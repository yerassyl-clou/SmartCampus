
"""Synthetic preview router tests. All platform/DB and wire activity is local."""
from contextlib import contextmanager
from time import time
from types import SimpleNamespace
from uuid import uuid4
import json
import os

from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import jwt
import pytest

from backend.app.routes.v2 import groq_preview_canary as canary
from backend.app.services.assistant.production_bootstrap import FunctionIdentityBoundary, _TOKENS
from backend.app.services.ordinary_groq_authority import canonical
from backend.tests.test_groq_chat import _mock_http_client


DEPLOY="dpl_GroqPreviewFake123"
HOST="smartcampus-backend-123abcxyz-yerassyl-clous-projects.vercel.app"
TEAM="team_GroqTest1000"
PROJECT="prj_GroqTest1000"
KEY="gsk_"+"a"*45


@pytest.fixture
def runtime(monkeypatch):
    actor=canary.ACTOR
    now=int(time())
    signer=generate_private_key(public_exponent=65537,key_size=2048)
    monkeypatch.setattr(canary,"_public_keys",lambda unused:({"fake-vercel":signer.public_key()},{}))
    manifest={
        "schema":canary.SCHEMA,"branch":canary.BRANCH,"tenant":canary.TENANT,"actor":actor,
        "git_sha":"a"*40,"team_id":TEAM,"project_id":PROJECT,"repo_id":"1234567",
        "course_id":canary.COURSE,"document_id":canary.DOCUMENT,"chunk_id":canary.CHUNK,
        "source_sha256":canary.SOURCE_SHA,"operation_id":str(uuid4()),
        "account_tag":"smartcampus-personal-free","key_sha256":canary._digest(KEY),
        "notice_sha256":canary.NOTICE_SHA,"question_sha256":canary.QUESTION_SHA,"chunk_sha256":canary.QUOTE_SHA,
    }
    raw=canonical(manifest)
    env={
      "VERCEL":"1","VERCEL_ENV":"preview","VERCEL_TARGET_ENV":"preview","VERCEL_DEPLOYMENT_ID":DEPLOY,
      "VERCEL_PROJECT_ID":PROJECT,"VERCEL_URL":HOST,"VERCEL_GIT_PROVIDER":"github",
      "VERCEL_GIT_REPO_OWNER":"yerassyl-clou","VERCEL_GIT_REPO_SLUG":"SmartCampus",
      "VERCEL_GIT_COMMIT_REF":canary.BRANCH,"VERCEL_GIT_COMMIT_SHA":manifest["git_sha"],
      "VERCEL_GIT_REPO_ID":manifest["repo_id"],"SMARTCAMPUS_RELEASE_MODE":"workspace",
      "SMARTCAMPUS_WORKSPACE_SERVICE":"1","SMARTCAMPUS_WORKSPACE_AUTH":"1",
      "SMARTCAMPUS_PREVIEW_SUPABASE_REF":canary.TENANT,"SMARTCAMPUS_SUPABASE_URL":f"https://{canary.TENANT}.supabase.co",
      "SMARTCAMPUS_GROQ_PREVIEW_GATE":canary.FLAG,"SMARTCAMPUS_GROQ_PREVIEW_PROFILE":raw,
      "SMARTCAMPUS_GROQ_PREVIEW_PROFILE_SHA256":canary._digest(raw),"SMARTCAMPUS_GROQ_PREVIEW_KEY":KEY,
    }
    for k,v in env.items():
        monkeypatch.setenv(k,v)
    for k in ("GROQ_API_KEY","SMARTCAMPUS_GROQ_PRODUCTION_KEY","SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE",
              "SMARTCAMPUS_ASSISTANT_PREVIEW_GATE",
              "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE","SMARTCAMPUS_PRODUCTION_SUPABASE_REF",
              "SMARTCAMPUS_PRODUCTION_WORKSPACE","OPENAI_LOG"):
        monkeypatch.delenv(k,raising=False)
    def sign(environment="preview",**claims):
        slug="yerassyl-clous-projects"
        return jwt.encode({
            "iss":"https://oidc.vercel.com/"+slug,"aud":"https://vercel.com/"+slug,
            "sub":f"owner:{slug}:project:smartcampus-backend:environment:{environment}",
            "owner":slug,"owner_id":TEAM,"project":"smartcampus-backend","project_id":PROJECT,
            "deployment_id":DEPLOY,"environment":environment,"iat":now-10,"nbf":now-10,"exp":now+120,
            **claims
        },signer,algorithm="RS256",headers={"kid":"fake-vercel","typ":"JWT"})
    return SimpleNamespace(actor=actor,sign=sign,scope=(canary._digest(raw),DEPLOY,HOST),
                           manifest=manifest,header={"x-vercel-oidc-token":sign()})


@pytest.mark.parametrize("tamper",[
    {"VERCEL_ENV":"production"},{"VERCEL_TARGET_ENV":"production"},{"VERCEL_ENV":"development"},
    {"VERCEL_GIT_COMMIT_REF":"integration/smartcampus-assistant-multi-v1"},
    {"VERCEL_GIT_COMMIT_SHA":"b"*40},{"VERCEL_DEPLOYMENT_ID":"dpl_DifferentProof012"},
    {"SMARTCAMPUS_PREVIEW_SUPABASE_REF":"b"*20},{"SMARTCAMPUS_SUPABASE_URL":"https://not-preview.invalid"},
    {"GROQ_API_KEY":"gsk_legacy_fake"},{"SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE":"old-active"},
    {"SMARTCAMPUS_GROQ_PRODUCTION_KEY":""},{"SMARTCAMPUS_GROQ_PRODUCTION_KEY":"gsk_prod_fixture_fails_closed"},
    {"SMARTCAMPUS_GROQ_PREVIEW_PROFILE_SHA256":"a"*64},
])
def test_groq_preview_exact_environment(runtime,tamper):
    token=_TOKENS.set((runtime.sign(),))
    try:
        assert canary._authority(runtime.actor,os.environ)
        assert canary._authority(runtime.actor,{**os.environ,**tamper}) is None
        assert canary._authority(str(uuid4()),os.environ) is None
    finally:
        _TOKENS.reset(token)


def test_preview_rejects_misplaced_production_key_by_membership_only(runtime):
    class NoKeyRead(dict):
        def get(self,key,*args):
            assert key not in ("GROQ_API_KEY","SMARTCAMPUS_GROQ_PRODUCTION_KEY")
            return super().get(key,*args)
    env=NoKeyRead(os.environ)
    assert canary.mountable(env)
    env["SMARTCAMPUS_GROQ_PRODUCTION_KEY"]=""
    assert not canary.mountable(env)


def test_groq_preview_rejects_prod_or_body_supplied_platform_tokens(runtime):
    for candidate in ((),(runtime.sign("production"),),(runtime.sign(),runtime.sign()),
                      (runtime.sign(deployment_id="dpl_SomethingElse100"),)):
        token=_TOKENS.set(candidate)
        try:
            assert canary._authority(runtime.actor,os.environ) is None
        finally:
            _TOKENS.reset(token)


class Native:
    def __init__(self,runtime):
        self.scope=runtime.scope
        self.state="ready"
        self.paused=False
        self.ack_lost=False
        self.charges=[]
        self.marks=0

    def execute(self,sql,params):
        assert params[:3]==self.scope
        if "groq_preview_mark" in sql:
            assert params[3]==canary.NOTICE_SHA
            if self.state!="ready" or self.paused:
                return Row({"result":"already_marked"})
            self.marks+=1
            self.state="marked"
            return Row({"result":"newly_marked","remaining_ms":4999})
        if "groq_preview_live" in sql:
            expected={"wire":"marked","readback":"settled"}
            return Row({"ok":not self.paused and self.state==expected[params[3]]})
        if "groq_preview_status" in sql:
            return Row({"state":"paused" if self.paused else self.state})
        if "groq_preview_settle" in sql:
            self.charges.append(params[3:])
            self.state="settled" if params[3] else "uncertain"
            return Row({"state":self.state})
        if "groq_preview_revoke" in sql:
            self.paused=True
            return Row({"state":"paused"})
        pytest.fail("unexpected database action")

    def commit(self):
        if self.ack_lost:
            raise ConnectionError("ack lost")

    def close(self):
        pass


class Row:
    def __init__(self,row):
        self.row=row
    def fetchone(self):
        return self.row


def _app(runtime,native,monkeypatch):
    app=FastAPI()
    app.add_middleware(FunctionIdentityBoundary)
    @app.middleware("http")
    async def request_id(request,next_call):
        request.state.request_id="synthetic-preview"
        return await next_call(request)
    app.include_router(canary.router)
    app.dependency_overrides[canary.require_actor]=lambda:runtime.actor
    @contextmanager
    def tx(actor,consent=True):
        assert actor==runtime.actor
        yield native
    monkeypatch.setattr(canary,"transaction",tx)
    return TestClient(app)


@pytest.mark.parametrize("mode",["ok","lost_ack","late_revoke"])
def test_preview_wire_is_one_shot_atomic_mocked(runtime,monkeypatch,mode):
    native=Native(runtime)
    native.ack_lost=mode=="lost_ack"
    client=_app(runtime,native,monkeypatch)
    calls=[]
    def wire(request):
        assert native.state=="marked"
        raw=b"".join(request.stream)
        assert raw==request.content
        data=json.loads(raw)
        sent=json.loads(data["messages"][1]["content"])
        assert sent=={"question":canary.QUESTION,"locale":"en",
                      "passages":[{"chunk_id":"source_1","quote":canary.QUOTE}]}
        assert all(x.encode() not in raw for x in (runtime.actor,runtime.manifest["document_id"],runtime.manifest["chunk_id"]))
        assert data["model"]=="openai/gpt-oss-20b" and data["service_tier"]=="on_demand"
        calls.append(1)
        if mode=="late_revoke":
            native.paused=True
        return httpx.Response(200,json={"model":"openai/gpt-oss-20b",
            "usage":{"prompt_tokens":70,"completion_tokens":21,"total_tokens":91},
            "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":'{"chunk_id":"source_1"}'}}]})
    _mock_http_client(monkeypatch,wire)
    assert client.get(canary.PATH).status_code==404
    assert client.get(canary.PATH+"?question=invalid",headers=runtime.header).status_code==404
    status=client.get(canary.PATH,headers=runtime.header)
    assert status.status_code==200 and status.json()["data"]["state"]=="ready"
    body={"accepted":True,"notice_sha256":canary.NOTICE_SHA}
    assert client.post(canary.PATH,headers=runtime.header,json={**body,"question":"injected"}).status_code==422
    assert client.post(canary.PATH,headers=runtime.header,json={**body,"accepted":False}).status_code==409
    assert native.marks==0
    first=client.post(canary.PATH,headers=runtime.header,json=body)
    next_result=client.post(canary.PATH,headers=runtime.header,json=body)
    assert next_result.status_code==409 and native.marks==1
    if mode=="lost_ack":
        assert first.status_code==409 and not calls and not native.charges and native.state=="marked"
    else:
        assert calls==[1] and native.charges==[(91,"groq")]
        if mode=="ok":
            assert first.status_code==200
            assert first.json()["data"]=={"grounded":True,"state":"settled","tokens":91,"model":"openai/gpt-oss-20b"}
        else:
            assert first.status_code==409 and first.json()["detail"]=="provider_privacy_revoked"
    monkeypatch.delenv("SMARTCAMPUS_GROQ_PREVIEW_KEY")
    rev=client.delete(canary.PATH,headers=runtime.header)
    assert rev.status_code==200 and rev.json()["data"]["state"]=="paused"
