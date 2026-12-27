"""T13 on the disposable Unix-socket cluster only. Never connect to hosted Auth."""
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.app.data.cleanup import CleanupRepository
from backend.app.routes.session import verified_claims
from backend.app.routes.v2 import workspace
from backend.app.routes.v2.application import boundary
from backend.tests.test_text_uploads import lab  # noqa: F401


@pytest.fixture
def account_lab(request, monkeypatch):
    if os.getenv("SMARTCAMPUS_ACCOUNT_TCP_TEST") != "1":
        yield request.getfixturevalue("lab")
        return
    # Native Dot has environments without Unix socket support. Only a fresh,
    # private loopback cluster, random SCRAM, no external DSN or keys.
    import psycopg
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="sc-account-lifecycle-") as scratch:
        home = Path(scratch)
        data = home / "db"
        pw = home / "pw"
        password = secrets.token_hex(32)
        pw.write_text(password + "\n")
        pw.chmod(0o600)
        subprocess.run(["initdb", "-D", data, "-U", "postgres", "--auth-local=reject",
                        "--auth-host=scram-sha-256", "--pwfile",pw,"--locale=C","-E","UTF8"],
                       check=True, stdout=subprocess.DEVNULL)
        pw.unlink()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1",0))
            port=s.getsockname()[1]
        subprocess.run(["pg_ctl","-D",data,"-l",home/"postgres.log","-o",
                        f"-h 127.0.0.1 -k '' -p {port}","-w","start"],check=True,stdout=subprocess.DEVNULL)
        try:
            dsn=f"host=127.0.0.1 hostaddr=127.0.0.1 port={port} user=postgres dbname=postgres password={password} sslmode=disable"
            monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL",dsn)
            monkeypatch.delenv("SMARTCAMPUS_METRICS_RELEASE_ID",raising=False)
            with psycopg.connect(dsn,autocommit=True) as db:
                assert db.execute("select host(inet_server_addr())").fetchone()==("127.0.0.1",)
                assert Path(db.execute("show data_directory").fetchone()[0]).resolve()==data.resolve()
                db.execute((root/"tools/closed_stage/bootstrap.sql").read_text())
                for m in sorted((root/"database/supabase/migrations").glob("*.sql")):
                    db.execute(m.read_text())
                for f in ("preview_api.sql","profile_api.sql"):
                    db.execute((root/"database/supabase/operations"/f).read_text())
                actor,sid = str(uuid4()),str(uuid4())
                db.execute("INSERT INTO auth.users(id,email,email_confirmed_at) VALUES (%s,'a@example.test',now())",(actor,))
                db.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)",(sid,actor))
                db.execute("""INSERT INTO auth.identities VALUES (%s,'google',
                    '{"email":"a@example.test","email_verified":true,"sub":"a"}')""",(actor,))
                db.execute("""INSERT INTO smartcampus_private.workspace_owner(owner_key,google_email,issuer)
                    VALUES (%s,'a@example.test','https://lab.supabase.co/auth/v1')""",(actor,))
                token=verified_claims.set(dict(sub=actor,session_id=sid,role="authenticated",aud="authenticated",
                    iss="https://lab.supabase.co/auth/v1",exp=int(time.time())+600,is_anonymous=False,amr=[{"method":"oauth"}]))
                try:
                    yield db,actor,None
                finally:
                    verified_claims.reset(token)
        finally:
            subprocess.run(["pg_ctl","-D",data,"-m","immediate","-w","stop"],check=True,stdout=subprocess.DEVNULL)


def test_student_account_cleanup(account_lab, monkeypatch):
    db, singleton, _ = account_lab
    assert db.info.host.startswith("/tmp/") or (db.info.host=="127.0.0.1" and os.getenv("SMARTCAMPUS_ACCOUNT_TCP_TEST")=="1")
    # Mirror the real server-owned Auth column only for the synthetic lab.
    db.execute("ALTER TABLE auth.sessions ADD COLUMN created_at timestamptz NOT NULL DEFAULT clock_timestamp()")
    claims = verified_claims.get().copy()
    identities = {singleton: claims}
    student, other, operator, deferred = [str(uuid4()) for _ in range(4)]
    for actor in (student, other, operator,deferred):
        session = str(uuid4())
        email = actor + "@example.test"
        identities[actor] = dict(claims, sub=actor, session_id=session)
        db.execute("INSERT INTO auth.users(id,email,email_confirmed_at) VALUES (%s,%s,now())", (actor, email))
        db.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)", (session, actor))
        db.execute("""INSERT INTO auth.identities SELECT id,'google',
            jsonb_build_object('email',email,'email_verified',true,'sub',id) FROM auth.users WHERE id=%s""", (actor,))
        db.execute("""INSERT INTO smartcampus_private.launch_participants(owner_key,role,active,google_email,issuer)
            VALUES (%s,%s,true,%s,%s)""", (actor, "operator" if actor == operator else "student", email, claims["iss"]))
        db.execute("""UPDATE public.auth_profiles SET is_admin=%s,verified_consent=true,consent_accepted_at=now(),
            consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s""",
            (actor == operator, actor))
    db.execute("INSERT INTO public.operator_acl(owner_key) VALUES (%s)", (operator,))
    db.execute("INSERT INTO public.courses(owner_key,title) VALUES (%s,'Other')", (other,))
    db.execute("INSERT INTO workspace_release_registry VALUES (gen_random_uuid()::text,gen_random_uuid(),'lab','test')")
    snapshot = db.execute("""INSERT INTO metric_report_snapshots(workspace_id,release_id,window_from,
        window_until,cutoff,observed_from,eligibility_coverage_status,created_by)
        SELECT workspace_id,release_id,now(),now(),now(),now(),'unavailable',%s FROM workspace_release_registry
        RETURNING snapshot_id""", (operator,)).fetchone()[0]
    for actor in (student, other):
        db.execute("INSERT INTO metric_report_snapshot_accounts VALUES (%s,%s)", (snapshot, actor))
        db.execute("INSERT INTO smartcampus_private.report_accounts VALUES (%s,%s,1,2)", (snapshot, actor))

    app = FastAPI()
    app.middleware("http")(boundary)
    app.include_router(workspace.pg_router, prefix="/api/v2")

    async def verified():
        verified_claims.set(identities[actor])
        return actor

    app.dependency_overrides[workspace.require_actor] = verified
    client = TestClient(app)

    def remove(key=None, **body):
        return client.request("DELETE", "/api/v2/account", json=body, headers={"Idempotency-Key": str(key or uuid4())})

    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("SMARTCAMPUS_ACCOUNT_CLEANUP", raising=False)
    actor = student
    assert remove(confirm=True).status_code == 503
    monkeypatch.setenv("SMARTCAMPUS_ACCOUNT_CLEANUP", "1")
    assert remove(confirm=True).status_code == 503  # No separately installed worker guard.
    guard = Path(__file__).resolve().parents[2] / "database/supabase/operations/account_eligibility.sql"
    db.execute(guard.read_text())
    assert remove(confirm=True).status_code == 503  # Legacy eligibility alone is not enough.
    db.execute("SET smartcampus.account_lifecycle_install='account-lifecycle-held-v1'")
    db.execute(guard.with_name("account_lifecycle_held.sql").read_text())
    assert remove(confirm=True).status_code == 503  # Installed but deliberately held.
    db.execute("UPDATE smartcampus_private.account_lifecycle_gate SET enabled=true")
    # Unsupported partial/immutable Preview catalog shapes must fail closed;
    # these temporary fixture DDL probes never change provider/QA records.
    with db.transaction(force_rollback=True):
        db.execute("CREATE TABLE smartcampus_private.ordinary_groq_payload_permits(actor uuid not null)")
        db.execute("SET LOCAL ROLE smartcampus_workspace_api")
        assert db.execute("SELECT smartcampus_private.account_lifecycle_mounted()").fetchone()==(False,)
        db.execute("RESET ROLE")
        db.execute("""ALTER TABLE smartcampus_private.ordinary_groq_payload_permits ADD FOREIGN KEY(actor)
                       REFERENCES auth_profiles(owner_key) ON DELETE CASCADE""")
        db.execute("SET LOCAL ROLE smartcampus_workspace_api")
        assert db.execute("SELECT smartcampus_private.account_lifecycle_mounted()").fetchone()==(True,)
    with db.transaction(force_rollback=True):
        db.execute("CREATE TABLE smartcampus_private.groq_preview_dispatch(actor uuid not null)")
        db.execute("SET LOCAL ROLE smartcampus_workspace_api")
        assert db.execute("SELECT smartcampus_private.account_lifecycle_mounted()").fetchone()==(False,)
    for role in ("anon","authenticated","smartcampus_workspace_api"):
        assert db.execute("""SELECT has_function_privilege(%s,'public.verify_account_cleanup_scope(uuid,uuid)','EXECUTE'),
              has_function_privilege(%s,'public.verify_account_cleanup_ready(uuid,uuid)','EXECUTE')""",(role,role)).fetchone()==(False,False)
    from psycopg import Error as PgError
    with pytest.raises(PgError) as denied:
        with db.transaction():
            db.execute("SET LOCAL ROLE smartcampus_workspace_api")
            db.execute("SELECT set_config('request.jwt.claims',%s,true),set_config('request.jwt.claim.sub',%s,true)",
                       (json.dumps(identities[student]),student))
            db.execute("SELECT * FROM public.request_cleanup('account',%s,%s)",(other,uuid4()))
    assert denied.value.sqlstate=="42501"
    db.execute("""INSERT INTO smartcampus_private.launch_participants(owner_key,role,active,google_email,issuer)
        SELECT owner_key,'student',true,google_email,issuer FROM smartcampus_private.workspace_owner""")
    for actor in (singleton, operator):
        assert remove(confirm=True).status_code == 403
    actor = student
    for value in (False, 1, "true"):
        assert remove(confirm=value).status_code == 422
    assert remove(confirm=True, owner_key=other).status_code == 422

    db.execute("UPDATE auth_profiles SET consent_version='stale' WHERE owner_key=%s", (student,))
    # No renewed consent is required merely to request deletion; the fresh
    # server-owned session timestamp is independently mandatory.
    db.execute("UPDATE auth.sessions SET created_at=now()-interval '6 minutes' WHERE user_id=%s",(student,))
    reply=remove(confirm=True)
    assert reply.status_code==403 and reply.json()["detail"]=="reauthentication_required",reply.text
    db.execute("UPDATE auth.sessions SET created_at=now() WHERE user_id=%s",(student,))
    db.execute("""UPDATE auth_profiles SET consent_version=(SELECT current_version FROM consent_policy)
                  WHERE owner_key=%s""", (student,))
    db.execute("UPDATE auth.sessions SET not_after=now() WHERE user_id=%s", (student,))
    assert remove(confirm=True).status_code == 403
    db.execute("UPDATE auth.sessions SET not_after=NULL WHERE user_id=%s", (student,))
    course = db.execute("INSERT INTO courses(owner_key,title) VALUES (%s,'Mine') RETURNING id", (student,)).fetchone()[0]
    with db.transaction():
        db.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps(identities[student]),))
        doc = db.execute("SELECT create_owned_document(%s,'A')", (course,)).fetchone()[0]
        intent = db.execute("""SELECT intent_id FROM create_document_upload_intent(
            %s,%s,%s,'a.pdf','application/pdf',100)""", (course, doc, uuid4())).fetchone()[0]
    assert remove(confirm=True).status_code == 503
    db.execute("INSERT INTO smartcampus_private.text_uploads VALUES (%s)", (intent,))
    db.execute("INSERT INTO smartcampus_private.upload_parts VALUES (%s,0,'abc')", (intent,))
    assert remove(confirm=True).status_code==409  # Active upload reservation.
    # Close the synthetic upload window without dropping its counted receipt.
    db.execute("""UPDATE upload_intents SET status='expired',created_at=now()-interval '3 days',
                expires_at=now()-interval '3 days' WHERE id=%s""",(intent,))
    db.execute("""UPDATE upload_admission_receipts SET admitted_at=now()-interval '3 days',
                  almaty_day=(now() at time zone 'Asia/Almaty')::date-3 WHERE intent_id=%s""",(intent,))

    # Prior nonterminal cleanup may still contain owner/raw Storage paths.
    prior=db.execute("""INSERT INTO cleanup_jobs(owner_key,operation_id,target_type,target_id)
                       VALUES (%s,%s,'document',%s) RETURNING id""",(student,uuid4(),doc)).fetchone()[0]
    assert remove(confirm=True).status_code==409
    db.execute("UPDATE cleanup_jobs SET state='completed',completed_at=now() WHERE id=%s",(prior,))
    orphan=db.execute("""INSERT INTO storage.objects(bucket_id,name,owner_id)
        VALUES ('smartcampus-documents',%s,%s) RETURNING id""",(student+'/orphan.pdf',student)).fetchone()[0]
    assert remove(confirm=True).status_code==503
    db.execute("DELETE FROM storage.objects WHERE id=%s",(orphan,))
    bucket,object_key=db.execute("select bucket_id,object_key from upload_intents where id=%s",(intent,)).fetchone()
    # A synthetic object exactly registered to this owner, unlike the orphan.
    db.execute("INSERT INTO storage.objects(bucket_id,name,owner_id) VALUES (%s,%s,%s)",(bucket,object_key,student))

    # An old unknown charge still blocks deletion. Only a known settled,
    # expired personal window may proceed; aggregate token rows survive.
    spend=uuid4()
    db.execute("""INSERT INTO ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
       reserved_tokens,state,created_at,send_started_at,settled_at) VALUES (%s,'registered',%s,
       (now() at time zone 'Asia/Almaty')::date-3,100,'uncertain',now()-interval '3 days',
       now()-interval '3 days',now()-interval '3 days')""",(spend,student))
    assert remove(confirm=True).status_code==409
    db.execute("UPDATE ai_usage_ledger SET state='settled',charged_tokens=80 WHERE operation_id=%s",(spend,))
    db.execute("""INSERT INTO smartcampus_private.assistant_usage_daily(provider,quota_scope,resource,
                   window_start,window_end,reserved_units,actual_units)
                  VALUES ('cloudflare','synthetic','neurons',now()-interval '3 days',
                          now()-interval '2 days',1396,92)""")
    held_key=uuid4()
    with db.transaction():
        db.execute("""INSERT INTO smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
            VALUES (%s,%s,repeat('a',64),'{}'::jsonb)""",(student,held_key))
        held=db.execute("""INSERT INTO smartcampus_private.assistant_operations(owner_key,operation_key,state,
              request_fingerprint,source_fingerprint,notice_version,consent_epoch)
            VALUES (%s,%s,'pending',repeat('a',64),repeat('b',64),'test',now()) RETURNING id""",
            (student,held_key)).fetchone()[0]
    assert remove(confirm=True).status_code==409
    db.execute("UPDATE smartcampus_private.assistant_operations SET state='cancelled' WHERE id=%s",(held,))
    assert remove(key=held_key,confirm=True).status_code==409  # Another mutation's key.
    assert db.execute("select account_status from auth_profiles where owner_key=%s",(student,)).fetchone()==('active',)
    assert db.execute("select count(*) from cleanup_jobs where target_type='account' and owner_key=%s",(student,)).fetchone()==(0,)
    # The final own deletion does not require renewed processing consent.
    db.execute("""UPDATE auth_profiles SET verified_consent=false,consent_version=null,
               consent_accepted_at=null WHERE owner_key=%s""",(student,))
    db.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)",(uuid4(),student))
    key=uuid4()
    barrier=Barrier(2)
    def simultaneous():
        barrier.wait(timeout=8)
        return remove(key=key,confirm=True)
    with ThreadPoolExecutor(max_workers=2) as workers:
        replies=[f.result(timeout=15) for f in [workers.submit(simultaneous) for _ in range(2)]]
    assert sorted(r.status_code for r in replies) in ([202,403],[202,409]),[r.text for r in replies]
    reply=next(r for r in replies if r.status_code==202)
    assert reply.status_code == 202 and reply.headers["Cache-Control"] == "no-store", reply.text
    assert reply.json()["data"]["status"] == "pending"
    job = UUID(reply.json()["data"]["receipt_id"])
    assert remove(confirm=True).status_code == 403
    assert remove(key=key,confirm=True).status_code==403  # Revoked credential is not a receipt capability.
    assert db.execute("select count(*) from cleanup_jobs where target_type='account' and owner_key=%s",(student,)).fetchone()==(1,)
    assert db.execute("select account_status,verified_consent from auth_profiles where owner_key=%s",(student,)).fetchone()==('deleting',False)
    assert db.execute("select count(*) from auth.sessions where user_id=%s",(student,)).fetchone()==(0,)
    assert db.execute("select count(*) from auth.sessions where user_id=%s",(other,)).fetchone()==(1,)
    assert db.execute("select subject_key,charged_tokens,state from ai_usage_ledger where operation_id=%s",(spend,)).fetchone()==(None,80,'settled')
    # Owner-linked report rows scrubbed by native request, before any Auth hop.
    assert db.execute("select count(*) from smartcampus_private.report_accounts where account_id=%s",(student,)).fetchone()==(0,)
    assert db.execute("select count(*) from metric_report_snapshot_accounts where owner_key=%s",(student,)).fetchone()==(0,)
    assert db.execute("select count(*) from metric_report_snapshots where snapshot_id=%s",(snapshot,)).fetchone()==(1,)

    db.execute("SET smartcampus.account_worker_install='account-worker-held-v1'")
    db.execute(guard.with_name("account_worker_held.sql").read_text())
    for role in ("anon", "authenticated", "smartcampus_workspace_api"):
        assert db.execute("""SELECT has_function_privilege(%s,'public.next_account_cleanup()','execute'),
            has_function_privilege(%s,'public.account_cleanup_step(uuid,uuid,uuid,text)','execute')""",
            (role,role)).fetchone()==(False,False)

    def next_account():
        with db.transaction():
            db.execute("SET LOCAL ROLE service_role")
            return db.execute("SELECT public.next_account_cleanup()").fetchone()[0]
    assert next_account()==job

    class LabWorker:
        fail_auth=True
        lose_auth_ack=False
        auth_calls=0
        storage_calls=0
        def rpc(self, name, params):
            from psycopg.rows import dict_row
            assert name in {"claim_cleanup", "verify_cleanup_storage", "verify_account_cleanup_scope", "verify_account_cleanup_ready", "complete_cleanup", "fail_cleanup"}
            with db.transaction(), db.cursor(row_factory=dict_row) as cur:
                cur.execute("SET LOCAL ROLE service_role")
                cur.execute(f"SELECT * FROM public.{name}(" + ",".join(["%s"]*len(params)) + ")", tuple(params.values()))
                row = cur.fetchone()
                if name=="claim_cleanup" and row["state"]=="claimed" and row["job_id"]==job:
                    def step(owner, path):
                        return cur.execute("SELECT public.account_cleanup_step(%s,%s,%s,%s) AS action",
                              (job,row["lease_token"],owner,path)).fetchone()["action"]
                    assert step(other,object_key)=="hold"
                    assert step(student,"unregistered")=="hold"
                    if not self.storage_calls:
                        assert step(student,None)=="hold"
                        assert step(student,object_key)=="storage"
                    else:
                        assert step(student,object_key)=="absent"
                        assert step(student,None)==("auth" if self.auth_calls==1 else "absent")
            data = [dict(row, owner_key=str(row["owner_key"]))] if name == "claim_cleanup" else row[name]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))

        def delete_object(self, bucket_id, key):
            assert (bucket_id,key)==(bucket,object_key)
            self.storage_calls+=1
            assert db.execute("DELETE FROM storage.objects WHERE bucket_id=%s AND name=%s AND owner_id=%s",
                              (bucket_id,key,student)).rowcount==1

        def delete_user(self, owner_key):
            assert owner_key == UUID(student)
            self.auth_calls+=1
            if self.fail_auth:
                raise RuntimeError("synthetic Auth dependency outage")
            with db.transaction():
                assert not db.execute("SELECT 1 FROM smartcampus_private.workspace_owner WHERE owner_key=%s", (owner_key,)).fetchone()
                assert not db.execute("SELECT 1 FROM auth.sessions WHERE user_id=%s",(owner_key,)).fetchone()
                # Synthetic Auth adapter touches only Auth, never app reports/data.
                db.execute("DELETE FROM auth.identities WHERE user_id=%s", (owner_key,))
                db.execute("DELETE FROM auth.sessions WHERE user_id=%s", (owner_key,))
                db.execute("DELETE FROM auth.users WHERE id=%s", (owner_key,))
            if self.lose_auth_ack:
                raise RuntimeError("synthetic lost Auth commit response")

    worker = LabWorker()
    repo = CleanupRepository(worker, worker, worker, worker)
    from backend.app.data.cleanup import CleanupDependencyError
    with pytest.raises(CleanupDependencyError):
        repo.process(job)
    assert db.execute("select state from cleanup_jobs where id=%s",(job,)).fetchone()==('failed',)
    assert db.execute("select count(*) from auth.users where id=%s",(student,)).fetchone()==(1,)
    assert next_account() is None  # retry cool-down
    worker.fail_auth=False
    worker.lose_auth_ack=True
    with pytest.raises(CleanupDependencyError):
        repo.process(job)
    assert db.execute("select state from cleanup_jobs where id=%s",(job,)).fetchone()==('failed',)
    assert db.execute("select count(*) from auth.users where id=%s",(student,)).fetchone()==(0,)
    worker.lose_auth_ack=False
    assert repo.process(job) == repo.process(job) == "completed"
    assert worker.auth_calls==3
    assert worker.storage_calls==1  # Successful Storage removal isn't repeated after the Auth outage.
    assert db.execute("select count(*) from storage.objects where bucket_id=%s and name=%s",(bucket,object_key)).fetchone()==(0,)
    for table, key in [("auth.users","id"), ("auth_profiles","owner_key"), ("courses","owner_key"),
                       ("smartcampus_private.launch_participants","owner_key"),
                       ("smartcampus_private.report_accounts","account_id"),
                       ("metric_report_snapshot_accounts","owner_key")]:
        assert db.execute(f"SELECT {key}::text FROM {table} WHERE {key} IN (%s,%s)", (student, other)).fetchall() == [(other,)]
    for table in ("upload_parts", "text_uploads"):
        assert not db.execute(f"SELECT 1 FROM smartcampus_private.{table} WHERE intent_id=%s", (intent,)).fetchone()
    assert db.execute("SELECT owner_key,target_id,operation_id FROM cleanup_jobs WHERE id=%s", (job,)).fetchone() == (None,None,None)
    assert db.execute("SELECT owner_key,target_id,operation_id FROM cleanup_jobs WHERE id=%s", (prior,)).fetchone() == (None,None,None)
    assert db.execute("select subject_key,charged_tokens,state from ai_usage_ledger where operation_id=%s",(spend,)).fetchone()==(None,80,'settled')
    assert db.execute("""SELECT reserved_units,actual_units FROM smartcampus_private.assistant_usage_daily
                         WHERE provider='cloudflare' AND quota_scope='synthetic'""").fetchone()==(1396,92)

    # A recent known, settled personal use is not a reason to force the
    # student to wait to request deletion. Revoke/tombstone immediately,
    # retain identity through the conservative 48h cutoff and keep gross.
    actor=deferred
    recent_use=uuid4()
    admitted=db.execute("""INSERT INTO ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
       reserved_tokens,charged_tokens,state,send_started_at,settled_at)
       VALUES (%s,'registered',%s,(now() at time zone 'Asia/Almaty')::date,100,70,'settled',now(),now())
       RETURNING settled_at""",(recent_use,deferred)).fetchone()[0]
    reply=remove(confirm=True)
    assert reply.status_code==202,reply.text
    delayed_job=UUID(reply.json()["data"]["receipt_id"])
    cutoff=db.execute("select not_before from smartcampus_private.account_lifecycle_jobs where job_id=%s",(delayed_job,)).fetchone()[0]
    from datetime import timedelta
    assert next_account() is None
    assert cutoff>=admitted+timedelta(hours=48)
    assert db.execute("select count(*) from auth.users where id=%s",(deferred,)).fetchone()==(1,)
    assert db.execute("select account_status from auth_profiles where owner_key=%s",(deferred,)).fetchone()==('deleting',)
    assert db.execute("select count(*) from auth.sessions where user_id=%s",(deferred,)).fetchone()==(0,)
    # Simulate fresh OAuth session for the existing (not yet erased) identity.
    resumed=uuid4()
    db.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)",(resumed,deferred))
    identities[deferred]["session_id"]=str(resumed)
    assert remove(confirm=True).status_code==403
    with pytest.raises(CleanupDependencyError,match="account_cleanup_not_ready"):
        repo.process(delayed_job)
    assert worker.auth_calls==3
    assert db.execute("select state from cleanup_jobs where id=%s",(delayed_job,)).fetchone()==('failed',)
    assert db.execute("select count(*) from auth.users where id=%s",(deferred,)).fetchone()==(1,)
    assert db.execute("select count(*) from auth.sessions where user_id=%s",(deferred,)).fetchone()==(0,)
    assert db.execute("select subject_key,charged_tokens,state from ai_usage_ledger where operation_id=%s",(recent_use,)).fetchone()==(None,70,'settled')


def test_profile_owner_and_validation(lab):
    from backend.app.routes.v2.application import validation_error, RequestValidationError
    from backend.app.data.workspace_pg import session_info, transaction

    db, actor, _ = lab
    other = str(uuid4())
    db.execute("INSERT INTO auth.users(id,email,email_confirmed_at) VALUES (%s,'b@example.test',now())", (other,))
    for role in ("anon", "authenticated", "service_role"):
        assert db.execute("""SELECT has_function_privilege(%s,
                            'smartcampus_private.profile_names(uuid[],uuid)','EXECUTE'),
                            has_column_privilege(%s,'auth_profiles','name_override','UPDATE')""",
                          (role, role)).fetchone() == (False, False)
    assert session_info(actor)["name_source"] == "default"
    db.execute("""UPDATE auth.identities SET identity_data=identity_data ||
                  '{"full_name":"Google Name"}' WHERE user_id=%s""", (actor,))
    assert session_info(actor)["display_name"] == "Google Name"
    app = FastAPI()
    app.middleware("http")(boundary)
    app.exception_handler(RequestValidationError)(validation_error)
    app.include_router(workspace.pg_router)
    app.dependency_overrides[workspace.require_actor] = lambda: actor
    client = TestClient(app)

    def patch(body, suffix=""):
        return client.patch("/profile" + suffix, json=body, headers={"Idempotency-Key": str(uuid4())})

    for value in ("", "  ", "Ө"*81, "a\nb", "b\r", "\ta", "\0", "b\x7f", "\x85", "a\u2028b", "a\u202eb", 1, False):
        assert patch({"display_name": value}).status_code == 422
    assert patch({}).status_code == 422
    for field in ("email", "user_id", "role", "owner_key", "verified_consent"):
        assert patch({field: other, "display_name": "Forbidden"}).status_code == 422
    assert patch({"display_name": "Forbidden"}, "?user_id=" + other).status_code == 422
    with transaction(actor) as api:
        assert not api.execute("SELECT has_table_privilege(current_user,'auth.users','SELECT') AS ok").fetchone()["ok"]
        assert not api.execute("SELECT * FROM smartcampus_private.profile_names(%s::uuid[],null)", ([other],)).fetchall()
        assert api.execute("UPDATE auth_profiles SET name_override='Forbidden' WHERE owner_key=%s", (other,)).rowcount == 0
    assert db.execute("SELECT name_override FROM auth_profiles WHERE owner_key=%s", (other,)).fetchone() == (None,)
    for value in ("Ө", "Қ"*80, "Әлия-Нұр О'Коннор"):
        reply = patch({"display_name": "  " + value + "  "})
        assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
        assert reply.json()["data"] == {"display_name": value, "name_source": "manual"}
    db.execute("""UPDATE auth.identities SET identity_data=identity_data ||
                  '{"full_name":"Updated"}' WHERE user_id=%s""", (actor,))
    assert session_info(actor)["display_name"] == value
    assert patch({"display_name": None}).json()["data"] == {"display_name": "Updated", "name_source": "google"}
    assert db.execute("""SELECT count(*) FROM smartcampus_private.workspace_requests
                         WHERE result::text LIKE '%Әлия%'""").fetchone() == (0,)
    db.execute("DELETE FROM auth.sessions WHERE user_id=%s", (actor,))
    assert patch({"display_name": "Forbidden"}).status_code == 403
