"""Isolated HTTP mock + real disposable native SQL, never hosted transport."""
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from backend.app.data.account_cleanup_worker import (
    BUCKET, MOCK_CREDENTIAL, ORIGIN, PROJECT_REF, HeldAccountWorker, WorkerWitness,
    _MockHTTPS,
)
from backend.app.data.cleanup import CleanupDependencyError
from backend.tests.test_account_control import account_lab  # noqa: F401
from backend.app.routes.session import verified_claims

RELEASE = "1" * 40
WORKER = "2" * 64
APPROVAL = "3" * 64
WITNESS = WorkerWitness(PROJECT_REF, RELEASE, WORKER, APPROVAL)
ROOT = Path(__file__).resolve().parents[2]
OPERATIONS = ROOT / "database/supabase/operations"


def assert_wire_request(request):
    assert str(request.url).startswith(ORIGIN + "/")
    assert request.url.host == PROJECT_REF + ".supabase.co"
    assert request.url.scheme == "https" and not request.url.query
    assert request.headers["apikey"] == MOCK_CREDENTIAL
    assert request.headers["authorization"] == "Bearer " + MOCK_CREDENTIAL
    assert "cookie" not in request.headers
    assert request.method in ("POST", "DELETE")
    return json.loads(request.content)


def test_disabled_and_no_real_transport_or_wrong_project():
    def no_http(_):
        pytest.fail("should not dispatch")
    mock = httpx.MockTransport(no_http)
    assert HeldAccountWorker(WITNESS, transport=mock).run_once() == "disabled"
    wrong = WorkerWitness("another-project", RELEASE, WORKER, APPROVAL)
    assert HeldAccountWorker(wrong, transport=mock, enabled=True).run_once() == "held"
    with httpx.HTTPTransport() as real:
        with pytest.raises(CleanupDependencyError, match="account_worker_held"):
            HeldAccountWorker(WITNESS, transport=real, enabled=True)
    with pytest.raises(CleanupDependencyError):
        _MockHTTPS(mock)._request("DELETE", "/auth/v1/admin/users/../../foreign", {"should_soft_delete": False}, rpc=False)
    with pytest.raises(CleanupDependencyError):
        _MockHTTPS(mock).rpc("unreviewed_rpc", {})


@pytest.mark.parametrize("bad", ["course", "document", "owner", "lease", "object", "bucket", "not_claimed"])
def test_forged_claim_never_dispatches_delete(bad):
    owner, job = uuid4(), uuid4()
    path = f"{owner}/{uuid4()}/{uuid4()}/{uuid4()}.pdf"
    calls = []

    def gateway(request):
        body = assert_wire_request(request)
        calls.append(request.url.path)
        assert request.method == "POST"
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "account_cleanup_worker_next":
            assert body == WITNESS.parameters()
            return httpx.Response(200, json={"status": "selected", "job_id": str(job)})
        if name == "account_cleanup_worker_probe":
            assert body["p_stage"] == "claim" and body["p_job_id"] == str(job)
            return httpx.Response(200, json={"status": "ready", "owner": str(owner)})
        if name == "claim_cleanup":
            assert body["p_job_id"] == str(job)
            receipt = dict(job_id=str(job), owner_key=str(owner), target_type="account", target_id=str(owner),
                           state="claimed", objects=[dict(bucket_id=BUCKET, object_key=path)],
                           lease_token=body["p_lease_token"], lease_expires_at=datetime.now(timezone.utc).isoformat())
            if bad in ("course", "document"):
                receipt["target_type"] = bad
            elif bad == "owner":
                receipt["owner_key"] = str(uuid4())
            elif bad == "lease":
                receipt["lease_token"] = str(uuid4())
            elif bad == "object":
                receipt["objects"][0]["object_key"] = f"{uuid4()}/{uuid4()}/{uuid4()}/{uuid4()}.pdf"
            elif bad == "bucket":
                receipt["objects"][0]["bucket_id"] = "other-bucket"
            else:
                receipt["state"] = "completed"
            return httpx.Response(200, json=[receipt])
        pytest.fail("unsupported call after invalid receipt")

    assert HeldAccountWorker(WITNESS, transport=httpx.MockTransport(gateway), enabled=True).run_once() == "held"
    assert len(calls) == 3


@pytest.mark.parametrize("status", [302, 307, 404, 429, 500])
def test_delete_nonpositive_http_is_not_absence_or_redirect(status, caplog):
    caplog.set_level("INFO")
    calls = []
    owner = uuid4()
    path = f"{owner}/{uuid4()}/{uuid4()}/{uuid4()}.pdf"

    def gateway(request):
        assert_wire_request(request)
        calls.append(request.url.path)
        return httpx.Response(status, headers={"Location": "https://untrusted.example/"}, json={"error": "synthetic"})

    wire = _MockHTTPS(httpx.MockTransport(gateway))
    with pytest.raises(CleanupDependencyError, match="account_worker_held"):
        wire.storage_delete(path)
    with pytest.raises(CleanupDependencyError, match="account_worker_held"):
        wire.auth_delete(owner)
    assert calls == [f"/storage/v1/object/{BUCKET}", f"/auth/v1/admin/users/{owner}"]
    assert str(owner) not in caplog.text and path not in caplog.text and MOCK_CREDENTIAL not in caplog.text


@pytest.fixture
def worker_lab(account_lab):
    """#140 real native code on a fresh local DB; synthetic issuer witness only."""
    db, _owner, _ = account_lab
    assert db.info.host.startswith("/tmp/") or db.info.host == "127.0.0.1"
    db.execute("ALTER TABLE auth.sessions ADD COLUMN created_at timestamptz NOT NULL DEFAULT clock_timestamp()")
    db.execute((OPERATIONS / "account_eligibility.sql").read_text())
    db.execute("SET smartcampus.account_lifecycle_install='account-lifecycle-held-v1'")
    db.execute((OPERATIONS / "account_lifecycle_held.sql").read_text())
    # Worker verifies this exact production-admission issuer shape. The lab
    # already has a seeded synthetic identity, so the strictly fresh-only
    # production installer itself is NOT applied here. No real project read.
    db.execute("""CREATE TABLE smartcampus_private.production_admission(
        singleton boolean primary key default true check(singleton), issuer text not null,
        mode text not null default 'closed')""")
    db.execute("INSERT INTO smartcampus_private.production_admission(issuer) VALUES (%s)", (ORIGIN + "/auth/v1",))
    db.execute("SET smartcampus.account_cleanup_worker_install='account-cleanup-worker-held-v1'")
    db.execute(f"SET smartcampus.account_cleanup_worker_project_ref='{PROJECT_REF}'")
    db.execute((OPERATIONS / "account_cleanup_worker_held.sql").read_text())
    # No initial gate row and no opened app admission on install.
    assert db.execute("SELECT count(*) FROM smartcampus_private.account_cleanup_worker_authority").fetchone() == (0,)
    assert db.execute("SELECT enabled FROM smartcampus_private.account_lifecycle_gate").fetchone() == (False,)
    return db


def native_rpc(db, name, params, role="service_role"):
    from psycopg.rows import dict_row
    assert name in {"account_cleanup_worker_next", "account_cleanup_worker_probe", "claim_cleanup",
                    "verify_account_cleanup_scope", "verify_cleanup_storage", "verify_account_cleanup_ready",
                    "complete_cleanup", "fail_cleanup"}
    assert role in ("service_role", "authenticated", "anon", "smartcampus_workspace_api")
    with db.transaction(), db.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SET LOCAL ROLE {role}")
        cur.execute(f"SELECT * FROM public.{name}(" + ",".join(["%s"] * len(params)) + ")", tuple(params.values()))
        row = cur.fetchone()
        if name == "claim_cleanup":
            return json.loads(json.dumps(row, default=str)) if row is None else [json.loads(json.dumps(row, default=str))]
        return row[name]


def enroll(db):
    # Only synthetic fixture values; explicit owner approval row, never the
    # app admission gate. Worker can drain accepted jobs with new requests off.
    db.execute("""INSERT INTO smartcampus_private.account_cleanup_worker_authority
        (project_ref,release_sha,worker_pin,approval_pin,enabled,approved_at,valid_until)
        VALUES (%s,%s,%s,%s,true,now(),now()+interval '1 hour')""", (PROJECT_REF, RELEASE, WORKER, APPROVAL))


def seed_actor(db):
    owner, sid = str(uuid4()), str(uuid4())
    email = f"{owner}@example.test"
    db.execute("INSERT INTO auth.users(id,email,email_confirmed_at) VALUES (%s,%s,now())", (owner, email))
    db.execute("INSERT INTO auth.identities VALUES (%s,'google',jsonb_build_object('email',%s::text,'email_verified',true,'sub',%s::text))", (owner,email,owner))
    db.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)", (sid, owner))
    claims = dict(verified_claims.get(), sub=owner, session_id=sid)
    db.execute("""INSERT INTO smartcampus_private.launch_participants(owner_key,role,active,google_email,issuer)
                  VALUES (%s,'student',true,%s,%s)""", (owner, email, claims["iss"]))
    db.execute("""UPDATE public.auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                  consent_version=(SELECT current_version FROM public.consent_policy) WHERE owner_key=%s""", (owner,))
    return owner, claims


def seed_job(db, *, object_count=0, known_spend=False):
    """Admit one actual #140 marked account job (synthetic, no hosted user)."""
    owner, claims = seed_actor(db)
    objects = []
    course = db.execute("INSERT INTO courses(owner_key,title) VALUES (%s,'Synthetic') RETURNING id", (owner,)).fetchone()[0]
    for idx in range(object_count):
        with db.transaction():
            db.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps(claims),))
            doc = db.execute("SELECT create_owned_document(%s,%s)", (course, f"Synthetic {idx}")).fetchone()[0]
            intent = db.execute("SELECT intent_id FROM create_document_upload_intent(%s,%s,%s,'a.pdf','application/pdf',100)",
                                (course, doc, uuid4())).fetchone()[0]
        db.execute("INSERT INTO smartcampus_private.text_uploads VALUES (%s)", (intent,))
        db.execute("""UPDATE upload_intents SET status='expired',created_at=now()-interval '3 days',
                 expires_at=now()-interval '3 days' WHERE id=%s""", (intent,))
        db.execute("""UPDATE upload_admission_receipts SET admitted_at=now()-interval '3 days',
                     almaty_day=(now() at time zone 'Asia/Almaty')::date-3 WHERE intent_id=%s""", (intent,))
        bucket,key = db.execute("SELECT bucket_id,object_key FROM upload_intents WHERE id=%s", (intent,)).fetchone()
        db.execute("INSERT INTO storage.objects(bucket_id,name,owner_id) VALUES (%s,%s,%s)", (bucket,key,owner))
        objects.append(key)
    if known_spend:
        db.execute("""INSERT INTO ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
             reserved_tokens,charged_tokens,state,created_at,send_started_at,settled_at)
             VALUES (%s,'registered',%s,(now() at time zone 'Asia/Almaty')::date-3,
                100,80,'settled',now()-interval '3 days',now()-interval '3 days',now()-interval '3 days')""", (uuid4(),owner))
    # Explicitly accept a real local native #140 job, then close new intake.
    db.execute("UPDATE smartcampus_private.account_lifecycle_gate SET enabled=true")
    with db.transaction():
        db.execute("SET LOCAL ROLE smartcampus_workspace_api")
        db.execute("SELECT set_config('request.jwt.claims',%s,true),set_config('request.jwt.claim.sub',%s,true)",
                   (json.dumps(claims), owner))
        job = db.execute("SELECT job_id FROM public.request_cleanup('account',%s,%s)", (owner, uuid4())).fetchone()[0]
    db.execute("UPDATE smartcampus_private.account_lifecycle_gate SET enabled=false")
    return owner, str(job), sorted(objects)


def next_job(db, witness=WITNESS, role="service_role"):
    return native_rpc(db, "account_cleanup_worker_next", witness.parameters(), role=role)


def probe(db, job, stage, lease=None, key=None, token=None):
    return native_rpc(db, "account_cleanup_worker_probe", {**WITNESS.parameters(), "p_job_id": job,
        "p_stage": stage, "p_lease_token": lease, "p_bucket": BUCKET if stage == "storage" else None,
        "p_object_key": key, "p_attempt_token": token})


def test_native_project_gate_roles_legacy_nonaccount_cutoff_lease(worker_lab):
    from psycopg import Error as PgError
    db = worker_lab
    owner, job, _ = seed_job(db)
    assert next_job(db) == {"status": "held"}
    enroll(db)
    assert native_rpc(db,"account_cleanup_worker_next",{**WITNESS.parameters(),"p_project_ref":"foreign"})=={"status":"held"}
    for role in ("anon", "authenticated", "smartcampus_workspace_api"):
        with pytest.raises(PgError) as exc:
            next_job(db, role=role)
        assert exc.value.sqlstate == "42501"
    for changed in (WorkerWitness(PROJECT_REF, "a" * 40, WORKER, APPROVAL),
                    WorkerWitness(PROJECT_REF, RELEASE, "a" * 64, APPROVAL),
                    WorkerWitness(PROJECT_REF, RELEASE, WORKER, "a" * 64)):
        assert next_job(db, changed) == {"status": "held"}
    with db.transaction(force_rollback=True):
        db.execute("UPDATE smartcampus_private.production_admission SET issuer='https://wrong-project.supabase.co/auth/v1'")
        assert next_job(db) == {"status": "held"}
    with db.transaction(force_rollback=True):
        db.execute("CREATE TABLE smartcampus_private.preview_route_receipts(dummy boolean)")
        assert next_job(db) == {"status": "held"}
    with db.transaction(force_rollback=True):
        db.execute("UPDATE smartcampus_private.account_cleanup_worker_authority SET enabled=false")
        assert next_job(db) == {"status": "held"}
    with db.transaction(force_rollback=True):
        db.execute("UPDATE smartcampus_private.account_cleanup_worker_authority SET approved_at=now()-interval '2 hours', valid_until=now()-interval '1 hour'")
        assert next_job(db) == {"status": "held"}
    with db.transaction(force_rollback=True):
        # Body/owner/search-path preimages checked again at runtime.
        db.execute("ALTER FUNCTION public.verify_account_cleanup_ready(uuid,uuid) SET search_path=public")
        assert next_job(db) == {"status": "held"}
    other,_=seed_actor(db)
    legacy=str(db.execute("INSERT INTO cleanup_jobs(owner_key,operation_id,target_type,target_id) VALUES (%s,%s,'account',%s) RETURNING id", (other, uuid4(), other)).fetchone()[0])
    course=str(db.execute("INSERT INTO cleanup_jobs(owner_key,operation_id,target_type,target_id) VALUES (%s,%s,'course',%s) RETURNING id", (other, uuid4(), uuid4())).fetchone()[0])
    db.execute("INSERT INTO smartcampus_private.account_lifecycle_jobs VALUES (%s,now())", (course,))
    assert probe(db, legacy, "claim") == {"status": "held"}
    assert probe(db, course, "claim") == {"status": "held"}
    assert next_job(db) == {"status": "selected", "job_id": job}
    with db.transaction(force_rollback=True):
        db.execute("UPDATE smartcampus_private.account_lifecycle_jobs SET not_before=now()+interval '1 hour' WHERE job_id=%s", (job,))
        assert next_job(db) == {"status": "empty"}
        assert probe(db, job, "claim") == {"status": "held"}
    assert probe(db, job, "auth", str(uuid4()), token=str(uuid4())) == {"status": "held"}
    lease=str(uuid4())
    native_rpc(db, "claim_cleanup", {"p_job_id": job,"p_lease_token": lease,"p_lease_seconds":120})
    assert next_job(db) == {"status": "empty"}
    assert probe(db, job, "auth", str(uuid4()), token=str(uuid4())) == {"status": "held"}
    with db.transaction(force_rollback=True):
        db.execute("UPDATE cleanup_jobs SET lease_expires_at=now()+interval '1 second' WHERE id=%s", (job,))
        assert probe(db, job, "auth", lease, token=str(uuid4())) == {"status": "held"}
    assert db.execute("SELECT count(*) FROM smartcampus_private.account_cleanup_worker_attempts").fetchone() == (0,)
    assert db.execute("SELECT count(*) FROM auth.users WHERE id=%s", (owner,)).fetchone() == (1,)


class NativeGateway:
    """Mock HTTP protocol atop real #140 PostgreSQL; fake physical storage/Auth."""
    def __init__(self, db, owner, keys):
        self.db, self.owner, self.keys = db, owner, keys
        self.events = []
        self.storage_failure = None
        self.auth_failure = None

    def __call__(self, request):
        body = assert_wire_request(request)
        path = request.url.path
        if request.method == "POST":
            name=path.rsplit("/",1)[-1]
            try:
                data=native_rpc(self.db, name, body)
            except Exception:
                return httpx.Response(409, json={"error":"synthetic failure"})
            return httpx.Response(204) if name=="fail_cleanup" else httpx.Response(200,json=data)
        if path==f"/storage/v1/object/{BUCKET}":
            assert set(body)=={"prefixes"} and len(body["prefixes"])==1
            key=body["prefixes"][0]
            assert key in self.keys and key.startswith(self.owner+"/")
            self.events.append(("storage",key))
            mode=self.storage_failure
            self.storage_failure=None
            # ONLY disposable fake Storage side effect; real worker must use
            # Storage API, never SQL metadata removal.
            if mode!="before":
                assert self.db.execute("DELETE FROM storage.objects WHERE bucket_id=%s AND name=%s AND owner_id=%s",(BUCKET,key,self.owner)).rowcount==1
            if mode:
                raise httpx.ReadTimeout("synthetic lost Storage ACK")
        else:
            assert path==f"/auth/v1/admin/users/{self.owner}" and body=={"should_soft_delete": False}
            self.events.append(("auth",None))
            mode=self.auth_failure
            self.auth_failure=None
            assert not self.db.execute("SELECT 1 FROM storage.objects WHERE owner_id=%s",(self.owner,)).fetchone()
            assert not self.db.execute("SELECT 1 FROM auth.sessions WHERE user_id=%s",(self.owner,)).fetchone()
            if mode!="before":
                with self.db.transaction():
                    self.db.execute("DELETE FROM auth.identities WHERE user_id=%s",(self.owner,))
                    self.db.execute("DELETE FROM auth.users WHERE id=%s",(self.owner,))
            if mode:
                raise httpx.ReadTimeout("synthetic lost Auth ACK")
        return httpx.Response(200, json={"synthetic": True})


def run(gateway):
    return HeldAccountWorker(WITNESS, transport=httpx.MockTransport(gateway), enabled=True).run_once()


def test_native_storage_and_auth_after_lost_ack_skip_exact_absent_and_scrub(worker_lab):
    db=worker_lab
    other,_=seed_actor(db)
    db.execute("INSERT INTO smartcampus_private.assistant_usage_daily(provider,quota_scope,resource,window_start,window_end,reserved_units,actual_units) VALUES ('cloudflare','synthetic','neurons',now()-interval '3 days',now()-interval '2 days',1396,92)")
    owner,job,keys=seed_job(db,object_count=2,known_spend=True)
    enroll(db)
    gateway=NativeGateway(db,owner,keys)
    gateway.storage_failure="after"
    assert run(gateway)=="held"
    assert db.execute("SELECT count(*) FROM smartcampus_private.account_cleanup_worker_attempts WHERE job_id=%s",(job,)).fetchone()==(1,)
    assert db.execute("SELECT state FROM cleanup_jobs WHERE id=%s",(job,)).fetchone()==('failed',)
    gateway.auth_failure="after"
    assert run(gateway)=="held"
    assert [x[0] for x in gateway.events]==["storage","storage","auth"]
    assert len(set(x[1] for x in gateway.events[:2]))==2
    assert db.execute("SELECT count(*) FROM auth.users WHERE id=%s",(owner,)).fetchone()==(0,)
    assert db.execute("SELECT count(*) FROM smartcampus_private.account_cleanup_worker_attempts WHERE job_id=%s",(job,)).fetchone()==(3,)
    assert run(gateway)=="completed"
    assert run(gateway)=="empty"
    assert len(gateway.events)==3
    assert db.execute("SELECT state,owner_key,target_id,operation_id FROM cleanup_jobs WHERE id=%s",(job,)).fetchone()==('completed',None,None,None)
    assert db.execute("SELECT count(*) FROM smartcampus_private.account_cleanup_worker_attempts WHERE job_id=%s",(job,)).fetchone()==(0,)
    assert db.execute("SELECT count(*) FROM storage.objects WHERE owner_id=%s",(owner,)).fetchone()==(0,)
    assert db.execute("SELECT count(*) FROM auth.users WHERE id=%s",(other,)).fetchone()==(1,)
    assert db.execute("SELECT reserved_units,actual_units FROM smartcampus_private.assistant_usage_daily WHERE quota_scope='synthetic'").fetchone()==(1396,92)
    assert db.execute("SELECT subject_key,reserved_tokens,charged_tokens,state FROM ai_usage_ledger").fetchall()==[(None,100,80,'settled')]


@pytest.mark.parametrize("stage", ["storage", "auth"])
def test_native_unknown_present_never_repeats_automatic_delete(worker_lab,stage):
    db=worker_lab
    owner,job,keys=seed_job(db,object_count=int(stage=="storage"))
    enroll(db)
    gateway=NativeGateway(db,owner,keys)
    setattr(gateway,stage+"_failure","before")
    assert run(gateway)=="held"
    assert run(gateway)=="held"
    assert [x[0] for x in gateway.events]==[stage]
    assert db.execute("SELECT count(*) FROM smartcampus_private.account_cleanup_worker_attempts WHERE job_id=%s",(job,)).fetchone()==(1,)
    assert db.execute("SELECT count(*) FROM auth.users WHERE id=%s",(owner,)).fetchone()==(1,)
    assert db.execute("SELECT state FROM cleanup_jobs WHERE id=%s",(job,)).fetchone()==('failed',)


def test_native_two_claimers_one_lease_and_foreign_storage_denied(worker_lab):
    """Both candidates can see one due ID; only one native lease wins."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    import psycopg
    db=worker_lab
    owner,job,keys=seed_job(db,object_count=1)
    enroll(db)
    assert next_job(db)==next_job(db)=={"status":"selected","job_id":job}
    barrier=Barrier(2)
    leases=[str(uuid4()),str(uuid4())]
    assert db.info.host.startswith("/tmp/") or db.info.host=="127.0.0.1"
    # Only the existing ephemeral lab connection info (random synthetic auth).
    def contender(lease):
        with psycopg.connect(db.info.dsn,password=db.info.password,autocommit=True) as local:
            assert local.info.host==db.info.host
            assert probe(local,job,"claim")=={"status":"ready","owner":owner}
            barrier.wait(timeout=10)
            try:
                data=native_rpc(local,"claim_cleanup",{"p_job_id":job,"p_lease_token":lease,"p_lease_seconds":120})
            except psycopg.Error as exc:
                return exc.sqlstate,lease
            assert data[0]["lease_token"]==lease
            return "claimed",lease
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(contender,leases))
    assert sorted(x[0] for x in results)==["55P03","claimed"]
    winner=next(l for state,l in results if state=="claimed")
    loser=next(l for state,l in results if state=="55P03")
    token=lambda: str(uuid4())
    foreign=f"{uuid4()}/{uuid4()}/{uuid4()}/{uuid4()}.pdf"
    own_unregistered=f"{owner}/{uuid4()}/{uuid4()}/{uuid4()}.pdf"
    assert probe(db,job,"storage",loser,keys[0],token())=={"status":"held"}
    assert probe(db,job,"storage",winner,foreign,token())=={"status":"held"}
    assert probe(db,job,"storage",winner,own_unregistered,token())=={"status":"held"}
    assert probe(db,job,"auth",winner,token=token())=={"status":"held"}  # Storage remains.
    assert db.execute("SELECT count(*) FROM smartcampus_private.account_cleanup_worker_attempts WHERE job_id=%s",(job,)).fetchone()==(0,)
    assert db.execute("SELECT count(*) FROM storage.objects WHERE owner_id=%s",(owner,)).fetchone()==(1,)


def test_native_mark_ack_lost_no_wire_and_no_automatic_remark(worker_lab):
    db=worker_lab
    owner,job,keys=seed_job(db,object_count=1)
    enroll(db)
    class LoseMarkGateway(NativeGateway):
        lose=True
        def __call__(self,request):
            response=super().__call__(request)
            if (self.lose and request.url.path.endswith("/account_cleanup_worker_probe")
                    and json.loads(request.content)["p_stage"]=="storage"):
                assert response.json()["status"]=="marked"
                self.lose=False
                raise httpx.ReadTimeout("synthetic lost native-mark ACK")
            return response
    gateway=LoseMarkGateway(db,owner,keys)
    assert run(gateway)=="held"
    assert run(gateway)=="held"
    assert gateway.events==[]
    assert db.execute("SELECT count(*) FROM smartcampus_private.account_cleanup_worker_attempts WHERE job_id=%s",(job,)).fetchone()==(1,)
    assert db.execute("SELECT count(*) FROM storage.objects WHERE owner_id=%s",(owner,)).fetchone()==(1,)
    assert db.execute("SELECT count(*) FROM auth.users WHERE id=%s",(owner,)).fetchone()==(1,)
