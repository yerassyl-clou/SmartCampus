"""Rehearse the owner-only Preview upgrade in a fresh socket-only cluster."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4

import psycopg
from stage import BIN, HERE, ROOT

MIGRATIONS = ROOT / "database/supabase/migrations"
BASE = ("001_workspace.sql", "002_grants.sql", "004_workspace_session.sql",
        "005_workspace_session_rls.sql")
ISSUER = "https://fixture.supabase.co/auth/v1"


def account(db, name):
    user, session = uuid4(), uuid4()
    email = name + "@example.test"
    db.execute("INSERT INTO auth.users(id,email,email_confirmed_at) VALUES (%s,%s,now())", (user, email))
    db.execute("INSERT INTO auth.sessions(id,user_id) VALUES (%s,%s)", (session, user))
    identity = dict(sub=str(uuid4()), email=email, email_verified=True)
    db.execute("INSERT INTO auth.identities VALUES (%s,'google',%s)", (user, json.dumps(identity)))
    expiry = db.execute("SELECT extract(epoch FROM now())::bigint + 3600").fetchone()[0]
    return dict(sub=str(user), session_id=str(session), iss=ISSUER, role="authenticated",
                aud="authenticated", is_anonymous=False, exp=expiry, amr=[{"method": "oauth"}])


def snapshot(db):
    return db.execute("""
        SELECT to_jsonb(u),to_jsonb(s),to_jsonb(i),to_jsonb(w),to_jsonb(p)-'declined_version'-'name_override',to_jsonb(c)
        FROM auth.users u JOIN auth.sessions s ON s.user_id=u.id
        JOIN auth.identities i ON i.user_id=u.id
        JOIN smartcampus_private.workspace_owner w ON w.owner_key=u.id
        JOIN public.auth_profiles p ON p.owner_key=u.id CROSS JOIN public.consent_policy c
    """).fetchall()


def verify(db, owner, baseline, upgraded):
    assert snapshot(db) == baseline
    if upgraded:
        assert db.execute("SELECT name_override FROM auth_profiles").fetchall() == [(None,)]
    assert db.execute("""SELECT (SELECT count(*) FROM auth.users), (SELECT count(*) FROM courses),
        (SELECT count(*) FROM storage.objects), (SELECT count(*) FROM storage.buckets),
        has_function_privilege('anon','public.workspace_session_access()','EXECUTE'),
        has_table_privilege('authenticated','smartcampus_private.workspace_owner','SELECT')
        """).fetchone() == (1, 0, 0, int(upgraded), False, False)

    def check(claims, status, consent=False):
        db.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps(claims),))
        db.execute("SET LOCAL ROLE authenticated")
        result = db.execute("""SELECT public.workspace_session_access(),
            public.current_user_has_active_consent(), (SELECT array_agg(owner_key::text) FROM auth_profiles)
            """).fetchone()
        db.execute("RESET ROLE")
        assert result == (status, consent, [owner["sub"]] if status == "active" else None), status

    with db.transaction(force_rollback=True):
        outsider = account(db, "unlisted")
        check({}, "invalid")
        check(outsider, "denied")
        check(dict(owner, is_anonymous=True), "invalid")
        check(dict(owner, session_id=outsider["session_id"]), "invalid")
        check(dict(owner, amr=[{"method": "password"}]), "denied")
        check(dict(owner, iss="https://other.supabase.co/auth/v1"), "denied")
        check(owner, "active")
        db.execute("SET LOCAL ROLE authenticated")
        db.execute("SELECT public.accept_current_user_consent('privacy-v2')")
        db.execute("RESET ROLE")
        check(owner, "active", True)
        db.execute("UPDATE consent_policy SET current_version='privacy-next'")
        check(owner, "active")
        with db.transaction(force_rollback=True):
            db.execute("UPDATE auth.identities SET identity_data=identity_data-'email_verified'")
            check(owner, "denied")
        check(owner, "active")
        db.execute("DELETE FROM auth.sessions")
        check(owner, "invalid")


def rehearse(db):
    db.execute((HERE / "bootstrap.sql").read_text())
    for name in BASE:
        db.execute((MIGRATIONS / name).read_text())
    db.execute("ALTER TABLE public.consent_policy ENABLE ROW LEVEL SECURITY")
    owner = account(db, "owner")
    db.execute("INSERT INTO smartcampus_private.workspace_owner(owner_key,google_email,issuer) "
               "SELECT id,email,%s FROM auth.users", (ISSUER,))
    baseline = snapshot(db)
    assert len(baseline) == 1
    verify(db, owner, baseline, False)
    pending = [p for p in sorted(MIGRATIONS.glob("*.sql")) if p.name not in BASE]
    assert [p.name[:3] for p in pending[:3]] == ["003", "007", "008"]
    print("Missing migrations:", ", ".join(p.name for p in pending))
    with db.transaction(force_rollback=True):
        for path in pending:
            # Replace only each migration's outer transaction with the shared test transaction.
            sql = path.read_text()
            assert re.findall(r"(?im)^\s*(begin|commit|rollback);\s*$", sql.lower()) == ["begin", "commit"]
            db.execute(re.sub(r"(?im)^\s*(begin|commit);\s*$", "", sql))
        verify(db, owner, baseline, True)
    verify(db, owner, baseline, False)
    assert db.execute("SELECT to_regclass('public.upload_intents')").fetchone() == (None,)
    for path in pending:
        db.execute(path.read_text())
    verify(db, owner, baseline, True)
    print("PASS: owner-only baseline, transactional upgrade, rollback, committed upgrade and old session RPC")


def rehearse_admission(db):
    """Production policy is opt-in and must never alter an existing workspace."""
    db.execute((HERE / "bootstrap.sql").read_text())
    for path in sorted(MIGRATIONS.glob("*.sql")):
        db.execute(path.read_text())
    operations = MIGRATIONS.parent / "operations"
    db.execute((operations / "preview_api.sql").read_text())
    db.execute((operations / "profile_api.sql").read_text())
    # Reproduce the hosted platform's explicit browser grants. Revoking
    # privileges from PUBLIC alone does not remove grants made to named roles.
    db.execute("""GRANT EXECUTE ON FUNCTION
        public.append_event(uuid,text,uuid,text,text,text,text,uuid),
        public.record_metric_coverage(text,text,text,timestamptz,timestamptz,text,numeric,text,text,timestamptz),
        public.record_upload_processing_attempt(),
        public.create_document_upload_intent(uuid,uuid,uuid,text,text,bigint)
        TO anon, authenticated""")
    sql = (operations / "production_admission.sql").read_text()
    session = "https://productionlab0000001.supabase.co/auth/v1"
    preview = "https://previewfixture000001.supabase.co/auth/v1"
    def reject():
        try:
            db.execute(sql)
        except psycopg.errors.RaiseException as exc:
            db.execute("ROLLBACK")
            assert exc.diag.message_primary == "fresh_dedicated_production_required"
            assert db.execute("SELECT to_regclass('smartcampus_private.production_admission')").fetchone() == (None,)
        else:
            raise AssertionError("An unsafe admission policy installation was accepted")

    reject()
    db.execute("SELECT set_config('smartcampus.production_issuer',%s,false)", (session,))
    db.execute("SELECT set_config('smartcampus.preview_issuer',%s,false)", (session,))
    reject()
    db.execute("SELECT set_config('smartcampus.preview_issuer',%s,false)", (preview,))
    db.execute("INSERT INTO smartcampus_private.launch_settings(text_only) VALUES(true)")
    reject()
    db.execute("DELETE FROM smartcampus_private.launch_settings")
    with db.transaction(force_rollback=True):
        db.execute(re.sub(r"(?im)^\s*(begin|commit);\s*$", "", sql))
        assert db.execute("SELECT mode FROM smartcampus_private.production_admission").fetchone() == ("closed",)
    assert db.execute("SELECT to_regclass('smartcampus_private.production_admission')").fetchone() == (None,)
    db.execute(sql)
    db.execute((HERE / "release.sql").read_text())
    db.execute((MIGRATIONS.parent / "tests/production_admission.sql").read_text())
    assert db.execute("SELECT mode FROM smartcampus_private.production_admission").fetchone() == ("closed",)
    assert db.execute("SELECT count(*) FROM auth.users").fetchone() == (0,)
    print("PASS: isolated admission, mixed issuer refusal, rollback, RLS, signup limits and session revocation")


def main():
    if not __debug__:
        raise SystemExit("Assertions required")
    # Do not inherit libpq service, hostaddr or credential overrides.
    for key in list(os.environ):
        if key.startswith("PG"):
            del os.environ[key]
    for scenario in (rehearse, rehearse_admission):
        isolated(scenario)


def isolated(scenario):
    with tempfile.TemporaryDirectory(dir="/tmp") as socket:
        data = Path(socket) / "data"

        def run(tool, *args):
            subprocess.run([BIN / tool, *args], env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                           check=True, stdout=subprocess.DEVNULL)

        run("initdb", "-D", data, "-U", "postgres", "-E", "UTF8", "--locale=C",
            "--auth-local=trust", "--auth-host=reject")
        run("pg_ctl", "-D", data, "-l", Path(socket) / "server.log", "-o",
            f"-c listen_addresses='' -k {socket} -p 55497", "-w", "start")
        try:
            with psycopg.connect(host=socket, port=55497, user="postgres", dbname="postgres",
                                 autocommit=True) as db:
                scenario(db)
        finally:
            run("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    main()
