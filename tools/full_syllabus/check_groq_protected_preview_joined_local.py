"""Exact isolated protected Preview SQL rehearsal. Never point to hosted DB."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import stat
import socket
import os,json
from hashlib import sha256
from time import time
import sys
from uuid import UUID

import psycopg

ROOT = Path(__file__).resolve().parents[2]
SQL = Path(__file__).resolve().parent
DB = ROOT / "database/supabase"
ORIG = "20261222111002_full_syllabus_assistant.sql"
SOCKET = Path(sys.argv[1]).resolve()
if (not SOCKET.is_relative_to(Path("/tmp").resolve()) or SOCKET.name != "socket"
        or not stat.S_ISSOCK((SOCKET / ".s.PGSQL.5432").stat().st_mode)):
    raise RuntimeError("disposable private Unix-only cluster required")
DDL = DB / "migrations"


def connect(autocommit=True):
    return psycopg.connect(host=str(SOCKET), port=5432, dbname="postgres",
                           autocommit=autocommit, connect_timeout=5)


def _deny_tcp(method):
    original = getattr(socket.socket, method)
    def checked(sock, *args, **kwargs):
        if sock.family in (socket.AF_INET,socket.AF_INET6):
            raise AssertionError("actual provider/network traffic denied")
        return original(sock,*args,**kwargs)
    setattr(socket.socket, method, checked)


for _method in ("connect","connect_ex"):
    _deny_tcp(_method)


with connect() as con:
    assert con.execute("show listen_addresses").fetchone()[0] == ""
    assert con.execute("show smartcampus.personal_meter_trial").fetchone()[0] == "disposable_local_only"
    assert Path(con.execute("show data_directory").fetchone()[0]).resolve() == SOCKET.parent / "data"

    def run(sql, label):
        try:
            con.execute(sql, prepare=False)
        except psycopg.Error as e:
            raise RuntimeError(label) from e

    old = sorted(p for p in DDL.glob("*.sql") if p.name < ORIG)
    current = sorted(p for p in DDL.glob("*.sql") if p.name >= ORIG)
    artifacts = (ROOT / "tools/closed_stage/bootstrap.sql", *old,
                 ROOT / "tools/closed_stage/release.sql", DB / "operations/preview_api.sql",
                 DB / "operations/profile_api.sql", *current,
                 ROOT / "tools/closed_stage/accounts.sql",
                 DB / "operations/personal_external_meter_candidate.sql",
                 DB / "operations/preview_cloudflare_receipt.sql")
    for path in artifacts:
        run(path.read_text(), path.name)

    candidate = (DB / "operations/ordinary_groq_protected_preview.sql").read_text()
    con.execute("""update smartcampus_private.ordinary_groq_policy
                   set enforced=true,free_no_paid_verified=false,valid_until=null where singleton""")
    for candidate_env in ("missing_ref", "production_marker"):
        if candidate_env == "production_marker":
            con.execute("set smartcampus.groq_preview_install_ref='tuzspnktaesibhpecrzo'")
            con.execute("create table smartcampus_private.production_admission(fixture boolean)")
        try:
            con.execute(candidate, prepare=False)
        except psycopg.errors.RaiseException as err:
            assert err.diag.message_primary == "isolated_groq_preview_required"
            con.execute("rollback")
        else:
            raise AssertionError("wrong environment accepted")
        if candidate_env == "production_marker":
            con.execute("drop table smartcampus_private.production_admission")
    con.execute("set smartcampus.groq_preview_install_ref='tuzspnktaesibhpecrzo'")
    run(candidate, "dedicated blocked-legacy preview SQL")
    sys.path.insert(0,str(ROOT))
    import httpx,jwt,pytest
    from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
    from fastapi.testclient import TestClient
    from backend.app.routes.session import verified_claims
    from backend.app.routes.v2 import groq_preview_canary as canary
    from backend.tests.test_groq_chat import _mock_http_client
    host="smartcampus-backend-123abcxyz-yerassyl-clous-projects.vercel.app"
    dpl="dpl_PreviewGroqNative2026"
    key="gsk_"+"Z"*45
    p={"schema":canary.SCHEMA,"branch":canary.BRANCH,"tenant":canary.TENANT,"actor":canary.ACTOR,
            "git_sha":"a"*40,"team_id":"team_testPreviewA","project_id":"prj_testPreviewA","repo_id":"123",
            "document_id":canary.DOCUMENT,"course_id":canary.COURSE,"source_sha256":canary.SOURCE_SHA,
            "chunk_id":canary.CHUNK,"operation_id":"803eca2e-6b4a-4878-8a58-4ccaabb6a908",
            "account_tag":"qa-exclusive-preview","key_sha256":canary._digest(key),"notice_sha256":canary.NOTICE_SHA,
            "question_sha256":canary.QUESTION_SHA,"chunk_sha256":canary.QUOTE_SHA}
    raw=canary.canonical(p)
    digest=canary._digest(raw)
    sql=(SQL/"groq_protected_preview_fixture.sql").read_text()
    sql=sql.replace("protected-groq-fixture.vercel.app",host).replace("repeat('b',64)","'"+p["key_sha256"]+"'")
    sql=sql.replace("m::text","$preview_e2e$"+raw+"$preview_e2e$")
    with con.transaction():
        run(sql,"exact canonical reassembled app fixture")
    actor=canary.ACTOR
    assert con.execute("select manifest_sha256 from smartcampus_private.groq_preview_one_shot").fetchone()==(digest,)
    assert not con.execute("select is_admin from public.auth_profiles where owner_key=%s",(actor,)).fetchone()[0]
    assert not con.execute("select exists(select from public.operator_acl where owner_key=%s and active)",(actor,)).fetchone()[0]
    env={"VERCEL":"1","VERCEL_ENV":"preview","VERCEL_TARGET_ENV":"preview","VERCEL_DEPLOYMENT_ID":dpl,
      "VERCEL_PROJECT_ID":p["project_id"],"VERCEL_URL":host,"VERCEL_GIT_PROVIDER":"github",
      "VERCEL_GIT_REPO_OWNER":"yerassyl-clou","VERCEL_GIT_REPO_SLUG":"SmartCampus",
      "VERCEL_GIT_COMMIT_REF":canary.BRANCH,"VERCEL_GIT_COMMIT_SHA":p["git_sha"],"VERCEL_GIT_REPO_ID":p["repo_id"],
      "SMARTCAMPUS_RELEASE_MODE":"workspace","SMARTCAMPUS_WORKSPACE_SERVICE":"1","SMARTCAMPUS_WORKSPACE_AUTH":"1",
      "SMARTCAMPUS_PREVIEW_SUPABASE_REF":canary.TENANT,"SMARTCAMPUS_SUPABASE_URL":f"https://{canary.TENANT}.supabase.co",
      "SMARTCAMPUS_GROQ_PREVIEW_GATE":canary.FLAG,"SMARTCAMPUS_GROQ_PREVIEW_PROFILE":raw,
      "SMARTCAMPUS_GROQ_PREVIEW_PROFILE_SHA256":digest,"SMARTCAMPUS_GROQ_PREVIEW_KEY":key,
      "SMARTCAMPUS_METRICS_WORKSPACE_ID":"33333333-3333-4333-8333-333333333333","SMARTCAMPUS_METRICS_RELEASE_ID":"closed-rc",
      "SMARTCAMPUS_DATABASE_URL":f"host={SOCKET} port=5432 user=postgres dbname=postgres"}
    with pytest.MonkeyPatch.context() as mp:
        for k,v in env.items():
            mp.setenv(k,v)
        for k in ("GROQ_API_KEY","SMARTCAMPUS_GROQ_PRODUCTION_KEY",
                  "SMARTCAMPUS_ASSISTANT_PREVIEW_GATE","SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE",
                  "SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE","SMARTCAMPUS_PRODUCTION_SUPABASE_REF","OPENAI_LOG"):
            mp.delenv(k,raising=False)
        from backend.app.data import workspace_pg
        # Retain all real actor/session/database/proof logic. Only transport
        # is a Unix socket, with hosted TLS guard independently exercised.
        assert workspace_pg.hosted_tls(
            f"host=fixture.pooler.supabase.com user=fixture.{canary.TENANT}")["sslmode"]=="verify-full"
        def local_tls(value):
            assert value==env["SMARTCAMPUS_DATABASE_URL"]
            return {}
        mp.setattr(workspace_pg,"hosted_tls",local_tls)
        from backend.app.routes.v2.application import api
        keypair=generate_private_key(public_exponent=65537,key_size=2048)
        mp.setattr(canary,"_public_keys",lambda unused:({"local":keypair.public_key()},{}))
        slug="yerassyl-clous-projects"
        now=int(time())
        oidc=jwt.encode({"iss":"https://oidc.vercel.com/"+slug,"aud":"https://vercel.com/"+slug,
            "sub":f"owner:{slug}:project:smartcampus-backend:environment:preview","owner":slug,
            "owner_id":p["team_id"],"project":"smartcampus-backend","project_id":p["project_id"],
            "deployment_id":dpl,"environment":"preview","iat":now-3,"nbf":now-3,"exp":now+120},
            keypair,algorithm="RS256",headers={"kid":"local","typ":"JWT"})
        async def actor_token():
            verified_claims.set({"sub":actor,"session_id":"99999999-9999-4999-8999-999999999999",
                "role":"authenticated","aud":"authenticated","iss":f"https://{canary.TENANT}.supabase.co/auth/v1",
                "is_anonymous":False,"iat":now,"exp":now+120,"amr":[{"method":"oauth","timestamp":now}]})
            return actor
        api.dependency_overrides[canary.require_actor]=actor_token
        calls=[]
        mode=os.getenv("LOCAL_GROQ_JOIN_MODE","ok")
        def mock_wire(req):
            prompt=json.loads(json.loads(b"".join(req.stream))["messages"][1]["content"])
            assert prompt=={"question":canary.QUESTION,"locale":"en",
                     "passages":[{"chunk_id":"source_1","quote":canary.QUOTE}]}
            assert con.execute("""select l.state,p.state from public.ai_usage_ledger l
                        join smartcampus_personal.attempt p on p.operation_id=l.operation_id
                        where l.operation_id=%s""",(p["operation_id"],)).fetchone()==("sending","marked")
            calls.append(1)
            if mode=="late":
                con.execute("update smartcampus_private.groq_preview_one_shot set paused=true where singleton")
            return httpx.Response(200,json={"model":"openai/gpt-oss-20b",
                "usage":{"prompt_tokens":70,"completion_tokens":21,"total_tokens":91},
                "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":json.dumps({"chunk_id":None if mode=="null" else "source_1"})}}]})
        _mock_http_client(mp,mock_wire)
        client=TestClient(api)
        hdr={"x-vercel-oidc-token":oidc}
        assert client.get(canary.PATH).status_code==404
        get=client.get(canary.PATH,headers=hdr)
        assert get.status_code==200 and get.json()["data"]["state"]=="ready",get.text
        body={"accepted":True,"notice_sha256":canary.NOTICE_SHA}
        # A wrong credential is learned only after the SQL candidate mark,
        # and must roll back the vendor+canonical transaction before any wire.
        mp.setenv("SMARTCAMPUS_GROQ_PREVIEW_KEY","gsk_"+"Y"*45)
        denied=client.post(canary.PATH,json=body,headers=hdr)
        assert denied.status_code==503 and denied.json()["error"]["code"]=="provider_unavailable",denied.text
        assert not calls
        assert con.execute("select count(*) from public.ai_usage_ledger where operation_id=%s",(p["operation_id"],)).fetchone()==(0,)
        assert con.execute("select count(*) from smartcampus_personal.attempt where operation_id=%s",(p["operation_id"],)).fetchone()==(0,)
        mp.setenv("SMARTCAMPUS_GROQ_PREVIEW_KEY",key)
        sent=client.post(canary.PATH,json=body,headers=hdr)
        assert sent.status_code==(409 if mode in ("late","null") else 200), sent.text
        if mode=="late":
            assert sent.json()["error"]["code"]=="provider_privacy_revoked",sent.text
        elif mode=="null":
            assert sent.json()["error"]["code"]=="provider_invalid_response",sent.text
            assert con.execute("select outcome_code from public.ai_usage_ledger where operation_id=%s",(p["operation_id"],)).fetchone()==("provider_qa_not_grounded",)
        else:
            assert sent.json()["data"]=={"state":"settled","grounded":True,"tokens":91,"model":"openai/gpt-oss-20b"}
        repeated=client.post(canary.PATH,json=body,headers=hdr)
        assert repeated.status_code in (404,409) and calls==[1],repeated.text
        assert con.execute("""select l.state,l.reserved_tokens,l.charged_tokens,p.state from public.ai_usage_ledger l
             join smartcampus_personal.attempt p on p.operation_id=l.operation_id where l.operation_id=%s""",
             (p["operation_id"],)).fetchone()==("settled",1500,91,"terminal")
        assert con.execute("select count(*) from public.messages").fetchone()==(0,)
        print("PASS actual protected Preview ASGI + disposable local PostgreSQL + one mocked wire",mode)
