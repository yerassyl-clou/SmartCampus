"""Known pre-commit short lease is distinct from a possibly committed mark."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app.data import assistant_runtime_pg
from app.routes.v2 import pg_chat
from app.services.assistant.orchestrator import RoutingStop


@pytest.mark.parametrize("remaining,spent,accepted", [(1085, 0, False), (4999, 2.1, False), (4999, .1, True)])
def test_cloudflare_app_uses_remaining_budget_before_commit(monkeypatch, remaining, spent, accepted):
    events = []
    ticks = iter((100, 100 + spent))
    monkeypatch.setattr(assistant_runtime_pg, "monotonic", lambda: next(ticks))
    rt = object.__new__(assistant_runtime_pg.ExternalRuntime)
    rt.actor = "fixture"
    rt.operation = "fixture-operation"
    rt.prepared = SimpleNamespace(notice_version="fixture", source=SimpleNamespace(fingerprint="fixture"))
    for name in ("_check_attempt", "_wire_day", "_configure_timeout", "_lock", "_check_current"):
        setattr(rt, name, lambda *args, **kwargs: None)
    rt._check_wire = lambda request: None
    monkeypatch.setattr(assistant_runtime_pg, "lock_production_release", lambda *_: None)
    row = SimpleNamespace(fetchone=lambda: {"outcome": "newly_marked", "remaining_ms": remaining})

    @contextmanager
    def atomic(*args, **kwargs):
        try:
            yield SimpleNamespace(execute=lambda *_: row)
        except Exception:
            events.append("rollback")
            raise
        else:
            events.append("commit")

    monkeypatch.setattr(assistant_runtime_pg, "transaction", atomic)
    request = SimpleNamespace(provider="cloudflare", model="fixture", policy=SimpleNamespace(operator="fixture"))
    if accepted:
        assert rt._mark(SimpleNamespace(), request, personal_binding=()) == pytest.approx(104.999)
    else:
        with pytest.raises(RoutingStop) as error:
            rt._mark(SimpleNamespace(), request, personal_binding=())
        assert str(error.value) == "assistant_rate_limit"
    assert events == ["commit" if accepted else "rollback"]


def test_ordinary_commit_callback_receives_original_unextended_physical_fence(monkeypatch):
    monkeypatch.setattr(pg_chat, "monotonic", lambda: 100)
    seen = []
    fence = pg_chat._GroqWireFence(lambda at: seen.append(at) or 104, canonical_precommit=True)
    fence.mark()
    assert seen == [105]
    assert fence._deadline == 104


@pytest.mark.parametrize("fence,recipient,accepted", [(101.085, 250, False), (105, 201, False), (105, 250, True)])
def test_ordinary_final_fence_is_before_any_commit_and_retains_only_definite_marks(
    monkeypatch, fence, recipient, accepted
):
    trace = []
    state = set()
    monkeypatch.setattr(pg_chat, "monotonic", lambda: 100)
    monkeypatch.setattr(pg_chat, "time", lambda: 200)

    def native(*args):
        state.update(("vendor", "canonical"))
        return 104.5

    def recipient_bind(*args):
        state.add("recipient")

    def sql(statement):
        trace.append(statement)
        if statement.startswith("ROLLBACK"):
            state.clear()

    monkeypatch.setattr(pg_chat, "admit", native)
    monkeypatch.setattr(pg_chat, "_bind_recipient_receipt", recipient_bind)
    db = SimpleNamespace(execute=sql)
    legacy_grant = pg_chat.OrdinaryGroqGrant(
        deployment_id="dpl_FixtureOnly", sequence=1, expires_at=recipient,
        notice="fixture-notice", notice_sha256="a" * 64, proof_class="approved_public_nonpersonal",
        capsule_sha256="b" * 64, manifest_sha256="c" * 64, evidence_sha256="d" * 64,
        account_tag="fixture_account", key_sha256="e" * 64, public_catalog_sha256=None,
    )
    call = lambda: pg_chat._prepare_ordinary_mark(
        db, "actor", "operation", None, None, legacy_grant, None, None, fence,
    )
    if accepted:
        assert call() == 104.5
        assert trace == ["SAVEPOINT ordinary_groq_precommit"]
        assert state == {"vendor", "canonical", "recipient"}
    else:
        with pytest.raises(pg_chat.HTTPException) as error:
            call()
        assert (error.value.status_code, error.value.detail) == (429, "chat_limit")
        assert trace == ["SAVEPOINT ordinary_groq_precommit", "ROLLBACK TO SAVEPOINT ordinary_groq_precommit",
                         "RELEASE SAVEPOINT ordinary_groq_precommit"]
        assert not state
