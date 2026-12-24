"""Actual signed standing fixture, typed Ax-only fence, no inference."""
from dataclasses import replace
import pytest
from backend.tests.test_assistant_standing_runtime_v2 import lab, ACTOR
from backend.app.services.assistant.axforge_standing_base import AxStandingBase, AxStandingRevoke, GATE, GATE_VALUE
from backend.app.services.assistant.axforge_public_bootstrap import ProductionPublicService
from backend.app.services.assistant import axforge_public_bootstrap as bootstrap
from backend.app.data.assistant_release_pg import ReleaseSequencePin
from uuid import UUID


def test_exact_ax_only_base_seal_and_cold_independent_revoke(lab):
    resolve=lab.resolve(ordinary_only=True)
    revoke=resolve.axforge_public_revocation(ACTOR)
    assert type(revoke) is AxStandingRevoke
    base=resolve.axforge_public_base(ACTOR,revoke)
    assert type(base) is AxStandingBase
    assert set(base.guard())=={"dpl","sha","ref","base_issue","base_revoke","base_expires","base_mode","base_generation","base_revoke_sha"}
    assert base.guard()["base_generation"]==4
    assert base.guard()["base_revoke_sha"]==lab.s["revoke_capsule_sha256"]
    assert resolve.personal_marker_pin(ACTOR) is None
    assert resolve.ordinary_recipient_pin(ACTOR,"axforge","qwen3.8-27b") is None
    assert resolve.axforge_public_base(ACTOR,replace(revoke, revoke_capsule_sha="f"*64)) is None
    lab.controls["native"]=False
    assert resolve.axforge_public_base(ACTOR,revoke) is None
    assert resolve.axforge_public_revocation(ACTOR)==revoke
    lab.controls["issue"]=False
    assert resolve.axforge_public_revocation(ACTOR)==revoke
    lab.controls["revoke"]=False
    assert resolve.axforge_public_revocation(ACTOR) is None


def test_positive_mount_defaults_off_but_cold_withdrawal_stays(lab,monkeypatch):
    resolve=lab.resolve(ordinary_only=True)
    env=dict(lab.env)
    service=ProductionPublicService(env,{"synthetic-key":object()},resolver=lambda *a,**k:resolve)
    thread=UUID(int=42)
    seen=[]
    def read(actor,sql,args,*,consent):
        assert "read_axforge_public_scope" in sql
        assert actor==ACTOR and not consent and args[0]==thread
        seen.append(args)
        return {"withdrawable":True}
    monkeypatch.setattr(service,"one",read)
    def hold(*a,**k):
        pytest.fail("independent public grant should never be consulted when day/gate closed")
    monkeypatch.setattr(bootstrap,"verify_public_policy",hold)
    x=service.current(ACTOR,thread)
    assert x is not None and x.guard is None and x.grant is None and x.row["withdrawable"]
    assert set(x.revoke_guard)=={"dpl","sha","ref","base_revoke","base_mode","base_revoke_sha"}
    env[GATE]=GATE_VALUE
    lab.day["invalidated"]=True
    x=service.current(ACTOR,thread)
    assert x is not None and x.guard is None and x.grant is None
    assert len(seen)==2


def test_independent_ax_manifest_mandatory_even_current_base(lab,monkeypatch):
    resolve=lab.resolve(ordinary_only=True)
    env=dict(lab.env);env[GATE]=GATE_VALUE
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
