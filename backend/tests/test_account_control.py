"""T13 on the disposable Unix-socket cluster only. Never connect to hosted Auth."""
import json
from types import SimpleNamespace
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.data.cleanup import CleanupRepository
from backend.app.routes.session import verified_claims
from backend.app.routes.v2 import workspace
from backend.app.routes.v2.application import boundary
from backend.tests.test_text_uploads import lab  # noqa: F401


def test_student_account_cleanup(lab, monkeypatch):
    db, singleton, _ = lab
    assert db.info.host.startswith("/tmp/")
    claims = verified_claims.get().copy()
    identities = {singleton: claims}
    student, other, operator = [str(uuid4()) for _ in range(3)]
    for actor in (student, other, operator):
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

    def remove(**body):
        return client.request("DELETE", "/api/v2/account", json=body, headers={"Idempotency-Key": str(uuid4())})

    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("SMARTCAMPUS_ACCOUNT_CLEANUP", raising=False)
    actor = student
    assert remove(confirm=True).status_code == 503
    monkeypatch.setenv("SMARTCAMPUS_ACCOUNT_CLEANUP", "1")
    assert remove(confirm=True).status_code == 403  # No separately installed worker guard.
    guard = Path(__file__).resolve().parents[2] / "database/supabase/operations/account_eligibility.sql"
    db.execute(guard.read_text())
    db.execute("""INSERT INTO smartcampus_private.launch_participants(owner_key,role,active,google_email,issuer)
        SELECT owner_key,'student',true,google_email,issuer FROM smartcampus_private.workspace_owner""")
    for actor in (singleton, operator):
        assert remove(confirm=True).status_code == 403
    actor = student
    for value in (False, 1, "true"):
        assert remove(confirm=value).status_code == 422
    assert remove(confirm=True, owner_key=other).status_code == 422

    db.execute("UPDATE auth_profiles SET consent_version='stale' WHERE owner_key=%s", (student,))
    assert remove(confirm=True).status_code == 403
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
    reply = remove(confirm=True)
    assert reply.status_code == 202 and reply.headers["Cache-Control"] == "no-store", reply.text
    assert reply.json()["data"]["status"] == "pending"
    job = UUID(reply.json()["data"]["receipt_id"])
    assert remove(confirm=True).status_code == 403

    class LabWorker:
        def rpc(self, name, params):
            from psycopg.rows import dict_row
            assert name in {"claim_cleanup", "verify_cleanup_storage", "complete_cleanup"}
            with db.transaction(), db.cursor(row_factory=dict_row) as cur:
                cur.execute("SET LOCAL ROLE service_role")
                cur.execute(f"SELECT * FROM public.{name}(" + ",".join(["%s"]*len(params)) + ")", tuple(params.values()))
                row = cur.fetchone()
            data = [dict(row, owner_key=str(row["owner_key"]))] if name == "claim_cleanup" else row[name]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))

        def delete_object(self, bucket_id, object_key):
            # Never remove originals. Verify text provenance before cascading parts.
            assert db.execute("""SELECT FROM upload_intents i JOIN smartcampus_private.text_uploads t
                ON t.intent_id=i.id WHERE i.owner_key=%s AND i.bucket_id=%s AND i.object_key=%s""",
                (student, bucket_id, object_key)).fetchone() is not None

        def delete_user(self, owner_key):
            assert owner_key == UUID(student)
            with db.transaction():
                assert not db.execute("SELECT 1 FROM smartcampus_private.workspace_owner WHERE owner_key=%s", (owner_key,)).fetchone()
                db.execute("DELETE FROM smartcampus_private.report_accounts WHERE account_id=%s", (owner_key,))
                db.execute("DELETE FROM metric_report_snapshot_accounts WHERE owner_key=%s", (owner_key,))
                db.execute("DELETE FROM auth.identities WHERE user_id=%s", (owner_key,))
                db.execute("DELETE FROM auth.sessions WHERE user_id=%s", (owner_key,))
                db.execute("DELETE FROM auth.users WHERE id=%s", (owner_key,))

    worker = LabWorker()
    repo = CleanupRepository(worker, worker, worker, worker)
    assert repo.process(job) == repo.process(job) == "completed"
    for table, key in [("auth.users","id"), ("auth_profiles","owner_key"), ("courses","owner_key"),
                       ("smartcampus_private.launch_participants","owner_key"),
                       ("smartcampus_private.report_accounts","account_id"),
                       ("metric_report_snapshot_accounts","owner_key")]:
        assert db.execute(f"SELECT {key}::text FROM {table} WHERE {key} IN (%s,%s)", (student, other)).fetchall() == [(other,)]
    for table in ("upload_parts", "text_uploads"):
        assert not db.execute(f"SELECT 1 FROM smartcampus_private.{table} WHERE intent_id=%s", (intent,)).fetchone()
    assert db.execute("SELECT owner_key,target_id,operation_id FROM cleanup_jobs WHERE id=%s", (job,)).fetchone() == (None,None,None)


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
