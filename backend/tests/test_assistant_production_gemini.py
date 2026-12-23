"""No Google calls: real httpx mock + exact signed synthetic composition."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import time
from uuid import UUID

import httpx
import pytest

from backend.app.data.assistant_audience_pg import production_catalog_allowed
from backend.app.data.assistant_pg import PreparedRequest
from backend.app.data.assistant_release_pg import ReleaseSequencePin
from backend.app.routes.v2.assistant import AssistantFailure, AssistantQuestion
from backend.app.services.assistant import production_gemini as g
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.contracts import RoutePolicy
from backend.app.services.assistant.preview_fixture_v2 import QUESTION
from backend.app.services.assistant.providers import gemini_interactions as gi
from backend.app.services.assistant.prompt import render
from backend.app.services.assistant.production_binding import ProductionAuthorization

ACTOR, OTHER, DOC = (UUID(int=i) for i in (1,2,3))
WORDS=("Course objective: compare tides in a fictional bay.","Labs: 25%.","Project: 35%.",
       "Final exam: 40%.","Submission cutoff: 24 May 2027.","Closing deliverable: a printed tidal chart.")
# Valid-shaped string, deliberately not a provider key.
KEY="AIza"+"x"*32
KEY_SHA=sha256(KEY.encode()).hexdigest()
FINGERPRINT="a"*64
NOW=int(time.time())
PIN=ReleaseSequencePin("dpl_MockGemini2026",5,3,NOW+600)
SOURCE=assemble_context(DOC,[{"chunk_id":UUID(int=30+i),"chunk_index":i,
                            "locator":f"paragraph:{i+1}","excerpt":line} for i,line in enumerate(WORDS)],
                        source_sha256=FINGERPRINT,expected_chunk_count=len(WORDS),
                        expected_text_sha256=sha256("\n".join(WORDS).encode()).hexdigest())


def config(**changes):
    raw=g._canon({"schema":g.SCHEMA,"route":{
        "actor":str(ACTOR),"document":str(DOC),"original":FINGERPRINT,
        "text":sha256(SOURCE.full_text.encode()).hexdigest(),"chunks":len(WORDS),
        "project":"c"*64,"policy":"d"*64,"credential":KEY_SHA,"evidence":"e"*64,
        "checked_at":NOW-1,"expires_at":NOW+300,"max_input":75000,"context":100000,"output":2000,
        "free_unbilled_verified":True,"exact_key_project_verified":True,
        "adult_synthetic_only":True,"no_paid_fallback":True,**changes}})
    auth=ProductionAuthorization("a"*40,"main","unused.test","https://smartcampus.live","p"*20,"q"*20,
                                 str(ACTOR),"fixture",sha256(raw.encode()).hexdigest())
    env={"VERCEL_TARGET_ENV":"production","VERCEL_DEPLOYMENT_ID":PIN.deployment_id,g.GATE_KEY:g.GATE_VALUE}
    return raw,auth,env


def sample():
    system,user=render(full_text=SOURCE.full_text,question=g.QUESTION,locale="en",
                       now=datetime.now(timezone.utc))
    prompt=gi.reviewed_prompt(system,user)
    policy=RoutePolicy(gi.PROVIDER,gi.MODEL,gi.OPERATOR,True,True,True,75000,100000,2000,NOW+300)
    return gi.build(prompt,policy)


def structured():
    return json.dumps({"status":"grounded","claims":[{"text":x,"quotes":[x]} for x in WORDS],"note":""})


def success():
    return {"model":gi.MODEL,"object":"interaction","status":"completed","store":False,"service_tier":"standard",
            "steps":[{"type":"thought","signature":"opaque-not-a-secret"},
                     {"type":"model_output","content":[{"type":"text","text":structured()}]}],
            "usage":{"total_input_tokens":1000,"total_output_tokens":200,"total_thought_tokens":10,
                     "total_tokens":1210,"total_cached_tokens":0,"total_tool_use_tokens":0}}


@pytest.mark.parametrize("http,change,phase", [
    (200,{}, "known"),(200,{"status":"incomplete"},"known"),(503,{},"unknown"),(302,{},"unknown"),
    (429,{},"unknown"),(200,{"model":"gemini-helium"},"unknown"),
    (200,{"service_tier":"priority"},"unknown"),(200,{"store":True},"unknown"),
    (200,{"cost":"0.01"},"unknown"),(200,{"usage":None},"unknown"),
    (200,{"steps":[{"type":"function_call","name":"no"}]},"unknown"),
    (200,{"steps":[{"type":"thought","summary":["unexpected"]}]},"unknown"),
])
def test_exact_real_httpx_transport_uses_single_bound_interaction(http,change,phase):
    r=sample()
    hits=[]
    def handle(req):
        hits.append(req)
        assert req.method=="POST" and str(req.url)==gi.URL and KEY not in str(req.url)
        assert req.headers["x-goog-api-key"]==KEY
        obj=json.loads(req.content)
        assert set(obj)=={"model","input","system_instruction","background","store","stream","service_tier",
                          "cache_control","generation_config","response_format"}
        assert obj["store"] is obj["background"] is obj["stream"] is False
        assert obj["cache_control"]=={"mode":"off"} and obj["generation_config"]["tool_choice"]=="none"
        assert json.loads(obj["input"])["syllabus_text"]==SOURCE.full_text
        return httpx.Response(http,headers={"Location":"https://should-never-follow.invalid"},
                              stream=httpx.ByteStream(json.dumps({**success(),**change}).encode()))
    outcome,receipt=gi.send_interactions(r,key=KEY,key_hash=KEY_SHA,authorize=lambda:True,
                                        lease_remaining=lambda:0.9,timeout=1,transport=httpx.MockTransport(handle))
    assert outcome==phase and len(hits)==1
    if not change and http==200:
        result=gi.parse(receipt,r.policy)
        assert result.usage_known and result.output_tokens==210 and result.reasoning_tokens==10


@pytest.mark.parametrize("kwargs", [
    {"key":"AIza"+"z"*32}, {"authorize":lambda:False}, {"timeout":25},
    {"lease_remaining":lambda:0}, {"lease_remaining":lambda:-1}, {"lease_remaining":lambda:float("nan")},
    {"lease_remaining":lambda:5.1}, {"lease_remaining":lambda:True},
])
def test_expired_lease_or_wrong_key_never_opens_mock_wire(kwargs):
    def no(_):
        pytest.fail("unapproved wire attempted")
    opts={"key":KEY,"key_hash":KEY_SHA,"authorize":lambda:True,"lease_remaining":lambda:0.9,"timeout":1,
          "transport":httpx.MockTransport(no),**kwargs}
    phase, reply=gi.send_interactions(sample(),**opts)
    assert phase=="not_sent" and reply.delivery_uncertain


@pytest.mark.parametrize("reason", ["revoked_after_connect","expired_after_connect","second_iter"])
def test_no_body_yield_at_async_transport_boundary(reason):
    active=[True]
    left=[0.4]
    observed=[]
    limits=[]
    class AfterConnect(httpx.AsyncBaseTransport):
        async def handle_async_request(self,req):
            limits.append(req.extensions["timeout"])
            if reason=="revoked_after_connect":
                active[0]=False
            if reason=="expired_after_connect":
                left[0]=0
            async for data in req.stream:
                observed.append(data)
            async for data in req.stream:  # even a trusted transport cannot reuse this body
                observed.append(data)
            pytest.fail("unexpected retry or late body")
    req=sample()
    phase,reply=gi.send_interactions(req,key=KEY,key_hash=KEY_SHA,
                authorize=lambda:active[0],lease_remaining=lambda:left[0],
                timeout=4,transport=AfterConnect())
    assert phase=="unknown" and reply.delivery_uncertain
    assert observed==([req.sealed] if reason=="second_iter" else [])
    assert limits==[{"connect":0.4,"pool":0.4,"write":0.4,"read":4}]


@pytest.mark.parametrize("stop_at", ["none","after_dns","after_tls_revoked","after_tls_expired","after_headers"])
def test_default_httpcore_path_fences_tls_headers_and_body(monkeypatch,stop_at):
    left=[0.3]
    active=[True]
    writes=[]
    times=[]
    raw=json.dumps(success()).encode()
    resp=(b"HTTP/1.1 200 OK\r\nContent-Length: "+str(len(raw)).encode()
          +b"\r\nConnection: close\r\n\r\n"+raw)
    class SimulatedSocket:
        async def start_tls(self,context,server_hostname,timeout=None):
            assert context.verify_mode and context.check_hostname
            assert server_hostname=="generativelanguage.googleapis.com"
            times.append(("tls",timeout))
            if stop_at=="after_tls_expired":
                left[0]=0
            elif stop_at=="after_tls_revoked":
                active[0]=False
            return self
        async def write(self,data,timeout=None):
            times.append(("write",timeout))
            writes.append(data)
            if stop_at=="after_headers":
                left[0]=0
        async def read(self,*args,**kwargs):
            return resp
        def get_extra_info(self,info):
            return None
        async def aclose(self):
            pass
    class SimulatedNetwork:
        async def connect_tcp(self,host,port,timeout=None):
            assert host=="generativelanguage.googleapis.com" and port==443
            times.append(("connect",timeout))
            if stop_at=="after_dns":
                left[0]=0
            return SimulatedSocket()
    monkeypatch.setattr(gi.httpcore,"AnyIOBackend",SimulatedNetwork)
    request=sample()
    phase,reply=gi.send_interactions(request,key=KEY,key_hash=KEY_SHA,
                    authorize=lambda:active[0],lease_remaining=lambda:left[0],timeout=3)
    assert times[0]==("connect",0.3)
    assert all(0<seconds<=0.3 for _,seconds in times)
    wire=b"".join(writes)
    if stop_at=="none":
        assert phase=="known" and KEY.encode() in wire and wire.endswith(request.sealed)
    elif stop_at in ("after_dns","after_tls_revoked","after_tls_expired"):
        assert phase=="unknown" and reply.delivery_uncertain and wire==b""
    else:
        # Headers were permitted before expiry; document bytes were not.
        assert phase=="unknown" and reply.delivery_uncertain and KEY.encode() in wire
        assert request.sealed not in wire and len(writes)==1


@pytest.mark.parametrize("field", ["total_cached_tokens","total_tool_use_tokens","total_thought_tokens"])
def test_unexpected_or_unknown_usage_freezes(field):
    body=success()
    body["usage"][field]=None if field=="total_thought_tokens" else 2
    phase,_=gi._classify(httpx.Response(200),json.dumps(body).encode(),2000,2000)
    assert phase=="unknown"


@pytest.mark.parametrize("changes", [
    {"free_unbilled_verified":False},{"exact_key_project_verified":False},{"adult_synthetic_only":False},
    {"no_paid_fallback":False},{"credential":"malformed"},{"expires_at":NOW-1},{"project":"wrong"},
])
def test_signed_scope_and_billing_proofs_fail_closed(changes):
    raw, auth, env=config(**changes)
    assert g.build_service(env,authorization=auth,release_pin=PIN,approved_attestation=raw,
                           approval_alive=lambda:True,host_ready=lambda:True) is None


def test_unmounted_factory_cannot_replace_verified_ordinary_release(monkeypatch):
    from pathlib import Path
    from runpy import run_path
    from backend.app.services.assistant import production_binding as ordinary

    fixtures=run_path(str(Path(__file__).with_name("test_assistant_production_binding.py")))
    env,approval,bounds,_=fixtures["fixtures"]()
    env[g.GATE_KEY]=g.GATE_VALUE
    monkeypatch.setattr(g,"build_service",lambda *a,**k:pytest.fail("optional Gemini mounted"))
    args={"token_bounds":bounds,"release_pin":fixtures["RELEASE_PIN"],
          "approval_alive":lambda:True,"clock":lambda:fixtures["NOW"]}
    live=ordinary.production_assistant(env,authorization=approval,**args)
    assert set(live._approved_notices)=={"cloudflare-ordinary-v1","openrouter-ordinary-v1"}
    raw,_,_=config()
    assert ordinary.production_assistant(env,authorization=replace(approval,attestation_sha256=sha256(raw.encode()).hexdigest()),
                                          approved_attestation=raw,**args) is None
    assert env.protected_reads==[]


def prepared():
    return PreparedRequest("gemini-notice",(g.RECIPIENT,),False,False,"f"*64,SOURCE,
                           consent_epoch=datetime.now(timezone.utc),synthetic_approved=True,rollout="allowlist",
                           declared_syllabus=True,production_scope=True,release_pin=PIN)


def test_gate_default_denies_wrong_audience_binary_and_closed_question():
    raw, auth, env=config()
    service=g.build_service(env,authorization=auth,release_pin=PIN,approved_attestation=raw,
                           approval_alive=lambda:True,host_ready=lambda:True)
    assert service is not None and set(service._approved_notices)=={g.RECIPIENT}
    assert service.status(actor=str(OTHER)).available is False
    changed=AssistantQuestion(question="An unreviewed prompt.",locale="en",document_id=str(DOC))
    with pytest.raises(AssistantFailure):
        service.ask(actor=str(ACTOR),key=UUID(int=10),thread_id=UUID(int=11),payload=changed)
    good=prepared()
    assert production_catalog_allowed(good,g.QUESTION)
    assert not production_catalog_allowed(replace(good,rollout="all"),g.QUESTION)
    assert not production_catalog_allowed(replace(good,include_tasks=True),g.QUESTION)
    assert not production_catalog_allowed(good,"An unreviewed prompt.")
    assert g._source_ok(g._proof(raw,auth.attestation_sha256,NOW),good,ACTOR)
    assert not g._source_ok(g._proof(raw,auth.attestation_sha256,NOW),good,OTHER)
    assert not g._source_ok(g._proof(raw,auth.attestation_sha256,NOW),
                            replace(good,source=replace(SOURCE,fingerprint="b"*64)),ACTOR)
    del env[g.GATE_KEY]
    assert g.build_service(env,authorization=auth,release_pin=PIN,approved_attestation=raw,
                           approval_alive=lambda:True,host_ready=lambda:True) is None
    assert QUESTION==g.QUESTION



@pytest.mark.parametrize("mode", ["success","lost_commit","unknown","revoke_at_wire"])
def test_service_pipeline_keeps_exact_mark_and_does_not_repeat_or_publish_unknown(monkeypatch,mode):
    from contextlib import contextmanager
    from backend.app.data import assistant_runtime_pg
    from backend.app.data.assistant_pg import _hash
    from backend.app.routes.v2.assistant import AssistantMessage
    from backend.app.services.assistant import service as service_module

    raw,auth,plain=config()
    events=[]
    alive=[True]
    class SecretSpy(dict):
        def get(self,key,default=None):
            if key=="GEMINI_API_KEY":
                events.append("read_key")
                assert "core_commit" in events
            return super().get(key,default)
    env=SecretSpy({**plain,"GEMINI_API_KEY":KEY})
    class DbResult:
        def __init__(self,row):
            self.row=row
        def fetchone(self):
            return self.row
    class DB:
        mark=False
        def execute(self,sql,params=None):
            if "clock_timestamp() AT TIME ZONE 'Asia/Almaty'" in sql:
                from backend.app.services.assistant.prompt import ALMATY
                return DbResult({"day":datetime.now(ALMATY).date().isoformat()})
            if "assistant_reserve_external(" in sql:
                events.append("workspace_hold")
                return DbResult({"outcome":"ok"})
            if "assistant_gemini_synthetic_mark(" in sql:
                assert "workspace_hold" in events
                events.append("vendor_mark")
                return DbResult({"deadline":datetime.now(timezone.utc)+timedelta(seconds=4)})
            if "assistant_mark_external_dispatch(" in sql:
                assert events[-1]=="vendor_mark"
                events.append("core_mark")
                self.mark=True
                return DbResult({"outcome":"ok"})
            if "assistant_gemini_synthetic_settle(" in sql:
                events.append(("vendor_settle",params[3]))
                return DbResult({"okay":True})
            if "assistant_settle_external(" in sql:
                events.append(("workspace_settle",params[2]))
                return DbResult({"outcome":params[2]})
            return DbResult(None)
    @contextmanager
    def tx(*args,**kwargs):
        db=DB()
        yield db
        if db.mark and mode=="lost_commit":
            raise RuntimeError("lost acknowledgment")
        if db.mark:
            events.append("core_commit")
    monkeypatch.setattr(g,"transaction",tx)
    monkeypatch.setattr(assistant_runtime_pg,"transaction",tx)
    monkeypatch.setattr(g,"lock_production_release",lambda db,p: events.append("signed_db_lock"))
    monkeypatch.setattr(assistant_runtime_pg.ExternalRuntime,"_check_current",lambda *a,**k: events.append("app_auth_source"))
    request=AssistantQuestion(question=g.QUESTION,locale="en",document_id=str(DOC))
    thread=UUID(int=98)
    fprint=_hash(["POST","/api/v2/threads/"+str(thread)+"/assistant/messages",request.model_dump(mode="json")])
    operation=UUID(int=99)
    monkeypatch.setattr(service_module,"prepare_request",lambda **_:replace(prepared(),request_fingerprint=fprint))
    monkeypatch.setattr(service_module,"claim_prepared",lambda **_:(operation,"pending",True))
    monkeypatch.setattr(assistant_runtime_pg.ExternalRuntime,"terminal",lambda *a,**k:None)
    def publish(**kw):
        checked=kw["checked"]
        assert checked.body.status=="grounded" and len(checked.body.citations)==6
        assert checked.provider==gi.PROVIDER and checked.output_tokens==210
        assert ("vendor_settle","known") in events
        events.append("workspace_publish")
        return AssistantMessage(id=UUID(int=89),role="assistant",text=checked.body.text,locale="en",
            model=gi.MODEL,provider=gi.PROVIDER,kind="grounded",outcome="grounded",
            citations=[{"document_id":DOC,"chunk_id":c.chunk_id,"page_or_section":c.locator,
                        "quote":SOURCE.spans[i].excerpt[c.quote_start:c.quote_end]}
                       for i,c in enumerate(checked.body.citations)])
    monkeypatch.setattr(service_module,"publish_external",publish)
    def wire(req):
        assert events.count("core_commit")==1 and events[-1]=="read_key"
        events.append("wire")
        assert req.headers["x-goog-api-key"]==KEY
        body=success()
        if mode=="unknown":
            del body["usage"]
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(body).encode()))
    def active():
        return alive[0] and (mode!="revoke_at_wire" or "core_commit" not in events)
    service=g.build_service(env,authorization=auth,release_pin=PIN,approved_attestation=raw,
                            approval_alive=active,host_ready=lambda:True,transport=httpx.MockTransport(wire))
    if mode=="success":
        reply=service.ask(actor=str(ACTOR),key=UUID(int=70),thread_id=thread,payload=request)
        assert reply.outcome=="grounded" and events.count("wire")==1 and events[-1]=="workspace_publish"
    else:
        with pytest.raises(AssistantFailure):
            service.ask(actor=str(ACTOR),key=UUID(int=70),thread_id=thread,payload=request)
        assert "workspace_publish" not in events
        assert events.count("wire")==int(mode=="unknown")
        if mode=="unknown":
            assert ("vendor_settle","unknown") in events
        elif mode=="revoke_at_wire":
            assert ("vendor_settle","not_sent") in events and "read_key" not in events
        else:
            assert "read_key" not in events
