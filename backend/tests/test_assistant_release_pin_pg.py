"""Production sequence pin transaction order, with no provider calls."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.data import assistant_publish_pg as publish
from backend.app.data import assistant_runtime_pg as runtime
from backend.app.data.assistant_release_pg import ReleaseSequencePin, lock_production_release
from backend.app.routes.v2.assistant import AssistantFailure
from backend.app.services.assistant.orchestrator import RoutingStop
from backend.tests.test_assistant_publish_pg import fixture

DEPLOYMENT = "dpl_" + "D"*24
EXPIRY = 4_100_000_000
PIN = ReleaseSequencePin(DEPLOYMENT, 31, 12, EXPIRY)


class DB:
    def __init__(self, *, latest=(31,12), succeeded=False):
        self.latest = latest
        self.succeeded = succeeded
        self.events = []
        self.row = None
        self.rowcount = 1
        self.epoch = datetime.now(timezone.utc)
        self.message = str(uuid4())

    def execute(self, statement, args=None):
        if "assistant_lock_release_approvals" in statement:
            self.events.append(("guard",args))
            self.row = {"admitted": args == (DEPLOYMENT, *self.latest, EXPIRY)}
        elif "assistant_mark_external_dispatch" in statement:
            self.events.append("mark")
            self.row = {"outcome":"ok"}
        elif "assistant_settle_external" in statement:
            self.events.append("settle")
            self.row = {"state":"succeeded"}
        elif "FROM smartcampus_private.assistant_operations" in statement:
            self.row = {"state":"succeeded" if self.succeeded else "sending",
                        "attempt_status":"succeeded" if self.succeeded else "sending",
                        "message_id":self.message, "leased":True, "consent_epoch":self.epoch}
        elif "UPDATE smartcampus_private.assistant_operations" in statement:
            self.events.append("operation")
        elif "UPDATE smartcampus_private.workspace_requests" in statement:
            self.events.append("receipt")
        return self

    def fetchone(self):
        return self.row

    @contextmanager
    def transaction(self, _actor, *, consent):
        assert consent is True
        self.events.append("begin")
        try:
            yield self
        except Exception:
            self.events.append("rollback")
            raise
        else:
            self.events.append("commit")


def test_unpinned_preview_and_bad_production_pin_never_query_release_ledger():
    db = DB()
    lock_production_release(db, SimpleNamespace(production_scope=False,release_pin=None))
    for scope, pin in ((True,None),(True,{}),(False,PIN)):
        with pytest.raises(AssistantFailure) as err:
            lock_production_release(db,SimpleNamespace(production_scope=scope,release_pin=pin))
        assert err.value.code == "assistant_disabled"
    assert not db.events
    for ident,seq in (("wrong",7),(DEPLOYMENT,True),(DEPLOYMENT,0),(DEPLOYMENT,2**63)):
        with pytest.raises(ValueError):
            ReleaseSequencePin(ident,seq,12,EXPIRY)


@pytest.mark.parametrize(("scope","latest","expected"), [
    (True,(31,12),["begin",("guard",(DEPLOYMENT,31,12,EXPIRY)),"mark","commit"]),
    (True,(32,12),["begin",("guard",(DEPLOYMENT,31,12,EXPIRY)),"rollback"]),
    (True,(31,13),["begin",("guard",(DEPLOYMENT,31,12,EXPIRY)),"rollback"]),
    (False,(32,13),["begin","mark","commit"]),
])
def test_latest_pin_checked_in_same_transaction_before_mark(monkeypatch,scope,latest,expected):
    db = DB(latest=latest)
    actor,key,thread,payload,prepared = fixture()
    prepared = replace(prepared,consent_epoch=db.epoch,
                       production_scope=scope,release_pin=PIN if scope else None)
    monkeypatch.setattr(runtime,"transaction",db.transaction)
    for name in ("_check_attempt","_wire_day","_check_current"):
        monkeypatch.setattr(runtime.ExternalRuntime,name,lambda *_a,**_kw:None)
    monkeypatch.setattr(runtime.ExternalRuntime,"_check_wire",lambda *_a:"2026-12-22")
    call = runtime.ExternalRuntime(actor=actor,key=key,operation=uuid4(),thread=thread,
                                   payload=payload,prepared=prepared,approved_notices={})
    request = SimpleNamespace(provider="openrouter",model="fixture",policy=SimpleNamespace(operator="fixture"))
    if "rollback" in expected:
        with pytest.raises(RoutingStop,match="assistant_disabled"):
            call.mark(object(),request)
    else:
        call.mark(object(),request)
    assert db.events == expected


@pytest.mark.parametrize(("scope","latest","already_saved","tail"), [
    (True,(31,12),False,[("guard",(DEPLOYMENT,31,12,EXPIRY)),"settle","persist","operation","receipt","load","commit"]),
    (True,(32,12),False,[("guard",(DEPLOYMENT,31,12,EXPIRY)),"rollback"]),
    (True,(31,13),False,[("guard",(DEPLOYMENT,31,12,EXPIRY)),"rollback"]),
    (True,(31,13),True,["load","commit"]),
    (False,(32,13),False,["settle","persist","operation","receipt","load","commit"]),
])
def test_latest_pin_checked_before_publication_never_rewrites_historical_replay(
        monkeypatch,scope,latest,already_saved,tail):
    db = DB(latest=latest,succeeded=already_saved)
    actor,key,thread,payload,prepared = fixture()
    prepared = replace(prepared,consent_epoch=db.epoch,
                       production_scope=scope,release_pin=PIN if scope else None)
    checked = SimpleNamespace(provider="openrouter",model="fixture",input_tokens=200,output_tokens=30,
                              request_fingerprint=prepared.request_fingerprint,
                              source_fingerprint=prepared.source.fingerprint)
    saved = {"assistant": True,"id": db.message,"model": checked.model,"provider":checked.provider}
    monkeypatch.setattr(publish,"transaction",db.transaction)
    monkeypatch.setattr(publish,"_receipt",lambda *_a:{"result":saved})
    monkeypatch.setattr(publish,"_notice",lambda *_a:SimpleNamespace(
        rollout="allowlist",version=prepared.notice_version,recipient_ids=prepared.recipient_ids,
        recipients=[SimpleNamespace(model=checked.model,provider=checked.provider)]))
    monkeypatch.setattr(publish,"_consent_state",lambda *_a: SimpleNamespace(accepted=True))
    monkeypatch.setattr(publish,"_current_consent_epoch",lambda *_a:db.epoch)
    monkeypatch.setattr(publish,"_fresh_source",lambda *_a:prepared.source)
    monkeypatch.setattr(publish,"check_production_audience",lambda *_a:None)
    monkeypatch.setattr(publish,"check_references",lambda *_a:None)
    monkeypatch.setattr(publish,"_persist_verified",lambda *_a,**_kw: db.events.append("persist") or saved)
    monkeypatch.setattr(publish,"_load_saved",lambda *_a: db.events.append("load") or "existing-safe-reply")
    args = dict(actor=actor,key=key,operation=uuid4(),thread=thread,payload=payload,prepared=prepared,
                checked=checked,approved_notices={},latency_ms=6,countdown_timeout_ms=1000)
    if "rollback" in tail:
        with pytest.raises(AssistantFailure) as err:
            publish.publish_external(**args)
        assert err.value.code == "assistant_disabled"
    else:
        assert publish.publish_external(**args) == "existing-safe-reply"
    assert db.events == ["begin",*tail]
