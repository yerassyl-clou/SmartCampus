"""Erasure SQL against the existing synthetic Unix-socket lab only."""
import json
from pathlib import Path
from uuid import uuid4

from backend.app.routes.session import verified_claims
from backend.tests.test_text_uploads import lab  # noqa: F401


def test_hosted_account_cleanup_sql_contract(lab):
    db, workspace_owner, _ = lab
    assert db.info.host.startswith("/tmp/") and db.info.user == "postgres"
    root = Path(__file__).resolve().parents[2]
    ddl = (root / "database/supabase/operations/account_cleanup_worker.sql").read_text()
    db.execute(ddl)
    db.execute(ddl)  # Safe installation does not create an active policy.

    student, other, operator = [uuid4() for _ in range(3)]
    tokens = {}
    for actor in (student, other, operator):
        session = uuid4()
        claims = dict(verified_claims.get(), sub=str(actor), session_id=str(session))
        tokens[actor] = json.dumps(claims)
        email = f"{actor}@example.test"
        db.execute("INSERT INTO auth.users(id,email,email_confirmed_at) VALUES (%s,%s,now())",
                   (actor, email))
        db.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)", (session, actor))
        db.execute("""INSERT INTO auth.identities SELECT id,'google',
            jsonb_build_object('email',email,'email_verified',true,'sub',id::text)
            FROM auth.users WHERE id=%s""", (actor,))
        db.execute("""INSERT INTO smartcampus_private.launch_participants
            (owner_key,role,active,google_email,issuer) VALUES (%s,%s,true,%s,%s)""",
            (actor, "operator" if actor == operator else "student", email, claims["iss"]))
        db.execute("""UPDATE public.auth_profiles SET is_admin=%s, verified_consent=true,
            consent_accepted_at=now(), consent_version=(SELECT current_version FROM public.consent_policy)
            WHERE owner_key=%s""", (actor == operator, actor))
    db.execute("INSERT INTO public.operator_acl(owner_key,granted_by) VALUES (%s,%s)", (operator, student))

    def as_actor(actor, query, params=()):
        with db.transaction():
            db.execute("SET LOCAL ROLE smartcampus_workspace_api")
            db.execute("SELECT set_config('request.jwt.claims',%s,true)", (tokens[actor],))
            return db.execute(query, params).fetchone()[0]

    def service(query, params=()):
        with db.transaction():
            db.execute("SET LOCAL ROLE service_role")
            return db.execute(query, params).fetchone()[0]

    for role in ("anon", "authenticated", "smartcampus_workspace_api"):
        for sig in ("public.list_account_cleanup_jobs(integer)",
                    "public.scrub_account_cleanup_reports(uuid,uuid)",
                    "public.record_account_cleanup_worker_ready()"):
            assert not db.execute("SELECT has_function_privilege(%s,%s,'EXECUTE')",
                                  (role, sig)).fetchone()[0]
    allowed = "SELECT smartcampus_private.api_account_cleanup_allowed()"
    heartbeat = "SELECT public.record_account_cleanup_worker_ready()"
    pending = "SELECT count(*) FROM public.list_account_cleanup_jobs(2)"
    assert not as_actor(student, allowed)
    assert not service(heartbeat)
    db.execute("""UPDATE smartcampus_private.account_cleanup_control
        SET policy_revision='account-erasure-v1', admission_mode='qa_allowlist'""")
    db.execute("INSERT INTO smartcampus_private.account_cleanup_qa VALUES (%s),(%s)", (student, operator))
    assert not as_actor(student, allowed)  # Config alone must not admit an account.
    assert service(heartbeat)
    assert as_actor(student, allowed)
    assert not as_actor(other, allowed)
    assert not as_actor(operator, allowed)

    db.execute("""INSERT INTO public.workspace_release_registry
        (release_id,workspace_id,verification_ref,source_version) VALUES ('lab',gen_random_uuid(),'lab','test')""")
    snapshot = db.execute("""INSERT INTO public.metric_report_snapshots(workspace_id,release_id,
        window_from,window_until,cutoff,observed_from,eligibility_coverage_status,created_by)
        SELECT workspace_id,release_id,now(),now(),now(),now(),'unavailable',%s
        FROM public.workspace_release_registry WHERE release_id='lab' RETURNING snapshot_id""",
        (operator,)).fetchone()[0]
    db.execute("""INSERT INTO public.metric_report_snapshot_values(snapshot_id,metric,classification,
        release_id,mode,value,coverage_status) VALUES (%s,'total_registered','registered','lab','live',2,'complete')""",
        (snapshot,))
    for actor in (student, other):
        db.execute("INSERT INTO public.metric_report_snapshot_accounts VALUES (%s,%s)", (snapshot, actor))
        db.execute("INSERT INTO smartcampus_private.report_accounts VALUES (%s,%s,1,2)", (snapshot, actor))
        db.execute("INSERT INTO public.courses(owner_key,title) VALUES (%s,'Synthetic cohort')", (actor,))

    job = as_actor(student, "SELECT job_id FROM public.request_cleanup('account',%s,%s)",
                   (student, uuid4()))
    assert not as_actor(student, allowed)
    assert db.execute("SELECT account_status FROM public.auth_profiles WHERE owner_key=%s",
                      (student,)).fetchone()[0] == "deleting"
    assert service(pending) == 1
    lease, retry = uuid4(), uuid4()
    claim = "SELECT state FROM public.claim_cleanup(%s,%s,120)"
    scrub = "SELECT public.scrub_account_cleanup_reports(%s,%s)"
    assert service(claim, (job, lease)) == "claimed"
    assert service(pending) == 0
    assert service(scrub, (job, lease))
    assert db.execute("SELECT account_id FROM smartcampus_private.report_accounts").fetchall() == [(other,)]
    assert db.execute("SELECT owner_key FROM public.metric_report_snapshot_accounts").fetchall() == [(other,)]
    assert db.execute("SELECT granted_by FROM public.operator_acl WHERE owner_key=%s",
                      (operator,)).fetchone() == (None,)

    # Local stand-in for successful GoTrue hard-delete. Do not call a hosted API.
    db.execute("DELETE FROM auth.sessions WHERE user_id=%s", (student,))
    db.execute("DELETE FROM auth.identities WHERE user_id=%s", (student,))
    db.execute("DELETE FROM auth.users WHERE id=%s", (student,))
    # Model a lost external receipt and restart after the original worker lease.
    db.execute("UPDATE public.cleanup_jobs SET lease_expires_at=now()-interval '1 second' WHERE id=%s",
               (job,))
    assert service(pending) == 1
    assert service(claim, (job, retry)) == "claimed"
    assert service(scrub, (job, retry))
    assert service("SELECT public.complete_cleanup(%s,%s)", (job, retry)) == "completed"
    assert db.execute("SELECT owner_key,target_id,operation_id FROM public.cleanup_jobs WHERE id=%s",
                      (job,)).fetchone() == (None, None, None)
    assert db.execute("SELECT owner_key FROM public.courses WHERE owner_key<>%s",
                      (workspace_owner,)).fetchall() == [(other,)]
    assert db.execute("SELECT value FROM public.metric_report_snapshot_values WHERE snapshot_id=%s",
                      (snapshot,)).fetchone() == (2,)
