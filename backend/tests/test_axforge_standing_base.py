"""Actual signed standing fixture, typed Ax-only fence, no inference."""
from dataclasses import replace
import pytest
from backend.tests.test_assistant_standing_runtime_v2 import lab, ACTOR
from backend.app.services.assistant.axforge_standing_base import AxStandingBase, AxStandingRevoke, GATE, GATE_VALUE
from backend.app.services.assistant.axforge_public_bootstrap import ProductionPublicService
from backend.app.services.assistant import axforge_public_bootstrap as bootstrap
from backend.app.services.assistant.axforge_public_policy import GATE as PUBLIC_GATE, MODE as PUBLIC_MODE
from uuid import UUID


def test_exact_ax_only_base_seal_and_cold_independent_revoke(lab):
    resolve=lab.resolve(ordinary_only=True)
    revoke=resolve.axforge_public_revocation(ACTOR)
    assert type(revoke) is AxStandingRevoke
    base=resolve.axforge_public_base(ACTOR,revoke)
    assert type(base) is AxStandingBase
    assert set(base.guard())=={"dpl","sha","ref","base_issue","base_revoke","base_mode","base_issue_sha","base_revoke_sha"}
    assert base.guard()["base_issue_sha"]==lab.s["issue_capsule_sha256"]
    assert base.guard()["base_revoke_sha"]==lab.s["revoke_capsule_sha256"]
    assert resolve.personal_marker_pin(ACTOR) is None
    assert resolve.ordinary_recipient_pin(ACTOR,"axforge","qwen3.8-27b") is None
    assert resolve.axforge_public_base(ACTOR,replace(revoke, revoke_capsule_sha="f"*64)) is None
    lab.controls["native"]=False
    lab.day["invalidated"]=True
    assert resolve.axforge_public_base(ACTOR,revoke)==base
    lab.controls["static_native"]=False
    assert resolve.axforge_public_base(ACTOR,revoke) is None
    assert resolve.axforge_public_revocation(ACTOR)==revoke
    lab.controls["issue"]=False
    assert resolve.axforge_public_revocation(ACTOR)==revoke
    lab.controls["revoke"]=False
    assert resolve.axforge_public_revocation(ACTOR) is None


def test_positive_mount_defaults_off_but_static_withdrawal_stays(lab,monkeypatch):
    import asyncio
    resolve=lab.resolve(ordinary_only=True)
    env=dict(lab.env);env[PUBLIC_GATE]=PUBLIC_MODE
    service=ProductionPublicService(env,{"synthetic-key":object()},resolver=lambda *a,**k:resolve)
    thread=UUID(int=42); key=UUID(int=43); seen=[]
    def read(actor,sql,args,*,consent):
        assert actor==ACTOR and not consent
        assert args[0]==thread and "read_axforge_public_scope" not in sql
        seen.append(sql)
        if "axforge_public_privacy_status" in sql:
            assert set(args[1].obj)=={"dpl","sha","ref","base_revoke","base_mode","base_revoke_sha"}
            return {"withdrawable":True,"consent_revision":3}
        assert "write_axforge_public_consent_revision" in sql and ",false," in sql
        assert args[1]==key and args[-1]==3
        return {"result":"revoked"}
    monkeypatch.setattr(service,"one",read)
    monkeypatch.setattr(bootstrap,"verify_public_policy",lambda *a,**k:pytest.fail("privacy must never verify Ax grant"))
    assert service.current(ACTOR,thread) is None
    assert asyncio.run(service.privacy_status(ACTOR,thread))==(True,3)
    env.pop(PUBLIC_GATE)
    lab.controls["static_native"]=False;lab.controls["issue"]=False
    assert service.current(ACTOR,thread) is None
    assert asyncio.run(service.privacy_withdraw(ACTOR,thread,key,3)) is True
    assert asyncio.run(service.save_consent(ACTOR,thread,key,True,UUID(int=7),3)) is False
    assert asyncio.run(service.public_message(ACTOR,thread,key,"objective","en",UUID(int=7))).result=="disabled"
    assert len(seen)==2


def test_independent_ax_manifest_mandatory_even_current_base(lab,monkeypatch):
    resolve=lab.resolve(ordinary_only=True)
    env=dict(lab.env);env[GATE]=GATE_VALUE;env[PUBLIC_GATE]=PUBLIC_MODE
    service=ProductionPublicService(env,{"synthetic-key":object()},resolver=lambda *a,**k:resolve)
    monkeypatch.setattr(service,"one",lambda *a,**k:{"manifest":"invalid","withdrawable":True})
    seen=[]
    def deny(*a,**k):
        seen.append(k.get("manifest"));return None
    monkeypatch.setattr(bootstrap,"verify_public_policy",deny)
    x=service.current(ACTOR,UUID(int=4))
    assert x is not None and x.guard is None and x.grant is None and seen==["invalid"]
    env.pop("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")
    assert service.current(ACTOR,UUID(int=4)) is None
