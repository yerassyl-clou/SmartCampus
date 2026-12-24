import json
import time
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.services.assistant import axforge_public_policy as policy
from backend.app.services.assistant.release_capsule import AUDIENCES, HEADER_TYPES, ISSUER, PinnedPublicKey
from backend.tests.test_assistant_axforge_production_synthetic import digest, target
from backend.tests.test_assistant_production_binding import fixtures

EDITION=UUID("66666666-6666-4666-8666-666666666699")
SECTIONS={"objective":"Map ocean currents and compare seasonal changes.",
          "assessment":"Projects 60%, final exam 40%.",
          "submission":"Submit project on 18 May 2027.",
          "deliverable":"A coastal current atlas."}
KID="axforge-public-v1-fixture"

def make(*, env_changes=None, changes=None, edition_raw=None, wrong_digest=False, raw_override=None, kid=KID):
    env,*_=fixtures()
    env.update({"VERCEL_TARGET_ENV":"production",policy.GATE:policy.MODE,**(env_changes or {})})
    snap=target(env)
    now=int(time.time())
    raw_edition=edition_raw or policy.encode_curated_edition(SECTIONS)
    fields=dict(schema=policy.MODE,model=policy.MODEL,operator=policy.OPERATOR,region=policy.REGION,
        notice=policy.NOTICE,recipient=policy.RECIPIENT,controller_approval_ref_sha="a"*64,
        vendor_terms_snapshot_sha="b"*64,terms_profile=policy.TERMS_PROFILE,terms_reviewed_at=now-120,
        region_evidence_sha="7"*64,region_reviewed_at=now-120,
        account_evidence_sha="c"*64,account_tag="d"*64,key_sha256="e"*64,
        period_start=now-500,period_end=now-500+2592000,outside_used_upper=54_000,outside_holds_upper=12_000,
        grant_tokens=3_000_000,safe_cap=2_700_000,reviewed_at=now-100,expires_at=now+300,max_input=15_000,token_bound_sha="5"*64,
        edition=str(EDITION),edition_sha=digest(raw_edition),edition_authority_sha="9"*64)
    fields.update(dict.fromkeys(policy._POSITIVE,True))
    fields["region_binding_sha"]=policy.region_binding_digest(fields)
    fields.update(changes or {})
    manifest=raw_override or policy._canonical(fields)
    priv=Ed25519PrivateKey.generate()
    cap=jwt.encode(dict(iss=ISSUER,aud=AUDIENCES["issue"],sub=snap.subject,iat=now-60,nbf=now-50,exp=now+500,
        jti=str(uuid4()),schema=1,purpose="issue",sequence=8,target=snap.target_claim(),review_ref="native-trial",
        attestation_sha256=digest(manifest) if not wrong_digest else "f"*64),
        priv,algorithm="EdDSA",headers={"typ":HEADER_TYPES["issue"],"kid":kid})
    revoke_key=Ed25519PrivateKey.generate()
    revoke_kid="axforge-public-v1-revoke-fixture"
    revoke_cap=jwt.encode(dict(iss=ISSUER,aud=AUDIENCES["revoke"],sub=snap.subject,iat=now-60,nbf=now-50,exp=now+500,
        jti=str(uuid4()),schema=1,purpose="revoke",sequence=4,target=snap.target_claim(),review_ref="native-trial"),
        revoke_key,algorithm="EdDSA",headers={"typ":HEADER_TYPES["revoke"],"kid":revoke_kid})
    args=dict(expected=snap,capsule=cap,sequence=8,revoke_capsule=revoke_cap,revoke_sequence=4,
        public_policy_keys={kid:PinnedPublicKey("issue",priv.public_key(),now-600,now+600),
                           revoke_kid:PinnedPublicKey("revoke",revoke_key.public_key(),now-600,now+600)},
        manifest=manifest,now=lambda:now)
    return policy.verify_public_policy(env,**args),env,args,raw_edition

@pytest.mark.parametrize("change",[
    {"model":"qwen3.8-27b"},{"region":"us-east-1"},{"recipient":"cloudflare-ordinary-v1"},
    {"schema":"ordinary-v1"},{"schema":"axforge-production-synthetic-v1"},{"notice":"privacy-v2"},
    {"period_end":"2027-01-21"},{"period_end":True},{"expires_at":0},
    {"grant_tokens":0},{"safe_cap":3_000_000},{"outside_used_upper":-1},
    {"outside_used_upper":2_699_000,"outside_holds_upper":1_000},
    {"edition":str(UUID(int=0))},{"edition_authority_sha":"0"*64},{"account_evidence_sha":"f"*63},{"key_sha256":"0"*64},
    {"unexpected_source":"upload"},*[{k:False} for k in policy._POSITIVE],
])
def test_signed_misclassified_or_nonfree_proof_still_denied(change):
    cap,env,*_=make(changes=change)
    assert cap is None and not env.protected_reads

def test_guard_rejects_ambient_enable_policy_loss_and_wrong_authority():
    cap,env,args,_=make()
    assert cap is not None and not env.protected_reads
    assert make(env_changes={policy.GATE:"off"})[0] is None
    assert make(env_changes={"VERCEL_TARGET_ENV":"preview"})[0] is None
    assert make(env_changes={"VERCEL":"0"})[0] is None
    assert make(env_changes={"VERCEL_URL":"campus.example.com"})[0] is None
    assert make(wrong_digest=True)[0] is None
    assert make(kid="ordinary-issue-key")[0] is None
    assert make(raw_override='{"schema":"signed-public-edition-v1","schema":"ordinary-v1"}')[0] is None
    assert policy.verify_public_policy(env,**(args|{"sequence":7})) is None
    assert policy.verify_public_policy(env,**(args|{"revoke_sequence":3})) is None
    assert policy.verify_public_policy(env,**(args|{"revoke_capsule":args["capsule"]})) is None
    env["VERCEL_DEPLOYMENT_ID"]="dpl_WRONGDEPLOY"
    assert not policy.ready(env,args["expected"],cap)
    assert not env.protected_reads

@pytest.mark.parametrize("lang",["ru","kk","en"])
def test_exact_byte_frame_uses_only_specific_signed_public_sections(lang):
    grant,_,_,raw=make()
    wire=policy.frame_reviewed_edition(grant,stored_canonical=raw,intent="assessment",language=lang)
    assert wire and wire.wire_sha==digest(wire.payload.decode("ascii"))
    data=json.loads(wire.payload)
    assert data["model"] == "qwen3.8-27b-nvfp4" and data["enable_thinking"] is False and data["stream"] is False
    assert [v["role"] for v in data["messages"]]==["system","user"]
    assert "Projects 60%" in data["messages"][1]["content"]
    assert all(v not in data["messages"][1]["content"] for v in ("18 May","coastal","currents"))
    assert not set(data)&{"user","metadata","tool","tools","attachments","thread","course","cache","extra_body"}
    assert str(EDITION).encode() not in wire.payload
    assert "Projects 60%" not in repr(wire)

@pytest.mark.parametrize("value",[
    "Address: lecture@example.edu","Website https://example.edu","ＷＷＷ．example.edu",
    "Student ID: 012345678910","Student ID: A3055","Это ИИН: 123",
    "External identifier UUID a1aaaaaa-bbbb-cc99-8ddd-aeaeaeaeeeee",
    "Invisible\u202econtrol"," Noncanonical space ","Decomposed e\u0301",
])
def test_obvious_sensitive_or_noncanonical_material_is_rejected_even_when_signed(value):
    raw=policy._canonical(SECTIONS|{"deliverable":value})
    grant,_,_,_=make(edition_raw=raw)
    assert grant and policy.encode_curated_edition(SECTIONS|{"deliverable":value}) is None
    assert policy.frame_reviewed_edition(grant,stored_canonical=raw,intent="deliverable",language="en") is None

def test_arbitrary_user_chat_history_or_edited_source_never_framed():
    grant,_,_,raw=make()
    assert policy.frame_reviewed_edition(grant,stored_canonical=raw,intent="my instructor's name",language="en") is None
    assert policy.frame_reviewed_edition(grant,stored_canonical=raw,intent="summary",language="ru-KZ") is None
    assert policy.frame_reviewed_edition(grant,stored_canonical=raw+" ",intent="summary",language="en") is None
    with pytest.raises(TypeError):
        policy.frame_reviewed_edition(grant,stored_canonical=raw,intent="summary",language="en",history=["private"])


def _mapped(*, single=False):
    fields=dict(delivery_mode=policy.DIRECT,notice_sha=policy.NOTICE_SHA,wire_model="qwen3.8-27b",wire_binding_sha="1"*64,catalog_sha="2"*64,actual_vendor_used=52_898,
                funding_mode="exact_utc_30d",cycle_reset_date_only=None,nonrenewing_cutoff=None,no_rollover=False,
                long_budget=True,same_account_catalog_and_billing=True,exclusive_current_writer=True,
                no_outstanding_unknown_meter=True)
    if single:
        from datetime import datetime,timedelta,timezone
        safe=datetime.now(timezone.utc)+timedelta(days=4)
        conservative=int(safe.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
        refill=(safe+timedelta(days=1)).date().isoformat()
        fields.update(funding_mode="single_use_no_rollover",cycle_reset_date_only=refill,
                      nonrenewing_cutoff=conservative,no_rollover=True,long_budget=False,period_start=None,period_end=None)
    return fields


@pytest.mark.parametrize("single",[True,False])
def test_exact_signed_public_wire_alias_remains_distinct_from_billed_model(single):
    grant,*_=make(changes=_mapped(single=single))
    assert grant and grant.wire_model=="qwen3.8-27b" and grant.long_budget is (not single)


@pytest.mark.parametrize("changes",[
    {"same_account_catalog_and_billing":False},{"wire_binding_sha":"0"*64},
    {"wire_model":"qwen3.8-27b-nvfp4"},{"delivery_mode":"automatic-fallback"},{"notice_sha":"a"*64},{"exclusive_current_writer":False},{"no_outstanding_unknown_meter":False},
    {"actual_vendor_used":54_001},{"nonrenewing_cutoff":0},{"long_budget":True},{"no_rollover":False},
    {"cycle_reset_date_only":"anytime"},{"period_start":42},
])
def test_correctly_signed_but_unqualified_one_shot_public_mapping_rejected(changes):
    grant,*_=make(changes=_mapped(single=True)|changes)
    assert grant is None


def bounded_fields():
    return _mapped(single=True)|{"funding_mode":policy.BOUNDED,"recurring_authorized":True,"aggregate_policy_sha":"8"*64,"max_input":7012}


def test_recurring_needs_exact_independent_mode_fields_and_second_runtime_gate():
    good=bounded_fields()
    reviewed,*_=make(changes=good,env_changes={policy.BOUNDED_GATE:policy.BOUNDED_GATE_VALUE})
    assert reviewed and reviewed.funding_mode==policy.BOUNDED and reviewed.aggregate_policy_sha=="8"*64
    no_gate,*_=make(changes=good)
    wrong,*_=make(changes=good,env_changes={policy.BOUNDED_GATE:"1"})
    assert no_gate is None and wrong is None
    first,*_=make(changes=_mapped(single=True),env_changes={policy.BOUNDED_GATE:policy.BOUNDED_GATE_VALUE})
    assert first and first.funding_mode==policy.ONE_SHOT and first.aggregate_policy_sha is None


@pytest.mark.parametrize("changed",[
    {"funding_mode":"bounded_nonrenewing_v1"},{"funding_mode":policy.ONE_SHOT},
    {"recurring_authorized":False},{"recurring_authorized":1},
    {"aggregate_policy_sha":"0"*64},{"aggregate_policy_sha":"8"*63},
    {"max_input":7013},{"long_budget":True},{"no_rollover":False},
    {"period_start":1},{"period_end":1},{"nonrenewing_cutoff":4102444800},
    {"no_outstanding_unknown_meter":False},{"exclusive_current_writer":False},
    {"no_paid_or_bonus_balance":False},{"delivery_mode":"automatic_fallback"},
    {"outside_used_upper":2_699_999,"outside_holds_upper":2},
])
def test_recurring_signed_negative_never_promotes_r5_or_weakens_privacy_budget(changed):
    value,*_=make(changes=bounded_fields()|changed,env_changes={policy.BOUNDED_GATE:policy.BOUNDED_GATE_VALUE})
    assert value is None


def test_recurring_cannot_be_encoded_as_manifest_without_signed_fields():
    missing=_mapped(single=True)|{"funding_mode":policy.BOUNDED}
    value,*_=make(changes=missing,env_changes={policy.BOUNDED_GATE:policy.BOUNDED_GATE_VALUE})
    assert value is None


@pytest.mark.parametrize("changes",[
    {"region":"eu-se-1"},
    {"region":"eu-es-1"},
    {"region":"eu-es-1+eu-se-1"},
    {"region":"eu-se-1+eu-es-1+us-east-1"},
    {"terms_profile":"unknown"},
    {"region_evidence_sha":"0"*64},
    {"region_binding_sha":"0"*64},
    {"region_reviewed_at":1},
    {"terms_reviewed_at":1},
    {"key_sha256":"f"*64},
    {"account_tag":"f"*64},
    {"vendor_terms_snapshot_sha":"f"*64},
    {"notice":"axforge-public-eea-overnight-ram-v1"},
])
def test_region_terms_pair_bound_evidence_denies_stale_or_unbound_signed_manifest(changes):
    grant,*_=make(changes=_mapped(single=True)|changes)
    assert grant is None


def test_current_two_region_manifest_with_fresh_same_account_proof():
    cap,env,args,_=make(changes=_mapped(single=True))
    assert cap and cap.region=="eu-se-1+eu-es-1" and cap.terms_profile==policy.TERMS_PROFILE
    assert cap.region_binding_sha==policy.region_binding_digest(json.loads(args["manifest"]))
    assert policy.region_proof_current(cap,args["now"]())
    assert policy.ready(env,args["expected"],cap,now=args["now"])
    from dataclasses import replace
    assert not policy.region_proof_current(replace(cap,region="eu-se-1"),args["now"]())
    assert not policy.region_proof_current(replace(cap,region_reviewed_at=1),args["now"]())
