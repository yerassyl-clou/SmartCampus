"""Signed ASGI no-wire scope and real local handlers; no sockets or account data."""
from collections.abc import Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from time import time
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import jwt
import pytest

from backend.app.data import assistant_local_fallback as local, assistant_provisional as provisional, assistant_pg as pg
from backend.app.routes.v2 import assistant, application
from backend.app.services.assistant import preview_local_recovery as qa, production_bootstrap as platform
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.preview_fixture_v2 import FixturePin

ACTOR, COURSE, THREAD, DOC, CHUNK, RATE, UNAVAILABLE, OPAQUE, OTHER = map(
    lambda i: str(UUID(int=i)), range(1,10))
HOST = "smartcampus-backend-a123b456c-yerassyl-clous-projects.vercel.app"
DEPLOYMENT = "dpl_12345678"
NOW = int(time())
LINE = "The final exam weight is 45%."
BODY = dict(question=qa.QUESTION, locale="en", document_id=DOC, include_recent_context=False)
PATH = f"/threads/{THREAD}/assistant"
TARGET = dict(actor=ACTOR, course=COURSE, thread=THREAD, document=DOC, team="team_12345678",
    project="prj_12345678", repo="123456", sha="a"*40,
    issued_at=NOW-1, expires_at=NOW+120, operations=dict(rate=RATE, unavailable=UNAVAILABLE, opaque=OPAQUE))


def env_for(profile=None):
    profile = profile or TARGET
    raw = json.dumps(profile, sort_keys=True, separators=(",", ":"))
    return {"VERCEL":"1", "VERCEL_ENV":"preview", "VERCEL_TARGET_ENV":"preview",
            "VERCEL_URL":HOST, "VERCEL_PROJECT_ID":TARGET["project"], "VERCEL_DEPLOYMENT_ID":DEPLOYMENT,
            "VERCEL_GIT_REPO_ID":TARGET["repo"], "VERCEL_GIT_COMMIT_SHA":TARGET["sha"],
            "VERCEL_GIT_COMMIT_REF":qa.BRANCH, "VERCEL_GIT_PROVIDER":"github",
            "VERCEL_GIT_REPO_OWNER":"yerassyl-clou", "VERCEL_GIT_REPO_SLUG":"SmartCampus",
            "SMARTCAMPUS_RELEASE_MODE":"workspace", "SMARTCAMPUS_AI_MODE":"extractive",
            "SMARTCAMPUS_WORKSPACE_SERVICE":"1",
            "SMARTCAMPUS_WORKSPACE_AUTH":"1", "SMARTCAMPUS_SUPABASE_URL":f"https://{qa.TENANT}.supabase.co",
            "SMARTCAMPUS_PREVIEW_SUPABASE_REF":qa.TENANT, qa.FLAG:"protected-no-transport-v1",
            qa.PROFILE:raw, qa.PROFILE+"_SHA256":sha256(raw.encode()).hexdigest()}


@pytest.mark.parametrize("override", [
    {"VERCEL_ENV":"production"}, {"VERCEL_TARGET_ENV":"staging"}, {"VERCEL_GIT_COMMIT_REF":"other"},
    {"VERCEL_URL":"alias.vercel.app"}, {"VERCEL_DEPLOYMENT_ID":"wrong"}, {"VERCEL_GIT_COMMIT_SHA":"b"*40},
    {"VERCEL_GIT_REPO_ID":"12345"}, {"VERCEL_PROJECT_ID":"prj_other1234"}, {"VERCEL_GIT_REPO_OWNER":"unknown"},
    {"SMARTCAMPUS_PREVIEW_SUPABASE_REF":"a"*20}, {"SMARTCAMPUS_SUPABASE_URL":"https://example.invalid"},
    {"SMARTCAMPUS_PRODUCTION_REF":"main"}, {"GROQ_API_KEY":""}, {"CLOUDFLARE_OTHER_TOKEN":""},
    {"SMARTCAMPUS_GROQ_PREVIEW_GATE":"present"}, {"SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE":"present"},
    {"SMARTCAMPUS_AI_MODE":"groq"}, {"SMARTCAMPUS_AI_MODE":""}, {qa.FLAG:""}, {qa.PROFILE+"_SHA256":"b"*64},
    {"GROQ_THIRD_KEY":""}, {"FUTURE_LLM_API_KEY":""}, {"SMARTCAMPUS_ASSISTANT_PERSONAL_METER_GATE":""},
    {"SMARTCAMPUS_HIDDEN_GO":"1"}, {"SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE":""},
    {"SMARTCAMPUS_PHASE2_PREVIEW_AXFORGE_TOKEN":""}, {"SMARTCAMPUS_GEMINI_PROVIDER_KEY":""},
])
def test_competing_or_wrong_binding_rejected(override):
    env = env_for() | override
    assert qa.preview_local_recovery(env,clock=lambda:NOW) is None


def test_known_inherited_env_names_are_never_read_and_unknown_provider_gate_denies(monkeypatch):
    class NamesOnlyFixture(Mapping):
        def __init__(self):
            self.data = env_for() | dict.fromkeys(qa._INHERITED_NAMES)

        def __getitem__(self, name):
            if name in qa._INHERITED_NAMES:
                pytest.fail("Inherited provider value was read")
            return self.data[name]

        def __iter__(self):
            return iter(self.data)

        def __len__(self):
            return len(self.data)

    assert qa._INHERITED_NAMES == {
        "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "AXFORGE_API_KEY",
        "ZAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_MODEL",
    }
    env = NamesOnlyFixture()
    monkeypatch.setattr("backend.app.services.assistant.catalog.ServerRouteCatalog",
                        lambda *a, **k: pytest.fail("A provider catalog was instantiated"))
    assert type(application._bind_hosted_preview_assistant(env)) is qa.PreviewLocalRecovery
    del env.data["SMARTCAMPUS_AI_MODE"]
    assert application._bind_hosted_preview_assistant(env) is None
    env.data["SMARTCAMPUS_AI_MODE"] = "extractive"
    env.data["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_CLOUDFLARE_PROOF"] = ""
    assert application._bind_hosted_preview_assistant(env) is None
    env.data["VERCEL_ENV"] = "production"
    assert application._bind_hosted_preview_assistant(env) is None


def test_valid_boot_expires_and_never_falls_through_to_provider(monkeypatch):
    assert type(application._bind_hosted_preview_assistant(env_for())) is qa.PreviewLocalRecovery
    assert application._bind_hosted_preview_assistant(env_for() | {qa.FLAG:"", "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE":"on"}) is None
    for profile in (TARGET | {"deployment":DEPLOYMENT}, TARGET | {"hostname":HOST},
                    TARGET | {"expires_at":NOW}, TARGET | {"issued_at":NOW+1},
                    TARGET | {"expires_at":NOW+1800}, TARGET | {"document":"00000000-0000-0000-0000-000000000000"},
                    TARGET | {"operations":{"rate":RATE, "opaque":RATE, "unavailable":UNAVAILABLE}}):
        assert qa.preview_local_recovery(env_for(profile),clock=lambda:NOW) is None


@pytest.fixture(scope="module")
def signer():
    return rsa.generate_private_key(public_exponent=65537,key_size=2048)


def token(signer, **overrides):
    team = "yerassyl-clous-projects"
    claims = dict(iss="https://oidc.vercel.com/"+team, aud="https://vercel.com/"+team,
        sub=f"owner:{team}:project:smartcampus-backend:environment:preview", owner=team, owner_id=TARGET["team"],
        project="smartcampus-backend", project_id=TARGET["project"], deployment_id=DEPLOYMENT,
        environment="preview", iat=NOW-10, nbf=NOW-10, exp=NOW+300)
    return jwt.encode(claims | overrides, signer, algorithm="RS256", headers={"kid":"ephemeral"})


class Row:
    def __init__(self,value):
        self.value=value

    def fetchone(self):
        return self.value

    def fetchall(self):
        return self.value


class ModelStore:
    def __init__(self):
        self.originals={}; self.recovered={}; self.messages={}; self.activity=[]
        self.enrolled=True; self.course=True; self.revoked=False; self.primary=True
        self.now=NOW; self.reads=[]; self.writes=[]; self.policy_valid=True; self.stale_source=False
        self.tx_count=0
        self.cap_disabled=True
        fixture_hash=sha256(LINE.encode()).hexdigest()
        self.fixture=FixturePin("b"*64,fixture_hash,1)
        self.source=assemble_context(UUID(DOC), [
            dict(chunk_id=UUID(CHUNK), chunk_index=0, locator="p. 2", excerpt=LINE)
        ],source_sha256=self.fixture.original_sha256,expected_text_sha256=self.fixture.text_sha256,
          expected_chunk_count=1)

    def execute(self, sql, args=()):
        self.reads.append(sql)
        if "SELECT 1 FROM public.threads" in sql:
            assert args==(ACTOR,COURSE,THREAD,DOC,self.fixture.original_sha256)
            return Row({"ok":True} if self.course else None)
        if "FROM smartcampus_private.assistant_provider_policy p" in sql:
            assert "p.units_day IS NULL" in sql and "p.quota_scope='preview-cloudflare'" in sql
            return Row({"ok": True} if self.cap_disabled else None)
        if "operation_id=ANY" in sql:
            assert args[0]==ACTOR
            return Row([{"key":str(key)} for key in args[1] if key in self.originals])
        if "FROM smartcampus_private.workspace_requests r" in sql and "LEFT JOIN" in sql:
            origin=self.originals.get(args[1])
            return Row(dict(fingerprint=origin[0],result=origin[1],operation=None) if origin else None)
        if "FROM smartcampus_private.workspace_requests r" in sql:
            receipt=self.recovered.get(args[1])
            return Row({"result":receipt} if receipt else None)
        if "FROM smartcampus_private.workspace_requests" in sql and sql.lstrip().startswith("SELECT 1"):
            return Row(True if args[1] in self.originals or args[1] in self.recovered else None)
        if "FROM smartcampus_private.assistant_operations" in sql and sql.lstrip().startswith("SELECT 1"):
            return Row(None)
        if "SELECT id::text FROM public.messages" in sql:
            return Row({"id":args[-1]} if args[-1] in self.messages else None)
        if "INSERT INTO smartcampus_private.workspace_requests" in sql:
            self.writes.append("origin")
            self.originals.setdefault(args[1],(args[2],json.loads(args[3])))
            return Row(None)
        if "statement_timeout" in sql or "advisory_xact_lock" in sql:
            return Row(None)
        pytest.fail(f"unexpected SQL (including attempt write): {sql}")


@pytest.fixture
def rehearsal(monkeypatch, signer):
    store = ModelStore()
    env = env_for()
    for k,v in env.items():
        monkeypatch.setenv(k,v)
    bound = qa.preview_local_recovery(env,clock=lambda:store.now)
    assert type(bound) is qa.PreviewLocalRecovery
    monkeypatch.setattr(platform,"_public_keys",lambda _:({"ephemeral":signer.public_key()},{}))
    monkeypatch.setattr(qa,"_FIXTURES",{qa._TEXT:store.fixture})
    monkeypatch.setattr(qa,"_synthetic_allowed",lambda db,document:db.enrolled and str(document)==DOC)

    @contextmanager
    def tx(actor, *, consent=True):
        assert actor==ACTOR
        store.tx_count += 1
        if consent and not store.primary:
            raise HTTPException(403,"consent_required")
        yield store

    def notice(db,actor,manifest):
        assert actor==ACTOR and manifest==bound.notices()
        return pg.NoticeSnapshot("qa-notice",(),(qa._NOTICE_RECIPIENT,) if db.policy_valid else (),"allowlist")

    def consent(db,actor,notice_version,manifest):
        return ({"accepted_at":datetime.now(timezone.utc), "include_recent_context":False,"include_tasks":False}
                if not db.revoked and notice_version=="qa-notice" else None)

    # Fixed epoch actually checked by provisional readback.
    epoch=datetime.now(timezone.utc)
    def stable_consent(*args):
        row=consent(*args)
        return (row | {"accepted_at":epoch}) if row else None

    def src(db,actor,thread,doc):
        assert db is store and (actor,str(thread),str(doc))==(ACTOR,THREAD,DOC)
        if db.stale_source:
            return assemble_context(UUID(DOC), [
                dict(chunk_id=UUID(CHUNK),chunk_index=0,locator="p. 2",excerpt=LINE)
            ], expected_text_sha256=db.fixture.text_sha256,expected_chunk_count=1)
        return db.source

    def mutate(db,request,actor,key,body,writer):
        if key not in db.recovered:
            db.recovered[key]=writer()
        return db.recovered[key]

    def save(db,actor,thread,payload,result,rows):
        assert str(thread)==THREAD and actor==ACTOR and payload.question==qa.QUESTION
        ident=str(UUID(int=100+len(db.messages)))
        db.messages[ident]=dict(result,id=ident)
        return db.messages[ident]

    m=monkeypatch.setattr
    for module in (local, provisional, qa):
        m(module,"transaction",tx); m(module,"_fresh_source",src)
    from datetime import timedelta
    m(pg,"_notice",notice); m(qa,"_consent",stable_consent); m(provisional,"_consent",stable_consent)
    m(qa,"_status",lambda db,actor,manifest,*,dispatch_ready:assistant.AssistantStatus(
        available=True,notice_version="qa-notice",server_time=epoch,resets_at=epoch+timedelta(hours=1),
        consent=assistant.ConsentState(accepted=not db.revoked,has_unrevoked=not db.revoked,notice_version="qa-notice")))
    for module in (local, provisional):
        m(module,"thread",lambda *_: {"course_title":"test"})
        m(module,"search_slot",lambda db,thread,*,local:local is True and str(thread)==THREAD)
    m(local,"save_turn",save); m(local,"mutate",mutate)
    m(local,"record",lambda db,actor,key,phase:db.activity.append(phase))
    m(local,"messages",lambda db,*args,message_id:{"items":[db.messages[message_id]]})

    app=FastAPI()
    app.add_middleware(platform.FunctionIdentityBoundary)
    app.middleware("http")(application.boundary)
    app.add_exception_handler(HTTPException,application.http_error)
    app.include_router(assistant.router)
    app.state.bound_syllabus_assistant=bound
    def actor(request:Request):
        return ACTOR if request.headers.get("authorization")=="Member" else OTHER
    app.dependency_overrides[assistant.require_actor]=actor

    client=TestClient(app,base_url="https://"+HOST)
    def call(method,suffix,key=RATE,body=BODY,wire_token=True,**overrides):
        headers={"Authorization":"Member","Idempotency-Key":key}
        if wire_token is not False:
            headers["X-Vercel-Oidc-Token"]=token(signer) if wire_token is True else wire_token
        path=suffix if suffix=="/assistant/status" else PATH+suffix
        return client.request(method,path,headers=headers | overrides,
                              **({"json":body} if method=="POST" else {}))
    return call, store, bound


def test_status_supplies_exact_pending_keys_only_to_current_signed_qa_actor(rehearsal):
    call,store,_=rehearsal
    disabled=call("GET","/assistant/status",Authorization="Other").json()["data"]
    assert "qa_no_transport" not in disabled and "qa_recovery" not in disabled
    revoked=call("GET","/assistant/status",wire_token=False).json()["data"]
    assert "qa_recovery" not in revoked
    store.revoked=True
    stale=call("GET","/assistant/status").json()["data"]
    assert stale["qa_no_transport"] is True and stale["qa_recovery"] is None
    store.revoked=False
    valid=call("GET","/assistant/status").json()["data"]
    assert valid["qa_recovery"]==dict(course_id=COURSE,thread_id=THREAD,document_id=DOC,question=qa.QUESTION,
                                     operations={"rate":RATE,"unavailable":UNAVAILABLE,"opaque":OPAQUE})
    assert call("POST","/messages").status_code==429
    assert "rate" not in call("GET","/assistant/status").json()["data"]["qa_recovery"]["operations"]
    baseline=store.tx_count
    start=len(store.reads)
    assert call("GET","/local-answer").json()["data"]=={"state":"ready"}
    assert store.tx_count==baseline+1
    assert [key for key,i in enumerate(store.reads[start:]) if "operation_id=%s" in i]
    store.revoked=True
    response=call("GET","/local-answer")
    assert response.status_code==409 and "data" not in response.json()


def test_two_definite_errors_use_exact_local_writer_and_never_create_external_state(rehearsal):
    call,store,_=rehearsal
    for key,code,http in ((RATE,"assistant_provider_minute_limit",429),(UNAVAILABLE,"assistant_unavailable",503)):
        status=call("POST","/messages",key)
        assert status.status_code==http and status.json()["error"]["code"]==code
        assert call("GET","/local-answer",key).json()["data"]=={"state":"ready"}
        first=call("POST","/local-answer",key).json()["data"]
        assert "45%" in first["text"] and "local search, no new AI request" in first["text"]
        assert "provider" not in first and first["citations"]
        assert call("POST","/local-answer",key).json()["data"]==first
        assert call("GET","/local-answer",key).json()["data"]=={"state":"saved","id":first["id"]}
    assert store.writes==["origin","origin"] and len(store.messages)==2 and len(store.activity)==6


def test_opaque_503_only_provisional_source_never_receipt_history_or_activity(rehearsal):
    call,store,_=rehearsal
    response=call("POST","/messages",OPAQUE)
    assert response.status_code==503 and "error" not in response.json()
    assert call("GET","/local-answer",OPAQUE).json()["data"]=={"state":"waiting"}
    assert call("POST","/local-answer",OPAQUE).status_code==409
    body=BODY | {"notice_version":"qa-notice"}
    result=call("POST","/local-excerpt",OPAQUE,body=body)
    assert result.status_code==200 and "no-store" in result.headers["cache-control"]
    assert result.json()["data"]["status"]=="provisional_excerpt"
    cite=result.json()["data"]["citations"][0]
    assert cite["document_id"]==DOC and cite["chunk_id"]==CHUNK and cite["quote"] in LINE
    assert not (store.originals or store.writes or store.recovered or store.messages or store.activity)
    store.revoked=True
    assert call("POST","/local-excerpt",OPAQUE,body=body).json()["error"]["code"]=="assistant_consent_required"


def test_denies_wrong_actor_host_thread_key_document_scope_policy_expiry_and_signature(rehearsal,signer):
    call,store,bound=rehearsal
    for kwargs in (
        {"Authorization":"Other"}, {"Host":"wrong.invalid"}, {"wire_token":False},
        {"wire_token":token(signer,deployment_id="dpl_different")}, {"wire_token":token(signer,environment="production")},
        {"key":OTHER}, {"body":BODY|{"document_id":OTHER}}, {"body":BODY|{"locale":"ru"}},
        {"body":BODY|{"question":"different"}}, {"body":BODY|{"include_recent_context":True}},
    ):
        assert call("POST","/messages",**kwargs).json()["error"]["code"]=="assistant_disabled"
    assert call("POST","/messages?fault=opaque").json()["error"]["code"]=="assistant_disabled"
    assert call("GET","/local-answer",key=OTHER).json()["error"]["code"]=="assistant_disabled"
    assert call("POST","/local-excerpt",key=RATE,body=BODY|{"notice_version":"qa-notice"}).status_code==409
    for flag in ("course","enrolled","policy_valid","cap_disabled"):
        setattr(store,flag,False)
        assert call("POST","/messages").json()["error"]["code"]=="assistant_disabled"
        setattr(store,flag,True)
    store.stale_source=True
    assert call("POST","/messages").json()["error"]["code"]=="assistant_disabled"
    store.stale_source=False
    store.primary=False
    assert call("POST","/messages").json()["error"]["code"]=="consent_required"
    store.primary=True
    for name,value in (("VERCEL_DEPLOYMENT_ID","dpl_validnew123"),
                       ("VERCEL_URL","smartcampus-backend-z123b456c-yerassyl-clous-projects.vercel.app")):
        previous=bound._env[name]
        bound._env[name]=value
        assert call("POST","/messages").json()["error"]["code"]=="assistant_disabled"
        bound._env[name]=previous
    store.now=TARGET["expires_at"]
    assert call("POST","/messages").json()["error"]["code"]=="assistant_disabled"
    assert not (store.originals or store.writes or store.recovered or store.messages or store.activity)


from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: E402,F401


def test_native_signed_preview_faults(synthetic_chat_cluster, monkeypatch, signer):
    """Exact harness entry points, real disposable PG; no provider or Supabase network."""
    from uuid import uuid4
    import psycopg
    from backend.app.routes.session import verified_claims
    from backend.app.routes.v2.pg_chat import router as chat_router

    dsn = synthetic_chat_cluster
    actor = "22222222-2222-4222-8222-222222222222"
    session,course,thread,doc,chunk = [str(uuid4()) for _ in range(5)]
    source_hash, text_hash = "c"*64, sha256(LINE.encode()).hexdigest()
    monkeypatch.setattr(qa,"_FIXTURES",{qa._TEXT:FixturePin(source_hash,text_hash,1)})
    monkeypatch.setattr(platform,"_public_keys",lambda _:({"ephemeral":signer.public_key()},{}))
    monkeypatch.setenv("VERCEL_ENV","preview")
    monkeypatch.setenv("VERCEL_GIT_COMMIT_REF",qa.BRANCH)
    monkeypatch.delenv("VERCEL",raising=False)  # the real DB runs only over the local test socket
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL",psycopg.conninfo.make_conninfo(dsn,user="sc_preview_login"))
    monkeypatch.setenv("SMARTCAMPUS_METRICS_WORKSPACE_ID","33333333-3333-4333-8333-333333333333")
    monkeypatch.setenv("SMARTCAMPUS_METRICS_RELEASE_ID","closed-rc")
    env=env_for(TARGET | dict(actor=actor,course=course,thread=thread,document=doc))
    with psycopg.connect(dsn) as db:
        for name in ("assistant_api","assistant_quota","assistant_history","document_text_manifest","assistant_synthetic"):
            db.execute(f"SELECT smartcampus_private.configure_{name}_grants()")
        db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')",(session,actor))
        db.execute("""UPDATE public.auth_profiles SET verified_consent=true,consent_accepted_at=now(),
            consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s""",(actor,))
        db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES (%s,%s,'Synthetic Course')",(course,actor))
        db.execute("INSERT INTO public.threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Synthetic QA')",(thread,actor,course))
        db.execute("""INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,source_sha256)
            VALUES (%s,%s,%s,'Synthetic Syllabus','ready',true,%s)""",(doc,actor,course,source_hash))
        db.execute("""INSERT INTO public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
            VALUES (%s,%s,%s,0,'p. 2',%s)""",(chunk,actor,doc,LINE))
        db.execute("""INSERT INTO smartcampus_private.document_text_manifests
            (owner_key,document_id,chunk_count,text_sha256) VALUES (%s,%s,1,%s)""",(actor,doc,text_hash))
        db.execute("""INSERT INTO smartcampus_private.assistant_allowlist(owner_key,synthetic,expires_at)
            VALUES (%s,true,now()+interval '1 hour')""",(actor,))
        db.execute("""INSERT INTO smartcampus_private.assistant_synthetic_documents
            (owner_key,document_id,expires_at,source_sha256)
            VALUES (%s,%s,now()+interval '1 hour',%s)""",(actor,doc,source_hash))
        db.execute("""INSERT INTO smartcampus_private.assistant_provider_policy
            (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,
             account_verified,valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,
             requests_minute,requests_day)
            VALUES ('cloudflare',%s,%s,%s,true,true,true,true,true,now()+interval '1 hour',
                    'preview-cloudflare',24000,32000,2000,20,50)""",
            (qa._NOTICE.model,qa._NOTICE.operator,qa._NOTICE_RECIPIENT))
        db.execute("UPDATE smartcampus_private.assistant_config SET rollout='allowlist'")
        before=db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone()

    app=FastAPI()
    app.add_middleware(platform.FunctionIdentityBoundary)
    app.middleware("http")(application.boundary)
    app.add_exception_handler(HTTPException,application.http_error)
    app.include_router(assistant.router)
    app.include_router(chat_router)
    app.state.bound_syllabus_assistant=qa.preview_local_recovery(env,clock=lambda:NOW)
    async def signed_actor():
        verified_claims.set(dict(sub=actor,session_id=session,exp=NOW+3600,iat=NOW,role="authenticated",
            aud="authenticated",iss="https://staging.supabase.co/auth/v1",is_anonymous=False,
            amr=[{"method":"oauth","timestamp":NOW}]))
        return actor
    app.dependency_overrides[assistant.require_actor]=signed_actor
    client=TestClient(app,base_url="https://"+HOST,headers={"X-Vercel-Oidc-Token":token(signer)})
    path=f"/threads/{thread}/assistant"
    action=BODY | {"document_id":doc}
    def key(value):
        return {"Idempotency-Key":value}
    status=client.get("/assistant/status")
    assert status.status_code==200,status.text
    state=status.json()["data"]
    assert state["available"] and not state["consent"]["accepted"] and not state["follow_up_references"]
    assert state["qa_no_transport"] and state["qa_recovery"] is None
    assert "No external AI" in state["recipients"][0]["privacy_summary"]
    assert client.post(path+"/messages",json=action,headers=key(RATE)).json()["error"]["code"]=="assistant_consent_required"
    with psycopg.connect(dsn) as db:
        db.execute("UPDATE smartcampus_private.assistant_provider_policy SET units_day=2700 WHERE provider='cloudflare'")
    assert client.get("/assistant/status").json()["error"]["code"]=="assistant_disabled"
    assert client.post(path+"/messages",json=action,headers=key(RATE)).json()["error"]["code"]=="assistant_disabled"
    with psycopg.connect(dsn) as db:
        db.execute("UPDATE smartcampus_private.assistant_provider_policy SET units_day=NULL WHERE provider='cloudflare'")
    vote={"notice_version":state["notice_version"],"accepted":True}
    accepted=client.post("/assistant/consent",json=vote,headers=key(str(uuid4())))
    assert accepted.status_code==200 and accepted.json()["data"]["consent"]["accepted"],accepted.text

    plan=client.get("/assistant/status").json()["data"]["qa_recovery"]
    assert plan==dict(course_id=course,thread_id=thread,document_id=doc,question=qa.QUESTION,
                      operations={"rate":RATE,"unavailable":UNAVAILABLE,"opaque":OPAQUE})
    opaque=client.post(path+"/messages",json=action,headers=key(OPAQUE))
    assert opaque.status_code==503 and "error" not in opaque.json()
    assert client.get(path+"/local-answer",headers=key(OPAQUE)).json()["data"]=={"state":"waiting"}
    quote=client.post(path+"/local-excerpt",json=action|{"notice_version":vote["notice_version"]},headers=key(OPAQUE))
    assert quote.status_code==200 and quote.json()["data"]["citations"][0]["quote"] in LINE,quote.text

    ids=[]
    for op,http in ((RATE,429),(UNAVAILABLE,503)):
        assert client.post(path+"/messages",json=action,headers=key(op)).status_code==http
        assert client.get(path+"/local-answer",headers=key(op)).json()["data"]=={"state":"ready"}
        result=client.post(path+"/local-answer",json=action,headers=key(op))
        assert result.status_code==200,result.text
        saved=result.json()["data"]
        assert "45%" in saved["text"] and saved["citations"] and "provider" not in saved
        assert client.post(path+"/local-answer",json=action,headers=key(op)).json()["data"]==saved
        ids.append(saved["id"])
    assert len(set(ids))==2
    assert client.get("/assistant/status").json()["data"]["qa_recovery"]["operations"]=={"opaque":OPAQUE}
    history=client.get(f"/threads/{thread}/messages")
    assert [item["role"] for item in history.json()["data"]["items"]]==["user","assistant","user","assistant"]
    revoked=client.post("/assistant/consent",json=vote|{"accepted":False},headers=key(str(uuid4())))
    assert revoked.status_code==200,revoked.text
    blocked=client.post(path+"/local-excerpt",json=action|{"notice_version":vote["notice_version"]},headers=key(OPAQUE))
    assert blocked.status_code==409 and blocked.json()["error"]["code"]=="assistant_consent_required"
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone()==before
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_operations WHERE owner_key=%s",(actor,)).fetchone()==(0,)
        assert db.execute("SELECT count(*) FROM smartcampus_private.workspace_requests WHERE operation_id=%s",(OPAQUE,)).fetchone()==(0,)
