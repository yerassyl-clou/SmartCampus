import base64
import csv
import hashlib
from http.client import HTTPException
import hmac
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest


ROOT = Path(__file__).resolve().parents[2]
POSTGRES_TEST = os.getenv("SMARTCAMPUS_POSTGRES_TEST") == "1"
ACCEPTED_MIGRATION_HASHES = {
    "001_workspace.sql": "11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887",
    "002_grants.sql": "5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19",
    "003_uploads.sql": "e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c",
    "004_workspace_session.sql": "a339e12667c6cb93d944859ed446bfb17abcb49dd1de3131f6d7c2eb14efcb7e",
    "005_workspace_session_rls.sql": "b078431c53b549577cb2f2aba862dc414582a0ee153122b688f818a7eb72d96e",
}


MIGRATIONS = ROOT / "database/supabase/migrations"
FINAL09_MIGRATIONS = ("007_usage_search_cleanup.sql", "008_final09_review_fixes.sql")


def migration_sql(name):
    sql = (MIGRATIONS / name).read_bytes()
    if name in ACCEPTED_MIGRATION_HASHES:
        assert hashlib.sha256(sql).hexdigest() == ACCEPTED_MIGRATION_HASHES[name]
    return sql.decode("utf-8")


def test_migration_versions_are_unique_and_preserve_main():
    files = sorted(MIGRATIONS.glob("*.sql"))
    versions = [int(path.name.split("_", 1)[0]) for path in files]
    assert versions == sorted(set(versions)), "duplicate or unordered migration version"
    for name in (*ACCEPTED_MIGRATION_HASHES, *FINAL09_MIGRATIONS):
        migration_sql(name)


def check_workspace_session_rls(psql, scalar, owner, outsider, *, uploads_installed):
    issuer = "https://staging.supabase.co/auth/v1"
    owner_session, outsider_session, second_session = (str(uuid4()) for _ in range(3))
    psql(
        f"""
        ALTER TABLE auth.users ADD COLUMN email text,
          ADD COLUMN banned_until timestamptz,
          ADD COLUMN deleted_at timestamptz;
        CREATE TABLE auth.sessions (
          id uuid PRIMARY KEY,
          user_id uuid NOT NULL REFERENCES auth.users(id),
          not_after timestamptz
        );
        CREATE TABLE auth.identities (
          user_id uuid NOT NULL REFERENCES auth.users(id),
          provider text NOT NULL,
          identity_data jsonb NOT NULL
        );
        CREATE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql STABLE AS $$
          SELECT nullif(current_setting('request.jwt.claims', true), '')::jsonb;
        $$;
        GRANT USAGE ON SCHEMA auth TO authenticated;
        UPDATE auth.users SET email = 'owner@example.test', email_confirmed_at = now() WHERE id = '{owner}';
        UPDATE auth.users SET email = 'other@example.test', email_confirmed_at = now() WHERE id = '{outsider}';
        INSERT INTO auth.sessions (id, user_id) VALUES
          ('{owner_session}', '{owner}'), ('{outsider_session}', '{outsider}'), ('{second_session}', '{owner}');
        INSERT INTO auth.identities VALUES
          ('{owner}', 'google', '{{"email":"owner@example.test","email_verified":true,"sub":"google-owner"}}'),
          ('{outsider}', 'google', '{{"email":"other@example.test","email_verified":true,"sub":"google-other"}}');
        """
    )

    def as_session(sub, session_id, **overrides):
        claims = {
            "sub": sub, "session_id": session_id, "role": "authenticated", "aud": "authenticated",
            "iss": issuer, "exp": int(time.time()) + 300, "is_anonymous": False,
            "amr": [{"method": "oauth"}], **overrides,
        }
        return f"SET ROLE authenticated; SET request.jwt.claims = '{json.dumps(claims)}';"

    owner_request = as_session(owner, owner_session)
    outsider_request = as_session(outsider, outsider_session)
    verify = "SELECT public.workspace_session_access();"
    psql(migration_sql("004_workspace_session.sql"))
    assert scalar(owner_request + verify) == "denied"
    psql(
        f"""
        INSERT INTO smartcampus_private.workspace_owner (owner_key, google_email, issuer)
        VALUES ('{owner}', 'owner@example.test', '{issuer}');
        """
    )
    assert scalar(owner_request + verify) == "active"
    psql(migration_sql("005_workspace_session_rls.sql"))
    psql("SET ROLE anon; " + verify, expect_success=False)
    psql("SET ROLE authenticated; SELECT * FROM smartcampus_private.workspace_owner;", expect_success=False)

    # A second verified Google account and an OAuth AMR from a different user
    # cannot authorize either a private API session or access to workspace rows.
    assert scalar(outsider_request + verify) == "denied"
    assert scalar(as_session(outsider, owner_session) + verify) == "invalid"
    assert scalar(as_session(owner, owner_session, amr=[{"method": "password"}]) + verify) == "denied"
    assert scalar(as_session(owner, owner_session, iss="https://different.supabase.co/auth/v1") + verify) == "denied"
    assert scalar(as_session(owner, owner_session, aud="anon") + verify) == "invalid"
    assert scalar(as_session(owner, owner_session, exp=1) + verify) == "invalid"
    psql(f"UPDATE auth.identities SET identity_data = identity_data || '{{\"email_verified\":false}}' WHERE user_id = '{owner}';")
    assert scalar(owner_request + verify) == "denied"
    psql(f"UPDATE auth.identities SET identity_data = identity_data || '{{\"email_verified\":true}}' WHERE user_id = '{owner}';")

    consent_version = scalar("SELECT current_version FROM public.consent_policy;")
    psql(owner_request + f"SELECT public.accept_current_user_consent('{consent_version}');")
    psql(outsider_request + f"SELECT public.accept_current_user_consent('{consent_version}');", expect_success=False)
    assert scalar(owner_request + verify) == "active"
    assert scalar(owner_request + f"SELECT count(*) FROM public.courses WHERE owner_key = '{owner}';") == "1"
    assert scalar(owner_request + f"SELECT count(*) FROM public.courses WHERE owner_key = '{outsider}';") == "0"
    assert scalar(outsider_request + "SELECT count(*) FROM public.courses;") == "0"
    assert scalar(outsider_request + "SELECT count(*) FROM public.auth_profiles;") == "0"
    # Staging recorded OAuth 004/005 without uploads 003. Exercise that path
    # and a separate fresh, ordered installation against the same session checks.
    if not uploads_installed:
        psql(migration_sql("003_uploads.sql"))
    for migration in FINAL09_MIGRATIONS:
        psql(migration_sql(migration))
    assert scalar(owner_request + verify) == "active"
    assert scalar("SELECT to_regprocedure('public.summarize(uuid)') IS NOT NULL;") == "t"
    course_id = scalar(owner_request + "SELECT id FROM public.courses;")
    document_id = scalar(owner_request + f"SELECT public.create_owned_document('{course_id}', 'Private document');")
    object_key = scalar(owner_request + f"""
        SELECT object_key FROM public.create_document_upload_intent(
          '{course_id}', '{document_id}', '{uuid4()}', 'fixture.pdf', 'application/pdf', 1024
        );
        """)
    psql(owner_request + f"""
        INSERT INTO storage.objects (bucket_id, name) VALUES ('smartcampus-documents', '{object_key}');
        """)
    assert scalar(owner_request + "SELECT count(*) FROM storage.objects WHERE bucket_id = 'smartcampus-documents';") == "1"
    assert scalar(outsider_request + "SELECT count(*) FROM storage.objects WHERE bucket_id = 'smartcampus-documents';") == "0"

    # Even with a permissive policy, only the mediated delivery check may pass.
    delivery = (ROOT / "database/supabase/migrations/20261218161659_private_document_delivery.sql").read_text()
    psql(delivery)
    psql(delivery)
    visible = "SELECT count(*) FROM storage.objects WHERE bucket_id = 'smartcampus-documents';"
    permitted = f"SELECT public.can_read_document_upload('smartcampus-documents', '{object_key}');"
    assert scalar(owner_request + visible) == "0"
    assert scalar(owner_request + permitted) == "t"
    assert scalar(outsider_request + permitted) == "f"
    psql("UPDATE public.consent_policy SET current_version = 'privacy-next' WHERE policy_key = 1;")
    assert scalar(owner_request + permitted) == "f"
    psql(owner_request + "SELECT public.accept_current_user_consent('privacy-next');")
    assert scalar(owner_request + permitted) == "t"
    assert scalar(owner_request + visible) == "0"

    # The protected FINAL-09 paths require both an active #74 session and
    # their original owner/operator permissions. Exercise normal session rotation.
    workspace_id = str(uuid4())
    psql(f"""
        UPDATE public.auth_profiles SET is_admin = true WHERE owner_key = '{owner}';
        INSERT INTO public.operator_acl (owner_key) VALUES ('{owner}');
        SET ROLE service_role;
        SELECT public.register_workspace_release(
          '{workspace_id}', 'workspace-check', 'synthetic verification', 'local-session-test'
        );
    """)
    snapshot_query = f"""
        SELECT public.create_metric_report_snapshot(
          '{workspace_id}', 'workspace-check',
          now() - interval '1 day', now() - interval '1 second',
          now() - interval '1 day', 'unavailable'
        );
    """
    snapshot_id = scalar(owner_request + snapshot_query)
    summary_query = f"SELECT count(*) FROM public.summarize('{snapshot_id}');"
    assert int(scalar(owner_request + summary_query)) > 0
    spare_document = scalar(owner_request + f"SELECT public.create_owned_document('{course_id}', 'Cleanup fixture');")
    operation_id = str(uuid4())
    cleanup_query = f"SELECT created FROM public.request_cleanup('document','{spare_document}','{operation_id}');"
    assert scalar(owner_request + cleanup_query) == "t"
    assert scalar(owner_request + cleanup_query) == "f"

    psql(f"DELETE FROM auth.sessions WHERE id = '{owner_session}';")
    assert scalar(owner_request + verify) == "invalid"
    assert scalar(owner_request + permitted) == "f"
    assert scalar(owner_request + "SELECT count(*) FROM public.courses;") == "0"
    assert scalar(owner_request + "SELECT count(*) FROM public.auth_profiles;") == "0"
    assert scalar(owner_request + "SELECT count(*) FROM storage.objects WHERE bucket_id = 'smartcampus-documents';") == "0"
    psql(owner_request + "SELECT public.create_owned_course('Revoked write');", expect_success=False)
    for query in (snapshot_query, summary_query, cleanup_query):
        result = psql(owner_request + query, expect_success=False)
        assert "active_workspace_session_required" in result.stderr
    replacement = as_session(owner, second_session)
    assert scalar(replacement + verify) == "active"
    assert int(scalar(replacement + summary_query)) > 0
    assert scalar(replacement + cleanup_query) == "f"


@pytest.mark.skipif(
    not POSTGRES_TEST,
    reason="set SMARTCAMPUS_POSTGRES_TEST=1 to run disposable PostgreSQL integration",
)
def test_v2_schema_on_disposable_postgres():
    if shutil.which("docker") is None:
        pytest.skip("Docker is required for disposable PostgreSQL integration")

    container = f"smartcampus-schema-{uuid4().hex[:10]}"
    network = f"smartcampus-schema-net-{uuid4().hex[:8]}"
    postgrest_container = f"smartcampus-postgrest-{uuid4().hex[:8]}"
    postgrest_started = False

    def command(args, *, input_text=None, check=True):
        result = subprocess.run(
            args,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=120,
        )
        if check:
            assert result.returncode == 0, result.stdout + result.stderr
        return result

    def psql(sql, *, expect_success=True, database="postgres"):
        result = command(
            [
                "docker",
                "exec",
                "-i",
                container,
                "psql",
                "-U",
                "postgres",
                "-d",
                database,
                "-X",
                "-v",
                "ON_ERROR_STOP=1",
                "-At",
            ],
            input_text=sql,
            check=False,
        )
        if expect_success is not None:
            assert expect_success == (result.returncode == 0), result.stdout + result.stderr
        return result

    def scalar(sql, *, database="postgres"):
        lines = [
            line
            for line in psql(sql, database=database).stdout.splitlines()
            if line and not line.startswith(("SET", "INSERT ", "UPDATE "))
        ]
        assert lines, sql
        return lines[-1]

    def register_release(workspace_id, release_id):
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.register_workspace_release(
              '{workspace_id}', '{release_id}', 'synthetic verification record',
              'postgres-fixture-v1'
            );
            """
        )

    def register_workspace_account(workspace_id, owner_key):
        consent_version = scalar(
            "SELECT current_version FROM public.consent_policy WHERE policy_key = 1;"
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_key}';
            SELECT public.accept_current_user_consent('{consent_version}');
            """
        )
        psql(
        f"""
            SET ROLE service_role;
            SELECT public.record_workspace_release_account(
              '{workspace_id}', '{owner_key}', 'synthetic workspace membership'
            );
            """
        )

    def record_eligibility_snapshot(
        workspace_id, release_id, cutoff, denominator, source_version="final-18-check-v1"
    ):
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.record_workspace_metric_eligibility_snapshot(
              '{workspace_id}', '{release_id}', '{cutoff}', 'complete',
              {denominator}, '{source_version}', 'Synthetic dated eligibility evidence.'
            );
            """
        )

    def create_metrics_snapshot(
        operator_id,
        workspace_id,
        release_id,
        window_from,
        window_until,
        observed_from,
        eligibility_status="complete",
        eligibility_source="synthetic-auth-snapshot-v1",
        cutoff=None,
    ):
        return scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{operator_id}';
            SELECT public.create_metric_report_snapshot(
              '{workspace_id}', '{release_id}', '{window_from}', '{window_until}',
              '{observed_from}', '{eligibility_status}',
              {f"'{eligibility_source}'" if eligibility_source else 'null'},
              'Synthetic eligibility snapshot.',
              {f"'{cutoff}'" if cutoff else 'null'}
            );
            """
        )

    def run_concurrently(*named_sql):
        barrier = threading.Barrier(len(named_sql))
        results = {}

        def run(name, sql):
            barrier.wait()
            results[name] = psql(sql, expect_success=None)

        workers = [
            threading.Thread(target=run, args=(name, sql))
            for name, sql in named_sql
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=120)
        assert all(not worker.is_alive() for worker in workers), "concurrent SQL timed out"
        return results

    def run_ordered_race(writer_sql, delete_sql, *, writer_first, writer_error=None):
        # Keep the first psql session open. A fixed pg_sleep could finish before
        # a busy Docker host had even started the second client.
        first_name = f"f03-holder-{uuid4().hex[:8]}"
        second_name = f"f03-waiter-{uuid4().hex[:8]}"
        first_sql, second_sql = ((writer_sql, delete_sql) if writer_first else
                                 (delete_sql, writer_sql))
        args = ["docker", "exec", "-i", container, "psql", "-U", "postgres",
                "-d", "postgres", "-X", "-v", "ON_ERROR_STOP=1", "-At"]

        def wait_for_state(condition, session):
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if session.poll() is not None:
                    stdout, stderr = session.communicate()
                    pytest.fail(f"SQL session ended before barrier: {stdout} {stderr}")
                if scalar(f"SELECT count(*) FROM pg_stat_activity WHERE {condition};") == "1":
                    return
                time.sleep(0.02)
            pytest.fail(f"SQL transaction barrier timed out: {condition}")

        def connect():
            return subprocess.Popen(args, text=True, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        with connect() as first, connect() as second:
            try:
                first.stdin.write(f"SET application_name = '{first_name}';\nBEGIN;\n"
                                  f"{first_sql}\nSELECT 1 AS sc_barrier;\n")
                first.stdin.flush()
                wait_for_state(f"application_name='{first_name}' AND state='idle in transaction' "
                               "AND query LIKE 'SELECT 1 AS sc_barrier%'", first)
                second.stdin.write(f"SET application_name = '{second_name}';\nBEGIN;\n"
                                   f"{second_sql}\nCOMMIT;\n")
                second.stdin.flush()
                wait_for_state(f"application_name='{second_name}' AND EXISTS ("
                               f"SELECT 1 FROM pg_stat_activity holder WHERE holder.application_name='{first_name}' "
                               "AND holder.pid=ANY(pg_blocking_pids(pg_stat_activity.pid)))", second)
                output, error = first.communicate("COMMIT;\n", timeout=15)
                assert first.returncode == 0, output + error
                output, error = second.communicate(timeout=15)
                if writer_first or writer_error is None:
                    assert second.returncode == 0, output + error
                else:
                    assert second.returncode != 0 and writer_error in error, output + error
            finally:
                for process in (first, second):
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=10)

    command(["docker", "network", "create", network])
    command(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            container,
            "--network",
            network,
            "--network-alias",
            "schema-db",
            "-e",
            "POSTGRES_PASSWORD=local-test-only",
            "postgres:16-alpine",
        ]
    )
    try:
        for _ in range(60):
            ready = command(
                [
                    "docker",
                    "exec",
                    container,
                    "pg_isready",
                    "-h",
                    "127.0.0.1",
                    "-U",
                    "postgres",
                ],
                check=False,
            )
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            pytest.fail("disposable PostgreSQL did not become ready")

        psql(
            """
            CREATE ROLE anon NOLOGIN;
            CREATE ROLE authenticated NOLOGIN;
            CREATE ROLE service_role NOLOGIN BYPASSRLS;
            CREATE ROLE authenticator LOGIN NOINHERIT PASSWORD 'local-postgrest-only';
            GRANT anon, authenticated TO authenticator;
            """
        )
        auth_and_storage_schema = """
            CREATE SCHEMA auth;
            CREATE TABLE auth.users (
              id uuid PRIMARY KEY,
              raw_user_meta_data jsonb,
              email_confirmed_at timestamptz,
              created_at timestamptz NOT NULL DEFAULT now()
            );
            CREATE FUNCTION auth.uid() RETURNS uuid
            LANGUAGE sql STABLE
            AS $fn$
              SELECT coalesce(
                nullif(current_setting('request.jwt.claim.sub', true), ''),
                nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'
              )::uuid
            $fn$;
            CREATE SCHEMA storage;
            CREATE TABLE storage.buckets (
              id text PRIMARY KEY,
              name text NOT NULL,
              public boolean NOT NULL,
              file_size_limit bigint,
              allowed_mime_types text[]
            );
            CREATE TABLE storage.objects (
              id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
              bucket_id text NOT NULL REFERENCES storage.buckets(id),
              name text NOT NULL,
              owner_id uuid,
              metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
              UNIQUE (bucket_id, name)
            );
            ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
            GRANT USAGE ON SCHEMA storage TO anon, authenticated, service_role;
            GRANT SELECT, INSERT, UPDATE, DELETE ON storage.objects TO anon, authenticated, service_role;
            """
        psql(auth_and_storage_schema)
        # Auth test double in the multi-account DB only. The two workspace
        # databases below always install and exercise real 004/005 instead.
        psql("""
            CREATE SCHEMA smartcampus_private;
            CREATE FUNCTION smartcampus_private.workspace_access_status()
            RETURNS text LANGUAGE sql STABLE AS $$
              SELECT CASE WHEN auth.uid() IS NULL THEN 'invalid' ELSE 'active' END;
            $$;
        """)
        # Isolate the historical multi-account contract suite from the protected
        # workspace's single-owner policy; both composed paths are checked below.
        for migration in ("001_workspace.sql", "002_grants.sql", "003_uploads.sql"):
            psql(migration_sql(migration))

        legacy_owner = "00000000-0000-0000-0000-000000000099"
        legacy_course = "00000000-0000-0000-0000-000000000098"
        legacy_document = "00000000-0000-0000-0000-000000000097"
        legacy_intent = "00000000-0000-0000-0000-000000000096"
        legacy_operation = "00000000-0000-0000-0000-000000000095"
        legacy_object_key = (
            f"{legacy_owner}/{legacy_course}/{legacy_document}/{legacy_intent}.pdf"
        )
        psql(
            f"""
            INSERT INTO auth.users(id, raw_user_meta_data, email_confirmed_at)
            VALUES ('{legacy_owner}', '{{"name":"Legacy upload"}}', now());
            INSERT INTO public.courses(id, owner_key, title)
            VALUES ('{legacy_course}', '{legacy_owner}', 'Legacy course');
            INSERT INTO public.documents(id, owner_key, course_id, title, ingestion_status)
            VALUES ('{legacy_document}', '{legacy_owner}', '{legacy_course}',
                    'Legacy upload', 'failed');
            INSERT INTO public.upload_intents(
              id, operation_id, owner_key, course_id, document_id, object_key,
              original_filename, media_type, reserved_bytes, status, created_at
            ) VALUES (
              '{legacy_intent}', '{legacy_operation}', '{legacy_owner}',
              '{legacy_course}', '{legacy_document}', '{legacy_object_key}',
              'legacy.pdf', 'application/pdf', 1000, 'failed',
              clock_timestamp() - interval '1 day'
            );
            """
        )
        for migration in FINAL09_MIGRATIONS:
            psql(migration_sql(migration))
        assert scalar(
            """
            SELECT (to_regprocedure(
              'public.summarize(timestamptz,timestamptz,text)'
            ) IS NULL)::text || ':' ||
            has_function_privilege(
              'authenticated', 'public.summarize(uuid)', 'EXECUTE'
            )::text || ':' ||
            has_function_privilege(
              'anon', 'public.summarize(uuid)', 'EXECUTE'
            )::text || ':' ||
            has_function_privilege(
              'authenticated',
              'public.summarize_unfrozen(timestamptz,timestamptz,text)',
              'EXECUTE'
            )::text;
            """
        ) == "true:true:false:false"
        assert scalar(
            f"""
            SELECT terminal_status || ':' || (object_key = '{legacy_object_key}')
                   || ':' || (request_fingerprint IS NOT NULL)
            FROM public.upload_admission_receipts
            WHERE owner_key = '{legacy_owner}' AND operation_id = '{legacy_operation}';
            """
        ) == "failed:true:true"
        legacy_consent_version = scalar(
            "SELECT current_version FROM public.consent_policy WHERE policy_key = 1;"
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{legacy_owner}';
            SELECT public.accept_current_user_consent('{legacy_consent_version}');
            SELECT intent_id || ':' || status
            FROM public.create_document_upload_intent(
              '{legacy_course}', '{legacy_document}', '{legacy_operation}',
              'legacy.pdf', 'application/pdf', 1000
            );
            """
        )
        assert scalar(
            f"""
            SELECT (SELECT count(*) FROM public.upload_intents
                    WHERE owner_key = '{legacy_owner}')
                   || ':' ||
                   (SELECT count(*) FROM public.upload_admission_receipts
                    WHERE owner_key = '{legacy_owner}');
            """
        ) == "1:1"
        psql(
            f"""
            UPDATE public.upload_intents
            SET status = 'expired', object_absent_at = clock_timestamp()
            WHERE id = '{legacy_intent}';
            """
        )
        psql(
            """
            INSERT INTO storage.buckets(id, name, public)
            VALUES ('other-bucket', 'other-bucket', false);
            CREATE POLICY unrelated_bucket_access ON storage.objects
              FOR ALL TO authenticated
              USING (bucket_id = 'other-bucket')
              WITH CHECK (bucket_id = 'other-bucket');
            """
        )
        for migration in FINAL09_MIGRATIONS:
            psql(migration_sql(migration))
        assert scalar(
            """
            SELECT (to_regprocedure(
              'public.summarize(timestamptz,timestamptz,text)'
            ) IS NULL)::text || ':' ||
            has_function_privilege(
              'authenticated', 'public.summarize(uuid)', 'EXECUTE'
            )::text || ':' ||
            has_function_privilege(
              'anon', 'public.summarize(uuid)', 'EXECUTE'
            )::text || ':' ||
            has_function_privilege(
              'authenticated',
              'public.summarize_unfrozen(timestamptz,timestamptz,text)',
              'EXECUTE'
            )::text;
            """
        ) == "true:true:false:false"

        # The dedicated disposable source database is explicitly configured by
        # its service; neither membership nor the analytics caller chooses it.
        release_test_workspace = "00000000-0000-0000-0000-000000000091"
        register_release(release_test_workspace, "release-test")
        psql("""
            SET ROLE service_role;
            SELECT public.configure_producer_instance_release(
                'release-test', 'disposable dedicated project receipt');
        """)

        owner_a = "00000000-0000-0000-0000-000000000001"
        owner_b = "00000000-0000-0000-0000-000000000002"
        psql(
            f"""
            INSERT INTO auth.users(id, raw_user_meta_data, email_confirmed_at) VALUES
              ('{owner_a}', '{{"name":"Synthetic A"}}', now()),
              ('{owner_b}', '{{"name":"Synthetic B"}}', now());
            """
        )
        assert scalar(
            """
            SELECT count(*) || ':' || (
              SELECT bool_and(not is_admin and not verified_consent
                              and account_class = 'registered')
              FROM public.auth_profiles
              WHERE owner_key IN (
                '00000000-0000-0000-0000-000000000001',
                '00000000-0000-0000-0000-000000000002'
              )
            )
            FROM public.auth_profiles;
            """
        ) == "3:true"

        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.current_user_has_active_consent();
            """
        ) == "f"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT count(*) FROM public.auth_profiles;
            """
        ) == "1"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.accept_current_user_consent('obsolete');
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_owned_course('No consent');
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            UPDATE public.auth_profiles SET is_admin = true
            WHERE owner_key = '{owner_a}';
            """,
            expect_success=False,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT count(*) FROM public.courses;
            """
        ) == "0"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO storage.objects(bucket_id, name)
            VALUES ('other-bucket', 'preserve-existing-policy');
            UPDATE storage.objects SET metadata = '{{"updated":true}}'::jsonb
            WHERE bucket_id = 'other-bucket' AND name = 'preserve-existing-policy';
            """
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT metadata FROM storage.objects
            WHERE bucket_id = 'other-bucket' AND name = 'preserve-existing-policy';
            """
        ) == '{"updated": true}'
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            DELETE FROM storage.objects
            WHERE bucket_id = 'other-bucket' AND name = 'preserve-existing-policy';
            """
        )
        assert scalar(
            "SELECT count(*) FROM storage.objects WHERE bucket_id = 'other-bucket';"
        ) == "0"

        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.accept_current_user_consent('privacy-v2');
            SELECT public.create_owned_course('Course 1');
            """
        )
        register_release("00000000-0000-0000-0000-000000000090", "consent-rotation")
        register_workspace_account("00000000-0000-0000-0000-000000000090", owner_a)
        psql(
            "UPDATE public.consent_policy SET current_version = 'privacy-v3' WHERE policy_key = 1;"
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000250',
              'course_created', '{owner_a}', null, 'consent-rotation', 'live', null,
              (SELECT id FROM public.courses
               WHERE owner_key = '{owner_a}' AND title = 'Course 1')
            );
            """,
            expect_success=False,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.current_user_has_active_consent();
            """
        ) == "f"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.accept_current_user_consent('privacy-v2');
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_owned_course('Stale consent');
            """,
            expect_success=False,
        )
        assert scalar(
            f"SELECT count(*) FROM public.courses WHERE owner_key = '{owner_a}';"
        ) == "1"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.accept_current_user_consent('privacy-v3');
            SELECT public.create_owned_course('Course ' || n)
            FROM generate_series(2, 10) n;
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_owned_course('Course 11');
            """,
            expect_success=False,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT count(*) FROM public.courses;
            """
        ) == "10"

        course_a = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT id FROM public.courses ORDER BY created_at, id LIMIT 1;
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            DO $$
            DECLARE n integer;
            BEGIN
              FOR n IN 1..5 LOOP
                PERFORM public.create_owned_document(
                  '{course_a}', 'Document ' || n
                );
              END LOOP;
            END $$;
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_owned_document('{course_a}', 'Document 6');
            """,
            expect_success=False,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT count(*) FROM public.documents WHERE course_id = '{course_a}';
            """
        ) == "5"
        other_course = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT id FROM public.courses
            WHERE id <> '{course_a}' AND deleted_at IS NULL
            ORDER BY id LIMIT 1;
            """
        )
        other_course_document = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_owned_document('{other_course}', 'Other course source');
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            INSERT INTO public.deadlines(
              owner_key, course_id, title, due_on, origin, source_document_id, source_locator
            ) VALUES (
              '{owner_a}', '{course_a}', 'Mismatched extraction', '2026-12-20',
              'extracted', '{other_course_document}', 'page:1'
            );
            """,
            expect_success=False,
        )
        manual_deadline = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.deadlines(owner_key, course_id, title, due_on)
            VALUES ('{owner_a}', '{course_a}', 'Manual deadline', '2026-12-20')
            RETURNING id;
            """
        )
        course_less_thread = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.threads(owner_key, course_id, title)
            VALUES ('{owner_a}', null, 'Course-less thread')
            RETURNING id;
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            INSERT INTO public.messages(owner_key, thread_id, role, content)
            VALUES ('{owner_a}', '{course_less_thread}', 'assistant', 'Standalone thread');
            """
        )
        assert scalar(
            f"SELECT count(*) FROM public.deadlines WHERE id = '{manual_deadline}' "
            "AND origin = 'manual' AND source_document_id IS NULL;"
        ) == "1"

        document_for_upload = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT id FROM public.documents
            WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
            ORDER BY created_at, id LIMIT 1;
            """
        )
        operation_id = "00000000-0000-0000-0000-000000000101"
        upload_values = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT * FROM public.create_document_upload_intent(
              '{course_a}', '{document_for_upload}', '{operation_id}',
              'lecture.pdf', 'application/pdf', 1000
            );
            """
        )
        upload_id, bucket_id, object_key, upload_status, _ = upload_values.split("|")
        assert bucket_id == "smartcampus-documents"
        assert upload_status == "reserved"
        assert object_key.startswith(f"{owner_a}/{course_a}/{document_for_upload}/{upload_id}.pdf")
        assert scalar(
            """
            SELECT file_size_limit || ':' || public FROM storage.buckets
            WHERE id = 'smartcampus-documents';
            """
        ) == "10000000:false"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT * FROM public.create_document_upload_intent(
              '{course_a}', '{document_for_upload}', '{operation_id}',
              'lecture.pdf', 'application/pdf', 1000
            );
            """
        ) == upload_values
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_document_upload_intent(
              '{course_a}', '{document_for_upload}',
              '00000000-0000-0000-0000-000000000102',
              'large.pdf', 'application/pdf', 10000001
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_document_upload_intent(
              '{course_a}', '{document_for_upload}',
              '{operation_id}',
              'lecture.pdf', 'application/pdf', 1001
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.accept_current_user_consent('privacy-v3');
            SELECT public.create_document_upload_intent(
              '{course_a}', '{document_for_upload}',
              '00000000-0000-0000-0000-000000000103',
              'forged.pdf', 'application/pdf', 1000
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO storage.objects(bucket_id, name)
            VALUES ('{bucket_id}', '{object_key}');
            """,
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO storage.objects(bucket_id, name)
            VALUES ('{bucket_id}', '{object_key}');
            """,
            expect_success=False,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT count(*) FROM storage.objects
            WHERE bucket_id = '{bucket_id}' AND name = '{object_key}';
            """
        ) == "0"
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.claim_document_upload(
              '{upload_id}', '{owner_a}',
              '00000000-0000-0000-0000-000000000201', 120
            );
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            UPDATE storage.objects SET metadata = '{{"changed":true}}'::jsonb
            WHERE bucket_id = '{bucket_id}' AND name = '{object_key}';
            """
        )
        assert scalar(
            f"""
            SELECT metadata FROM storage.objects
            WHERE bucket_id = '{bucket_id}' AND name = '{object_key}';
            """
        ) == "{}"
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT status || ':' || coalesce(lease_token::text, 'null')
            FROM public.complete_document_upload(
              '{upload_id}', '00000000-0000-0000-0000-000000000201',
              32, repeat('a', 64), 'pdf', 1,
              '[{{"locator":"page:1","excerpt":"Verified synthetic PDF text"}}]'::jsonb
            );
            """
        ) == "ready:null"
        spare_document = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT id FROM public.documents
            WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
              AND id <> '{document_for_upload}'
            ORDER BY created_at, id LIMIT 1;
            """
        )
        expired_intent = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT intent_id FROM public.create_document_upload_intent(
              '{course_a}', '{spare_document}',
              '00000000-0000-0000-0000-000000000104',
              'max.pdf', 'application/pdf', 10000000
            );
            """
        )
        psql(
            f"""
            UPDATE public.upload_intents
            SET expires_at = now() - interval '1 minute'
            WHERE id = '{expired_intent}';
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{expired_intent}');
            """
        )
        assert scalar(
            f"SELECT status FROM public.upload_intents WHERE id = '{expired_intent}';"
        ) == "expired"
        assert scalar(
            f"""
            SELECT capacity_bytes || ':' || (object_absent_at IS NOT NULL)
            FROM public.upload_intents WHERE id = '{expired_intent}';
            """
        ) == "10000000:true"

        stored_documents = [
            spare_document,
            *[
                row
                for row in psql(
                    f"""
                    SELECT id FROM public.documents
                    WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
                      AND id NOT IN ('{document_for_upload}', '{spare_document}')
                    ORDER BY id LIMIT 3;
                    """
                ).stdout.splitlines()
                if len(row) == 36
            ],
        ]
        assert len(stored_documents) == 4
        capacity_courses = [
            row
            for row in psql(
                f"""
                SELECT id FROM public.courses
                WHERE owner_key = '{owner_a}' AND id <> '{course_a}'
                ORDER BY id LIMIT 3;
                """
            ).stdout.splitlines()
            if len(row) == 36
        ]
        assert len(capacity_courses) == 3
        capacity_candidates = []
        for index, course_id in enumerate(capacity_courses):
            capacity_candidates.append(
                (
                    course_id,
                    scalar(
                    f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_a}';
                    SELECT public.create_owned_document(
                      '{course_id}', 'Capacity candidate {index}'
                    );
                    """
                    ),
                )
            )
        assert len(capacity_candidates) == 3
        for index, document_id in enumerate(stored_documents):
            psql(
                f"""
                UPDATE public.documents
                SET source_bucket = 'smartcampus-documents',
                    source_key = 'synthetic/{owner_a}/capacity-source-{index}.pdf',
                    source_bytes = 7499992,
                    source_sha256 = repeat('b', 64),
                    source_format = 'pdf',
                    page_count = 1,
                    ingestion_status = 'ready'
                WHERE id = '{document_id}';
                """
            )
        assert scalar(
            f"""
            SELECT coalesce(sum(source_bytes), 0)
            FROM public.documents WHERE owner_key = '{owner_a}' AND source_key IS NOT NULL;
            """
        ) == "30000000"

        capacity_operations = [str(uuid4()), str(uuid4())]
        capacity_results = [None, None]
        capacity_barrier = threading.Barrier(2)

        def reserve_capacity_slot(index):
            candidate_course, candidate_document = capacity_candidates[index]
            capacity_barrier.wait()
            capacity_results[index] = psql(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_a}';
                SELECT * FROM public.create_document_upload_intent(
                  '{candidate_course}', '{candidate_document}',
                  '{capacity_operations[index]}', 'capacity-{index}.pdf',
                  'application/pdf', 1
                );
                """,
                expect_success=None,
            )

        capacity_workers = [
            threading.Thread(target=reserve_capacity_slot, args=(index,))
            for index in range(2)
        ]
        for worker in capacity_workers:
            worker.start()
        for worker in capacity_workers:
            worker.join()
        assert sum(result.returncode == 0 for result in capacity_results) == 1, [
            result.stdout + result.stderr for result in capacity_results
        ]
        assert sum("user_storage_quota_reached" in result.stderr for result in capacity_results) == 1
        winning_operation, winning_result = next(
            (operation, result)
            for operation, result in zip(capacity_operations, capacity_results)
            if result.returncode == 0
        )
        winning_values = next(
            line for line in winning_result.stdout.splitlines() if "|" in line
        ).split("|")
        winning_intent, _, winning_key = winning_values[:3]
        assert scalar(
            f"SELECT sum(capacity_bytes) FROM public.upload_intents "
            f"WHERE owner_key = '{owner_a}' AND status = 'reserved';"
        ) == "10000000"
        duplicate_intent = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT * FROM public.create_document_upload_intent(
              '{capacity_candidates[capacity_operations.index(winning_operation)][0]}',
              '{capacity_candidates[capacity_operations.index(winning_operation)][1]}',
              '{winning_operation}', 'capacity-{capacity_operations.index(winning_operation)}.pdf',
              'application/pdf', 1
            );
            """
        ).split("|")[0]
        assert duplicate_intent == winning_intent
        assert scalar(
            f"SELECT count(*) FROM public.upload_intents "
            f"WHERE owner_key = '{owner_a}' AND status = 'reserved';"
        ) == "1"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO storage.objects(bucket_id, name)
            VALUES ('smartcampus-documents', '{winning_key}');
            RESET ROLE;
            UPDATE public.upload_intents
            SET expires_at = now() - interval '1 minute'
            WHERE id = '{winning_intent}';
            """
        )
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{winning_intent}');
            """
        ) == "f"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_document_upload_intent(
              '{capacity_candidates[2][0]}', '{capacity_candidates[2][1]}', '{uuid4()}',
              'blocked.pdf', 'application/pdf', 1
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE service_role;
            DELETE FROM storage.objects
            WHERE bucket_id = 'smartcampus-documents' AND name = '{winning_key}';
            SELECT public.release_expired_document_upload('{winning_intent}');
            """
        )
        assert scalar(
            f"SELECT object_absent_at IS NOT NULL FROM public.upload_intents "
            f"WHERE id = '{winning_intent}';"
        ) == "t"

        failure_course, failure_document = capacity_candidates[2]
        failure_operation = str(uuid4())
        failure_intent = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT intent_id FROM public.create_document_upload_intent(
              '{failure_course}', '{failure_document}', '{failure_operation}',
              'failure.pdf', 'application/pdf', 1
            );
            """
        )
        failure_key = scalar(
            f"SELECT object_key FROM public.upload_intents WHERE id = '{failure_intent}';"
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO storage.objects(bucket_id, name)
            VALUES ('smartcampus-documents', '{failure_key}');
            SET ROLE service_role;
            SELECT public.claim_document_upload(
              '{failure_intent}', '{owner_a}', '00000000-0000-0000-0000-000000000221', 120
            );
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.fail_document_upload(
              '{failure_intent}', '00000000-0000-0000-0000-000000000222', 'wrong_lease'
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            UPDATE public.upload_intents
            SET lease_expires_at = now() - interval '1 second', expires_at = now() - interval '1 second'
            WHERE id = '{failure_intent}';
            SET ROLE service_role;
            SELECT public.fail_document_upload(
              '{failure_intent}', '00000000-0000-0000-0000-000000000221', 'expired_lease'
            );
            """,
            expect_success=False,
        )
        assert scalar(
            f"SELECT status FROM public.upload_intents WHERE id = '{failure_intent}';"
        ) == "processing"
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.claim_document_upload(
              '{failure_intent}', '{owner_a}', '00000000-0000-0000-0000-000000000223', 120
            );
            SELECT public.fail_document_upload(
              '{failure_intent}', '00000000-0000-0000-0000-000000000223', 'parser_failed'
            );
            """
        )
        assert scalar(
            f"SELECT status || ':' || error_code FROM public.upload_intents "
            f"WHERE id = '{failure_intent}';"
        ) == "failed:parser_failed"
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{failure_intent}');
            """
        ) == "f"
        psql(
            f"""
            UPDATE public.upload_intents
            SET expires_at = now() - interval '1 minute'
            WHERE id = '{failure_intent}';
            """
        )
        psql(
            f"""
            UPDATE public.documents
            SET source_bytes = 1
            WHERE owner_key = '{owner_a}'
              AND source_key LIKE 'synthetic/%capacity-source-%';
            """
        )
        newer_intent = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT intent_id FROM public.create_document_upload_intent(
              '{failure_course}', '{failure_document}', '{uuid4()}',
              'newer.pdf', 'application/pdf', 1
            );
            """
        )
        assert scalar(
            f"SELECT ingestion_status FROM public.documents WHERE id = '{failure_document}';"
        ) == "uploading"
        psql(
            f"""
            SET ROLE service_role;
            DELETE FROM storage.objects
            WHERE bucket_id = 'smartcampus-documents' AND name = '{failure_key}';
            SELECT public.release_expired_document_upload('{failure_intent}');
            """
        )
        assert scalar(
            f"SELECT status || ':' || (object_absent_at IS NOT NULL) "
            f"FROM public.upload_intents WHERE id = '{failure_intent}';"
        ) == "expired:true"
        assert scalar(
            f"SELECT ingestion_status FROM public.documents WHERE id = '{failure_document}';"
        ) == "uploading"
        old_intent_snapshot = scalar(
            f"""
            SELECT status || ':' || capacity_bytes || ':' || object_absent_at::text || ':' || updated_at::text
            FROM public.upload_intents WHERE id = '{failure_intent}';
            """
        )
        document_snapshot = scalar(
            f"""
            SELECT ingestion_status
            FROM public.documents WHERE id = '{failure_document}';
            """
        )
        newer_intent_snapshot = scalar(
            f"""
            SELECT status || ':' || updated_at::text
            FROM public.upload_intents WHERE id = '{newer_intent}';
            """
        )
        charged_capacity = scalar(
            f"""
            SELECT coalesce(sum(capacity_bytes), 0)
            FROM public.upload_intents
            WHERE owner_key = '{owner_a}'
              AND status IN ('reserved', 'uploading', 'processing', 'failed');
            """
        )
        assert charged_capacity == "10000000"
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{failure_intent}');
            """
        ) == "f"
        assert scalar(
            f"""
            SELECT status || ':' || capacity_bytes || ':' || object_absent_at::text || ':' || updated_at::text
            FROM public.upload_intents WHERE id = '{failure_intent}';
            """
        ) == old_intent_snapshot
        assert scalar(
            f"""
            SELECT ingestion_status
            FROM public.documents WHERE id = '{failure_document}';
            """
        ) == document_snapshot
        assert scalar(
            f"""
            SELECT status || ':' || updated_at::text
            FROM public.upload_intents WHERE id = '{newer_intent}';
            """
        ) == newer_intent_snapshot
        assert scalar(
            f"""
            SELECT coalesce(sum(capacity_bytes), 0)
            FROM public.upload_intents
            WHERE owner_key = '{owner_a}'
              AND status IN ('reserved', 'uploading', 'processing', 'failed');
            """
        ) == charged_capacity
        psql(
            f"""
            UPDATE public.upload_intents
            SET expires_at = now() - interval '1 minute'
            WHERE id = '{newer_intent}';
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{newer_intent}');
            """
        )
        assert scalar(
            f"SELECT ingestion_status FROM public.documents WHERE id = '{failure_document}';"
        ) == "pending"
        psql(
            f"""
            UPDATE public.upload_intents
            SET object_absent_at = NULL
            WHERE id = '{failure_intent}';
            UPDATE public.upload_admission_receipts
            SET admitted_at = now() - interval '1 day',
                almaty_day = ((now() - interval '1 day') at time zone 'Asia/Almaty')::date
            WHERE owner_key = '{owner_a}';
            """
        )
        legacy_successor_intent = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT intent_id FROM public.create_document_upload_intent(
              '{failure_course}', '{failure_document}', '{uuid4()}',
              'legacy-successor.pdf', 'application/pdf', 1
            );
            """
        )
        assert scalar(
            f"SELECT ingestion_status FROM public.documents WHERE id = '{failure_document}';"
        ) == "uploading"
        legacy_charge_query = f"""
            SELECT coalesce(sum(intent.capacity_bytes), 0)
            FROM public.upload_intents intent
            WHERE intent.owner_key = '{owner_a}'
              AND (
                intent.status IN ('reserved', 'uploading', 'processing', 'failed')
                OR (
                  intent.status = 'expired'
                  AND (
                    intent.object_absent_at IS NULL
                    OR EXISTS (
                      SELECT 1 FROM storage.objects object
                      WHERE object.bucket_id = intent.bucket_id
                        AND object.name = intent.object_key
                    )
                  )
                )
              );
        """
        assert scalar(legacy_charge_query) == "20000000"
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{failure_intent}');
            """
        ) == "t"
        assert scalar(
            f"SELECT status || ':' || (object_absent_at IS NOT NULL) "
            f"FROM public.upload_intents WHERE id = '{failure_intent}';"
        ) == "expired:true"
        assert scalar(
            f"SELECT status FROM public.upload_intents WHERE id = '{legacy_successor_intent}';"
        ) == "reserved"
        assert scalar(
            f"SELECT ingestion_status FROM public.documents WHERE id = '{failure_document}';"
        ) == "uploading"
        assert scalar(legacy_charge_query) == "10000000"
        legacy_old_intent_snapshot = scalar(
            f"""
            SELECT status || ':' || capacity_bytes || ':' || object_absent_at::text || ':' || updated_at::text
            FROM public.upload_intents WHERE id = '{failure_intent}';
            """
        )
        legacy_successor_snapshot = scalar(
            f"""
            SELECT status || ':' || updated_at::text
            FROM public.upload_intents WHERE id = '{legacy_successor_intent}';
            """
        )
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{failure_intent}');
            """
        ) == "f"
        assert scalar(
            f"""
            SELECT status || ':' || capacity_bytes || ':' || object_absent_at::text || ':' || updated_at::text
            FROM public.upload_intents WHERE id = '{failure_intent}';
            """
        ) == legacy_old_intent_snapshot
        assert scalar(
            f"SELECT status || ':' || updated_at::text "
            f"FROM public.upload_intents WHERE id = '{legacy_successor_intent}';"
        ) == legacy_successor_snapshot
        assert scalar(
            f"SELECT ingestion_status FROM public.documents WHERE id = '{failure_document}';"
        ) == "uploading"
        assert scalar(legacy_charge_query) == "10000000"
        psql(
            f"""
            UPDATE public.upload_intents
            SET expires_at = now() - interval '1 minute'
            WHERE id = '{legacy_successor_intent}';
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{legacy_successor_intent}');
            """
        )
        assert scalar(
            f"SELECT ingestion_status FROM public.documents WHERE id = '{failure_document}';"
        ) == "pending"
        stored_document_ids = ", ".join(f"'{document_id}'" for document_id in stored_documents)
        psql(
            f"""
            UPDATE public.documents
            SET source_bucket = null, source_key = null, source_bytes = null,
                source_sha256 = null, source_format = null, page_count = null,
                ingestion_status = 'pending'
            WHERE id IN ({stored_document_ids});
            """
        )
        psql(
            f"""
            UPDATE public.upload_intents
            SET created_at = now() - interval '1 day'
            WHERE owner_key = '{owner_a}';
            UPDATE public.upload_admission_receipts
            SET admitted_at = now() - interval '1 day',
                almaty_day = ((now() - interval '1 day') at time zone 'Asia/Almaty')::date
            WHERE owner_key = '{owner_a}';
            DO $$
            BEGIN
              IF to_regclass('public.upload_processing_attempts') IS NOT NULL THEN
                UPDATE public.upload_processing_attempts
                SET almaty_day = (now() at time zone 'Asia/Almaty')::date - 1
                WHERE owner_key = '{owner_a}';
              END IF;
            END $$;
            """
        )

        owner_c = str(uuid4())
        psql(
            f"""
            INSERT INTO auth.users(id, raw_user_meta_data)
            VALUES ('{owner_c}', '{{"name":"Synthetic C"}}');
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_c}';
            SELECT public.accept_current_user_consent('privacy-v3');
            SELECT public.create_owned_course('Capacity course');
            """
        )
        course_c = scalar(
            f"SELECT id FROM public.courses WHERE owner_key = '{owner_c}';"
        )
        document_c = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_c}';
            SELECT public.create_owned_document('{course_c}', 'Capacity document');
            """
        )
        psql(
            """
            DO $$
            DECLARE
              v_owner uuid;
              v_course uuid;
              v_document uuid;
              n integer;
            BEGIN
              FOR n IN 1..69 LOOP
                v_owner := md5('global-capacity-owner-' || n)::uuid;
                v_course := gen_random_uuid();
                v_document := gen_random_uuid();
                INSERT INTO auth.users(id, raw_user_meta_data)
                VALUES (v_owner, jsonb_build_object('name', 'Capacity fixture ' || n));
                INSERT INTO public.courses(owner_key, id, title)
                VALUES (v_owner, v_course, 'Capacity fixture');
                INSERT INTO public.documents(
                  owner_key, id, course_id, title, source_bucket, source_key,
                  source_bytes, source_sha256, source_format, page_count, ingestion_status
                ) VALUES (
                  v_owner, v_document, v_course, 'Capacity fixture',
                  'smartcampus-documents', 'synthetic/global/' || n || '.pdf',
                  case when n = 69 then 9999968 else 10000000 end,
                  repeat('c', 64), 'pdf', 1, 'ready'
                );
              END LOOP;
            END $$;
            """
        )
        assert scalar(
            "SELECT sum(source_bytes) FROM public.documents WHERE source_key like 'synthetic/global/%';"
        ) == "689999968"
        global_operations = [str(uuid4()), str(uuid4())]
        global_candidates = [
            (owner_a, other_course, other_course_document),
            (owner_c, course_c, document_c),
        ]
        global_results = [None, None]
        global_barrier = threading.Barrier(2)

        def reserve_global_slot(index):
            owner, course, document = global_candidates[index]
            global_barrier.wait()
            global_results[index] = psql(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner}';
                SELECT * FROM public.create_document_upload_intent(
                  '{course}', '{document}', '{global_operations[index]}',
                  'global-{index}.pdf', 'application/pdf', 1
                );
                """,
                expect_success=None,
            )

        global_workers = [
            threading.Thread(target=reserve_global_slot, args=(index,))
            for index in range(2)
        ]
        for worker in global_workers:
            worker.start()
        for worker in global_workers:
            worker.join()
        assert sum(result.returncode == 0 for result in global_results) == 1, [
            result.stdout + result.stderr for result in global_results
        ]
        assert sum("global_storage_quota_reached" in result.stderr for result in global_results) == 1
        accepted_global_operation = next(
            operation
            for operation, result in zip(global_operations, global_results)
            if result.returncode == 0
        )
        assert scalar(
            """
            SELECT coalesce(sum(source_bytes), 0) +
              (SELECT coalesce(sum(capacity_bytes), 0)
               FROM public.upload_intents
               WHERE status IN ('reserved', 'uploading', 'processing', 'failed'))
            FROM public.documents WHERE source_key IS NOT NULL;
            """
        ) == "700000000"
        global_intent = scalar(
            f"SELECT id FROM public.upload_intents WHERE operation_id = '{accepted_global_operation}';"
        )
        psql(
            f"""
            UPDATE public.upload_intents SET expires_at = now() - interval '1 minute'
            WHERE id = '{global_intent}';
            SET ROLE service_role;
            SELECT public.release_expired_document_upload('{global_intent}');
            """
        )
        assert scalar(
            f"SELECT object_absent_at IS NOT NULL FROM public.upload_intents "
            f"WHERE id = '{global_intent}';"
        ) == "t"
        psql(
            f"""
            DELETE FROM auth.users WHERE id = '{owner_c}';
            DELETE FROM auth.users
            WHERE id IN (
              SELECT md5('global-capacity-owner-' || n)::uuid
              FROM generate_series(1, 69) n
            );
            """
        )

        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT status || ':' || coalesce(lease_token::text, 'null')
            FROM public.complete_document_upload(
              '{upload_id}', '00000000-0000-0000-0000-000000000000',
              32, repeat('a', 64), 'pdf', 1,
              '[{{"locator":"page:1","excerpt":"Retry must not replace the completed chunk"}}]'::jsonb
            );
            """
        ) == "ready:null"
        assert scalar(
            f"""
            SELECT excerpt FROM public.document_chunks
            WHERE document_id = '{document_for_upload}' AND chunk_index = 0;
            """
        ) == "Verified synthetic PDF text"
        assert scalar(
            f"""
            SELECT ingestion_status || ':' || source_format || ':' || source_bytes
            FROM public.documents WHERE id = '{document_for_upload}';
            """
        ) == "ready:pdf:32"
        assert scalar(
            f"""
            SELECT status || ':' || actual_bytes FROM public.upload_intents
            WHERE id = '{upload_id}';
            """
        ) == "ready:32"
        assert scalar(
            f"""
            SELECT locator || ':' || excerpt FROM public.document_chunks
            WHERE document_id = '{document_for_upload}' AND chunk_index = 0;
            """
        ) == "page:1:Verified synthetic PDF text"
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.complete_document_upload(
              '{upload_id}', '00000000-0000-0000-0000-000000000201',
              32, repeat('a', 64), 'pdf', 1,
              '[{{"locator":"page:1","excerpt":"Verified synthetic PDF text"}}]'::jsonb
            );
            """
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT locator || ':' || excerpt FROM public.read_context(
              '{course_a}', 'Verified synthetic PDF text', 4
            ) LIMIT 1;
            """
        ) == "page:1:Verified synthetic PDF text"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT count(*) FROM public.read_context(
              '{course_a}', 'Verified synthetic PDF text', 4
            );
            """
        ) == "0"
        original_document_title = scalar(
            f"SELECT title FROM public.documents WHERE id = '{document_for_upload}';"
        )
        data_ops_fixtures = json.loads(
            (ROOT / "contracts/DATA_OPS_V2_FIXTURES.json").read_text()
        )
        read_context_fixture = data_ops_fixtures["rpcs"]["read_context"]["success"][0]
        psql(
            f"""
            UPDATE public.documents SET title = 'Exam guide'
            WHERE id = '{document_for_upload}';
            INSERT INTO public.document_chunks(
              id, owner_key, document_id, chunk_index, locator, excerpt
            ) VALUES (
              '{read_context_fixture["chunk_id"]}', '{owner_a}',
              '{document_for_upload}', 1,
              'page:3', 'Synthetic retrieval excerpt.'
            );
            """
        )
        sql_read_context = json.loads(
            scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_a}';
                SELECT row_to_json(context)::text
                FROM public.read_context(
                  '{course_a}', 'Synthetic retrieval excerpt', 4
                ) context
                LIMIT 1;
                """
            )
        )
        expected_read_context = {
            **read_context_fixture,
            "document_id": document_for_upload,
            "course_id": course_a,
        }
        assert sql_read_context == expected_read_context
        assert isinstance(sql_read_context["rank"], (int, float))
        assert sql_read_context["rank"] > 0
        psql(
            f"""
            DELETE FROM public.document_chunks
            WHERE document_id = '{document_for_upload}' AND chunk_index = 1;
            UPDATE public.documents SET title = '{original_document_title}'
            WHERE id = '{document_for_upload}';
            """
        )

        locale_document = spare_document
        inactive_document = scalar(
            f"""
            SELECT id FROM public.documents
            WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
              AND id NOT IN ('{document_for_upload}', '{locale_document}')
              AND ingestion_status = 'pending'
            ORDER BY id LIMIT 1;
            """
        )
        deleted_document = scalar(
            f"""
            SELECT id FROM public.documents
            WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
              AND id NOT IN (
                '{document_for_upload}', '{locale_document}', '{inactive_document}'
              )
              AND ingestion_status = 'pending'
            ORDER BY id LIMIT 1;
            """
        )
        retrieval_chunks = [
            (locale_document, 1, "locale-en-1", "Internationalization fallback candidate 1."),
            (locale_document, 2, "locale-en-2", "Internationalization fallback candidate 2."),
            (locale_document, 3, "locale-en-3", "Internationalization fallback candidate 3."),
            (locale_document, 4, "locale-en-4", "Internationalization fallback candidate 4."),
            (locale_document, 5, "locale-en-5", "Internationalization fallback candidate 5."),
            (locale_document, 6, "locale-ru", "Международный поиск с русским запросом."),
            (locale_document, 7, "locale-kk", "Университеттік материалдардағы іздеу."),
            (other_course_document, 0, "other-course", "crosscourseonly marker"),
            (inactive_document, 0, "inactive-document", "inactiveonlyword"),
            (deleted_document, 0, "deleted-document", "deletedonlyword"),
        ]
        chunk_values = ",\n".join(
            f"('{owner_a}', '{document_id}', {chunk_index}, '{locator}', '{excerpt}')"
            for document_id, chunk_index, locator, excerpt in retrieval_chunks
        )
        psql(
            f"""
            UPDATE public.documents SET ingestion_status = 'ready'
            WHERE id = '{locale_document}';
            UPDATE public.documents SET ingestion_status = 'ready'
            WHERE id = '{other_course_document}';
            UPDATE public.documents SET ingestion_status = 'ready'
            WHERE id = '{deleted_document}';
            INSERT INTO public.document_chunks(
              owner_key, document_id, chunk_index, locator, excerpt
            ) VALUES {chunk_values};
            UPDATE public.documents
            SET deleted_at = clock_timestamp()
            WHERE id = '{deleted_document}';
            """
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT count(*) || ':' || bool_and(locator LIKE 'locale-en-%')
            FROM public.read_context('{course_a}', 'internation', 4);
            """
        ) == "4:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT locator FROM public.read_context('{course_a}', 'междунаро', 4);
            """
        ) == "locale-ru"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT locator FROM public.read_context('{course_a}', 'университет', 4);
            """
        ) == "locale-kk"
        for excluded_term in ("crosscourseonly", "inactiveonlyword", "deletedonlyword"):
            assert scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_a}';
                SELECT count(*) FROM public.read_context('{course_a}', '{excluded_term}', 4);
                """
            ) == "0"
        psql(
            f"""
            UPDATE public.documents
            SET ingestion_status = 'pending', deleted_at = null
            WHERE id = '{deleted_document}';
            UPDATE public.documents SET ingestion_status = 'pending'
            WHERE id = '{locale_document}';
            DELETE FROM public.document_chunks
            WHERE locator LIKE 'locale-%'
               OR locator IN ('other-course', 'inactive-document', 'deleted-document');
            """
        )

        concurrent_operation = str(uuid4())
        reservation_results = []
        reservation_barrier = threading.Barrier(2)

        def reserve_same_operation():
            reservation_barrier.wait()
            reservation_results.append(
                psql(
                    f"""
                    SET ROLE service_role;
                    SELECT * FROM public.reserve_ai(
                      '{concurrent_operation}', 'registered', '{owner_a}', 500
                    );
                    """
                ).stdout.strip().splitlines()[-1].split("|")[-1]
            )

        reservation_workers = [
            threading.Thread(target=reserve_same_operation) for _ in range(2)
        ]
        for worker in reservation_workers:
            worker.start()
        for worker in reservation_workers:
            worker.join()
        assert sorted(reservation_results) == ["f", "t"]
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT created FROM public.reserve_ai(
              '{concurrent_operation}', 'registered', '{owner_a}', 500
            );
            """
        ) == "f"
        psql(
            f"""
            UPDATE public.ai_usage_ledger
            SET created_at = now() - interval '2 minutes'
            WHERE actor_class = 'registered' AND subject_key = '{owner_a}';
            """
        )
        extra_operations = [str(uuid4()) for _ in range(3)]
        for operation in extra_operations:
            psql(
                f"""
                SET ROLE service_role;
                SELECT * FROM public.reserve_ai(
                  '{operation}', 'registered', '{owner_a}', 500
                );
                """
            )
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{uuid4()}', 'registered', '{owner_a}', 500
            );
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{uuid4()}', 'registered', '{owner_a}', 500
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            UPDATE public.ai_usage_ledger
            SET created_at = now() - interval '2 minutes'
            WHERE actor_class = 'registered' AND subject_key = '{owner_a}';
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{uuid4()}', 'registered', '{owner_a}', 500
            );
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{uuid4()}', 'registered', '{owner_a}', 500
            );
            """,
            expect_success=False,
        )
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.begin_ai_send('{concurrent_operation}');
            """
        ) == "t"
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.begin_ai_send('{concurrent_operation}');
            """
        ) == "f"
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.settle_ai(
              '{concurrent_operation}', 400, 'success', false
            );
            """
        )
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT charged_tokens FROM public.settle_ai(
              '{concurrent_operation}', 900, 'retry', false
            );
            """
        ) == "400"

        expired_reservation = str(uuid4())
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{expired_reservation}', 'ops', '{uuid4()}', 100
            );
            RESET ROLE;
            UPDATE public.ai_usage_ledger
            SET reservation_expires_at = clock_timestamp() - interval '1 second'
            WHERE operation_id = '{expired_reservation}';
            """
        )
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.begin_ai_send('{expired_reservation}');
            """
        ) == "f"
        assert scalar(
            f"""
            SELECT state FROM public.ai_usage_ledger
            WHERE operation_id = '{expired_reservation}';
            """
        ) == "rejected"

        dispatch_subject = str(uuid4())
        demo_previous_operation = str(uuid4())
        dispatch_operation = str(uuid4())
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{dispatch_operation}', 'demo', '{dispatch_subject}', 100
            );
            RESET ROLE;
            INSERT INTO public.ai_usage_ledger(
              operation_id, actor_class, subject_key, almaty_day,
              reserved_tokens, charged_tokens, state, created_at,
              reservation_expires_at, send_started_at, settled_at
            ) VALUES
          ('{demo_previous_operation}', 'demo', '{dispatch_subject}',
               (clock_timestamp() at time zone 'Asia/Almaty')::date,
               100, 100, 'settled', clock_timestamp() - interval '2 hours',
               clock_timestamp() - interval '90 minutes',
               clock_timestamp() - interval '30 minutes', clock_timestamp());
            UPDATE public.ai_usage_ledger
            SET almaty_day = (clock_timestamp() at time zone 'Asia/Almaty')::date - 1,
                dispatch_almaty_day = (clock_timestamp() at time zone 'Asia/Almaty')::date - 1
            WHERE operation_id = '{demo_previous_operation}';
            """
        )
        dispatch_result = psql(
            f"""
            SET ROLE service_role;
            SELECT public.begin_ai_send('{dispatch_operation}');
            """,
            expect_success=False,
        )
        assert "demo_hourly_quota_reached" in dispatch_result.stderr
        assert any(
            error["message"] in dispatch_result.stderr
            for error in data_ops_fixtures["rpcs"]["begin_ai_send"]["errors"]
        )
        psql(
            f"""
            UPDATE public.ai_usage_ledger
            SET created_at = clock_timestamp() - interval '2 hours',
                reservation_expires_at = clock_timestamp() + interval '1 hour'
            WHERE operation_id = '{dispatch_operation}';
            """
        )
        demo_admission = psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{uuid4()}', 'demo', '{dispatch_subject}', 100
            );
            """,
            expect_success=False,
        )
        assert "demo_hourly_quota_reached" in demo_admission.stderr

        boundary_subject = str(uuid4())
        boundary_operation = str(uuid4())
        previous_dispatches = [str(uuid4()) for _ in range(6)]
        previous_dispatch_values = ",\n".join(
            f"('{operation}', 'registered', '{boundary_subject}', "
            "(clock_timestamp() at time zone 'Asia/Almaty')::date - 1, "
            "100, 100, 'settled', clock_timestamp() - interval '2 hours', "
            "clock_timestamp() - interval '1 hour', "
            "clock_timestamp() - interval '90 minutes', "
            "clock_timestamp() - interval '85 minutes', "
            "(clock_timestamp() at time zone 'Asia/Almaty')::date)"
            for operation in previous_dispatches
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{boundary_operation}', 'registered', '{boundary_subject}', 100
            );
            RESET ROLE;
            INSERT INTO public.ai_usage_ledger(
              operation_id, actor_class, subject_key, almaty_day,
              reserved_tokens, charged_tokens, state, created_at,
              reservation_expires_at, send_started_at, settled_at,
              dispatch_almaty_day
            ) VALUES {previous_dispatch_values};
            UPDATE public.ai_usage_ledger
            SET almaty_day = almaty_day - 1, created_at = created_at - interval '2 days'
            WHERE operation_id = '{boundary_operation}';
            """
        )
        boundary_dispatch = psql(
            f"""
            SET ROLE service_role;
            SELECT public.begin_ai_send('{boundary_operation}');
            """,
            expect_success=False,
        )
        assert "ai_quota_reached" in boundary_dispatch.stderr
        boundary_admission = psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{uuid4()}', 'registered', '{boundary_subject}', 100
            );
            """,
            expect_success=False,
        )
        assert "ai_quota_reached" in boundary_admission.stderr
        assert scalar(
            f"""
            SELECT (SELECT count(*) FROM public.ai_usage_ledger
                    WHERE subject_key = '{boundary_subject}'
                      AND dispatch_almaty_day = (clock_timestamp() at time zone 'Asia/Almaty')::date)
                   || ':' ||
                   (SELECT almaty_day < (clock_timestamp() at time zone 'Asia/Almaty')::date
                    FROM public.ai_usage_ledger
                    WHERE operation_id = '{boundary_operation}');
            """
        ) == "6:true"
        assert scalar(
            f"SELECT state FROM public.ai_usage_ledger WHERE operation_id = '{dispatch_operation}';"
        ) == "reserved"
        psql(
            f"""
            UPDATE public.ai_usage_ledger
            SET created_at = clock_timestamp() - interval '2 minutes',
                dispatch_almaty_day = CASE
                  WHEN state in ('sending', 'uncertain', 'settled')
                    THEN (clock_timestamp() at time zone 'Asia/Almaty')::date - 1
                  ELSE null
                END,
                send_started_at = CASE
                  WHEN state in ('sending', 'uncertain', 'settled')
                    THEN clock_timestamp() - interval '2 minutes'
                  ELSE send_started_at
                END
            WHERE actor_class = 'demo' AND subject_key = '{dispatch_subject}';
            """
        )
        rolling_operation = str(uuid4())
        rolling_subject = str(uuid4())
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{rolling_operation}', 'registered', '{rolling_subject}', 100
            );
            RESET ROLE;
            INSERT INTO public.ai_usage_ledger(
              operation_id, actor_class, subject_key, almaty_day,
              reserved_tokens, charged_tokens, state, created_at,
              reservation_expires_at, send_started_at, settled_at
            ) VALUES
              {", ".join(
                  f"('{uuid4()}', 'registered', '{uuid4()}', "
                  "(clock_timestamp() at time zone 'Asia/Almaty')::date - 1, "
                  "100, 100, 'settled', clock_timestamp(), clock_timestamp(), "
                  "clock_timestamp(), clock_timestamp())"
                  for _ in range(4)
              )};
            """
        )
        rolling_result = psql(
            f"""
            SET ROLE service_role;
            SELECT public.begin_ai_send('{rolling_operation}');
            """,
            expect_success=False,
        )
        assert "ai_quota_reached" in rolling_result.stderr
        assert scalar(
            f"SELECT state FROM public.ai_usage_ledger WHERE operation_id = '{rolling_operation}';"
        ) == "reserved"
        psql(
            f"""
            UPDATE public.ai_usage_ledger
            SET created_at = clock_timestamp() - interval '2 minutes'
            WHERE operation_id = '{rolling_operation}';
            """
        )
        rolling_admission = psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{uuid4()}', 'registered', '{uuid4()}', 100
            );
            """,
            expect_success=False,
        )
        assert "ai_quota_reached" in rolling_admission.stderr
        psql(
            f"""
            UPDATE public.ai_usage_ledger
            SET almaty_day = (clock_timestamp() at time zone 'Asia/Almaty')::date - 1,
                dispatch_almaty_day = CASE
                  WHEN dispatch_almaty_day IS NOT NULL
                    THEN (clock_timestamp() at time zone 'Asia/Almaty')::date - 1
                  ELSE null
                END,
                created_at = clock_timestamp() - interval '1 day',
                send_started_at = CASE
                  WHEN send_started_at IS NOT NULL
                    THEN clock_timestamp() - interval '1 day'
                  ELSE null
                END,
                settled_at = CASE
                  WHEN settled_at IS NOT NULL
                    THEN clock_timestamp() - interval '1 day'
                  ELSE null
                END
            WHERE state <> 'rejected';
            """
        )
        assert scalar(
            """
            SELECT count(*) || ':' ||
                   coalesce(sum(case when state in ('reserved', 'sending')
                                     then reserved_tokens else charged_tokens end), 0)
            FROM public.ai_usage_ledger ledger
            WHERE ledger.state <> 'rejected'
              AND ((ledger.state = 'reserved'
                    AND ledger.created_at >= clock_timestamp() - interval '1 minute')
                   OR ledger.send_started_at >= clock_timestamp() - interval '1 minute');
            """
        ) == "0:0"

        concurrent_subject = str(uuid4())
        concurrent_overage_ops = [str(uuid4()) for _ in range(3)]
        for operation in concurrent_overage_ops[:2]:
            psql(
                f"""
                SET ROLE service_role;
                SELECT * FROM public.reserve_ai(
                  '{operation}', 'ops', '{concurrent_subject}', 100
                );
                SELECT public.begin_ai_send('{operation}');
                """
            )
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{concurrent_overage_ops[2]}', 'ops', '{concurrent_subject}', 100
            );
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.begin_ai_send('{concurrent_overage_ops[2]}');
            """,
            expect_success=False,
        )
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT charged_tokens || ':' || overage_tokens || ':' || overage_status
            FROM public.settle_ai('{concurrent_overage_ops[0]}', 500, 'success', false);
            """
        ) == "500:400:pending"
        expected_overage_reconciliation = dict(
            data_ops_fixtures["rpcs"]["reconcile_ai_overage"]["success"][0]
        )
        expected_overage_reconciliation["operation_id"] = concurrent_overage_ops[0]
        actual_overage_reconciliation = json.loads(
            scalar(
                f"""
                SET ROLE service_role;
                SELECT row_to_json(reconciled)::text
                FROM public.reconcile_ai_overage(
                  '{concurrent_overage_ops[0]}', 'provider_bill_reconciled'
                ) reconciled;
                """
            )
        )
        assert actual_overage_reconciliation == expected_overage_reconciliation
        assert scalar(
            f"""
            SELECT overage_reconciliation_code
            FROM public.ai_usage_ledger
            WHERE operation_id = '{concurrent_overage_ops[0]}';
            """
        ) == "provider_bill_reconciled"

        admission_operation = str(uuid4())
        admission_identity = str(uuid4())
        signup_fixture = data_ops_fixtures["rpcs"]["reserve_signup"]
        actual_signup_admission = json.loads(
            scalar(
                f"""
                SET ROLE service_role;
                SELECT row_to_json(admission)::text
                FROM public.reserve_signup(
                  '{admission_operation}', '{admission_identity}'
                ) admission;
                """
            )
        )
        assert actual_signup_admission == signup_fixture["success"][0]
        actual_signup_replay = json.loads(
            scalar(
                f"""
                SET ROLE service_role;
                SELECT row_to_json(admission)::text
                FROM public.reserve_signup(
                  '{admission_operation}', '{admission_identity}'
                ) admission;
                """
            )
        )
        assert actual_signup_replay == signup_fixture["terminal_replay"][0]

        psql(
            f"""
            UPDATE public.upload_intents
            SET created_at = now() - interval '1 day'
            WHERE owner_key = '{owner_a}';
            UPDATE public.upload_admission_receipts
            SET admitted_at = now() - interval '1 day',
                almaty_day = ((now() - interval '1 day') at time zone 'Asia/Almaty')::date
            WHERE owner_key = '{owner_a}';
            """
        )
        other_pending_documents = [
            line
            for line in psql(
                f"""
                SELECT id FROM public.documents
                WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
                  AND ingestion_status = 'pending'
                  AND id <> '{spare_document}'
                ORDER BY id;
                """
            ).stdout.splitlines()
            if len(line) == 36
        ]
        capacity_documents = [spare_document] + other_pending_documents
        assert len(capacity_documents) == 4
        capacity_sizes = [10000000, 10000000, 10000000]
        capacity_intents = []
        for document_id, reserved_bytes in zip(capacity_documents, capacity_sizes):
            capacity_intents.append(
                scalar(
                    f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_a}';
                    SELECT intent_id FROM public.create_document_upload_intent(
                      '{course_a}', '{document_id}', '{uuid4()}',
                      'capacity-{len(capacity_intents)}.pdf', 'application/pdf',
                      {reserved_bytes}
                    );
                    """
                )
            )
        assert scalar(
            f"""
            SELECT coalesce(sum(source_bytes), 0) +
              (SELECT coalesce(sum(capacity_bytes), 0) FROM public.upload_intents
               WHERE owner_key = '{owner_a}'
                 AND status IN ('reserved', 'uploading', 'processing', 'failed'))
            FROM public.documents
            WHERE owner_key = '{owner_a}' AND source_key IS NOT NULL;
            """
        ) == "30000032"
        rejected_capacity = psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_document_upload_intent(
              '{course_a}', '{capacity_documents[3]}', '{uuid4()}',
              'over-cap.pdf', 'application/pdf', 1
            );
            """,
            expect_success=None,
        )
        assert "user_storage_quota_reached" in rejected_capacity.stderr
        psql(
            f"""
            INSERT INTO public.upload_intents(
              operation_id, owner_key, course_id, document_id, bucket_id, object_key,
              original_filename, media_type, reserved_bytes
            ) VALUES (
              '{uuid4()}', '{owner_a}', '{course_a}', '{capacity_documents[0]}',
              'smartcampus-documents', '{owner_a}/{course_a}/{uuid4()}.pdf',
              'over-cap.pdf', 'application/pdf', 1
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            INSERT INTO public.upload_processing_attempts(
              lease_token, intent_id, owner_key, almaty_day
            )
            SELECT md5('seed-attempt-' || n)::uuid, md5('seed-intent-' || n)::uuid,
              null, (now() at time zone 'Asia/Almaty')::date
            FROM generate_series(1, 37) n;
            """
        )
        lease_one, lease_two, lease_three, lease_four = [str(uuid4()) for _ in range(4)]
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.claim_document_upload(
              '{capacity_intents[0]}', '{owner_a}', '{lease_one}', 120
            );
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.claim_document_upload(
              '{capacity_intents[1]}', '{owner_a}', '{lease_two}', 120
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            UPDATE public.upload_intents
            SET lease_expires_at = now() - interval '1 second'
            WHERE id = '{capacity_intents[0]}';
            SET ROLE service_role;
            SELECT public.claim_document_upload(
              '{capacity_intents[1]}', '{owner_a}', '{lease_two}', 120
            );
            """
        )
        psql(
            f"""
            UPDATE public.upload_intents
            SET lease_expires_at = now() - interval '1 second'
            WHERE id = '{capacity_intents[1]}';
            SET ROLE service_role;
            SELECT public.claim_document_upload(
              '{capacity_intents[2]}', '{owner_a}', '{lease_three}', 120
            );
            """
        )
        psql(
            f"""
            UPDATE public.upload_intents
            SET lease_expires_at = now() - interval '1 second'
            WHERE id = '{capacity_intents[2]}';
            SET ROLE service_role;
            SELECT public.claim_document_upload(
              '{capacity_intents[2]}', '{owner_a}', '{lease_four}', 120
            );
            """,
            expect_success=False,
        )

        grounded_thread = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.threads(owner_key, course_id, title)
            VALUES ('{owner_a}', '{course_a}', 'Grounded metrics fixture')
            RETURNING id;
            """
        )
        grounded_chunk = scalar(
            f"""
            SELECT id FROM public.document_chunks
            WHERE document_id = '{document_for_upload}' AND deleted_at IS NULL
            ORDER BY chunk_index LIMIT 1;
            """
        )
        grounded_messages = []
        for answer in ("Grounded answer one", "Grounded answer two", "Grounded answer three"):
            grounded_messages.append(
                scalar(
                    f"""
                    INSERT INTO public.messages(owner_key, thread_id, role, content)
                    VALUES ('{owner_a}', '{grounded_thread}', 'assistant', '{answer}')
                    RETURNING id;
                    """
                )
            )
        psql(
            f"""
            INSERT INTO public.message_citations(owner_key, message_id, chunk_id, document_id)
            VALUES
              ('{owner_a}', '{grounded_messages[0]}', '{grounded_chunk}', '{document_for_upload}'),
              ('{owner_a}', '{grounded_messages[1]}', '{grounded_chunk}', '{document_for_upload}'),
              ('{owner_a}', '{grounded_messages[2]}', '{grounded_chunk}', '{document_for_upload}');
            """
        )

        register_workspace_account(release_test_workspace, owner_a)
        register_workspace_account(release_test_workspace, owner_b)
        # The course was produced before any analytics call. Both memberships
        # are valid, but only the independently recorded source release is valid.
        register_release("00000000-0000-0000-0000-000000000093", "release-next")
        register_workspace_account("00000000-0000-0000-0000-000000000093", owner_a)
        first_other_scope = psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '{uuid4()}', 'course_created', '{owner_a}', null,
              'release-next', 'live', null, '{course_a}'
            );
            """, expect_success=False)
        assert "operation_scope_conflict" in first_other_scope.stderr
        assert scalar(f"""
            SELECT release_id FROM public.product_source_release_evidence
            WHERE source_kind='courses' AND source_key='{course_a}';
        """) == "release-test"
        rate_op = str(uuid4())
        # Producer and telemetry are separate operations. A true limiter
        # refusal need not have a successful AI reservation in the ledger.
        rate_probe = psql(f"""
            BEGIN;
            SET LOCAL ROLE service_role;
            SELECT public.record_live_rate_limit_source('{rate_op}','{owner_a}','request_quota');
            SELECT public.append_event('{rate_op}','rate_limited','{owner_a}',null,
                                       'release-test','live','request_quota',null);
            RESET ROLE;
            SELECT 'denial:' || (e.occurred_at=r.occurred_at)::text
            FROM public.product_events e JOIN public.live_rate_limit_receipts r USING(operation_id)
            WHERE r.operation_id='{rate_op}';
            ROLLBACK;
        """)
        assert "denial:true" in rate_probe.stdout
        event_ids = {}
        for event_type, operation, activity in (
            ("course_created", "00000000-0000-0000-0000-000000000301", course_a),
            ("document_ready", "00000000-0000-0000-0000-000000000302", document_for_upload),
            ("grounded_chat", "00000000-0000-0000-0000-000000000303", grounded_messages[0]),
        ):
            event_ids[event_type] = scalar(
                f"""
                SET ROLE service_role;
                SELECT public.append_event(
                  '{operation}', '{event_type}', '{owner_a}', null,
                  'release-test', 'live', null, '{activity}'
                );
                """
            )
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000301',
              'course_created', '{owner_a}', null, 'release-test', 'live', null, '{course_a}'
            );
            """
        ) == event_ids["course_created"]
        second_release_event = psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000301',
              'course_created', '{owner_a}', null, 'release-next', 'live', null, '{course_a}'
            );
            """,
            expect_success=False,
        )
        assert "operation_scope_conflict" in second_release_event.stderr
        unverified_release_event = psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '{uuid4()}', 'course_created', '{owner_a}', null,
              'unverified-release', 'live', null, '{course_a}'
            );
            """,
            expect_success=False,
        )
        assert "unverified_workspace_release" in unverified_release_event.stderr
        assert any(
            error["message"] in unverified_release_event.stderr
            for error in data_ops_fixtures["rpcs"]["append_event"]["errors"]
        )
        for index, message_id in enumerate(grounded_messages[1:], start=4):
            psql(
                f"""
                SET ROLE service_role;
                SELECT public.append_event(
                  '00000000-0000-0000-0000-00000000030{index}',
                  'grounded_chat', '{owner_a}', null, 'release-test', 'live', null,
                  '{message_id}'
                );
                """
            )
        metrics_from = datetime.now(timezone.utc) - timedelta(hours=30)
        metrics_until = datetime.now(timezone.utc) - timedelta(seconds=2)
        psql(
            f"""
            UPDATE public.product_events
            SET occurred_at = now() - interval '28 hours'
            WHERE event_id = '{event_ids['course_created']}';
            UPDATE public.product_events
            SET occurred_at = now() - interval '27 hours'
            WHERE event_id = '{event_ids['document_ready']}';
            SET ROLE service_role;
            SELECT public.append_event(
              '{concurrent_operation}', 'ai_admitted', '{owner_a}', null,
              'release-test', 'live'
            );
            SELECT public.append_event(
              '{concurrent_operation}', 'ai_settled', '{owner_a}', null,
              'release-test', 'live'
            );
            SELECT public.append_event(
              '{admission_operation}', 'signup_admitted', null, 'automated',
              'release-test', 'ops'
            );
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000306',
              'rate_limited', null, 'demo', 'release-test', 'demo', 'request_quota'
            );
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000307',
              'grounded_chat', null, 'staff', 'release-test', 'ops', null
            );
            RESET ROLE;
            UPDATE public.product_events
            SET occurred_at = '{metrics_until.isoformat()}'::timestamptz - interval '1 second'
            WHERE release_id = 'release-test'
              AND event_type IN ('rate_limited', 'signup_admitted');
            UPDATE public.signup_admissions
            SET admitted_at = '{metrics_until.isoformat()}'::timestamptz - interval '2 seconds',
                almaty_day = (
                  ('{metrics_until.isoformat()}'::timestamptz - interval '2 seconds')
                  at time zone 'Asia/Almaty'
                )::date
            WHERE operation_id = '{admission_operation}';
            """
        )
        assert scalar(
            f"""
            SELECT count(*)
            FROM public.signup_admissions admission
            JOIN public.product_events event
              ON event.operation_id = admission.operation_id
            WHERE admission.operation_id = '{admission_operation}'
              AND admission.state = 'admitted'
              AND admission.admitted_at >= '{metrics_from.isoformat()}'::timestamptz
              AND admission.admitted_at < '{metrics_until.isoformat()}'::timestamptz
              AND event.event_type = 'signup_admitted'
              AND event.release_id = 'release-test'
              AND event.occurred_at >= '{metrics_from.isoformat()}'::timestamptz
              AND event.occurred_at < '{metrics_until.isoformat()}'::timestamptz
              AND event.occurred_at <= '{metrics_until.isoformat()}'::timestamptz;
            """
        ) == "1"
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '{concurrent_operation}', 'operation_error', '{owner_a}', null,
              'release-test', 'live', 'provider_timeout'
            );
            """,
            expect_success=False,
        )
        # Earlier quota cases deliberately fill the shared ledger; age those counters before metrics fixtures.
        psql(
            """
            UPDATE public.ai_usage_ledger
            SET almaty_day = (clock_timestamp() at time zone 'Asia/Almaty')::date - 1,
                dispatch_almaty_day = CASE
                  WHEN dispatch_almaty_day IS NOT NULL
                    THEN (clock_timestamp() at time zone 'Asia/Almaty')::date - 1
                  ELSE null
                END,
                created_at = clock_timestamp() - interval '2 minutes',
                send_started_at = CASE
                  WHEN send_started_at IS NOT NULL
                    THEN clock_timestamp() - interval '2 minutes'
                  ELSE null
                END
            WHERE state <> 'rejected';
            """
        )
        error_operation = str(uuid4())
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.reserve_ai(
              '{error_operation}', 'registered', '{owner_a}', 100
            );
            SELECT public.begin_ai_send('{error_operation}');
            SELECT * FROM public.settle_ai(
              '{error_operation}', 130, 'provider_timeout', true
            );
            SELECT public.append_event(
              '{error_operation}', 'ai_admitted', '{owner_a}', null,
              'release-test', 'live'
            );
            SELECT public.append_event(
              '{error_operation}', 'ai_settled', '{owner_a}', null,
              'release-test', 'live'
            );
            SELECT public.append_event(
              '{error_operation}', 'operation_error', '{owner_a}', null,
              'release-test', 'live', 'provider_timeout'
            );
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '{concurrent_operation}', 'ai_admitted', '{owner_b}', null,
              'release-test', 'live'
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            INSERT INTO public.product_events(
              operation_id, event_type, owner_key, actor_class, release_id, mode,
              outcome_code
            ) VALUES (
              '{concurrent_operation}', 'operation_error', '{owner_a}', 'registered',
              'release-test', 'live', 'provider_timeout'
            );
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000308',
              'operation_error', '{owner_a}', null, 'release-test', 'live', 'provider_timeout'
            );
            """,
            expect_success=False,
        )
        psql(
            f"""
            UPDATE public.auth_profiles SET is_admin = true WHERE owner_key = '{owner_b}';
            INSERT INTO public.operator_acl(owner_key) VALUES ('{owner_b}');
            """
        )
        metrics_from_text = metrics_from.isoformat()
        metrics_until_text = metrics_until.isoformat()
        admission_inside_operation = str(uuid4())
        admission_outside_operation = str(uuid4())
        for operation, admitted_at, settled_at in (
            (
                admission_inside_operation,
                metrics_from + timedelta(minutes=1),
                metrics_until + timedelta(seconds=1),
            ),
            (
                admission_outside_operation,
                metrics_from - timedelta(seconds=1),
                metrics_from + timedelta(minutes=2),
            ),
        ):
            psql(
                f"""
                SET ROLE service_role;
                SELECT * FROM public.reserve_ai(
                  '{operation}', 'registered', '{owner_a}', 100
                );
                SELECT public.begin_ai_send('{operation}');
                SELECT * FROM public.settle_ai(
                  '{operation}', 100, 'provider_timeout', true
                );
                SELECT public.append_event(
                  '{operation}', 'ai_admitted', '{owner_a}', null,
                  'release-test', 'live'
                );
                SELECT public.append_event(
                  '{operation}', 'ai_settled', '{owner_a}', null,
                  'release-test', 'live'
                );
                SELECT public.append_event(
                  '{operation}', 'operation_error', '{owner_a}', null,
                  'release-test', 'live', 'provider_timeout'
                );
                RESET ROLE;
                UPDATE public.ai_usage_ledger
                SET created_at = '{admitted_at.isoformat()}',
                    settled_at = '{settled_at.isoformat()}'
                WHERE operation_id = '{operation}';
                UPDATE public.product_events
                SET occurred_at = CASE
                  WHEN event_type = 'ai_admitted'
                    THEN '{admitted_at.isoformat()}'::timestamptz
                  ELSE '{settled_at.isoformat()}'::timestamptz
                END
                WHERE operation_id = '{operation}';
                """
            )
        psql(
            f"""
            UPDATE public.ai_usage_ledger
            SET created_at = '{(metrics_from + timedelta(minutes=3)).isoformat()}',
                settled_at = '{(metrics_until + timedelta(seconds=2)).isoformat()}'
            WHERE operation_id = '{error_operation}';
            UPDATE public.product_events
            SET occurred_at = CASE
              WHEN event_type = 'ai_admitted'
                THEN '{(metrics_from + timedelta(minutes=3)).isoformat()}'::timestamptz
              ELSE '{(metrics_until + timedelta(seconds=2)).isoformat()}'::timestamptz
            END
            WHERE operation_id = '{error_operation}';
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.record_metric_coverage(
              'active_accounts', 'release-test', 'live',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.record_metric_coverage(
              'eligible_active', 'release-test', 'live',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.record_metric_coverage(
              'returned_accounts', 'release-test', 'live',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.record_metric_coverage(
              'demo_events', 'release-test', 'demo',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.record_metric_coverage(
              'ai_admitted', 'release-test', 'live',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.record_metric_coverage(
              'ai_settled', 'release-test', 'live',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.record_metric_coverage(
              'signup_admitted', 'release-test', 'ops',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.record_metric_coverage(
              'operation_error', 'release-test', 'live',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.record_metric_coverage(
              'rate_limited', 'release-test', 'demo',
              '{metrics_from_text}', '{metrics_until_text}',
              'complete', 100, 'fixture-v1'
            );
            """
        )
        release_test_snapshot = create_metrics_snapshot(
            owner_b,
            release_test_workspace,
            "release-test",
            metrics_from_text,
            metrics_until_text,
            metrics_from_text,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value FROM public.summarize('{release_test_snapshot}')
            WHERE metric = 'demo_events' AND mode = 'demo';
            """
        ) == "1"
        assert scalar(
            f"""
            SELECT (
              SELECT created_at >= '{metrics_from_text}'::timestamptz
                 AND created_at < '{metrics_until_text}'::timestamptz
                 AND settled_at >= '{metrics_until_text}'::timestamptz
              FROM public.ai_usage_ledger
              WHERE operation_id = '{admission_inside_operation}'
            )::text || ':' || (
              SELECT created_at < '{metrics_from_text}'::timestamptz
                 AND settled_at >= '{metrics_from_text}'::timestamptz
                 AND settled_at < '{metrics_until_text}'::timestamptz
              FROM public.ai_usage_ledger
              WHERE operation_id = '{admission_outside_operation}'
            )::text || ':' || (
              SELECT created_at >= '{metrics_from_text}'::timestamptz
                 AND created_at < '{metrics_until_text}'::timestamptz
                 AND settled_at >= '{metrics_until_text}'::timestamptz
              FROM public.ai_usage_ledger
              WHERE operation_id = '{error_operation}'
            )::text || ':' || (
              SELECT outcome_code = 'success'
                 AND created_at >= '{metrics_from_text}'::timestamptz
                 AND created_at < '{metrics_until_text}'::timestamptz
              FROM public.ai_usage_ledger
              WHERE operation_id = '{concurrent_operation}'
            )::text;
            """
        ) == "true:true:true:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator
            FROM public.summarize('{release_test_snapshot}')
            WHERE metric = 'operation_error' AND mode = 'live';
            """
        ) == "2:3"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value FROM public.summarize('{release_test_snapshot}')
            WHERE metric = 'ai_settled' AND mode = 'live';
            """
        ) == "2"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value FROM public.summarize('{release_test_snapshot}')
            WHERE metric = 'signup_admitted' AND mode = 'ops';
            """
        ) == "1"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value FROM public.summarize('{release_test_snapshot}')
            WHERE metric = 'rate_limited' AND mode = 'demo';
            """
        ) == "1"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT coverage_status || ':' || coalesce(value::text, 'null')
            FROM public.summarize('{release_test_snapshot}')
            WHERE metric = 'total_registered' AND mode = 'live';
            """
        ) == "complete:1"
        with (ROOT / "docs/final-exam/pilot/metrics-fixture.csv").open(newline="") as fixture_file:
            normal_reference = {
                row["metric"]: row for row in csv.DictReader(fixture_file)
            }
        with (ROOT / "docs/final-exam/pilot/metrics-midnight-fixture.csv").open(
            newline=""
        ) as fixture_file:
            midnight_reference = {
                row["metric"]: row for row in csv.DictReader(fixture_file)
            }
        final18_reference = json.loads(
            (ROOT / "contracts/DATA_OPS_V2_FIXTURES.json").read_text()
        )["final_18_sql_reference"]
        def expected_reference(row):
            return f"{row['value'] if row['value'] is not None else 'null'}:{row['denominator']}:{row['coverage_status']}"
        fixture_owners = [str(uuid4()) for _ in range(6)]
        fixture_owner_values = ",\n".join(
            f"('{owner}', '{{}}', '2026-11-01T00:00:00+05:00', "
            f"'2026-11-01T00:00:00+05:00')"
            for owner in fixture_owners
        )
        fixture_workspace = "00000000-0000-0000-0000-000000000092"
        register_release(fixture_workspace, "fixture-release-a")
        psql(
            f"""
            UPDATE auth.users
            SET created_at = '2026-11-01T00:00:00+05:00',
                email_confirmed_at = '2026-11-01T00:00:00+05:00'
            WHERE id = '{owner_b}';
            UPDATE public.workspace_release_registry
            SET verified_at = '2026-11-01T00:00:00+05:00'
            WHERE release_id = 'fixture-release-a';
            INSERT INTO auth.users(id, raw_user_meta_data, created_at, email_confirmed_at)
            VALUES {fixture_owner_values};
            INSERT INTO public.product_events(
              operation_id, event_type, owner_key, actor_class, release_id, mode,
              eligible_at_event, consent_version, consent_accepted_at, occurred_at
            ) VALUES
              ('{uuid4()}', 'document_ready', '{fixture_owners[0]}', 'registered',
               'fixture-release-a', 'live', true, 'fixture-consent',
               '2026-11-01T00:00:00+05:00', '2026-11-08T19:00:00Z'),
              ('{uuid4()}', 'document_ready', '{fixture_owners[1]}', 'registered',
               'fixture-release-a', 'live', true, 'fixture-consent',
               '2026-11-01T00:00:00+05:00', '2026-12-07T17:59:59Z'),
              ('{uuid4()}', 'document_ready', '{fixture_owners[2]}', 'registered',
               'fixture-release-a', 'live', true, 'fixture-consent',
               '2026-11-01T00:00:00+05:00', '2026-12-07T19:00:00Z'),
              ('{uuid4()}', 'deadline_saved', '{fixture_owners[2]}', 'registered',
               'fixture-release-a', 'live', true, 'fixture-consent',
               '2026-11-01T00:00:00+05:00', '2026-12-07T19:30:00Z'),
              ('{uuid4()}', 'document_ready', '{fixture_owners[3]}', 'registered',
               'fixture-release-a', 'live', true, 'fixture-consent',
               '2026-11-01T00:00:00+05:00', '2026-12-08T04:59:59Z'),
              ('{uuid4()}', 'document_ready', '{fixture_owners[4]}', 'registered',
               'fixture-release-a', 'live', true, 'fixture-consent',
               '2026-11-01T00:00:00+05:00', '2026-11-08T18:00:00Z'),
              ('{uuid4()}', 'grounded_chat', '{fixture_owners[2]}', 'registered',
               'fixture-release-a', 'live', true, 'fixture-consent',
               '2026-11-01T00:00:00+05:00', '2026-12-07T20:00:00Z');
            """
        )
        for fixture_owner in fixture_owners:
            register_workspace_account(fixture_workspace, fixture_owner)
        psql(
            f"""
            UPDATE public.workspace_release_accounts
            SET verified_at = '2026-11-01T00:00:00+05:00'
            WHERE workspace_id = '{fixture_workspace}';
            """
        )
        psql(
            f"""
            UPDATE public.product_events
            SET workspace_id = '{fixture_workspace}'
            WHERE release_id = 'fixture-release-a';
            INSERT INTO public.product_event_operation_scopes(
              operation_id, workspace_id, release_id
            )
            SELECT DISTINCT operation_id, '{fixture_workspace}'::uuid, 'fixture-release-a'
            FROM public.product_events
            WHERE release_id = 'fixture-release-a'
            ON CONFLICT (operation_id) DO NOTHING;
            """
        )
        record_eligibility_snapshot(
            fixture_workspace,
            "fixture-release-a",
            final18_reference["normal_cutoff"],
            6,
        )
        record_eligibility_snapshot(
            fixture_workspace,
            "fixture-release-a",
            final18_reference["midnight_cutoff"],
            6,
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.record_metric_coverage(
              'active_accounts', 'fixture-release-a', 'live',
              '{normal_reference['dau']['from']}', '{normal_reference['dau']['until']}',
              'complete', 100, 'final-18-check-v1', null,
              '{final18_reference["normal_cutoff"]}'
            );
            SELECT public.record_metric_coverage(
              'active_accounts', 'fixture-release-a', 'live',
              '{normal_reference['mau_30d']['from']}', '{normal_reference['mau_30d']['until']}',
              'complete', 100, 'final-18-check-v1', null,
              '{final18_reference["normal_cutoff"]}'
            );
            SELECT public.record_metric_coverage(
              'active_accounts', 'fixture-release-a', 'live',
              '{midnight_reference['mau_30d']['from']}', '{midnight_reference['mau_30d']['until']}',
              'partial', 50, 'final-18-check-v1',
              '{final18_reference["midnight"]["rolling_30_day_mau"]["limitation"]}',
              '{final18_reference["midnight_cutoff"]}'
            );
            SELECT public.record_metric_coverage(
              'eligible_active', 'fixture-release-a', 'live',
              '{final18_reference["normal_observed_from"]}',
              '{final18_reference["normal_cutoff"]}',
              'complete', 100, 'final-18-check-v1', null,
              '{final18_reference["normal_cutoff"]}'
            );
            SELECT public.record_metric_coverage(
              'eligible_active', 'fixture-release-a', 'live',
              '{final18_reference["midnight_observed_from"]}',
              '{final18_reference["midnight_cutoff"]}',
              'complete', 100, 'final-18-check-v1', null,
              '{final18_reference["midnight_cutoff"]}'
            );
            SELECT public.record_metric_coverage(
              'new_registered', 'fixture-release-a', 'live',
              '{final18_reference["normal_observed_from"]}',
              '{final18_reference["normal_cutoff"]}',
              'complete', 100, 'final-18-check-v1', null,
              '{final18_reference["normal_cutoff"]}'
            );
            SELECT public.record_metric_coverage(
              'new_registered', 'fixture-release-a', 'live',
              '{final18_reference["midnight_observed_from"]}',
              '{final18_reference["midnight_cutoff"]}',
              'complete', 100, 'final-18-check-v1', null,
              '{final18_reference["midnight_cutoff"]}'
            );
            """
        )
        # Receipt evidence is an aggregate at this exact cutoff, not today's
        # workspace membership. The source version must match metric coverage.
        for kind, count in (("normal", 6), ("midnight", 0)):
            psql(f"""
                SET ROLE service_role;
                SELECT public.record_workspace_registration_count(
                  '{fixture_workspace}', 'fixture-release-a',
                  '{final18_reference[f"{kind}_observed_from"]}',
                  '{final18_reference[f"{kind}_cutoff"]}',
                  '{final18_reference[f"{kind}_cutoff"]}',
                  {count}, 'final-18-check-v1'
                );
            """)
        normal_dau_snapshot = create_metrics_snapshot(
            owner_b,
            fixture_workspace,
            "fixture-release-a",
            final18_reference["normal_observed_from"],
            final18_reference["normal_cutoff"],
            final18_reference["normal_observed_from"],
            cutoff=final18_reference["normal_cutoff"],
        )
        midnight_dau_snapshot = create_metrics_snapshot(
            owner_b,
            fixture_workspace,
            "fixture-release-a",
            final18_reference["midnight_observed_from"],
            final18_reference["midnight_cutoff"],
            final18_reference["midnight_observed_from"],
            cutoff=final18_reference["midnight_cutoff"],
        )
        # With a historical interval but the current default cutoff, stock
        # and activity denominators include current eligible accounts, also
        # accounts confirmed after the historical interval ended.
        newly_eligible_owner = str(uuid4())
        psql(f"""
            INSERT INTO auth.users(id, raw_user_meta_data, created_at, email_confirmed_at)
            VALUES ('{newly_eligible_owner}', '{{}}', statement_timestamp(),
                    statement_timestamp());
        """)
        register_workspace_account(fixture_workspace, newly_eligible_owner)
        current_stock_snapshot = create_metrics_snapshot(
            owner_b,
            fixture_workspace,
            "fixture-release-a",
            final18_reference["normal_observed_from"],
            final18_reference["normal_cutoff"],
            final18_reference["normal_observed_from"],
        )
        assert scalar(f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || coverage_status ||
                   ':' || (window_until < as_of)::text ||
                   ':' || (effective_from = as_of AND effective_until = as_of)::text ||
                   ':' || (coverage_as_of = as_of)::text
            FROM public.summarize('{current_stock_snapshot}')
            WHERE metric = 'total_registered' AND mode = 'live';
        """) == "7:complete:true:true:true"
        assert scalar(f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{current_stock_snapshot}')
            WHERE metric = 'new_registered' AND mode = 'live';
        """) == "6:7:complete"
        assert scalar(f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{current_stock_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
        """) == "2:7:complete"
        psql(f"DELETE FROM auth.users WHERE id = '{newly_eligible_owner}';")
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
            """
        ) == expected_reference(final18_reference["normal"]["dau"])
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'rolling_30_day_mau' AND mode = 'live';
            """
        ) == expected_reference(final18_reference["normal"]["rolling_30_day_mau"])
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'eligible_active' AND mode = 'live';
            """
        ) == expected_reference(final18_reference["normal"]["eligible_active"])
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT coalesce(value::text, 'null') || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{midnight_dau_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
            """
        ) == expected_reference(final18_reference["midnight"]["dau"])
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{midnight_dau_snapshot}')
            WHERE metric = 'rolling_30_day_mau' AND mode = 'live';
            """
        ) == expected_reference(final18_reference["midnight"]["rolling_30_day_mau"])
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{midnight_dau_snapshot}')
            WHERE metric = 'eligible_active' AND mode = 'live';
            """
        ) == expected_reference(final18_reference["midnight"]["eligible_active"])
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || coalesce(denominator::text, 'null') || ':' ||
                   coverage_status
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'total_registered' AND mode = 'live';
            """
        ) == "6:null:complete"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'new_registered' AND mode = 'live';
            """
        ) == "6:6:complete"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{midnight_dau_snapshot}')
            WHERE metric = 'new_registered' AND mode = 'live';
            """
        ) == "0:6:complete"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (as_of = '{final18_reference["normal_cutoff"]}')::text || ':' ||
                   (window_from = '{final18_reference["normal_observed_from"]}')::text || ':' ||
                   (window_until = '{final18_reference["normal_cutoff"]}')::text || ':' ||
                   (observed_from = '{final18_reference["normal_observed_from"]}')::text
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'rolling_30_day_mau' AND mode = 'live';
            """
        ) == "true:true:true:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (greatest(
              window_from, observed_from,
              ((least(window_until, as_of) at time zone 'Asia/Almaty')::date::timestamp
                at time zone 'Asia/Almaty')
            ) = '{final18_reference["normal"]["dau"]["from"]}')::text
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
            """
        ) == "true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (greatest(
              window_from, observed_from,
              (((least(window_until, as_of) at time zone 'Asia/Almaty')::date - 29)
                ::timestamp at time zone 'Asia/Almaty')
            ) = '{normal_reference["mau_30d"]["from"]}')::text
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'rolling_30_day_mau' AND mode = 'live';
            """
        ) == "true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT string_agg(
              coverage_percent || ':' || source_version || ':' ||
              (coverage_as_of = '{final18_reference["normal_cutoff"]}')::text,
              ',' ORDER BY metric
            )
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric IN ('active_accounts', 'rolling_30_day_mau')
              AND mode = 'live';
            """
        ) == "100.00:final-18-check-v1:true,100.00:final-18-check-v1:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (greatest(
              window_from, observed_from,
              ((least(window_until, as_of) at time zone 'Asia/Almaty')::date::timestamp
                at time zone 'Asia/Almaty')
            ) = '{final18_reference["midnight"]["dau"]["from"]}')::text || ':' ||
                   (greatest(
                     window_from, observed_from,
                     (((least(window_until, as_of) at time zone 'Asia/Almaty')::date - 29)
                       ::timestamp at time zone 'Asia/Almaty')
                   ) = '{midnight_reference["mau_30d"]["from"]}')::text
            FROM public.summarize('{midnight_dau_snapshot}')
            WHERE metric = 'rolling_30_day_mau' AND mode = 'live';
            """
        ) == "true:true"
        for reference_name, snapshot_id in (
            ("normal", normal_dau_snapshot),
            ("midnight", midnight_dau_snapshot),
        ):
            cutoff = final18_reference[f"{reference_name}_cutoff"]
            observed_from = final18_reference[f"{reference_name}_observed_from"]
            reference = final18_reference[reference_name]
            for fixture_metric, sql_metric in (
                ("dau", "active_accounts"),
                ("rolling_30_day_mau", "rolling_30_day_mau"),
                ("eligible_active", "eligible_active"),
            ):
                expected = reference[fixture_metric]
                expected_from = expected.get("from", observed_from)
                expected_until = expected.get("until", cutoff)
                expected_value = (
                    "null::bigint"
                    if expected["value"] is None
                    else f"{expected['value']}::bigint"
                )
                expected_percent = {
                    "complete": "100::numeric",
                    "observed": "100::numeric",
                    "partial": "50::numeric",
                    "unavailable": "null::numeric",
                }[expected["coverage_status"]]
                expected_source = (
                    "null::text"
                    if expected["coverage_status"] == "unavailable"
                    else "'final-18-check-v1'::text"
                )
                expected_limitation = expected.get("limitation")
                limitation_check = (
                    "limitation is null"
                    if expected_limitation is None
                    else "limitation = '"
                    + expected_limitation.replace("'", "''")
                    + "'"
                )
                metadata_matches = scalar(
                    f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_b}';
                    SELECT (
                      value IS NOT DISTINCT FROM {expected_value}
                      AND denominator = {expected["denominator"]}
                      AND coverage_status = '{expected["coverage_status"]}'
                      AND coverage_percent IS NOT DISTINCT FROM {expected_percent}
                      AND source_version IS NOT DISTINCT FROM {expected_source}
                      AND {limitation_check}
                      AND as_of = '{cutoff}'
                      AND coverage_as_of = '{cutoff}'
                      AND effective_from = '{expected_from}'
                      AND effective_until = '{expected_until}'
                    )::text
                    FROM public.summarize('{snapshot_id}')
                    WHERE metric = '{sql_metric}' AND mode = 'live';
                    """
                )
                assert metadata_matches == "true", (
                    f"{reference_name}/{fixture_metric} metadata mismatch: "
                    f"{metadata_matches}"
                )
        assert scalar(
            f"""
            SELECT (SELECT count(*) FROM public.metric_report_snapshot_accounts
                    WHERE snapshot_id = '{normal_dau_snapshot}')
                   || ':' ||
                   (SELECT count(*) FROM public.metric_report_snapshot_accounts
                    WHERE snapshot_id = '{midnight_dau_snapshot}');
            """
        ) == "0:0"
        unavailable_eligibility_cutoff_text = final18_reference["normal_cutoff"]
        unavailable_eligibility_window_from = (
            datetime.fromisoformat(final18_reference["normal_observed_from"])
            - timedelta(seconds=1)
        ).isoformat()
        unavailable_source_cutoff = (
            datetime.fromisoformat(final18_reference["normal_cutoff"])
            - timedelta(minutes=5)
        )
        unavailable_source_cutoff_text = unavailable_source_cutoff.isoformat()
        unavailable_dau_from = final18_reference["normal"]["dau"]["from"]
        psql(
            f"""
            DELETE FROM public.workspace_metric_eligibility_snapshots
            WHERE workspace_id = '{fixture_workspace}'
              AND release_id = 'fixture-release-a'
              AND cutoff = '{unavailable_eligibility_cutoff_text}';
            SET ROLE service_role;
            SELECT public.record_metric_coverage(
              'active_accounts', 'fixture-release-a', 'live',
              '{unavailable_dau_from}', '{unavailable_source_cutoff_text}',
              'complete', 100, 'final-18-check-v1', null,
              '{unavailable_source_cutoff_text}'
            );
            """
        )
        unavailable_eligibility_snapshot = create_metrics_snapshot(
            owner_b,
            fixture_workspace,
            "fixture-release-a",
            unavailable_eligibility_window_from,
            final18_reference["normal_cutoff"],
            final18_reference["normal_observed_from"],
            cutoff=unavailable_eligibility_cutoff_text,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT release_id || ':' || coalesce(value::text, 'null') || ':'
                   || coalesce(denominator::text, 'null') || ':' || coverage_status
                   || ':' || (as_of = '{unavailable_eligibility_cutoff_text}')::text
                   || ':' || (coverage_as_of IS NULL)::text
                   || ':' || (greatest(window_from, observed_from)
                              = '{final18_reference["normal_observed_from"]}')::text
                   || ':' || (least(window_until, as_of)
                              = '{unavailable_eligibility_cutoff_text}')::text
                   || ':' || (limitation IS NOT NULL)::text
            FROM public.summarize('{unavailable_eligibility_snapshot}')
            WHERE metric = 'total_registered' AND mode = 'live';
            """
        ) == "fixture-release-a:null:null:unavailable:true:true:true:true:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT release_id || ':' || coalesce(value::text, 'null') || ':'
                   || coalesce(denominator::text, 'null')
                   || ':' || coverage_status
                   || ':' || (greatest(window_from, observed_from)
                              = '{final18_reference["normal_observed_from"]}')::text
                   || ':' || (least(window_until, as_of)
                              = '{unavailable_eligibility_cutoff_text}')::text
            FROM public.summarize('{unavailable_eligibility_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
            """
        ) == "fixture-release-a:2:null:complete:true:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT coalesce(value::text, 'null') || ':'
                   || coalesce(denominator::text, 'null') || ':' || coverage_status
            FROM public.summarize('{unavailable_eligibility_snapshot}')
            WHERE metric = 'eligible_active' AND mode = 'live';
            """
        ) == "5:null:observed"
        record_eligibility_snapshot(
            fixture_workspace,
            "fixture-release-a",
            unavailable_eligibility_cutoff_text,
            6,
        )
        unavailable_source_snapshot = create_metrics_snapshot(
            owner_b,
            fixture_workspace,
            "fixture-release-a",
            final18_reference["normal_observed_from"],
            final18_reference["normal_cutoff"],
            final18_reference["normal_observed_from"],
            cutoff=unavailable_source_cutoff_text,
        )
        for unavailable_metric in ("eligible_active", "new_registered"):
            assert scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT coalesce(value::text, 'null') || ':'
                       || coalesce(denominator::text, 'null') || ':' ||
                       coverage_status || ':' || (limitation IS NOT NULL)::text
                FROM public.summarize('{unavailable_source_snapshot}')
                WHERE metric = '{unavailable_metric}' AND mode = 'live';
                """
            ) == "null:null:unavailable:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (greatest(window_from, observed_from) = '{final18_reference["normal_observed_from"]}')::text
                   || ':' || (least(window_until, as_of) = '{unavailable_source_cutoff_text}')::text
            FROM public.summarize('{unavailable_source_snapshot}')
            WHERE metric = 'eligible_active' AND mode = 'live';
            """
        ) == "true:true"
        uncovered_observed_from = (
            datetime.fromisoformat(final18_reference["normal"]["dau"]["from"])
            + timedelta(hours=1)
        ).isoformat()
        uncovered_snapshot = create_metrics_snapshot(
            owner_b,
            fixture_workspace,
            "fixture-release-a",
            final18_reference["normal_observed_from"],
            final18_reference["normal_cutoff"],
            uncovered_observed_from,
            cutoff=final18_reference["normal_cutoff"],
        )
        assert scalar(
            f"""
            SELECT count(*) FROM public.metric_report_snapshot_values
            WHERE snapshot_id = '{uncovered_snapshot}'
              AND metric = 'active_accounts' AND mode = 'live';
            """
        ) == "1"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT coalesce(value::text, 'null') || ':' || denominator || ':' ||
                   coverage_status || ':' || (limitation IS NOT NULL)::text
            FROM public.summarize('{uncovered_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
            """
        ) == "null:6:unavailable:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (greatest(
              window_from, observed_from,
              ((least(window_until, as_of) at time zone 'Asia/Almaty')::date::timestamp
                at time zone 'Asia/Almaty')
            ) = '{uncovered_observed_from}')::text || ':' ||
                   (least(window_until, as_of) = '{final18_reference["normal_cutoff"]}')::text
            FROM public.summarize('{uncovered_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
            """
        ) == "true:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT coalesce(value::text, 'null') || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{uncovered_snapshot}')
            WHERE metric = 'course_created' AND mode = 'live';
            """
        ) == "null:6:unavailable"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (greatest(window_from, observed_from) = '{uncovered_observed_from}')::text
                   || ':' || (least(window_until, as_of) = '{final18_reference["normal_cutoff"]}')::text
                   || ':' || (limitation IS NOT NULL)::text
            FROM public.summarize('{uncovered_snapshot}')
            WHERE metric = 'course_created' AND mode = 'live';
            """
        ) == "true:true:true"
        for unavailable_metric in ("ai_admitted", "ai_settled"):
            assert scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT coalesce(value::text, 'null') || ':' || coverage_status || ':' ||
                       (denominator IS NOT NULL)::text || ':' ||
                       (limitation IS NOT NULL)::text
                FROM public.summarize('{uncovered_snapshot}')
                WHERE metric = '{unavailable_metric}' AND mode = 'live';
                """
            ) == "null:unavailable:false:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT coalesce(value::text, 'null') || ':' || coverage_status || ':' ||
                   denominator || ':' || (limitation IS NOT NULL)::text
            FROM public.summarize('{uncovered_snapshot}')
            WHERE metric = 'operation_error' AND mode = 'live';
            """
        ) == "null:unavailable:0:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (greatest(window_from, observed_from) = '{final18_reference["normal_observed_from"]}')::text
                   || ':' || (least(window_until, as_of) = '{unavailable_source_cutoff_text}')::text
                   || ':' || (limitation IS NOT NULL)::text
            FROM public.summarize('{unavailable_source_snapshot}')
            WHERE metric = 'new_registered' AND mode = 'live';
            """
        ) == "true:true:true"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT coalesce(value::text, 'null') || ':' || coverage_status
            FROM public.summarize('{uncovered_snapshot}')
            WHERE metric = 'new_registered' AND mode = 'live';
            """
        ) == "null:unavailable"
        empty_interval_snapshot = create_metrics_snapshot(
            owner_b,
            fixture_workspace,
            "fixture-release-a",
            final18_reference["normal_cutoff"],
            final18_reference["normal_cutoff"],
            final18_reference["normal_cutoff"],
            cutoff=final18_reference["normal_cutoff"],
        )
        empty_interval_metrics = (
            "active_accounts",
            "course_created",
            "eligible_active",
            "new_registered",
            "rolling_30_day_mau",
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT string_agg(
              metric || ':' || coalesce(value::text, 'null') || ':' ||
              coalesce(denominator::text, 'null') || ':' || coverage_status || ':' ||
              (coverage_percent IS NULL)::text || ':' || (limitation IS NOT NULL)::text,
              ',' ORDER BY metric
            )
            FROM public.summarize('{empty_interval_snapshot}')
            WHERE metric IN ({", ".join(repr(metric) for metric in empty_interval_metrics)})
              AND mode = 'live';
            """
        ) == (
            "active_accounts:null:6:unavailable:true:true,"
            "course_created:null:6:unavailable:true:true,"
            "eligible_active:null:6:unavailable:true:true,"
            "new_registered:null:6:unavailable:true:true,"
            "rolling_30_day_mau:null:6:unavailable:true:true"
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT string_agg(
              metric || ':' ||
              (case when metric = 'rolling_30_day_mau'
                then greatest(
                  window_from, observed_from,
                  (((least(window_until, as_of) at time zone 'Asia/Almaty')::date - 29)
                    ::timestamp at time zone 'Asia/Almaty')
                )
                else greatest(window_from, observed_from)
              end = '{final18_reference["normal_cutoff"]}')::text || ':' ||
              (least(window_until, as_of) = '{final18_reference["normal_cutoff"]}')::text,
              ',' ORDER BY metric
            )
            FROM public.summarize('{empty_interval_snapshot}')
            WHERE metric IN ({", ".join(repr(metric) for metric in empty_interval_metrics)})
              AND mode = 'live';
            """
        ) == (
            "active_accounts:true:true,course_created:true:true,"
            "eligible_active:true:true,new_registered:true:true,"
            "rolling_30_day_mau:true:true"
        )
        assert scalar(
            f"""
            SELECT count(*) FROM public.product_events
            WHERE release_id = 'fixture-release-a'
              AND event_type = 'document_ready'
              AND occurred_at = '2026-12-07T19:00:00Z';
            """
        ) == "1"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT release_id || ':' ||
                   (observed_from = '{midnight_reference["dau"]["observed_from"]}')::text || ':'
                   || (as_of <= statement_timestamp())::text
            FROM public.summarize('{midnight_dau_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
            """
        ) == "fixture-release-a:true:true"
        psql(
            f"""
            UPDATE public.auth_profiles
            SET account_status = 'deleting'
            WHERE owner_key = '{fixture_owners[2]}';
            """
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator
            FROM public.summarize('{normal_dau_snapshot}')
            WHERE metric = 'active_accounts' AND mode = 'live';
            """
        ) == "2:6"
        # The new source contract does not depend on current personal data.
        # This fixture owner has no other activity rows.
        psql(f"DELETE FROM auth.users WHERE id = '{fixture_owners[5]}';")
        reconstructed_snapshot = create_metrics_snapshot(
            owner_b, fixture_workspace, "fixture-release-a",
            final18_reference["normal_observed_from"], final18_reference["normal_cutoff"],
            final18_reference["normal_observed_from"], cutoff=final18_reference["normal_cutoff"],
        )
        assert scalar(f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{reconstructed_snapshot}')
            WHERE metric='new_registered' AND mode='live';
        """) == "6:6:complete"
        # Without exact source counts, a coverage record must never turn
        # today's smaller survivor count (or zero) into historical fact.
        wider_start = (datetime.fromisoformat(final18_reference["normal_observed_from"])
                       - timedelta(seconds=1)).isoformat()
        coverage_end = final18_reference["normal_cutoff"]
        effective_start = final18_reference["normal_observed_from"]
        psql(f"""
            SET ROLE service_role;
            SELECT public.record_metric_coverage('new_registered','fixture-release-a','live',
              '{wider_start}','{coverage_end}','complete',100,'final-18-check-v1',
              null,'{coverage_end}');
        """)
        unknown_snapshot = create_metrics_snapshot(
            owner_b, fixture_workspace, "fixture-release-a", wider_start, coverage_end,
            wider_start, cutoff=coverage_end,
        )
        assert scalar(f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT (value IS NULL)::text || ':' || denominator || ':' || coverage_status
            FROM public.summarize('{unknown_snapshot}')
            WHERE metric='new_registered' AND mode='live';
        """) == "true:6:unavailable"
        # Only own/source-matched events in [effective_start, coverage_end)
        # contribute. Coverage is deliberately absent for the requested envelope.
        for when in (wider_start, effective_start, coverage_end):
            oid = str(uuid4())
            psql(f"""
                INSERT INTO public.product_event_operation_scopes(operation_id,workspace_id,release_id)
                VALUES ('{oid}', '{fixture_workspace}','fixture-release-a');
                INSERT INTO public.product_events(operation_id,event_type,owner_key,
                  actor_class,workspace_id,release_id,mode,occurred_at)
                VALUES ('{oid}','rate_limited','{fixture_owners[0]}','registered',
                  '{fixture_workspace}','fixture-release-a','live','{when}');
            """)
        psql(f"""
            SET ROLE service_role;
            SELECT public.record_metric_coverage('rate_limited','fixture-release-a','live',
              '{effective_start}','{coverage_end}','complete',100,'final-18-check-v1',
              null,'{coverage_end}');
        """)
        clipped_snapshot = create_metrics_snapshot(
            owner_b, fixture_workspace, "fixture-release-a", wider_start, coverage_end,
            effective_start, cutoff=coverage_end,
        )
        assert scalar(f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || (denominator IS NULL)::text || ':' || coverage_status ||
                   ':' || (window_from = '{wider_start}')::text ||
                   ':' || (effective_from = '{effective_start}')::text ||
                   ':' || (effective_until = '{coverage_end}')::text
            FROM public.summarize('{clipped_snapshot}')
            WHERE metric='rate_limited' AND mode='live';
        """) == "1:true:complete:true:true:true"

        # Check the exported record_metric_coverage error against the actual RPC.
        expected_coverage_error = next(
            case for case in data_ops_fixtures["rpcs"]["record_metric_coverage"]["errors"]
            if case["message"] == "unverified_workspace_release"
        )
        coverage_err = psql(f"""
            \\set VERBOSITY verbose
            SET ROLE service_role;
            SELECT public.record_metric_coverage('new_registered','missing-metric-fixture','live',
              '{effective_start}','{coverage_end}','complete',100,'final-18-check-v1',
              null,'{coverage_end}');
        """, expect_success=False)
        assert expected_coverage_error["message"] in coverage_err.stderr
        assert expected_coverage_error["sqlstate"] in coverage_err.stderr

        # Keep demo/ops evidence clipped and point-in-time, regardless of
        # the metadata or event rows a wider legacy report could have read.
        clipped_from = "2026-12-01T00:00:00+05:00"
        clipped_until = "2026-12-01T01:00:00+05:00"
        requested_from = "2026-11-30T23:00:00+05:00"
        requested_until = "2026-12-01T02:00:00+05:00"
        future_coverage = "2026-12-01T01:01:00+05:00"
        in_window = "2026-12-01T00:30:00+05:00"
        reported_after_cutoff = "2026-12-01T01:05:00+05:00"
        delete_op, stale_op, late_op = [str(uuid4()) for _ in range(3)]
        delete_job, stale_job, late_job = [str(uuid4()) for _ in range(3)]
        psql(f"""
            INSERT INTO public.product_event_operation_scopes
              (operation_id, workspace_id, release_id)
            VALUES
              ('{delete_op}', '{fixture_workspace}', 'fixture-release-a'),
              ('{stale_op}', '{fixture_workspace}', 'fixture-release-a'),
              ('{late_op}', '{fixture_workspace}', 'fixture-release-a');
            INSERT INTO public.cleanup_completion_receipts
              (cleanup_job_id,completed_at,target_type,release_id,operation_proof)
            VALUES
              ('{delete_job}','{in_window}','document','fixture-release-a',
               sha256(convert_to('cleanup:v1:{delete_job}:{delete_op}', 'UTF8'))),
              ('{stale_job}','{in_window}','document','fixture-release-a',null),
              ('{late_job}','{in_window}','document','fixture-release-a',
               sha256(convert_to('cleanup:v1:{late_job}:{late_op}', 'UTF8')));
            INSERT INTO public.product_events
              (operation_id,event_type,actor_class,mode,activity_id,workspace_id,release_id,occurred_at)
            VALUES
              ('{delete_op}','delete_completed','automated','ops','{delete_job}',
               '{fixture_workspace}','fixture-release-a','{in_window}'),
              ('{stale_op}','delete_completed','automated','ops','{stale_job}',
               '{fixture_workspace}','fixture-release-a','{in_window}'),
              ('{late_op}','delete_completed','automated','ops','{late_job}',
               '{fixture_workspace}','fixture-release-a','{reported_after_cutoff}'),
              ('{uuid4()}','rate_limited','demo','demo',null,null,'fixture-release-a','{in_window}'),
              ('{uuid4()}','rate_limited','demo','demo',null,null,'fixture-release-a','{reported_after_cutoff}');
        """)

        def nonlive_coverage(start, until, verified_at):
            psql(f"""
                SET ROLE service_role;
                SELECT public.record_metric_coverage('rate_limited','fixture-release-a','demo',
                  '{start}','{until}','complete',100,'synthetic-cut',null,'{verified_at}');
                SELECT public.record_metric_coverage('delete_completed','fixture-release-a','ops',
                  '{start}','{until}','complete',100,'synthetic-cut',null,'{verified_at}');
            """)

        def nonlive_snapshot():
            return create_metrics_snapshot(
                owner_b, fixture_workspace, "fixture-release-a",
                requested_from, requested_until, clipped_from, cutoff=clipped_until,
            )

        def nonlive_rows(snapshot):
            return scalar(f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT string_agg(
                  metric || ':' || coalesce(value::text,'null') || ':' || coverage_status ||
                  ':' || (denominator IS NULL)::text ||
                  ':' || (effective_from = '{clipped_from}'
                          AND effective_until = '{clipped_until}')::text,
                  ',' ORDER BY metric
                )
                FROM public.summarize('{snapshot}')
                WHERE (metric='rate_limited' AND mode='demo')
                   OR (metric='delete_completed' AND mode='ops');
            """)

        nonlive_coverage(requested_from, requested_until, clipped_until)
        expected_unknown = (
            "delete_completed:null:unavailable:true:true,rate_limited:null:unavailable:true:true"
        )
        assert nonlive_rows(nonlive_snapshot()) == expected_unknown
        nonlive_coverage(clipped_from, clipped_until, future_coverage)
        assert nonlive_rows(nonlive_snapshot()) == expected_unknown
        nonlive_coverage(clipped_from, clipped_until, clipped_until)
        assert nonlive_rows(nonlive_snapshot()) == (
            "delete_completed:1:partial:true:true,rate_limited:1:complete:true:true"
        )
        # Historical snapshots with a requested end strictly before their
        # cutoff can observe delayed delivery. Completion, not delivery, is
        # what places deletion evidence in the requested interval.
        delivery_cutoff = "2026-12-01T01:10:00+05:00"
        psql(f"""
            UPDATE public.product_events
            SET occurred_at = '{reported_after_cutoff}'
            WHERE operation_id = '{stale_op}';
            UPDATE public.product_events
            SET occurred_at = '2026-12-01T01:15:00+05:00'
            WHERE operation_id = '{late_op}';
        """)
        delayed_snapshot = create_metrics_snapshot(
            owner_b, fixture_workspace, "fixture-release-a",
            requested_from, clipped_until, clipped_from, cutoff=delivery_cutoff,
        )
        assert nonlive_rows(delayed_snapshot) == (
            "delete_completed:1:partial:true:true,rate_limited:1:complete:true:true"
        )
        psql(f"""
            DELETE FROM public.product_events WHERE operation_id = '{delete_op}';
            DELETE FROM public.cleanup_completion_receipts
            WHERE cleanup_job_id IN ('{delete_job}', '{stale_job}', '{late_job}');
        """)
        unknown_completion_snapshot = create_metrics_snapshot(
            owner_b, fixture_workspace, "fixture-release-a",
            requested_from, clipped_until, clipped_from, cutoff=delivery_cutoff,
        )
        assert nonlive_rows(unknown_completion_snapshot) == (
            "delete_completed:null:unavailable:true:true,rate_limited:1:complete:true:true"
        )

        # An operation can be in the ledger window but its metric receipts
        # arrive only after the reporting cutoff.
        late_live_op = str(uuid4())
        psql(f"""
            INSERT INTO public.ai_usage_ledger
              (operation_id,actor_class,subject_key,almaty_day,reserved_tokens,
               state,outcome_code,created_at,send_started_at,settled_at)
            VALUES ('{late_live_op}','registered','{fixture_owners[0]}','2026-12-01',100,
                    'settled','provider_timeout','{in_window}','{in_window}','{in_window}');
            INSERT INTO public.product_event_operation_scopes
              (operation_id,workspace_id,release_id,independently_observed)
            VALUES ('{late_live_op}','{fixture_workspace}','fixture-release-a',true);
            INSERT INTO public.product_events
              (operation_id,event_type,owner_key,actor_class,mode,workspace_id,
               release_id,outcome_code,occurred_at)
            SELECT '{late_live_op}', event_type, '{fixture_owners[0]}','registered','live',
              '{fixture_workspace}','fixture-release-a','provider_timeout','{reported_after_cutoff}'
            FROM (VALUES ('ai_admitted'), ('ai_settled'), ('operation_error')) events(event_type);
            SET ROLE service_role;
            SELECT public.record_metric_coverage(metric,'fixture-release-a','live',
              '{clipped_from}','{clipped_until}','complete',100,'synthetic-cut',null,
              '{clipped_until}')
            FROM (VALUES ('ai_admitted'), ('ai_settled'), ('operation_error')) metrics(metric);
        """)
        late_live_snapshot = nonlive_snapshot()
        assert scalar(f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT string_agg(metric || ':' || value || ':' ||
                     coalesce(denominator::text,'null'), ',' ORDER BY metric)
            FROM public.summarize('{late_live_snapshot}')
            WHERE mode='live' AND metric IN ('ai_admitted','ai_settled','operation_error');
        """) == "ai_admitted:0:null,ai_settled:0:null,operation_error:0:0"
        psql(f"DELETE FROM public.ai_usage_ledger WHERE operation_id = '{late_live_op}';")

        fixture_owner_list = ", ".join(f"'{owner}'" for owner in fixture_owners)
        psql(
            f"""
            DELETE FROM public.product_events
            WHERE release_id = 'fixture-release-a';
            DELETE FROM public.product_event_operation_scopes
            WHERE release_id = 'fixture-release-a';
            DELETE FROM public.workspace_metric_eligibility_snapshots
            WHERE release_id = 'fixture-release-a';
            DELETE FROM public.workspace_registration_counts
            WHERE release_id = 'fixture-release-a';
            DELETE FROM public.metric_coverage
            WHERE release_id = 'fixture-release-a';
            DELETE FROM public.metric_report_snapshots
            WHERE release_id = 'fixture-release-a';
            DELETE FROM public.workspace_release_registry
            WHERE release_id = 'fixture-release-a';
            DELETE FROM auth.users WHERE id IN ({fixture_owner_list});
            """
        )
        psql(
            f"""
            UPDATE public.operator_acl SET active = false WHERE owner_key = '{owner_b}';
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT * FROM public.summarize('{release_test_snapshot}');
            """,
            expect_success=False,
        )

        cleanup_course = str(uuid4())
        cleanup_document = str(uuid4())
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.create_owned_course('Cleanup fixture');
            """
        )
        cleanup_course = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT id FROM public.courses WHERE title = 'Cleanup fixture';
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.create_owned_document('{cleanup_course}', 'Cleanup source');
            """
        )
        cleanup_document = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT id FROM public.documents WHERE title = 'Cleanup source';
            """
        )
        cleanup_intent = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT intent_id FROM public.create_document_upload_intent(
              '{cleanup_course}', '{cleanup_document}',
              '00000000-0000-0000-0000-000000000401',
              'remove.pdf', 'application/pdf', 1000
            );
            """
        )
        cleanup_key = scalar(
            f"SELECT object_key FROM public.upload_intents WHERE id = '{cleanup_intent}';"
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            INSERT INTO storage.objects(bucket_id, name)
            VALUES ('smartcampus-documents', '{cleanup_key}');
            """
        )
        psql(
            f"""
            UPDATE public.documents SET ingestion_status = 'ready'
            WHERE id = '{cleanup_document}';
            """
        )
        cleanup_chunk = scalar(
            f"""
            INSERT INTO public.document_chunks(
              owner_key, document_id, chunk_index, locator, excerpt
            ) VALUES (
              '{owner_b}', '{cleanup_document}', 0, 'cleanup-source', 'private source excerpt'
            ) RETURNING id;
            """
        )
        cleanup_thread = scalar(
            f"""
            INSERT INTO public.threads(owner_key, course_id, title)
            VALUES ('{owner_b}', '{cleanup_course}', 'Keep unrelated chat')
            RETURNING id;
            """
        )
        affected_message = scalar(
            f"""
            INSERT INTO public.messages(owner_key, thread_id, role, content)
            VALUES ('{owner_b}', '{cleanup_thread}', 'assistant', 'Private answer from source')
            RETURNING id;
            """
        )
        psql(
            f"""
            INSERT INTO public.messages(owner_key, thread_id, role, content)
            VALUES ('{owner_b}', '{cleanup_thread}', 'user', 'Retain unrelated conversation');
            INSERT INTO public.message_citations(owner_key, message_id, chunk_id, document_id)
            VALUES ('{owner_b}', '{affected_message}', '{cleanup_chunk}', '{cleanup_document}');
            """
        )
        cleanup_job = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT job_id FROM public.request_cleanup(
              'document', '{cleanup_document}', '00000000-0000-0000-0000-000000000402'
            );
            """
        )
        cleanup_lease = str(uuid4())
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.claim_cleanup('{cleanup_job}', '{cleanup_lease}', 120);
            """
        )
        psql(
            f"""
            UPDATE public.cleanup_jobs
            SET lease_expires_at = clock_timestamp() - interval '1 second'
            WHERE id = '{cleanup_job}';
            SET ROLE service_role;
            SELECT public.fail_cleanup(
              '{cleanup_job}', '{cleanup_lease}', 'expired_lease'
            );
            """,
            expect_success=False,
        )
        cleanup_lease = str(uuid4())
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.claim_cleanup('{cleanup_job}', '{cleanup_lease}', 120);
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.complete_cleanup('{cleanup_job}', '{cleanup_lease}');
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE service_role;
            DELETE FROM storage.objects
            WHERE bucket_id = 'smartcampus-documents' AND name = '{cleanup_key}';
            SELECT public.verify_cleanup_storage('{cleanup_job}', '{cleanup_lease}');
            SELECT public.complete_cleanup('{cleanup_job}', '{cleanup_lease}');
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000402',
              'delete_completed', null, 'automated', 'release-test', 'ops', null,
              '{cleanup_job}'
            );
            """
        )
        delete_cutoff = datetime.fromisoformat(
            scalar(
                """SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC',
                                  'YYYY-MM-DD"T"HH24:MI:SS.US');"""
            )
        ).replace(tzinfo=timezone.utc)
        delete_from_text = (delete_cutoff - timedelta(minutes=5)).isoformat()
        delete_cutoff_text = delete_cutoff.isoformat()
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.record_metric_coverage(
              'delete_completed', 'release-test', 'ops',
              '{delete_from_text}', '{delete_cutoff_text}',
              'complete', 100, 'fixture-v1', null, '{delete_cutoff_text}'
            );
            """
        )
        psql(f"UPDATE public.operator_acl SET active = true WHERE owner_key = '{owner_b}';")
        delete_snapshot = create_metrics_snapshot(
            owner_b,
            release_test_workspace,
            "release-test",
            delete_from_text,
            delete_cutoff_text,
            delete_from_text,
            cutoff=delete_cutoff_text,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value FROM public.summarize('{delete_snapshot}')
            WHERE metric = 'delete_completed' AND mode = 'ops';
            """
        ) == "1"
        assert scalar(
            f"SELECT state FROM public.cleanup_jobs WHERE id = '{cleanup_job}';"
        ) == "completed"
        assert scalar(
            f"SELECT count(*) FROM public.documents WHERE id = '{cleanup_document}';"
        ) == "0"
        assert scalar(
            f"""
            SELECT count(*) FROM public.messages message
            JOIN public.threads thread
              ON thread.owner_key = message.owner_key AND thread.id = message.thread_id
            WHERE thread.owner_key = '{owner_b}' AND thread.title = 'Keep unrelated chat'
              AND message.deleted_at IS NULL AND thread.deleted_at IS NULL
              AND message.role = 'user' AND message.content = 'Retain unrelated conversation';
            """
        ) == "1"
        assert scalar(
            f"SELECT content FROM public.messages WHERE id = '{affected_message}';"
        ) == "[Source removed]"
        assert scalar(
            f"SELECT count(*) FROM public.message_citations WHERE message_id = '{affected_message}';"
        ) == "0"
        assert scalar(
            f"SELECT count(*) FROM public.cleanup_job_objects WHERE job_id = '{cleanup_job}';"
        ) == "0"
        assert scalar(
            """
            SELECT count(*) FROM public.upload_admission_receipts
            WHERE operation_id = '00000000-0000-0000-0000-000000000401';
            """
        ) == "1"
        assert scalar(
            """
            SELECT terminal_status || ':' || (object_key IS NULL)::text
            FROM public.upload_admission_receipts
            WHERE operation_id = '00000000-0000-0000-0000-000000000401';
            """
        ) == "removed:true"
        terminal_replay_before = scalar(
            """
            SELECT (SELECT count(*) FROM public.upload_intents
                    WHERE operation_id = '00000000-0000-0000-0000-000000000401')
                   || ':' ||
                   (SELECT count(*) FROM public.upload_admission_receipts
                    WHERE operation_id = '00000000-0000-0000-0000-000000000401')
                   || ':' ||
                   (SELECT terminal_status FROM public.upload_admission_receipts
                    WHERE operation_id = '00000000-0000-0000-0000-000000000401');
            """
        )
        terminal_replay_result = psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT * FROM public.create_document_upload_intent(
              '{cleanup_course}', '{cleanup_document}',
              '00000000-0000-0000-0000-000000000401',
              'remove.pdf', 'application/pdf', 1000
            );
            """,
            expect_success=False,
        )
        assert "upload_intent_expired" in terminal_replay_result.stderr
        assert scalar(
            """
            SELECT (SELECT count(*) FROM public.upload_intents
                    WHERE operation_id = '00000000-0000-0000-0000-000000000401')
                   || ':' ||
                   (SELECT count(*) FROM public.upload_admission_receipts
                    WHERE operation_id = '00000000-0000-0000-0000-000000000401')
                   || ':' ||
                   (SELECT terminal_status FROM public.upload_admission_receipts
                    WHERE operation_id = '00000000-0000-0000-0000-000000000401');
            """
        ) == terminal_replay_before == "0:1:removed"
        retention_report_until = datetime.now(timezone.utc)
        retention_report_from = retention_report_until - timedelta(days=90)
        retention_report_from_text = retention_report_from.isoformat()
        retention_report_until_text = retention_report_until.isoformat()
        unproved_delete_operation = str(uuid4())
        unproved_delete_activity = str(uuid4())
        psql(
            f"""
            UPDATE public.cleanup_jobs
            SET completed_at = clock_timestamp() - interval '181 days'
            WHERE id = '{cleanup_job}';
            UPDATE public.cleanup_completion_receipts
            SET completed_at = clock_timestamp() - interval '60 days'
            WHERE cleanup_job_id = '{cleanup_job}';
            UPDATE public.product_events
            SET occurred_at = clock_timestamp() - interval '120 days'
            WHERE event_type = 'delete_completed' AND activity_id = '{cleanup_job}';
            INSERT INTO public.product_events(
              operation_id, event_type, actor_class, release_id, mode,
              activity_id, workspace_id, occurred_at
            ) VALUES (
              '{unproved_delete_operation}', 'delete_completed', 'automated',
              'release-test', 'ops', '{unproved_delete_activity}',
              '{release_test_workspace}', clock_timestamp() - interval '40 days'
            );
            INSERT INTO public.product_event_operation_scopes(
              operation_id, workspace_id, release_id
            ) VALUES (
              '{unproved_delete_operation}', '{release_test_workspace}', 'release-test'
            );
            SET ROLE service_role;
            SELECT public.record_metric_coverage(
              'delete_completed', 'release-test', 'ops',
              '{retention_report_from_text}', '{retention_report_until_text}',
              'complete', 100, 'fixture-v1'
            );
            SELECT public.prune_completed_cleanup_receipts();
            """
        )
        assert scalar(
            f"SELECT count(*) FROM public.cleanup_jobs WHERE id = '{cleanup_job}';"
        ) == "0"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value FROM public.summarize('{delete_snapshot}')
            WHERE metric = 'delete_completed' AND mode = 'ops';
            """
        ) == "1"
        post_prune_delete_snapshot = create_metrics_snapshot(
            owner_b,
            release_test_workspace,
            "release-test",
            retention_report_from_text,
            retention_report_until_text,
            retention_report_from_text,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT value || ':' || coverage_status || ':' || coverage_percent
            FROM public.summarize('{post_prune_delete_snapshot}')
            WHERE metric = 'delete_completed' AND mode = 'ops';
            """
        ) == "1:partial:99.99"
        deadline_id = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.deadlines(owner_key, course_id, title, due_on)
            VALUES ('{owner_a}', '{course_a}', 'Synthetic deadline', '2026-12-20')
            RETURNING id;
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            UPDATE public.deadlines
            SET status = 'completed', completed_at = now()
            WHERE id = '{deadline_id}';
            """
        )
        assert scalar(
            f"SELECT status FROM public.deadlines WHERE id = '{deadline_id}';"
        ) == "completed"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.delete_owned_deadline('{deadline_id}');
            """
        )
        assert scalar(
            f"""
            SELECT count(*) FROM public.deadlines
            WHERE id = '{deadline_id}' AND deleted_at IS NOT NULL;
            """
        ) == "1"
        cascade_deadline = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.deadlines(owner_key, course_id, title, due_on)
            VALUES ('{owner_a}', '{course_a}', 'Cascade deadline', '2026-12-21')
            RETURNING id;
            """
        )
        thread_id = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.threads(owner_key, course_id, title)
            VALUES ('{owner_a}', '{course_a}', 'Synthetic thread')
            RETURNING id;
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.messages(owner_key, thread_id, role, content)
            VALUES ('{owner_a}', '{thread_id}', 'user', 'Client write');
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE service_role;
            INSERT INTO public.messages(owner_key, thread_id, role, content)
            VALUES ('{owner_a}', '{thread_id}', 'assistant', 'Server write');
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.messages WHERE thread_id = '{thread_id}';
            """,
            expect_success=False,
        )

        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.accept_current_user_consent('privacy-v3');
            SELECT public.create_owned_course('B course');
            """
        )
        course_b = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT id FROM public.courses;
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            UPDATE public.courses SET title = 'Stolen title' WHERE id = '{course_b}';
            """
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT title FROM public.courses WHERE id = '{course_b}';
            """
        ) == "B course"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.create_owned_document('{course_b}', 'Forged');
            """,
            expect_success=False,
        )
        psql(
            f"""
            INSERT INTO public.documents(owner_key, course_id, title)
            VALUES ('{owner_a}', '{course_b}', 'Forged');
            """,
            expect_success=False,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT count(*) FROM public.courses WHERE owner_key = '{owner_b}';
            """
        ) == "0"

        course_race = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.create_owned_course('Concurrent lifecycle course');
            """
        )
        preexisting_thread = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            INSERT INTO public.threads(owner_key, course_id, title)
            VALUES ('{owner_b}', '{course_race}', 'Concurrent lifecycle thread')
            RETURNING id;
            """
        )
        course_race_results = run_concurrently(
            (
                "write",
                f"""
                BEGIN;
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                INSERT INTO public.deadlines(owner_key, course_id, title, due_on)
                VALUES ('{owner_b}', '{course_race}', 'Concurrent deadline', '2026-12-24');
                INSERT INTO public.threads(owner_key, course_id, title)
                VALUES ('{owner_b}', '{course_race}', 'Concurrent thread');
                RESET ROLE;
                SET ROLE service_role;
                INSERT INTO public.messages(owner_key, thread_id, role, content)
                VALUES ('{owner_b}', '{preexisting_thread}', 'assistant', 'Concurrent message');
                SELECT pg_sleep(0.1);
                COMMIT;
                """,
            ),
            (
                "delete",
                f"""
                BEGIN;
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT public.delete_owned_course('{course_race}');
                SELECT pg_sleep(0.1);
                COMMIT;
                """,
            ),
        )
        assert course_race_results["delete"].returncode == 0, (
            course_race_results["delete"].stdout + course_race_results["delete"].stderr
        )
        if course_race_results["write"].returncode != 0:
            assert "active_course_required" in course_race_results["write"].stderr, (
                course_race_results["write"].stdout + course_race_results["write"].stderr
            )
        assert scalar(
            f"""
            SELECT (
              (SELECT deleted_at IS NOT NULL FROM public.courses WHERE id = '{course_race}')
              AND NOT EXISTS (
                SELECT 1 FROM public.deadlines
                WHERE owner_key = '{owner_b}' AND course_id = '{course_race}'
                  AND deleted_at IS NULL
              )
              AND NOT EXISTS (
                SELECT 1 FROM public.threads
                WHERE owner_key = '{owner_b}' AND course_id = '{course_race}'
                  AND deleted_at IS NULL
              )
              AND NOT EXISTS (
                SELECT 1 FROM public.messages message
                JOIN public.threads thread
                  ON thread.owner_key = message.owner_key AND thread.id = message.thread_id
                WHERE thread.owner_key = '{owner_b}' AND thread.course_id = '{course_race}'
                  AND message.deleted_at IS NULL
              )
            );
            """
        ) == "t"

        document_race_course = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.create_owned_course('Concurrent source course');
            """
        )
        source_document_race = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.create_owned_document('{document_race_course}', 'Concurrent source');
            """
        )
        document_race_results = run_concurrently(
            (
                "write",
                f"""
                BEGIN;
                SET ROLE service_role;
                INSERT INTO public.deadlines(
                  owner_key, course_id, title, due_on, origin, source_document_id, source_locator
                ) VALUES (
                  '{owner_b}', '{document_race_course}', 'Concurrent extracted deadline',
                  '2026-12-25', 'extracted', '{source_document_race}', 'page:2'
                );
                SELECT pg_sleep(0.1);
                COMMIT;
                """,
            ),
            (
                "delete",
                f"""
                BEGIN;
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT public.delete_owned_document('{source_document_race}');
                SELECT pg_sleep(0.1);
                COMMIT;
                """,
            ),
        )
        assert document_race_results["delete"].returncode == 0, (
            document_race_results["delete"].stdout + document_race_results["delete"].stderr
        )
        if document_race_results["write"].returncode != 0:
            assert "active_source_document_required" in document_race_results["write"].stderr, (
                document_race_results["write"].stdout + document_race_results["write"].stderr
            )
        assert scalar(
            f"""
            SELECT (
              (SELECT deleted_at IS NOT NULL FROM public.documents
               WHERE id = '{source_document_race}')
              AND NOT EXISTS (
                SELECT 1 FROM public.deadlines
                WHERE owner_key = '{owner_b}'
                  AND source_document_id = '{source_document_race}'
                  AND deleted_at IS NULL
              )
            );
            """
        ) == "t"
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.delete_owned_course('{document_race_course}');
            """
        )

        def new_race_course(title):
            return scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT public.create_owned_course('{title}');
                """
            )

        def delete_race_course(course_id):
            return f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT public.delete_owned_course('{course_id}');
            """

        course_insert_cases = (
            (
                "deadline",
                lambda course_id, thread_id: f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_b}';
                    INSERT INTO public.deadlines(owner_key, course_id, title, due_on)
                    VALUES ('{owner_b}', '{course_id}', 'Ordered course deadline', '2026-12-26');
                """,
            ),
            (
                "thread",
                lambda course_id, thread_id: f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_b}';
                    INSERT INTO public.threads(owner_key, course_id, title)
                    VALUES ('{owner_b}', '{course_id}', 'Ordered course thread');
                """,
            ),
            (
                "message",
                lambda course_id, thread_id: f"""
                    SET ROLE service_role;
                    INSERT INTO public.messages(owner_key, thread_id, role, content)
                    VALUES ('{owner_b}', '{thread_id}', 'assistant', 'Ordered course message');
                """,
            ),
        )
        for kind, build_writer in course_insert_cases:
            for writer_first in (True, False):
                course_id = new_race_course(f"Ordered {kind} {writer_first}")
                message_parent_id = None
                if kind == "message":
                    message_parent_id = scalar(
                        f"""
                        SET ROLE authenticated;
                        SET request.jwt.claim.sub = '{owner_b}';
                        INSERT INTO public.threads(owner_key, course_id, title)
                        VALUES ('{owner_b}', '{course_id}', 'Ordered message parent')
                        RETURNING id;
                        """
                    )
                run_ordered_race(
                    build_writer(course_id, message_parent_id),
                    delete_race_course(course_id),
                    writer_first=writer_first,
                    writer_error=None if writer_first else "active_course_required",
                )
                assert scalar(
                    f"""
                    SELECT (
                      (SELECT deleted_at IS NOT NULL FROM public.courses WHERE id = '{course_id}')
                      AND NOT EXISTS (
                        SELECT 1 FROM public.deadlines
                        WHERE course_id = '{course_id}' AND deleted_at IS NULL
                      )
                      AND NOT EXISTS (
                        SELECT 1 FROM public.threads
                        WHERE course_id = '{course_id}' AND deleted_at IS NULL
                      )
                      AND NOT EXISTS (
                        SELECT 1 FROM public.messages message
                        JOIN public.threads thread
                          ON thread.owner_key = message.owner_key AND thread.id = message.thread_id
                        WHERE thread.course_id = '{course_id}' AND message.deleted_at IS NULL
                      )
                    );
                    """
                ) == "t"

        document_insert_cases = (
            (
                "extracted_deadline",
                lambda course_id, document_id: f"""
                    SET ROLE service_role;
                    INSERT INTO public.deadlines(
                      owner_key, course_id, title, due_on, origin, source_document_id, source_locator
                    ) VALUES (
                      '{owner_b}', '{course_id}', 'Ordered extracted deadline', '2026-12-27',
                      'extracted', '{document_id}', 'page:4'
                    );
                """,
            ),
            (
                "chunk",
                lambda course_id, document_id: f"""
                    SET ROLE service_role;
                    INSERT INTO public.document_chunks(
                      owner_key, document_id, chunk_index, locator, excerpt
                    ) VALUES (
                      '{owner_b}', '{document_id}', 0, 'page:4', 'Ordered extracted chunk'
                    );
                """,
            ),
        )
        for kind, build_writer in document_insert_cases:
            for writer_first in (True, False):
                course_id = new_race_course(f"Ordered document parent {kind} {writer_first}")
                document_id = scalar(
                    f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_b}';
                    SELECT public.create_owned_document('{course_id}', 'Ordered source {kind}');
                    """
                )
                run_ordered_race(
                    build_writer(course_id, document_id),
                    f"""
                        SET ROLE authenticated;
                        SET request.jwt.claim.sub = '{owner_b}';
                        SELECT public.delete_owned_document('{document_id}');
                    """,
                    writer_first=writer_first,
                    writer_error=(
                        None if writer_first else "active_source_document_required"
                    ),
                )
                assert scalar(
                    f"""
                    SELECT (
                      (SELECT deleted_at IS NOT NULL FROM public.documents WHERE id = '{document_id}')
                      AND NOT EXISTS (
                        SELECT 1 FROM public.document_chunks
                        WHERE document_id = '{document_id}' AND deleted_at IS NULL
                      )
                      AND NOT EXISTS (
                        SELECT 1 FROM public.deadlines
                        WHERE source_document_id = '{document_id}' AND deleted_at IS NULL
                      )
                    );
                    """
                ) == "t"
                psql(delete_race_course(course_id))

        # The FINAL-09 quota fixtures above exercise the daily cap separately.
        psql(
            """
            UPDATE public.upload_processing_attempts
            SET almaty_day = (now() at time zone 'Asia/Almaty')::date - 1;
            """
        )
        for writer_first in (True, False):
            finalize_course = new_race_course(
                f"Upload finalization ordering {writer_first}"
            )
            finalize_document = scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT public.create_owned_document(
                  '{finalize_course}', 'Upload finalization ordering'
                );
                """
            )
            finalize_intent = scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                SELECT intent_id FROM public.create_document_upload_intent(
                  '{finalize_course}', '{finalize_document}',
                  '{uuid4()}', 'finalize.pdf', 'application/pdf', 32
                );
                """
            )
            finalize_lease = str(uuid4())
            psql(
                f"""
                SET ROLE service_role;
                SELECT public.claim_document_upload(
                  '{finalize_intent}', '{owner_b}', '{finalize_lease}', 120
                );
                """
            )
            run_ordered_race(
                f"""
                    SET ROLE service_role;
                    SELECT public.complete_document_upload(
                      '{finalize_intent}', '{finalize_lease}', 32,
                      repeat('b', 64), 'pdf', 1,
                      '[{{"locator":"page:1","excerpt":"Finalized upload chunk"}}]'::jsonb
                    );
                """,
                f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_b}';
                    SELECT public.delete_owned_document('{finalize_document}');
                """,
                writer_first=writer_first,
                writer_error=(
                    None if writer_first else "active_source_document_required"
                ),
            )
            assert scalar(
                f"""
                SELECT (
                  (SELECT deleted_at IS NOT NULL FROM public.documents
                   WHERE id = '{finalize_document}')
                  AND NOT EXISTS (
                    SELECT 1 FROM public.document_chunks
                    WHERE document_id = '{finalize_document}' AND deleted_at IS NULL
                  )
                );
                """
            ) == "t"
            psql(delete_race_course(finalize_course))
            if not writer_first:
                psql(
                    f"""
                    SET ROLE service_role;
                    SELECT public.fail_document_upload(
                      '{finalize_intent}', '{finalize_lease}', 'parent_deleted'
                    );
                    RESET ROLE;
                    UPDATE public.upload_intents
                    SET expires_at = now() - interval '1 minute'
                    WHERE id = '{finalize_intent}';
                    SET ROLE service_role;
                    SELECT public.release_expired_document_upload('{finalize_intent}');
                    """
                )

        for writer_first in (True, False):
            edit_course = new_race_course(f"Ordered ordinary edits {writer_first}")
            edit_deadline = scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                INSERT INTO public.deadlines(owner_key, course_id, title, due_on)
                VALUES ('{owner_b}', '{edit_course}', 'Before edit', '2026-12-28')
                RETURNING id;
                """
            )
            edit_thread = scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                INSERT INTO public.threads(owner_key, course_id, title)
                VALUES ('{owner_b}', '{edit_course}', 'Before rename')
                RETURNING id;
                """
            )
            run_ordered_race(
                f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_b}';
                    UPDATE public.deadlines SET title = 'Edited deadline'
                    WHERE id = '{edit_deadline}' AND deleted_at IS NULL;
                    UPDATE public.threads SET title = 'Renamed thread'
                    WHERE id = '{edit_thread}' AND deleted_at IS NULL;
                """,
                delete_race_course(edit_course),
                writer_first=writer_first,
            )
            assert scalar(
                f"""
                SELECT (
                  (SELECT deleted_at IS NOT NULL FROM public.courses WHERE id = '{edit_course}')
                  AND NOT EXISTS (
                    SELECT 1 FROM public.deadlines
                    WHERE id = '{edit_deadline}' AND deleted_at IS NULL
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM public.threads
                    WHERE id = '{edit_thread}' AND deleted_at IS NULL
                  )
                );
                """
            ) == "t"

        for writer_first in (True, False):
            delete_course = new_race_course(f"Ordered ordinary delete {writer_first}")
            delete_deadline = scalar(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_b}';
                INSERT INTO public.deadlines(owner_key, course_id, title, due_on)
                VALUES ('{owner_b}', '{delete_course}', 'Before delete', '2026-12-29')
                RETURNING id;
                """
            )
            run_ordered_race(
                f"""
                    SET ROLE authenticated;
                    SET request.jwt.claim.sub = '{owner_b}';
                    SELECT public.delete_owned_deadline('{delete_deadline}');
                """,
                delete_race_course(delete_course),
                writer_first=writer_first,
                writer_error=None if writer_first else "deadline_not_found",
            )
            assert scalar(
                f"""
                SELECT (
                  (SELECT deleted_at IS NOT NULL FROM public.courses WHERE id = '{delete_course}')
                  AND (SELECT deleted_at IS NOT NULL FROM public.deadlines WHERE id = '{delete_deadline}')
                );
                """
            ) == "t"

        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.delete_owned_course(
              (SELECT id FROM public.courses WHERE title = 'Course 10')
            );
            """
        )
        barrier = threading.Barrier(2)
        course_results = []

        def create_course(title):
            barrier.wait()
            result = psql(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_a}';
                SELECT public.create_owned_course('{title}');
                """,
                expect_success=None,
            )
            course_results.append(result)

        workers = [
            threading.Thread(target=create_course, args=(f"Concurrent {n}",))
            for n in (1, 2)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        assert sum(result.returncode == 0 for result in course_results) == 1
        assert sum("course_cap_reached" in result.stderr for result in course_results) == 1
        assert scalar(
            f"""
            SELECT count(*) FROM public.courses
            WHERE owner_key = '{owner_a}' AND deleted_at IS NULL;
            """
        ) == "10"

        document_a = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT id FROM public.documents
            WHERE course_id = '{course_a}' AND deleted_at IS NULL
            ORDER BY created_at, id LIMIT 1;
            """
        )
        psql(
            f"""
            SET ROLE service_role;
            INSERT INTO public.deadlines(
              owner_key, course_id, title, due_on, origin, source_document_id, source_locator
            ) VALUES (
              '{owner_a}', '{course_a}', 'Source-backed deadline', '2026-12-22',
              'extracted', '{document_a}', 'page:3'
            );
            """
        )
        source_deadline = scalar(
            f"""
            SELECT id FROM public.deadlines
            WHERE owner_key = '{owner_a}' AND source_document_id = '{document_a}';
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.delete_owned_document('{document_a}');
            """
        )
        assert scalar(
            f"SELECT count(*) FROM public.deadlines WHERE id = '{source_deadline}' "
            "AND deleted_at IS NOT NULL;"
        ) == "1"
        barrier = threading.Barrier(2)
        document_results = []

        def create_document(title):
            barrier.wait()
            result = psql(
                f"""
                SET ROLE authenticated;
                SET request.jwt.claim.sub = '{owner_a}';
                SELECT public.create_owned_document('{course_a}', '{title}');
                """,
                expect_success=None,
            )
            document_results.append(result)

        workers = [
            threading.Thread(target=create_document, args=(f"Concurrent {n}",))
            for n in (1, 2)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        assert sum(result.returncode == 0 for result in document_results) == 1
        assert sum(
            "document_cap_reached" in result.stderr for result in document_results
        ) == 1
        assert scalar(
            f"""
            SELECT count(*) FROM public.documents
            WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
              AND deleted_at IS NULL;
            """
        ) == "5"

        psql(
            f"""
            INSERT INTO public.document_chunks(
              owner_key, document_id, chunk_index, locator, excerpt
            )
            SELECT owner_key, id, 0, 'p.1', 'Synthetic excerpt'
            FROM public.documents
            WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
              AND deleted_at IS NULL
            ORDER BY created_at LIMIT 1;
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.delete_owned_course('{course_a}');
            """
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.deadlines(owner_key, course_id, title, due_on)
            VALUES ('{owner_a}', '{course_a}', 'Deleted course deadline', '2026-12-23');
            """,
            expect_success=False,
        )
        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            INSERT INTO public.threads(owner_key, course_id, title)
            VALUES ('{owner_a}', '{course_a}', 'Deleted course thread');
            """,
            expect_success=False,
        )
        assert scalar(
            f"SELECT count(*) FROM public.deadlines WHERE id = '{manual_deadline}' "
            "AND deleted_at IS NOT NULL;"
        ) == "1"
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT count(*) FROM public.documents WHERE course_id = '{course_a}';
            """
        ) == "0"
        assert scalar(
            f"""
            SELECT count(*) FROM public.documents
            WHERE owner_key = '{owner_a}' AND course_id = '{course_a}'
              AND deleted_at IS NOT NULL;
            """
        ) == "6"
        assert scalar(
            f"""
            SELECT count(*) FROM public.document_chunks
            WHERE owner_key = '{owner_a}' AND deleted_at IS NOT NULL;
            """
        ) == "2"
        assert scalar(
            f"""
            SELECT count(*) FROM public.deadlines
            WHERE id = '{cascade_deadline}' AND deleted_at IS NOT NULL;
            """
        ) == "1"
        assert scalar(
            f"""
            SELECT count(*) FROM public.messages
            WHERE thread_id = '{thread_id}' AND deleted_at IS NOT NULL;
            """
        ) == "1"
        assert scalar(
            f"""
            SELECT count(*) FROM public.threads
            WHERE id = '{course_less_thread}' AND deleted_at IS NULL;
            """
        ) == "1"
        assert scalar(
            f"""
            SELECT count(*) FROM public.messages
            WHERE thread_id = '{course_less_thread}' AND deleted_at IS NULL;
            """
        ) == "1"
        psql(
            f"""
            SET ROLE service_role;
            INSERT INTO public.messages(owner_key, thread_id, role, content)
            VALUES ('{owner_a}', '{thread_id}', 'assistant', 'Write to deleted thread');
            """,
            expect_success=False,
        )

        assert scalar(
            """
            SELECT has_table_privilege('authenticated', 'public.courses', 'INSERT')
              || ':' || has_table_privilege('authenticated', 'public.documents', 'INSERT')
              || ':' || has_column_privilege(
                'service_role', 'public.document_chunks', 'excerpt', 'INSERT'
              )
              || ':' || has_table_privilege('service_role', 'public.document_chunks', 'SELECT');
            """
        ) == "false:false:true:false"
        psql(
            "SET ROLE anon; SELECT * FROM public.courses;",
            expect_success=False,
        )
        psql(
            "SET ROLE anon; SELECT public.create_owned_course('Anonymous');",
            expect_success=False,
        )
        jwt_secret = "local-postgrest-test-secret-32-bytes-minimum"
        command(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                postgrest_container,
                "--network",
                network,
                "-p",
                "127.0.0.1::3000",
                "-e",
                f"PGRST_DB_URI=postgres://authenticator:local-postgrest-only@{container}:5432/postgres",
                "-e",
                "PGRST_DB_SCHEMAS=public",
                "-e",
                "PGRST_DB_ANON_ROLE=anon",
                "-e",
                f"PGRST_JWT_SECRET={jwt_secret}",
                "-e",
                "PGRST_LOG_LEVEL=error",
                "postgrest/postgrest:v12.2.3",
            ]
        )
        postgrest_started = True
        mapped_port = command(
            ["docker", "port", postgrest_container, "3000/tcp"]
        ).stdout.strip().rsplit(":", 1)[1]
        api_root = f"http://127.0.0.1:{mapped_port}"
        for _ in range(60):
            try:
                with urlopen(api_root, timeout=2):
                    break
            except (URLError, HTTPException):
                time.sleep(1)
        else:
            pytest.fail("isolated PostgREST did not become ready")

        def authenticated_token(subject):
            def encode(value):
                return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")

            header = encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
            payload = encode(
                json.dumps(
                    {
                        "role": "authenticated",
                        "sub": subject,
                        "exp": int(time.time()) + 60,
                    }
                ).encode()
            )
            unsigned = f"{header}.{payload}"
            signature = hmac.new(
                jwt_secret.encode(), unsigned.encode(), hashlib.sha256
            ).digest()
            return f"{unsigned}.{encode(signature)}"

        def postgrest_courses(subject):
            request = Request(
                f"{api_root}/courses?select=id,title,owner_key",
                headers={"Authorization": f"Bearer {authenticated_token(subject)}"},
            )
            with urlopen(request, timeout=10) as response:
                assert response.status == 200
                return json.loads(response.read())

        courses_a = postgrest_courses(owner_a)
        courses_b = postgrest_courses(owner_b)
        assert courses_a and courses_b
        assert all(row["title"] != "B course" for row in courses_a)
        assert any(row["title"] == "B course" for row in courses_b)
        assert all(row["owner_key"] == owner_a for row in courses_a)
        assert all(row["owner_key"] == owner_b for row in courses_b)

        psql(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT public.create_owned_document('{cleanup_course}', 'Account cleanup source');
            """
        )
        account_document = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT id FROM public.documents WHERE title = 'Account cleanup source';
            """
        )
        account_intent = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT intent_id FROM public.create_document_upload_intent(
              '{cleanup_course}', '{account_document}',
              '00000000-0000-0000-0000-000000000405',
              'account-cleanup.pdf', 'application/pdf', 1000
            );
            """
        )
        account_object_key = scalar(
            f"SELECT object_key FROM public.upload_intents WHERE id = '{account_intent}';"
        )
        psql(
            f"""
            INSERT INTO storage.objects(bucket_id, name)
            VALUES ('smartcampus-documents', '{account_object_key}');
            """
        )
        prior_cleanup_jobs = [str(uuid4()), str(uuid4())]
        prior_cleanup_operations = [str(uuid4()), str(uuid4())]
        prior_cleanup_targets = [str(uuid4()), str(uuid4())]
        psql(
            f"""
            INSERT INTO public.cleanup_jobs(
              id, operation_id, owner_key, target_type, target_id, state,
              created_at, updated_at, completed_at
            ) VALUES
              ('{prior_cleanup_jobs[0]}', '{prior_cleanup_operations[0]}',
               '{owner_b}', 'document', '{prior_cleanup_targets[0]}',
               'completed', now(), now(), now()),
              ('{prior_cleanup_jobs[1]}', '{prior_cleanup_operations[1]}',
               '{owner_b}', 'course', '{prior_cleanup_targets[1]}',
               'completed', now(), now(), now());
            INSERT INTO public.cleanup_completion_receipts(
              cleanup_job_id, completed_at, target_type, release_id
            ) VALUES
              ('{prior_cleanup_jobs[0]}', now(), 'document', 'release-test'),
              ('{prior_cleanup_jobs[1]}', now(), 'course', 'release-test');
            """
        )
        queued_document_operation = str(uuid4())
        queued_document_job = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT job_id FROM public.request_cleanup(
              'document', '{account_document}', '{queued_document_operation}'
            );
            """
        )
        account_event = scalar(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000403',
              'course_created', '{owner_b}', null, 'release-test', 'live', null,
              '{cleanup_course}'
            );
            """
        )
        account_job = scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_b}';
            SELECT job_id FROM public.request_cleanup(
              'account', '{owner_b}', '00000000-0000-0000-0000-000000000404'
            );
            """
        )
        assert scalar(
            f"""
            SELECT count(*) FROM public.upload_admission_receipts
            WHERE operation_id = '00000000-0000-0000-0000-000000000405'
              AND owner_key IS NULL
              AND object_key = '{account_object_key}'
              AND request_fingerprint IS NULL;
            """
        ) == "1"
        assert scalar(
            f"SELECT owner_key IS NULL || ':' || actor_class || ':' || mode "
            f"FROM public.product_events WHERE event_id = '{account_event}';"
        ) == "true:automated:ops"
        account_lease = str(uuid4())
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.claim_cleanup('{account_job}', '{account_lease}', 120);
            """
        )
        assert scalar(
            f"""
            SET ROLE service_role;
            SELECT public.verify_cleanup_storage('{account_job}', '{account_lease}');
            """
        ) == "f"
        psql(
            f"""
            SET ROLE service_role;
            DELETE FROM storage.objects
            WHERE bucket_id = 'smartcampus-documents' AND name = '{account_object_key}';
            SELECT public.verify_cleanup_storage('{account_job}', '{account_lease}');
            RESET ROLE;
            DELETE FROM auth.users WHERE id = '{owner_b}';
            SET ROLE service_role;
            SELECT public.complete_cleanup('{account_job}', '{account_lease}');
            """
        )
        assert scalar(
            f"SELECT state || ':' || (owner_key IS NULL) || ':' || (target_id IS NULL) "
            f"FROM public.cleanup_jobs WHERE id = '{account_job}';"
        ) == "completed:true:true"
        assert scalar(
            f"""
            SELECT state || ':' || (owner_key IS NOT NULL)::text || ':' ||
                   (target_id = '{account_document}')::text || ':' ||
                   (operation_id = '{queued_document_operation}')::text || ':' ||
                   (SELECT count(*) FROM public.cleanup_job_objects
                    WHERE job_id = cleanup_jobs.id
                      AND bucket_id = 'smartcampus-documents'
                      AND object_key = '{account_object_key}')
            FROM public.cleanup_jobs
            WHERE id = '{queued_document_job}';
            """
        ) == "pending:true:true:true:1"
        queued_document_lease = str(uuid4())
        psql(
            f"""
            SET ROLE service_role;
            SELECT * FROM public.claim_cleanup(
              '{queued_document_job}', '{queued_document_lease}', 120
            );
            SELECT public.verify_cleanup_storage(
              '{queued_document_job}', '{queued_document_lease}'
            );
            SELECT public.complete_cleanup(
              '{queued_document_job}', '{queued_document_lease}'
            );
            """
        )
        assert scalar(
            f"""
            SELECT state || ':' || (owner_key IS NULL)::text || ':' ||
                   (target_id IS NULL)::text || ':' || (operation_id IS NULL)::text || ':' ||
                   (SELECT count(*) FROM public.cleanup_job_objects
                    WHERE job_id = cleanup_jobs.id)
            FROM public.cleanup_jobs
            WHERE id = '{queued_document_job}';
            """
        ) == "completed:true:true:true:0"
        for prior_job in prior_cleanup_jobs:
            assert scalar(
                f"""
                SELECT (owner_key IS NULL)::text || ':' ||
                       (target_id IS NULL)::text || ':' ||
                       (operation_id IS NULL)::text || ':' ||
                       (completed_at IS NOT NULL)::text
                FROM public.cleanup_jobs WHERE id = '{prior_job}';
                """
            ) == "true:true:true:true"
        assert scalar(
            f"""
            SELECT count(*) || ':' ||
                   string_agg(target_type, ',' ORDER BY target_type) || ':' ||
                   bool_and(release_id = 'release-test')
            FROM public.cleanup_completion_receipts
            WHERE cleanup_job_id IN ('{prior_cleanup_jobs[0]}', '{prior_cleanup_jobs[1]}');
            """
        ) == "2:course,document:true"
        assert scalar(
            f"SELECT count(*) FROM public.auth_profiles WHERE owner_key = '{owner_b}';"
        ) == "0"
        assert scalar(
            f"""
            SELECT count(*) FROM public.cleanup_job_objects
            WHERE job_id = '{account_job}' AND bucket_id = 'smartcampus-documents'
              AND object_key = '{account_object_key}' AND verified_absent_at IS NOT NULL;
            """
        ) == "0"
        assert scalar(
            f"""
            SELECT count(*) FROM public.cleanup_job_objects
            WHERE job_id = '{account_job}';
            """
        ) == "0"
        assert scalar(
            f"""
            SELECT count(*) FROM public.upload_admission_receipts
            WHERE operation_id = '00000000-0000-0000-0000-000000000405'
              AND owner_key IS NULL;
            """
        ) == "1"
        assert scalar(
            f"""
            SELECT terminal_status || ':' || (bucket_id IS NULL) || ':'
                   || (object_key IS NULL) || ':' || (intent_id IS NULL) || ':'
                   || (course_id IS NULL) || ':' || (document_id IS NULL) || ':'
                   || (request_fingerprint IS NULL)
            FROM public.upload_admission_receipts
            WHERE operation_id = '00000000-0000-0000-0000-000000000405';
            """
        ) == "removed:true:true:true:true:true:true"
        account_completion_at = scalar(
            f"""
            SELECT completed_at FROM public.cleanup_completion_receipts
            WHERE cleanup_job_id = '{account_job}';
            """
        )
        account_report_until = scalar("SELECT clock_timestamp();")
        psql(
            f"""
            SET ROLE service_role;
            SELECT public.append_event(
              '00000000-0000-0000-0000-000000000404',
              'delete_completed', null, 'automated', 'release-test', 'ops', null,
              '{account_job}'
            );
            SELECT public.record_metric_coverage(
              'delete_completed', 'release-test', 'ops',
              '{account_completion_at}', '{account_report_until}',
              'complete', 100, 'account-completion-fixture-v1'
            );
            RESET ROLE;
            UPDATE public.auth_profiles SET is_admin = true WHERE owner_key = '{owner_a}';
            INSERT INTO public.operator_acl(owner_key) VALUES ('{owner_a}')
            ON CONFLICT (owner_key) DO UPDATE
            SET active = true, revoked_at = null, expires_at = null;
            """
        )
        # Completion must already be tied to the queued request, independently
        # of when or how many times the reporting worker receives its message.
        assert scalar(f"""
          SELECT (operation_proof IS NOT NULL AND release_id='release-test')::text
          FROM public.cleanup_completion_receipts WHERE cleanup_job_id='{account_job}';
        """) == "true"
        account_delete_snapshot = create_metrics_snapshot(
            owner_a,
            release_test_workspace,
            "release-test",
            account_completion_at,
            account_report_until,
            account_completion_at,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT value || ':' || coverage_status
            FROM public.summarize('{account_delete_snapshot}')
            WHERE metric = 'delete_completed' AND mode = 'ops';
            """
        ) == "1:complete"
        assert scalar(
            f"""
            SELECT (SELECT target_type FROM public.cleanup_completion_receipts
                    WHERE cleanup_job_id = '{account_job}')
                   || ':' ||
                   (SELECT release_id FROM public.cleanup_completion_receipts
                    WHERE cleanup_job_id = '{account_job}')
                   || ':' ||
                   (SELECT (owner_key IS NULL AND target_id IS NULL AND operation_id IS NULL)::text
                    FROM public.cleanup_jobs WHERE id = '{account_job}');
            """
        ) == "account:release-test:true"
        psql(
            f"""
            UPDATE public.cleanup_jobs
            SET completed_at = clock_timestamp() - interval '181 days'
            WHERE id = '{account_job}';
            SELECT public.prune_completed_cleanup_receipts();
            """
        )
        # Use the same completion actor that the ops report counts.
        for non_worker_actor in ("ops", "staff"):
            invalid_actor = psql(
                f"""
                SET ROLE service_role;
                SELECT public.append_event(
                  '00000000-0000-0000-0000-000000000404',
                  'delete_completed', null, '{non_worker_actor}', 'release-test', 'ops',
                  null, '{account_job}'
                );
                """,
                expect_success=False,
            )
            assert "invalid_product_event" in invalid_actor.stderr

        completion_args = "'delete_completed', null, 'automated', 'release-test', 'ops'"
        for operation, outcome in (
            (str(uuid4()), "null"),
            ("00000000-0000-0000-0000-000000000404", "'different_result'"),
        ):
            conflict = psql(f"""
                SET ROLE service_role;
                SELECT public.append_event('{operation}', {completion_args}, {outcome}, '{account_job}');
            """, expect_success=False)
            assert "idempotency_conflict" in conflict.stderr
        assert scalar(f"""
            SET ROLE service_role;
            SELECT public.append_event('00000000-0000-0000-0000-000000000404',
                {completion_args}, null, '{account_job}') IS NOT NULL;
        """) == "t"
        assert scalar(
            f"""
            SELECT (SELECT count(*) FROM public.cleanup_jobs WHERE id = '{account_job}')
                   || ':' ||
                   (SELECT count(*) FROM public.cleanup_completion_receipts
                    WHERE cleanup_job_id = '{account_job}')
                   || ':' ||
                   (SELECT count(*) FROM public.product_events
                    WHERE event_type = 'delete_completed'
                      AND activity_id = '{account_job}'
                      AND release_id = 'release-test');
            """
        ) == "0:1:1"
        account_delete_after_prune_snapshot = create_metrics_snapshot(
            owner_a,
            release_test_workspace,
            "release-test",
            account_completion_at,
            account_report_until,
            account_completion_at,
        )
        assert scalar(
            f"""
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT value || ':' || coverage_status
            FROM public.summarize('{account_delete_after_prune_snapshot}')
            WHERE metric = 'delete_completed' AND mode = 'ops';
            """
        ) == "1:complete"

        command(
            ["docker", "exec", container, "createdb", "-U", "postgres", "recovery_check"]
        )
        backup = subprocess.run(
            ["docker", "exec", container, "pg_dump", "-U", "postgres", "-Fc", "postgres"],
            capture_output=True,
            timeout=120,
        )
        assert backup.returncode == 0, backup.stderr.decode(errors="replace")
        restored = subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                container,
                "pg_restore",
                "-U",
                "postgres",
                "-d",
                "recovery_check",
                "--no-owner",
            ],
            input=backup.stdout,
            capture_output=True,
            timeout=120,
        )
        assert restored.returncode == 0, restored.stderr.decode(errors="replace")
        assert command(
            [
                "docker",
                "exec",
                container,
                "psql",
                "-U",
                "postgres",
                "-d",
                "recovery_check",
                "-X",
                "-At",
                "-c",
                "SELECT count(*) || ':' || "
                "(SELECT current_version FROM public.consent_policy WHERE policy_key = 1) "
                "FROM public.auth_profiles;",
            ]
        ).stdout.strip() == "2:privacy-v3"

        for workspace_database, uploads_installed in (
            ("workspace_session_ordered", True),
            ("workspace_session_staging", False),
        ):
            command(["docker", "exec", container, "createdb", "-U", "postgres", workspace_database])

            def workspace_sql(sql, **kwargs):
                return psql(sql, database=workspace_database, **kwargs)

            def workspace_scalar(sql):
                return scalar(sql, database=workspace_database)

            workspace_sql(auth_and_storage_schema)
            for migration in ("001_workspace.sql", "002_grants.sql"):
                workspace_sql(migration_sql(migration))
            if uploads_installed:
                workspace_sql(migration_sql("003_uploads.sql"))
            workspace_sql(
                f"""
                INSERT INTO auth.users (id) VALUES ('{owner_a}'), ('{owner_b}');
                INSERT INTO public.courses (owner_key, title) VALUES
                  ('{owner_a}', 'Workspace owner course'), ('{owner_b}', 'Other owner course');
                """
            )
            check_workspace_session_rls(
                workspace_sql, workspace_scalar, owner_a, owner_b, uploads_installed=uploads_installed
            )

    finally:
        if postgrest_started:
            command(["docker", "rm", "-f", postgrest_container], check=False)
        command(["docker", "rm", "-f", container], check=False)
        command(["docker", "network", "rm", network], check=False)
