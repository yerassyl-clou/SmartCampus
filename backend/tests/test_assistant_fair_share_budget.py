from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError
from psycopg.errors import UndefinedFunction
import pytest

from backend.app.data.assistant_fair_share_pg import read_budget
from backend.app.data.assistant_runtime_pg import _stop
from backend.app.routes.v2.assistant import (
    AssistantBudgetV1, AssistantFailure, AssistantStatus, ConsentState, ERRORS,
)
from backend.app.services.assistant.orchestrator import _GLOBAL_STOPS, RoutingStop
from backend.app.services.assistant.service import _PUBLIC

NOW = datetime(2026,12,24,13,59,tzinfo=timezone.utc)
RESET = datetime(2026,12,25,tzinfo=timezone.utc)
BUDGET = dict(version=1, provider="cloudflare", resource="neurons", state="available",
              remaining_percent=73, entitlement_units=350, accounted_units=96, held_units=0,
              shared_burst_available=True, resets_at=RESET.isoformat())
CODE = "assistant_personal_budget_limit"


class FakeDB:
    def __init__(self, budget):
        self.budget = budget
        self.calls = []

    @contextmanager
    def transaction(self):
        yield

    def execute(self, statement, args):
        self.calls.append((statement,args))
        if isinstance(self.budget, Exception):
            raise self.budget
        return self

    def fetchone(self):
        return {"budget": self.budget}


def status(accepted=True):
    return AssistantStatus(available=True, notice_version="reviewed-notice", used=2,
                           resets_at=NOW + timedelta(hours=5), server_time=NOW,
                           consent=ConsentState(accepted=accepted))


def test_versioned_balance_never_overwrites_technical_count_and_old_wire_has_no_budget():
    old=status()
    db=FakeDB(BUDGET)
    budget=read_budget(db,old,{"daily_used":2})
    assert budget is None
    # 254 remaining out of 350 = 72% when displayed conservatively (floor).
    exact=dict(BUDGET,remaining_percent=72)
    budget=read_budget(FakeDB(exact),old,{"daily_used":2})
    assert budget.remaining_percent==72 and budget.resets_at==RESET
    assert db.calls[0][1]==("reviewed-notice",)
    legacy=old.wire_status()
    assert "budget" not in legacy and legacy["daily_limit"]==15
    metered=old.model_copy(update={"budget":budget}).wire_status()
    assert metered["used"]==legacy["used"]==2 and metered["resets_at"]==legacy["resets_at"]
    assert metered["budget"]["provider"]=="cloudflare"
    gated=read_budget(FakeDB(exact),old,{"daily_used":15})
    assert gated.state=="limited" and not gated.shared_burst_available
    rolling=read_budget(FakeDB(exact),old,{"daily_used":2,"rolling_used":5,"rolling_limit":5})
    assert rolling.state=="limited" and not rolling.shared_burst_available


@pytest.mark.parametrize("update",[
    {"state":"unavailable"}, {"state":"limited","shared_burst_available":True},
    {"state":"available","remaining_percent":101}, {"entitlement_units":True},
    {"resets_at":"2026-12-25T05:00:00+05:00"},
    {"remaining_percent":True},
])
def test_invalid_balance_not_rendered(update):
    with pytest.raises(ValidationError):
        AssistantBudgetV1.model_validate(dict(BUDGET,remaining_percent=72)|update)


def test_unavailable_consent_and_rollback_compatible():
    una=dict(BUDGET,state="unavailable",remaining_percent=None,entitlement_units=None,
             accounted_units=None,held_units=None,shared_burst_available=False)
    assert read_budget(FakeDB(una),status(False),{"daily_used":2}).state=="unavailable"
    assert read_budget(FakeDB(dict(BUDGET,remaining_percent=72)),status(False),{"daily_used":2}) is None
    assert read_budget(FakeDB(None),status(),{"daily_used":2}) is None
    assert read_budget(FakeDB(UndefinedFunction("migration not present")),status(),{"daily_used":2}) is None
    assert read_budget(FakeDB(dict(BUDGET,remaining_percent=72,resets_at=NOW)),status(),{"daily_used":2}) is None


def test_typed_budget_error_is_terminal_and_never_provider_fallback():
    assert CODE in _GLOBAL_STOPS
    assert _PUBLIC[CODE]==CODE and ERRORS[AssistantFailure(CODE).code]==429
    with pytest.raises(RoutingStop) as failure:
        _stop(CODE)
    assert str(failure.value)==CODE



@pytest.mark.parametrize("meter_marker,production,code,committed",[
    (True, True, CODE, True),
    (True, True, "skipped_daily_limit", True),
    (False, True, CODE, False),
    (True, False, CODE, False),
    (True, True, "unknown_outcome", False),
])
def test_reserve_denial_commits_only_reviewed_snapshot(monkeypatch,meter_marker,production,code,committed):
    from types import SimpleNamespace as NS
    from backend.app.data import assistant_runtime_pg as runtime
    from backend.app.services.assistant.orchestrator import RoutingSkip
    events = []
    class OutcomeDB:
        def execute(self,*args):
            return self
        def fetchone(self):
            return {"outcome":code,"fair_share_observed":meter_marker}
    @contextmanager
    def tx(*args,**kwargs):
        try:
            yield OutcomeDB()
        except Exception:
            events.append("rollback")
            raise
        else:
            events.append("commit")
    monkeypatch.setattr(runtime,"transaction",tx)
    model=object.__new__(runtime.ExternalRuntime)
    model.actor="fixture"
    model.operation="fixture"
    model.prepared=NS(production_scope=production,notice_version="fixture",source=NS(fingerprint="fixture"),release_pin=None)
    model._check_wire=lambda request: "fixture"
    model._configure_timeout=lambda db: None
    model._lock=lambda db: None
    model._wire_day=lambda db,prompt_day: None
    model._check_current=lambda *args,**kwargs: None
    request=NS(provider="cloudflare",model="fixture",policy=NS(operator="fixture"),prompt=NS(input_tokens=1,max_output_tokens=1))
    with pytest.raises((RoutingStop,RoutingSkip)):
        model.begin(request)
    assert events == ["commit" if committed else "rollback"]


@pytest.mark.parametrize("guard_current",[True,False])
def test_standing_generation_checked_before_fair_share_reservation(monkeypatch,guard_current):
    from types import SimpleNamespace as NS
    from backend.app.data import assistant_runtime_pg as runtime
    from backend.app.data.assistant_release_pg import ReleaseSequencePin
    events=[]
    pin=ReleaseSequencePin("dpl_fixture123",1,1,1799000000,4,"a"*40,"xfixvobhhzdvxajjwjlj")
    class OutcomeDB:
        def execute(self,query,*args):
            assert "assistant_reserve_external" in query and "cf_fair_share_v1_observed" in query
            events.append("native")
            return self
        def fetchone(self):
            return {"outcome":CODE,"fair_share_observed":True}
    @contextmanager
    def tx(*args,**kwargs):
        try:
            yield OutcomeDB()
        except Exception:
            events.append("rollback")
            raise
        else:
            events.append("commit")
    def bind(db,current):
        assert current is pin
        events.append("standing")
        if not guard_current:
            raise AssistantFailure("assistant_disabled")
    monkeypatch.setattr(runtime,"transaction",tx)
    monkeypatch.setattr(runtime,"bind_standing_pin",bind)
    model=object.__new__(runtime.ExternalRuntime)
    model.actor="fixture";model.operation="fixture"
    model.prepared=NS(production_scope=True,notice_version="fixture",source=NS(fingerprint="fixture"),release_pin=pin)
    model._check_wire=lambda request:"fixture"
    model._configure_timeout=lambda db:None
    model._lock=lambda db:None
    model._wire_day=lambda db,day:None
    model._check_current=lambda *a,**kw:None
    request=NS(provider="cloudflare",model="fixture",policy=NS(operator="fixture"),prompt=NS(input_tokens=1,max_output_tokens=1))
    with pytest.raises(RoutingStop) as e:
        model.begin(request)
    assert str(e.value)==(CODE if guard_current else "assistant_disabled")
    assert events==(["standing","native","commit"] if guard_current else ["standing","rollback"])
