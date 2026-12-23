"""Real exact #121 PostgreSQL schema and RLS + synthetic owner JWS + mock wire."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import json, os, socket, subprocess, sys, tempfile
from hashlib import sha256
from unittest.mock import patch
from uuid import UUID,uuid4

import httpx
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

TOP=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(TOP))
from backend.tests.test_assistant_axforge_production_synthetic import a, ACTOR,DOC,CHUNK,ORIG,TEXT,FAKE,digest,ready,model_response
from backend.app.data import assistant_pg,assistant_publish_pg
from backend.app.routes.v2.assistant import AssistantFailure,AssistantQuestion,ConsentWrite
from backend.app.services.assistant import production_binding

PG=Path(sys.argv[1]).resolve(strict=True)
MIG=TOP/"database/supabase/migrations"
OPS=MIG.parent/"operations"
STAGE=TOP/"tools/closed_stage"
ENV={"PATH":"/usr/bin:/bin","LC_ALL":"C"}
COURSE=UUID("66666666-6666-4666-8666-666666666610")
THREAD=UUID("66666666-6666-4666-8666-666666666619")
SESSION=UUID("66666666-6666-4666-8666-666666666601")

def call(*args):
    subprocess.run(args,check=True,env=ENV,stdout=subprocess.DEVNULL)

with tempfile.TemporaryDirectory(dir="/tmp",prefix="sc-ax-prod-") as tmp:
    root=Path(tmp); data=root/"pg"; sock=root/"s"; sock.mkdir(mode=0o700)
    call(PG/"initdb","-D",data,"-U","postgres","-E","UTF8","--auth-local=trust","--auth-host=reject","--no-sync")
    call(PG/"pg_ctl","-D",data,"-l",root/"pg.log","-o",f"-h '' -k {sock} -p 55291","-w","start")
    def sql(*args,error=None):
        out=subprocess.run([PG/"psql","-X","-q","-h",sock,"-p","55291","-U","postgres","-d","postgres",
                            "-v","ON_ERROR_STOP=1",*args],capture_output=True,text=True,env=ENV)
        if error:
            assert out.returncode and error in out.stderr, out.stderr
        elif out.returncode:
            raise RuntimeError(out.stderr)
    def connect():
        return psycopg.connect(host=str(sock),port=55291,user="postgres",dbname="postgres",row_factory=dict_row)
    def f(path):sql("-f",path)
    try:
        f(STAGE/"bootstrap.sql")
        cut="20261222111002_full_syllabus_assistant.sql"
        for item in sorted(MIG.glob("*.sql")):
            if item.name<cut: f(item)
        for item in (STAGE/"release.sql",OPS/"preview_api.sql",OPS/"profile_api.sql"):f(item)
        for item in sorted(MIG.glob("*.sql")):
            if item.name>=cut: f(item)
        f(STAGE/"accounts.sql")
        artifact=OPS/"assistant_axforge_production_synthetic.sql"
        attested="SET smartcampus.axforge_install_target='reviewed-dedicated-production-synthetic'"
        sql("-c",attested,"-f",artifact,error="dedicated_production_required")
        # The closed-stage identity fixture deliberately stays synthetic;
        # only rehearse the exact required dedicated-tenant install guard.
        sql("-c","CREATE TABLE smartcampus_private.production_admission(test_only boolean)")
        sql("-c",attested,"-f",artifact)
        sql("-c","DROP TABLE smartcampus_private.production_admission")
        env,_,_,_=__import__("backend.tests.test_assistant_production_binding",fromlist=["fixtures"]).fixtures()
        dep=env["VERCEL_DEPLOYMENT_ID"]
        with connect() as db:
            db.execute("UPDATE smartcampus_private.assistant_config SET rollout='allowlist'")
            db.execute("INSERT INTO auth.sessions(id,user_id) VALUES(%s,%s)",(SESSION,ACTOR))
            db.execute("""UPDATE public.auth_profiles SET verified_consent=true,consent_version='privacy-v2',
               consent_accepted_at=now() WHERE owner_key=%s""",(ACTOR,))
            db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES(%s,%s,'Synthetic course')",(COURSE,ACTOR))
            db.execute("""INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,
                 source_sha256,source_format,page_count,source_bytes) VALUES(%s,%s,%s,'Synthetic PDF','ready',true,%s,'pdf',1,128)""",
                 (DOC,ACTOR,COURSE,ORIG))
            db.execute("INSERT INTO public.threads(id,owner_key,course_id,title) VALUES(%s,%s,%s,'Synthetic chat')",(THREAD,ACTOR,COURSE))
            db.execute("""INSERT INTO public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
                           VALUES(%s,%s,%s,0,'page:1',%s)""",(CHUNK,ACTOR,DOC,TEXT))
            db.execute("""INSERT INTO smartcampus_private.document_text_manifests
                           (owner_key,document_id,chunk_count,text_sha256,source_proof) VALUES(%s,%s,1,%s,%s)""",
                       (ACTOR,DOC,digest(TEXT),Jsonb(dict(version=1,format="pdf",source_sha256=ORIG,pages=["native_text"]))))
            db.execute("INSERT INTO smartcampus_private.assistant_allowlist VALUES(%s,now()+interval '1 hour',true)",(ACTOR,))
            db.execute("""INSERT INTO smartcampus_private.assistant_synthetic_documents(owner_key,document_id,expires_at,source_sha256)
                          VALUES(%s,%s,now()+interval '1 hour',%s)""",(ACTOR,DOC,ORIG))
            db.execute("""INSERT INTO smartcampus_private.assistant_provider_policy
              (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,valid_until,
               quota_scope,max_input_tokens,context_tokens,max_output_tokens)
              VALUES('axforge','qwen3.8-27b','AxForge','axforge.qwen38.prod.synthetic.v1',
               true,true,true,true,true,now()+interval '1 hour','axforge-prod-synthetic-v1',20000,30000,1000)""")
            db.execute("""INSERT INTO smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,disabled,capsule)
                         VALUES(%s,'issue',5,false,'fixture.issue.approval'),(%s,'revoke',3,false,'fixture.revoke.approval')""",(dep,dep))

        holds=[False]
        @contextmanager
        def workspace(actor,consent=True,*,repeatable=False):
            with connect() as db:
                if repeatable:
                    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                db.execute("SET LOCAL ROLE smartcampus_workspace_api")
                db.execute("SELECT set_config('request.jwt.claim.sub',%s,true),set_config('request.jwt.claims',%s,true)",
                    (str(actor),json.dumps(dict(sub=str(actor),session_id=str(SESSION),role="authenticated",
                        aud="authenticated",iss="https://staging.supabase.co/auth/v1",is_anonymous=False,
                        exp=4_000_000_000,amr=[{"method":"oauth"}]))))
                assert not holds[0], 'app nested actor-locked workspace transaction'
                holds[0]=True
                try:
                    yield db
                finally:
                    holds[0]=False

        temporary,*_=ready()
        assert temporary is not None
        with workspace(ACTOR) as db:
            notice=assistant_pg._notice(db,str(ACTOR),temporary._notices()).version
        lane,env,proof,raw,_,signed,keys,snap=ready(changes={"notice":notice})
        assert lane and not env.protected_reads
        with connect() as db:
            db.execute("INSERT INTO smartcampus_private.axforge_prod_account_baseline VALUES(true,%s,to_timestamp(%s))",
                       (proof["account_tag"],proof["period_start"]))
            db.execute("""INSERT INTO smartcampus_private.axforge_prod_synthetic_review
                (digest,manifest,deployment,build_sha,tenant,owner_key,document_id,disabled,signed_capsule,authority_sequence)
                VALUES(%s,%s,%s,%s,%s,%s,%s,false,%s,8)""",
                (digest(raw),raw,lane.pin.deployment_id,lane.sha,lane.tenant,ACTOR,DOC,signed))
        called=[]
        def http_mock(request):
            # If a future code path opens a real socket, the explicit local
            # socket deny below and fixed HTTP transport test prevent egress.
            assert str(request.url)==a.axforge.URL and request.method=="POST"
            assert request.headers["authorization"]=="Bearer "+FAKE
            wire=json.loads(request.content)
            assert set(wire)=={"model","messages","max_tokens","temperature","chat_template_kwargs","response_format","stream"}
            assert wire["model"]=="qwen3.8-27b" and wire["chat_template_kwargs"]=={"enable_thinking":False}
            with connect() as db:
                debit=db.execute("SELECT status,accounted,input_hold,output_hold,wire_sha FROM smartcampus_private.axforge_prod_period_charge "
                                 "WHERE status='marked'").fetchone()
                assert debit and debit["accounted"]==debit["input_hold"]+debit["output_hold"]
                assert debit["wire_sha"]==sha256(request.content).hexdigest()
            called.append(wire["model"])
            return httpx.Response(200,json=model_response()) if len(called)==1 else httpx.Response(503)

        original_connect=socket.socket.connect
        def refuse_ip(s,*aa,**kk):
            if s.family in (socket.AF_INET,socket.AF_INET6): raise OSError("network disabled for fixture")
            return original_connect(s,*aa,**kk)

        def expect_failure(fn):
            try:
                fn()
            except AssistantFailure:
                return
            raise AssertionError("expected safe refusal")
        payload=AssistantQuestion(question=a.QUESTION,locale="en",document_id=str(DOC))
        key=uuid4()
        with ExitStack() as test:
            for module in (a,assistant_pg,assistant_publish_pg):
                test.enter_context(patch.object(module,"transaction",workspace))
            test.enter_context(patch.object(a,"_AxForgeTLS",lambda valid:httpx.MockTransport(http_mock)))
            test.enter_context(patch.object(socket.socket,"connect",refuse_ip))
            from types import SimpleNamespace
            pin=lane.pin
            class Resolver:
                _expected,_keyring=snap,keys
                def _verified_host(self): return {"bound":True}
                def _current(self,actor,purpose):
                    assert not holds[0], "approval resolver attempted a second actor-locked connection"
                    return SimpleNamespace(capsule=SimpleNamespace(sequence=5 if purpose=="issue" else 3,
                                           expires_at=pin.expires_at))
            base=Resolver()
            assert a.select_production_axforge({**env,a.GATE:"off"},str(ACTOR),base) is base
            lane=a.select_production_axforge(env,str(ACTOR),base)
            assert type(lane) is a._AxForgeLane and lane.grant.notice==notice
            assert lane.status(actor=str(ACTOR)).available
            expect_failure(lambda:lane.ask(actor=str(ACTOR),key=uuid4(),thread_id=THREAD,payload=payload))
            assert not called
            assert lane.consent(actor=str(ACTOR),key=uuid4(),payload=ConsentWrite(notice_version=notice,accepted=True)).consent.accepted
            real_publish=assistant_publish_pg.publish_external
            def lost_ack(**kwargs):
                real_publish(**kwargs)
                raise RuntimeError("fixture lost commit acknowledgement")
            with patch.object(assistant_publish_pg,"publish_external",lost_ack):
                try:
                    lane.ask(actor=str(ACTOR),key=key,thread_id=THREAD,payload=payload)
                    raise AssertionError("lost acknowledgement was presented as success")
                except AssistantFailure as e:
                    assert e.code=="send_pending"
            response=lane.ask(actor=str(ACTOR),key=key,thread_id=THREAD,payload=payload)
            assert response.provider=="axforge" and response.model=="qwen3.8-27b"
            assert response.citations[0].quote==TEXT
            assert lane.ask(actor=str(ACTOR),key=key,thread_id=THREAD,payload=payload).id==response.id
            assert len(called)==1
            expect_failure(lambda:lane.ask(actor=str(ACTOR),key=uuid4(),thread_id=THREAD,payload=payload))
            assert len(called)==2
            expect_failure(lambda:lane.ask(actor=str(ACTOR),key=uuid4(),thread_id=THREAD,payload=payload))
            assert len(called)==2
            with workspace(ACTOR) as db:
                msg=assistant_publish_pg._load_saved(db,str(ACTOR),THREAD,str(response.id))
                assert msg.model=="qwen3.8-27b" and msg.citations[0].quote==TEXT
            with connect() as db:
                known,unknown=db.execute("SELECT * FROM smartcampus_private.axforge_prod_period_charge ORDER BY marked_at").fetchall()
                assert known["status"]=="succeeded" and known["accounted"]==158
                assert unknown["status"]=="uncertain" and unknown["accounted"]==unknown["input_hold"]+unknown["output_hold"]
                assert db.execute("SELECT count(*) AS n FROM public.messages").fetchone()["n"]==2
                assert db.execute("SELECT count(*) AS n FROM smartcampus_private.assistant_message_metadata").fetchone()["n"]==1
            with connect() as db:
                db.execute("UPDATE smartcampus_private.axforge_prod_synthetic_review SET disabled=true")
            assert type(a.select_production_axforge(env,str(ACTOR),base)) is a._SelectedRevocationOnly
            with connect() as db:
                db.execute("UPDATE smartcampus_private.assistant_config SET rollout='all'")
            assert a.select_production_axforge(env,str(ACTOR),base) is base
            assert len(called)==2
        print("PASS: real PostgreSQL production-shaped guard/RLS, verified signed synthetic lane, exact single mark→mock HTTP, canonical citations/history, and sticky unknown/no replay/no fallback.")
    finally:
        call(PG/"pg_ctl","-D",data,"-m","fast","-w","stop")
