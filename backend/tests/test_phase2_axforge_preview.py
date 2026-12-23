"""Synthetic offline route + scope, rate, identity and wire controls only."""
from datetime import date,datetime,time as daytime,timedelta,timezone
from uuid import UUID
from types import SimpleNamespace
from hashlib import sha256
import asyncio
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.auth_v2 import require_actor
from backend.app.routes.v2 import phase2_axforge as web
from backend.app.services.assistant import phase2_axforge_preview as ax
from backend.app.services.assistant.contracts import WireReply

ACTOR = "22222222-2222-4222-8222-222222222222"
DOC = "66666666-6666-4666-8666-666666666610"
OP = UUID(int=22)
RECEIPT = UUID(int=23)
QUOTE = "Final line: The capstone is a printed rainfall atlas."
SECRET = "orx_live_fixture_only_not_a_valid_key"
KID="phase2-axforge-preview-fixture"

def sh(raw):
    return sha256(raw.encode() if isinstance(raw,str) else raw).hexdigest()

def fixtures(change=None,env_changes=None):
    now=int(time.time())
    env={ax.GATE:ax.MODE,ax.KEY:SECRET,"VERCEL":"1","VERCEL_ENV":"preview","VERCEL_TARGET_ENV":"preview",
         "VERCEL_GIT_COMMIT_REF":ax.BRANCH,"VERCEL_DEPLOYMENT_ID":"dpl_"+"a"*22,"VERCEL_GIT_COMMIT_SHA":"a"*40,
         "VERCEL_URL":"smartcampus-backend-a12345678-yerassyl-clous-projects.vercel.app",
         "SMARTCAMPUS_PREVIEW_SUPABASE_REF":ax.TENANT,"SMARTCAMPUS_SUPABASE_URL":f"https://{ax.TENANT}.supabase.co",
         "SMARTCAMPUS_WORKSPACE_SERVICE":"1","SMARTCAMPUS_WORKSPACE_AUTH":"1","SMARTCAMPUS_RELEASE_MODE":"workspace"}
    pin=ax.target_from_env(env)
    d=dict(schema=ax.MODE,tenant=ax.TENANT,deployment=pin.vercel_deployment_id,sha=pin.git_sha,hostname=pin.backend_hostname,
        team="team_"+"q"*20,project="prj_"+"k"*20,sequence=1,actor=ACTOR,document=DOC,
        billing_model=ax.MODEL,wire_model=ax.MODEL,region="eu-se-1",operator="AxForge",source_original_sha="a"*64,
        source_text_sha="b"*64,quote_sha=sh(QUOTE),chunk_count=3,wire_sha=sh(ax.freeze_wire(QUOTE)),
        account_tag="c"*64,credential_sha=sh(SECRET),catalog_evidence_sha="d"*64,funding_evidence_sha="e"*64,
        privacy_evidence_sha="f"*64,period_start=now-1000,period_end=now-1000+2592000,reviewed_at=now-30,
        expires_at=now+300,external_used_upper=54000,external_holds_upper=0,free_grant=3000000,safe_cap=2700000)
    d.update(dict.fromkeys(ax._POSITIVE,True))
    d.update(change or {})
    raw=ax._canon(d)
    digest=sh(raw)
    priv=Ed25519PrivateKey.generate()
    signed=jwt.encode(dict(iss=ax.REVIEW_ISSUER,aud=ax.REVIEW_AUDIENCE,sub=pin.vercel_deployment_id,
        iat=now-20,nbf=now-20,exp=now+440,sha256=digest,sequence=d['sequence'],scope=ax.MODE),
        priv,algorithm="EdDSA",headers={"typ":ax.REVIEW_TYPE,"kid":KID})
    keys={KID:ax.ScopedReviewKey(priv.public_key(),now-400,now+900)}
    env.update(env_changes or {})
    return env, pin, keys, dict(manifest=raw,approval=digest,capsule=signed,quote=QUOTE), d

@pytest.mark.parametrize("change",[
  {k:False} for k in ax._POSITIVE
]+[{"wire_model":"qwen3.8-27b"},{"billing_model":"qwen3.8-27b"},{"period_end":"2027-01-21"},
    {"account_tag":"0"*64},{"external_used_upper":2698673},{"external_holds_upper":-1},
    {"tenant":"some-different-tenant"},{"actor":str(UUID(int=2))},{"schema":"ordinary-v1"}])
def test_scoped_capsule_refuses_misclassified_free_model_or_period(change):
    _,pin,keys,row,_=fixtures(change)
    assert ax.verify_permit(row,pin,ACTOR,keys) is None

def test_scoped_capsule_tamper_wrong_quote_issuer_and_gate_do_not_register():
    env,pin,keys,row,d=fixtures()
    assert ax.verify_permit(row,pin,ACTOR,keys)
    assert ax.verify_permit(row|{"quote":"Final line: This was not approved."},pin,ACTOR,keys) is None
    assert ax.verify_permit(row|{"manifest":row["manifest"]+" "},pin,ACTOR,keys) is None
    assert ax.verify_permit(row,pin,ACTOR,{KID:ax.ScopedReviewKey(keys[KID].public_key,d["expires_at"],d["expires_at"]+20)}) is None
    assert ax.target_from_env(env|{"VERCEL_TARGET_ENV":"production"}) is None
    assert ax.target_from_env(env|{"SMARTCAMPUS_PRODUCTION_SUPABASE_REF":"p"*20}) is None
    assert ax.target_from_env(env|{"VERCEL_GIT_COMMIT_REF":"main"}) is None
    assert ax.target_from_env(env|{ax.GATE:"off"}) is None
    assert not web.install_phase2_axforge(FastAPI(),env,keys={},platform_ok=lambda *_:True)

def wire_reply(**edits):
    value={"model":ax.MODEL,"usage":{"prompt_tokens":80,"completion_tokens":22,"total_tokens":102},
           "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":json.dumps({"quote":QUOTE})}}]}
    return WireReply(200,value|edits)


class DB:
    def __init__(self,row):
        self.row,self.saved=row,None
        self.marks,self.settles,self.live_reads=0,0,0
        self.allowed=True
    def review(self,*_): return self.row
    def result(self,*_): return self.saved
    def mark(self,*_):
        self.marks+=1
        return {"result":"newly_marked","receipt":RECEIPT,
                "launch_not_after":datetime.fromtimestamp(time.time()+4,timezone.utc)}
    def live(self,*_):
        self.live_reads+=1
        return self.allowed
    def settle(self,*params):
        self.settles+=1
        ok,i,o,elapsed=params[-4:]
        state="uncertain" if i is None else "accepted" if ok else "invalid"
        self.saved=dict(state=state,billed_input=i,billed_output=o,latency_ms=elapsed,wire_model=params[-5].wire_model)
        return state


def test_actual_router_one_mock_request_same_key_replay_scope_and_no_exposed_content(monkeypatch):
    env,_,keys,row,_=fixtures(single_use_fields()|{"qa_actor_scope":ax._QA_SCOPE})
    db=DB(row)
    api=FastAPI()
    api.dependency_overrides[require_actor]=lambda:ACTOR
    assert web.install_phase2_axforge(api,env,keys=keys,platform_ok=lambda req,permit:True,store=db)
    calls=[]
    async def mock_post(req,body,seconds,transport,fenced):
        assert await fenced()
        assert seconds==12.0 and body==ax.freeze_wire(QUOTE)
        assert req.headers["Authorization"]=="Bearer "+SECRET
        assert not any(x in body for x in (ACTOR.encode(),DOC.encode(),b"course member",b"external_tool"))
        calls.append(1)
        return wire_reply()
    monkeypatch.setattr(ax,"_post",mock_post)
    c=TestClient(api)
    for bad in ({"confirmation":"other"},{"confirmation":"synthetic-only","question":"private"}):
        assert c.post(ax.PATH,headers={"idempotency-key":str(OP)},json=bad).status_code==422
    assert c.get(ax.PATH).json()["data"]=={"status":"reviewed"}
    assert c.get(ax.PATH+"?nope=1").status_code==422
    assert c.post(ax.PATH+"?nope=1",json={"confirmation":"synthetic-only"}).status_code==422
    assert c.put(ax.PATH,json={"confirmation":"synthetic-only"}).status_code==405
    one=c.post(ax.PATH,headers={"idempotency-key":str(OP)},json={"confirmation":"synthetic-only"})
    two=c.post(ax.PATH,headers={"idempotency-key":str(OP)},json={"confirmation":"synthetic-only"})
    assert one.json()["data"]==two.json()["data"] and set(one.json()["data"])=={"status","model","wire_model","billed_input","billed_output","latency_ms","grounded_exact_quote"}
    assert one.json()["data"]["status"]=="accepted" and quote_absent(one) and one.headers["cache-control"]=="no-store"
    assert db.marks==db.settles==len(calls)==1

def quote_absent(response):
    return QUOTE not in response.text and SECRET not in response.text and ACTOR not in response.text


@pytest.mark.parametrize("state", ["wrong_key","platform","alias","late","timeout","bad_usage"])
def test_negative_cases_preserve_holds_and_never_auto_send(monkeypatch,state):
    env,_,keys,row,_=fixtures(single_use_fields()|{"qa_actor_scope":ax._QA_SCOPE})
    db=DB(row)
    if state=="wrong_key": env[ax.KEY]="AIza_wrong_provider"
    calls=[]
    async def mock_post(req,body,seconds,transport,fenced):
        calls.append(1)
        if state=="late":
            db.allowed=False
            assert not await fenced()
            return WireReply(delivery_uncertain=True)
        if state=="alias": return wire_reply(model="qwen3.8-27b")
        if state=="timeout": raise TimeoutError()
        if state=="bad_usage": return wire_reply(usage={"prompt_tokens":80,"completion_tokens":130,"total_tokens":210})
        return wire_reply()
    monkeypatch.setattr(ax,"_post",mock_post)
    result=asyncio.run(ax.canary(env,ACTOR,OP,request=object(),keys=keys,
        platform_ok=lambda *_:state!="platform",store=db))
    if state in ("wrong_key","platform"):
        assert result["status"]=="disabled" and calls==[] and db.marks==db.settles==0
    else:
        assert result["status"]=="uncertain" and result["billed_input"] is None and db.marks==db.settles==len(calls)==1


def single_use_fields():
    # Fixture date only models the disclosure; not today's vendor dashboard.
    refill=datetime.now(timezone.utc).date()+timedelta(days=28)
    conservative=int(datetime.combine(refill-timedelta(days=1),daytime.min,tzinfo=timezone.utc).timestamp())
    return dict(funding_mode="single_use_no_rollover",no_rollover=True,cycle_reset_date_only=refill.isoformat(),
                nonrenewing_cutoff=conservative,period_start=None,period_end=None,actual_vendor_used=52898)


def test_nonrenewing_funding_requires_no_period_instants_and_stricter_cutoff():
    one=single_use_fields()
    _,pin,keys,row,_=fixtures(one)
    assert ax.verify_permit(row,pin,ACTOR,keys)
    for bad in ({"no_rollover":False},{"period_start":int(time.time())},{"period_end":int(time.time())+2592000},
        {"nonrenewing_cutoff":one["nonrenewing_cutoff"]+1},{"cycle_reset_date_only":"2027-01-21T00:00:00Z"},
        {"nonrenewing_cutoff":int(time.time())+10},{"actual_vendor_used":54001},{"external_holds_upper":2690000},
        {"funding_mode":"rolling"},{"wallet_zero":False}):
        _,pin,keys,row,_=fixtures(one|bad)
        assert ax.verify_permit(row,pin,ACTOR,keys) is None


def mapped_one_shot_fields():
    return single_use_fields() | {
        "wire_model":ax.WIRE_ALIAS,"wire_sha":sh(ax.freeze_wire(QUOTE,ax.WIRE_ALIAS)),
        "wire_billing_map":"axforge-qwen38-openai-wire-to-serverless-billing-v1",
        "vendor_usage_evidence_sha":"a"*64,"official_wire_docs_sha":"b"*64,
    }


def test_pinned_one_shot_mapping_not_generic_model_normalization():
    mapped=mapped_one_shot_fields()
    _,pin,keys,row,_=fixtures(mapped)
    permit=ax.verify_permit(row,pin,ACTOR,keys)
    assert permit and permit.wire_model=="qwen3.8-27b"
    assert json.loads(permit.wire)["model"]=="qwen3.8-27b"
    assert ax._classify(wire_reply(model="qwen3.8-27b"),QUOTE,permit.wire_model)==(True,80,22)
    assert ax._classify(wire_reply(model=ax.MODEL),QUOTE,permit.wire_model)==(False,None,None)
    assert ax._classify(wire_reply(model="qwen3.8-27b-unknown"),QUOTE,permit.wire_model)==(False,None,None)
    for bad in ({"wire_billing_map":"unreviewed"},{"vendor_usage_evidence_sha":"0"*64},
        {"official_wire_docs_sha":None},{"catalog_evidence_sha":"0"*64},{"wire_model":"qwen3.8-27b-new"},
        {"billing_model":"qwen3.8-27b"},{"funding_mode":"exact_utc_30d"},{"wire_sha":sh(ax.freeze_wire(QUOTE))}):
        _,pin,keys,row,_=fixtures(mapped|bad)
        assert ax.verify_permit(row,pin,ACTOR,keys) is None


@pytest.mark.parametrize("fields",[
    {},single_use_fields(),mapped_one_shot_fields(),
    {"qa_actor_scope":ax._QA_SCOPE},
    single_use_fields()|{"qa_actor_scope":"old-admin-scope"},
])
def test_old_or_unreviewed_non_admin_scope_never_enters_send_lane(fields):
    env,_,keys,row,_=fixtures(fields)
    db=DB(row)
    status=asyncio.run(ax.canary(env,ACTOR,OP,request=object(),keys=keys,
        platform_ok=lambda *_:True,store=db))
    assert status=={"status":"disabled"} and db.marks==0 and db.settles==0

def test_new_signed_exact_scope_is_tagged_independently():
    env,pin,keys,row,_=fixtures(mapped_one_shot_fields()|{"qa_actor_scope":ax._QA_SCOPE})
    assert ax.verify_permit(row,pin,ACTOR,keys).qa_scope_authorized is True
    db=DB(row)
    assert asyncio.run(ax.preview_readiness(env,ACTOR,request=object(),keys=keys,platform_ok=lambda *_:True,store=db))
    assert db.marks==0 and db.settles==0
