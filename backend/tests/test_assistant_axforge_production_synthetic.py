"""Offline staged production AxForge. Ephemeral owner and real mock HTTP only."""
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import time
from uuid import UUID,uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.services.assistant import production_axforge_lane as a
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.contracts import PromptEnvelope
from backend.app.services.assistant.production_binding import ReleaseSequencePin
from backend.app.services.assistant.release_capsule import (
    AUDIENCES,HEADER_TYPES,ISSUER,DeploymentIdentity,PinnedPublicKey,
)
from backend.app.services.assistant.prompt import render
from backend.app.services.assistant.providers._http import send_once, WITHHELD_CREDENTIAL
from backend.tests.test_assistant_production_binding import fixtures as host_fixture

FAKE = "fixture_axforge_explicitly_not_a_secret"
ACTOR=UUID("22222222-2222-4222-8222-222222222222")
DOC=UUID("66666666-6666-4666-8666-666666666612")
TEXT="Synthetic season assignment ends after rain."
CHUNK=UUID("66666666-6666-4666-8666-666666666622")
OP=UUID("66666666-6666-4666-8666-666666666633")
ORIG="c"*64

def digest(x):
    return sha256(x.encode()).hexdigest()

def target(env):
    return DeploymentIdentity("team_"+"T"*24,"prj_"+"P"*24,env["VERCEL_DEPLOYMENT_ID"],
      env["VERCEL_URL"],"12345","main",env["VERCEL_GIT_COMMIT_SHA"],
      env["SMARTCAMPUS_PRODUCTION_SUPABASE_REF"],env["SMARTCAMPUS_PREVIEW_SUPABASE_REF"],
      env["SMARTCAMPUS_METRICS_WORKSPACE_ID"],env["SMARTCAMPUS_METRICS_RELEASE_ID"])

def proof(now,**extra):
    return dict(schema=a.PURPOSE,actor=str(ACTOR),document=str(DOC),original_sha=ORIG,text_sha=digest(TEXT),
        chunk_count=1,notice="test-ax-notice",account_tag="d"*64,key_sha256=digest(FAKE),
        period_start=now-1000,period_end=now-1000+2592000,provider_grant_tokens=3_000_000,
        safe_cap=2_700_000,external_used_bound=54_000,reviewed_at=now-90,expires_at=now+400,
        max_input=20_000,max_output=1000,context=30_000,synthetic_only=True,free_grant_verified=True,
        paid_and_bonus_balance_zero=True,automatic_top_up_off=True,exclusive_or_fenced_account=True,
        ephemeral_ram_disclosed=True) | extra

def ready(*, changes=None, envs=None, date=None, platform_alive=lambda:True):
    env,_,_,_=host_fixture()
    env.update({"VERCEL_TARGET_ENV":"production",a.GATE:a.PRODUCTION_MODE,"AXFORGE_API_KEY":FAKE,**(envs or {})})
    env.protected_reads.clear()
    snap=target(env)
    now=date or int(time.time())
    data=proof(now,**(changes or {}))
    raw=json.dumps(data,ensure_ascii=True,sort_keys=True,separators=(",",":"))
    signer=Ed25519PrivateKey.generate()
    claims=dict(iss=ISSUER,aud=AUDIENCES["issue"],sub=snap.subject,iat=now-60,nbf=now-50,exp=now+1000,
       jti=str(uuid4()),schema=1,purpose="issue",sequence=8,target=snap.target_claim(),review_ref="offline-synthetic",
       attestation_sha256=digest(raw))
    capsule=jwt.encode(claims,signer,algorithm="EdDSA",headers={"typ":HEADER_TYPES["issue"],"kid":"test-issue"})
    keys={"test-issue":PinnedPublicKey("issue",signer.public_key(),now-3600,now+7200)}
    lane=a.register_production_axforge(env,expected=snap,synthetic_capsule=capsule,capsule_sequence=8,raw_manifest=raw,
        release_keys=keys,ordinary_pin=ReleaseSequencePin(snap.vercel_deployment_id,5,3,now+500),
        platform_alive=platform_alive,clock=lambda:now)
    return lane,env,data,raw,now,capsule,keys,snap

def source():
    return assemble_context(DOC,[dict(id=CHUNK,document_id=DOC,chunk_index=0,locator="page:1",excerpt=TEXT)],
        source_sha256=ORIG,expected_text_sha256=digest(TEXT),expected_chunk_count=1,
        source_proof={"version":1,"format":"pdf","source_sha256":ORIG,"pages":["native_text"]},
        source_format="pdf",source_page_count=1,require_extraction_proof=True)

def prompt_now(now):
    system,user=render(full_text=TEXT,question=a.QUESTION,locale="en",now=datetime.fromtimestamp(now,timezone.utc))
    return PromptEnvelope(system,user,len(system.encode())+len(user.encode())+2048,1000)

def model_response(**extra):
    return {"model":"qwen3.8-27b","usage":{"prompt_tokens":150,"completion_tokens":8,"total_tokens":158},
        "choices":[{"message":{"role":"assistant","content":json.dumps({"status":"grounded","note":"",
             "claims":[{"text":TEXT,"quotes":[TEXT]}]})},"finish_reason":"stop"}]} | extra

@pytest.mark.parametrize("changes",[
    {"synthetic_only":False},{"free_grant_verified":False},{"automatic_top_up_off":False},
    {"paid_and_bonus_balance_zero":False},{"exclusive_or_fenced_account":False},
    {"ephemeral_ram_disclosed":False},{"safe_cap":3_000_000},{"external_used_bound":2_700_000},
    {"period_end":"2027-01-21"},{"max_output":2001},{"original_sha":"unknown"},
    {"schema":"ordinary-v1"},
])
def test_signed_but_wrong_scope_or_nonfree_evidence_never_registers(changes):
    lane,env,*_=ready(changes=changes)
    assert lane is None and env.protected_reads==[]

def test_default_gate_keeps_candidate_dormant():
    lane,env,*_=ready(envs={a.GATE:"off"})
    assert lane is None and env.protected_reads==[]

def test_transport_grammar_keeps_general_egress_denied():
    lane,_,_,_,now,*_=ready()
    assert lane is not None
    plan=lane._prepare(actor=ACTOR,operation=OP,source=source(),prompt=prompt_now(now))
    assert b'"enable_thinking":false' in plan.envelope
    compiled=a.axforge.build_request(plan.prompt,lane.grant.policy(),secret=WITHHELD_CREDENTIAL,
        now=now,schema=a.response_schema())
    def abort(_): raise AssertionError("staged compiler leaked into generic egress")
    assert send_once(compiled,timeout_seconds=2,transport=httpx.MockTransport(abort)).error_class=="skipped_policy"

@pytest.mark.parametrize("extra",[
    {"model":"qwen3.8-27b-nvfp4"},{"cost":"0.001"},{"usage":{"prompt_tokens":100,"completion_tokens":20,"total_tokens":119}},
    {"usage":{"prompt_tokens":300000,"completion_tokens":20,"total_tokens":300020}},
    {"choices":[{"message":{"reasoning_content":"never transmitted"},"finish_reason":"stop"}]},
])
def test_unknown_usage_wrong_model_or_nonzero_cost_single_lane_uncertain(extra):
    lane,_,_,_,now,*_=ready()
    receipt=a._parse(a.WireReply(200,model_response(**extra)),prompt_now(now),lane.grant.policy())
    assert receipt.delivery_uncertain and receipt.content is None

def test_witnessed_result_has_exact_tokens_and_provider():
    lane,_,_,_,now,*_=ready()
    receipt=a._parse(a.WireReply(200,model_response()),prompt_now(now),lane.grant.policy())
    assert receipt.error_class is None and (receipt.provider,receipt.model)==("axforge","qwen3.8-27b")
    assert receipt.usage_known and (receipt.input_tokens,receipt.output_tokens)==(150,8)

def test_delayed_tls_style_transport_yields_zero_bytes_after_body_fence():
    import asyncio
    sent=[]
    elapsed=[0]
    lane,_,_,_,now,*_=ready()
    plan=lane._prepare(actor=ACTOR,operation=OP,source=source(),prompt=prompt_now(now))
    compiled=a.axforge.build_request(plan.prompt,lane.grant.policy(),secret=FAKE,now=now,schema=a.response_schema())
    class DelayedConnect(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            assert request.url==httpx.URL(a.axforge.URL)
            elapsed[0]+=6  # HTTP connection obtained; body has not been read yet.
            async for item in request.stream:
                sent.append(item)
            return httpx.Response(200,json=model_response())
    async def live():
        return elapsed[0]<5
    outcome=asyncio.run(a._post(compiled,plan.envelope,12,DelayedConnect(),live))
    assert outcome.delivery_uncertain and sent==[]

@pytest.mark.parametrize("case",["revoked_after_tls","expires_during_live_proof","valid"])
def test_actual_lane_transmits_neither_bearer_nor_body_after_post_tls_live_denial(monkeypatch,case):
    from contextlib import contextmanager
    from datetime import timedelta
    from hashlib import sha256

    state={"connected":False,"clock":10.0,"committed":False,"headers_or_body":[],"outcomes":[]}
    def approval_alive():
        if state["connected"] and case=="revoked_after_tls":
            return False
        if state["connected"] and case=="expires_during_live_proof":
            state["clock"]=16.0
        return True
    lane,_,_,_,now,*_=ready(platform_alive=approval_alive)
    assert lane is not None
    lane._monotonic=lambda:state["clock"]
    sample=source()
    prompt=prompt_now(now)

    class MockDB:
        def execute(self,query,args=()):
            if "prod_mark" in query:
                outcome={"until":datetime.now(timezone.utc)+timedelta(seconds=5)}
            elif "prod_reserve" in query:
                state["hash"]=args[-3]
                outcome={"outcome":"ok"}
            elif "prod_publication_check" in query:
                state["outcomes"].append("proof_checked")
                outcome={"ok":True}
            elif "prod_settle" in query:
                state["outcomes"].append(args[1])
                outcome={}
            else:
                outcome={}
            return type("Row",(),{"fetchone":lambda self:outcome})()

    @contextmanager
    def tx(actor, *, consent):
        assert str(actor)==str(ACTOR)
        yield MockDB()
        if "hash" in state:
            state["committed"]=True

    class FakeSocket(a.httpcore.AsyncNetworkStream):
        async def start_tls(self,ssl_context,server_hostname=None,timeout=None):
            assert state["committed"] and ssl_context.check_hostname and server_hostname=="api.axforge.ai"
            state["connected"]=True
            return self
        async def write(self,data,timeout=None):
            state["headers_or_body"].append(data)
        async def read(self,max_bytes,timeout=None):
            if state.get("response_sent"):
                return b""
            state["response_sent"]=True
            body=json.dumps(model_response()).encode()
            return b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
        async def aclose(self): pass
        def get_extra_info(self,info): return None

    class FakeBackend:
        async def connect_tcp(self,host,port,timeout=None,socket_options=None):
            assert host=="api.axforge.ai" and port==443
            return FakeSocket()

    monkeypatch.setattr(a,"transaction",tx)
    monkeypatch.setattr(lane,"_bound",lambda *_:None)
    monkeypatch.setattr(a.httpcore,"AnyIOBackend",FakeBackend)
    result=lane.dispatch(actor=ACTOR,operation=OP,source=sample,prompt=prompt)
    assert state["connected"] and state["committed"]
    if case!="valid":
        assert result.delivery_uncertain and result.content is None
        assert state["headers_or_body"]==[] and "uncertain" in state["outcomes"]
        return
    wire=b"".join(state["headers_or_body"])
    headers,body=wire.split(b"\r\n\r\n",1)
    assert b"authorization: Bearer "+FAKE.encode() in headers.lower().replace(b"bearer ",b"Bearer ")
    assert sha256(body).hexdigest()==state["hash"]
    assert result.usage_known and result.error_class is None


def test_exact_single_use_async_content_stream():
    import asyncio
    async def ok(): return True
    async def proof():
        stream=a._FencedBody(b"synthetic only",ok)
        assert [part async for part in stream]==[b"synthetic only"]
        with pytest.raises(a._NoWire):
            _=[part async for part in stream]
    asyncio.run(proof())
