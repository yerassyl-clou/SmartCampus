"""Exact operator path: ASGI -> actual private Unix PG/RLS -> fake TLS -> DB."""
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import UUID
import json
import socket
import subprocess
import sys
import tempfile

import httpcore
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi import FastAPI
from fastapi.testclient import TestClient

TOP=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(TOP))
from backend.tests.test_phase2_axforge_preview import ACTOR,DOC,OP,QUOTE,SECRET,fixtures,sh,wire_reply,mapped_one_shot_fields
from backend.app.auth_v2 import require_actor
from backend.app.routes.v2.phase2_axforge import install_phase2_axforge
from backend.app.services.assistant import phase2_axforge_preview as ax

PG=Path(sys.argv[1]).resolve(strict=True)
ST=TOP/"tools/closed_stage"
MG=TOP/"database/supabase/migrations"
OPS=MG.parent/"operations"
SESSION=UUID("55555555-5555-4555-8555-555555555555")
COURSE=UUID("66666666-6666-4666-8666-666666666620")
OP2=UUID(int=33)
SOURCE=["Synthetic fixture for rainfall exercises.","The second chapter covers rainfall.",QUOTE]
ISS=f"https://{ax.TENANT}.supabase.co/auth/v1"

def stop_tcp(name):
    real=getattr(socket.socket,name)
    def checked(self,*args,**kwargs):
        if self.family in (socket.AF_INET,socket.AF_INET6): raise AssertionError("actual network denied")
        return real(self,*args,**kwargs)
    setattr(socket.socket,name,checked)

for op in ("connect","connect_ex"): stop_tcp(op)

def call(*args,error=None):
    result = subprocess.run(args,text=True,capture_output=True,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"})
    if error:
        assert result.returncode and error in result.stderr,result.stderr
    else:
        assert result.returncode==0,result.stderr

def run():
    paused="--single-pause" in sys.argv
    single=paused or "--single" in sys.argv or "--single-unknown" in sys.argv or "--single-revoke" in sys.argv
    unknown="--single-unknown" in sys.argv or "--single-revoke" in sys.argv
    revoked="--single-revoke" in sys.argv
    funding=(mapped_one_shot_fields()|{"qa_actor_scope":ax._QA_SCOPE}) if single else {}
    outsider="44444444-4444-4444-8444-444444444444"
    admin="11111111-1111-4111-8111-111111111111"
    sessions={ACTOR:SESSION,outsider:UUID(int=199),admin:UUID(int=198)}
    with tempfile.TemporaryDirectory(prefix="sc-ax-p2-preview-",dir="/tmp") as tmp:
        base=Path(tmp)
        d=base/"data"
        s=base/"s"
        s.mkdir(mode=0o700)
        call(PG/"initdb","-D",d,"-U","postgres","-E","UTF8","--auth-local=trust","--auth-host=reject","--no-sync")
        call(PG/"pg_ctl","-D",d,"-l",base/"pg.log","-o",f"-h '' -k {s} -p 55297","-w","start")
        def sql(*args,error=None):
            call(PG/"psql","-X","-q","-h",s,"-p","55297","-U","postgres","-d","postgres","-v","ON_ERROR_STOP=1",*args,error=error)
        def dbconnect():
            return psycopg.connect(host=str(s),port=55297,user="postgres",dbname="postgres",row_factory=dict_row)
        try:
            sql("-f",ST/"bootstrap.sql")
            cut="20261222111002_full_syllabus_assistant.sql"
            for item in sorted(MG.glob("*.sql")):
                if item.name<cut: sql("-f",item)
            for item in (ST/"release.sql",OPS/"preview_api.sql",OPS/"profile_api.sql"): sql("-f",item)
            for item in sorted(MG.glob("*.sql")):
                if item.name>=cut: sql("-f",item)
            sql("-f",ST/"accounts.sql")
            sql("-f",OPS/"personal_external_meter_candidate.sql")
            own=OPS/"phase2_preview_axforge_canary.sql"
            flag="SET smartcampus.phase2_preview_install_ref='tuzspnktaesibhpecrzo'"
            sql("-c",flag,"-f",own,error="exact_phase2_preview_required")
            sql("-f",OPS/"preview_cloudflare_receipt.sql")
            sql("-f",own,error="exact_phase2_preview_required")
            sql("-c",flag,"-f",own,error="exact_phase2_preview_required")  # Groq exclusive native guard absent
            sql("-c","UPDATE smartcampus_private.ordinary_groq_policy SET enforced=true WHERE singleton")
            sql("-c","SET smartcampus.groq_preview_install_ref='tuzspnktaesibhpecrzo'","-f",OPS/"ordinary_groq_protected_preview.sql")
            sql("-c","ALTER TABLE public.ai_usage_ledger DISABLE TRIGGER groq_preview_exclusive_mark")
            sql("-c",flag,"-f",own,error="exact_phase2_preview_required")
            sql("-c","ALTER TABLE public.ai_usage_ledger ENABLE TRIGGER groq_preview_exclusive_mark")
            sql("-c","UPDATE smartcampus_private.ordinary_groq_policy SET enforced=false WHERE singleton")
            sql("-c",flag,"-f",own,error="phase2_preview_canonical_and_groq_writer_must_be_dormant")
            sql("-c","UPDATE smartcampus_private.ordinary_groq_policy SET enforced=true WHERE singleton")
            sql("-c","CREATE TABLE smartcampus_private.production_admission(block boolean)")
            sql("-c",flag,"-f",own,error="exact_phase2_preview_required")
            sql("-c","DROP TABLE smartcampus_private.production_admission")
            sql("-c",flag,"-f",own)

            full=sh("\n".join(SOURCE))
            env,target,pins,row,proof=fixtures({"source_text_sha":full}|funding)
            record=(target.vercel_deployment_id,target.git_sha,ax.TENANT)
            @contextmanager
            def tx(actor,consent=True,*,role="smartcampus_workspace_api",issuer=ISS):
                with dbconnect() as db:
                    assert role in ("smartcampus_workspace_api","anon","authenticated","service_role")
                    db.execute("SET LOCAL ROLE "+role)
                    claims=dict(sub=actor,session_id=str(sessions[actor]),role="authenticated",aud="authenticated",iss=issuer,
                        is_anonymous=False,exp=4_000_000_000,amr=[{"method":"oauth"}])
                    db.execute("SELECT set_config('request.jwt.claim.sub',%s,true),set_config('request.jwt.claims',%s,true)",
                       (actor,json.dumps(claims)))
                    yield db
            def seed_review(current,fields):
                with dbconnect() as db:
                    db.execute("""INSERT INTO smartcampus_private.phase2_preview_axforge_policy(
                      approval,manifest,capsule,deployment,build_sha,tenant,owner_key,document_id,
                      sequence,period_start,period_end,funding_mode,wire_model,cycle_reset_date_only,nonrenewing_cutoff,reviewed_at,expires_at,revoked)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,to_timestamp(%s),to_timestamp(%s),%s,%s,%s,to_timestamp(%s),
                             to_timestamp(%s),to_timestamp(%s),false)""",
                      (current["approval"],current["manifest"],current["capsule"],*record,ACTOR,fields["document"],fields["sequence"],
                       fields["period_start"],fields["period_end"],fields.get("funding_mode","exact_utc_30d"),fields["wire_model"],
                       fields.get("cycle_reset_date_only"),fields.get("nonrenewing_cutoff"),fields["reviewed_at"],fields["expires_at"]))
            with dbconnect() as db:
                for fixture,session in sessions.items():
                    db.execute("INSERT INTO auth.sessions(id,user_id) VALUES(%s,%s)",(session,fixture))
                    db.execute("UPDATE smartcampus_private.launch_participants SET issuer=%s WHERE owner_key=%s",(ISS,fixture))
                    db.execute("""UPDATE public.auth_profiles SET verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
                                WHERE owner_key=%s""",(fixture,))
                db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES(%s,%s,'Synthetic only')",(COURSE,ACTOR))
                db.execute("""INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,
                     source_sha256,source_format,page_count,source_bytes) VALUES(%s,%s,%s,'Synthetic rehearsal','ready',true,%s,'pdf',3,128)""",
                     (DOC,ACTOR,COURSE,proof["source_original_sha"]))
                for i,line in enumerate(SOURCE):
                    db.execute("""INSERT INTO public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
                               VALUES(%s,%s,%s,%s,%s,%s)""",(UUID(int=100+i),ACTOR,DOC,i,f"page:{i+1}",line))
                db.execute("""INSERT INTO smartcampus_private.document_text_manifests(owner_key,document_id,chunk_count,text_sha256,source_proof)
                              VALUES(%s,%s,3,%s,%s)""",(ACTOR,DOC,full,Jsonb(dict(version=1,format="pdf",
                              source_sha256=proof["source_original_sha"],pages=["ocr_verified"]*3))))
                db.execute("INSERT INTO smartcampus_private.assistant_allowlist VALUES(%s,now()+interval '1 hour',true)",(ACTOR,))
                db.execute("""INSERT INTO smartcampus_private.assistant_synthetic_documents(owner_key,document_id,expires_at,source_sha256)
                      VALUES(%s,%s,now()+interval '1 hour',%s)""",(ACTOR,DOC,proof["source_original_sha"]))
                db.execute("""INSERT INTO smartcampus_private.phase2_preview_axforge_account(singleton,account_tag,first_period_start,funding_mode)
                    VALUES(true,%s,to_timestamp(%s),%s)""",(proof["account_tag"],proof["period_start"],proof.get("funding_mode","exact_utc_30d")))
            store=ax.PreviewStore(tx)
            assert store.review(ACTOR,target) is None
            seed_review(row,proof)
            assert store.review(ACTOR,target) is None  # even a signed actor needs the native ACL
            assert store.review(outsider,target) is None and store.review(admin,target) is None
            with dbconnect() as db:
                db.execute("""INSERT INTO smartcampus_private.phase2_preview_axforge_qa_acl
                   (owner_key,deployment,build_sha,tenant,document_id,source_original_sha,source_text_sha,valid_until,disabled)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,to_timestamp(%s),false)""",
                   (ACTOR,*record,DOC,proof["source_original_sha"],full,proof["expires_at"]+300))
            with tx(ACTOR) as db:
                assert db.execute("SELECT smartcampus_private.api_operator() AS allowed").fetchone()=={"allowed":False}
            with tx(admin) as db:
                assert db.execute("SELECT smartcampus_private.api_operator() AS allowed").fetchone()=={"allowed":True}
            assert store.review(outsider,target) is None and store.review(admin,target) is None
            if not single:
                assert store.review(ACTOR,target) is None
                permit=ax.verify_permit(row,target,ACTOR,pins)
                assert permit and not permit.qa_scope_authorized
                assert store.mark(ACTOR,OP,target,permit)["result"]=="route_unverified"
                print("PASS prior exact-period/admin-shaped proof cannot arm the dedicated S8 single-use canary")
                return
            assert store.review(ACTOR,target) is None  # active ACL and signed proof are not enough: account is paused
            with dbconnect() as db:
                db.execute("UPDATE smartcampus_private.phase2_preview_axforge_account SET paused=false")
            assert store.review(ACTOR,target)==row
            try:
                with tx(ACTOR) as db:
                    db.execute("SELECT * FROM smartcampus_private.phase2_preview_axforge_qa_acl")
            except psycopg.errors.InsufficientPrivilege: pass
            else: raise AssertionError("active QA actor could see live ACL rows")
            with tx(ACTOR,issuer="https://wrong.supabase.co/auth/v1") as db:
                assert db.execute("SELECT * FROM smartcampus_private.phase2_axforge_locked(%s,%s,%s)",record).fetchone() is None
            for role in ("anon","authenticated","service_role"):
                try:
                    with tx(ACTOR,role=role) as db: db.execute("SELECT * FROM smartcampus_private.phase2_axforge_locked(%s,%s,%s)",record)
                except psycopg.errors.InsufficientPrivilege: pass
                else: raise AssertionError("untrusted role read closed canary")
            permit=ax.verify_permit(row,target,ACTOR,pins)
            assert permit
            with dbconnect() as db:
                db.execute("UPDATE smartcampus_private.phase2_preview_axforge_account SET paused=true")
            assert store.mark(ACTOR,OP,target,permit)["result"]=="route_unverified"
            with dbconnect() as db:
                assert db.execute("SELECT count(*) AS n FROM smartcampus_private.phase2_preview_axforge_attempt").fetchone()=={"n":0}
                db.execute("UPDATE smartcampus_private.phase2_preview_axforge_account SET paused=false")
                db.execute("UPDATE public.courses SET deleted_at=now() WHERE id=%s",(COURSE,))
            assert store.mark(ACTOR,OP,target,permit)["result"]=="route_unverified"
            with dbconnect() as db:
                db.execute("UPDATE public.courses SET deleted_at=NULL WHERE id=%s",(COURSE,))

            state={"op":OP,"writes":[],"transport_runs":0,"delete_after_connect":False}
            class FakeSocket(httpcore.AsyncNetworkStream):
                async def start_tls(self,ssl_context,server_hostname=None,timeout=None):
                    assert ssl_context.check_hostname and server_hostname=="api.axforge.ai"
                    with dbconnect() as db:
                        assert db.execute("""SELECT a.receipt=m.receipt AS ok FROM smartcampus_private.phase2_preview_axforge_attempt a
                          JOIN smartcampus_personal.attempt m ON m.operation_id=a.operation WHERE a.operation=%s""",
                          (state["op"],)).fetchone()=={"ok":True}  # real commit observed before connect
                        if revoked:
                            db.execute("UPDATE smartcampus_private.phase2_preview_axforge_qa_acl SET disabled=true")
                        elif state["delete_after_connect"]:
                            db.execute("UPDATE public.documents SET deleted_at=now() WHERE id=%s",(DOC,))
                    return self
                async def write(self,data,timeout=None): state["writes"].append(data)
                async def read(self,max_bytes,timeout=None):
                    if getattr(self,"done",False): return b""
                    self.done=True
                    if unknown:
                        return b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n"
                    if paused:
                        # The exact request already crossed the fake wire. A real
                        # successful reply has known usage, but is no longer publishable.
                        assert b"".join(state["writes"]).endswith(ax.freeze_wire(QUOTE,proof["wire_model"]))
                        with dbconnect() as db:
                            db.execute("UPDATE smartcampus_private.phase2_preview_axforge_account SET paused=true")
                    raw=json.dumps(wire_reply(model=proof["wire_model"]).body).encode()
                    return b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "+str(len(raw)).encode()+b"\r\n\r\n"+raw
                async def aclose(self): pass
                def get_extra_info(self,key): return None
            class FakeBackend:
                async def connect_tcp(self,host,port,timeout=None,socket_options=None):
                    assert (host,port)==("api.axforge.ai",443)
                    state["transport_runs"]+=1
                    return FakeSocket()

            def endpoint(keys,oid):
                app=FastAPI()
                app.dependency_overrides[require_actor]=lambda:ACTOR
                assert install_phase2_axforge(app,env,keys=keys,platform_ok=lambda *_:True,store=store)
                client=TestClient(app)
                if paused:
                    assert client.get(ax.PATH).status_code==200
                return client,lambda:client.post(ax.PATH,headers={"idempotency-key":str(oid)},json={"confirmation":"synthetic-only"})

            with patch.object(httpcore,"AnyIOBackend",FakeBackend):
                client,send=endpoint(pins,OP)
                first,repeat=send(),send()
                if paused:
                    assert first.status_code==repeat.status_code==client.get(ax.PATH).status_code==404,first.json()
                    assert state["transport_runs"]==1 and len(state["writes"])>=2
                    assert store.result(ACTOR,OP,permit) is None  # standalone cached-result check
                    with dbconnect() as db:
                        assert db.execute("""SELECT a.state,a.accounted,a.billed_input,a.billed_output,m.state AS canonical
                           FROM smartcampus_private.phase2_preview_axforge_attempt a
                           JOIN smartcampus_personal.attempt m ON m.operation_id=a.operation""").fetchall()==[
                           {"state":"discarded","accounted":102,"billed_input":80,"billed_output":22,"canonical":"terminal"}]
                        assert db.execute("SELECT count(*) AS n FROM public.messages").fetchone()=={"n":0}
                        assert db.execute("SELECT count(*) AS n FROM smartcampus_private.groq_preview_dispatch").fetchone()=={"n":0}
                    print("PASS account paused after wire: exact known usage settles as discarded; GET/result/replay denied; no message/other dispatch")
                    return
                if revoked:
                    assert first.status_code==repeat.status_code==404,first.json()
                    assert state["transport_runs"]==1 and state["writes"]==[]
                    with dbconnect() as db:
                        assert db.execute("""SELECT a.state,a.accounted,m.state AS canonical
                           FROM smartcampus_private.phase2_preview_axforge_attempt a
                           JOIN smartcampus_personal.attempt m ON m.operation_id=a.operation""").fetchone()==(
                           {"state":"uncertain","accounted":1328,"canonical":"uncertain"})
                    print("PASS S8 ACL revoked post-TLS: no bearer/body, inaccessible result, durable uncertain hold")
                    return
                assert first.json()["data"]==repeat.json()["data"] and first.json()["data"]["status"]==("uncertain" if unknown else "accepted"),first.json()
                assert state["transport_runs"]==1 and len(state["writes"])>=2
                heads,body=b"".join(state["writes"]).split(b"\r\n\r\n",1)
                assert ("Bearer "+SECRET).encode() in heads and body==ax.freeze_wire(QUOTE,proof["wire_model"])
                assert first.json()["data"]["wire_model"]==proof["wire_model"] and first.json()["data"]["model"]==ax.MODEL
                assert full.encode() not in body and ACTOR not in first.text and DOC not in first.text
                assert QUOTE not in first.text and SECRET not in first.text
                if not unknown:
                    assert store.result(ACTOR,OP,permit)["state"]=="accepted"
                    with dbconnect() as db:
                        db.execute("UPDATE smartcampus_private.phase2_preview_axforge_account SET paused=true")
                    assert store.result(ACTOR,OP,permit) is None
                    assert client.get(ax.PATH).status_code==send().status_code==404
                    with dbconnect() as db:
                        db.execute("UPDATE smartcampus_private.phase2_preview_axforge_account SET paused=false")
                _,_,new_keys,new_row,new_proof=fixtures({"source_text_sha":full,"sequence":2,
                    "period_start":proof["period_start"],"period_end":proof["period_end"]}|funding)
                seed_review(new_row,new_proof)
                # A new signed epoch cannot create a second account marker.
                assert store.review(ACTOR,target)==new_row
                _,send_second=endpoint(new_keys,OP2)
                second=send_second()
                assert second.status_code==409 and second.json()["error"]["code"]=="phase2_axforge_already_marked",second.json()
                assert state["transport_runs"]==1
                with dbconnect() as db:
                    assert db.execute("""SELECT a.state,a.accounted,a.period_start,a.funding_mode,m.state AS canonical
                      FROM smartcampus_private.phase2_preview_axforge_attempt a
                      JOIN smartcampus_personal.attempt m ON m.operation_id=a.operation""").fetchall()==[
                       {"state":"uncertain" if unknown else "accepted","accounted":1328 if unknown else 102,
                        "period_start":None,"funding_mode":"single_use_no_rollover","canonical":"uncertain" if unknown else "terminal"}]
                    assert db.execute("SELECT count(*) AS n FROM public.messages").fetchone()=={"n":0}
                    assert db.execute("SELECT phase FROM smartcampus_personal.activation WHERE singleton").fetchone()=={"phase":"dormant"}
                    assert db.execute("SELECT count(*) AS n FROM smartcampus_private.groq_preview_dispatch").fetchone()=={"n":0}
                sql("-c","UPDATE smartcampus_private.phase2_preview_axforge_account SET funding_mode='exact_utc_30d',first_period_start=now()",
                    error="phase2_axforge_account_rebase")
                sql("-c","UPDATE smartcampus_private.phase2_preview_axforge_qa_acl SET owner_key='44444444-4444-4444-8444-444444444444'",
                    error="phase2_axforge_qa_scope_immutable")
                print("PASS scoped non-admin S8 vs normal student/admin, second signed epoch cannot send, "
                      + ("unknown hold preserved" if unknown else "settled usage preserved"))
        finally:
            call(PG/"pg_ctl","-D",d,"-m","immediate","-w","stop")

if __name__=="__main__":
    run()
