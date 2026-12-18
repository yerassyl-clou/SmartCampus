import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest


ROOT = Path(__file__).resolve().parents[2]
POSTGRES_TEST = os.getenv("SMARTCAMPUS_POSTGRES_TEST") == "1"


def check_workspace_session_rls(psql, scalar, owner, outsider):
    issuer = "https://staging.supabase.co/auth/v1"
    owner_session, outsider_session, second_session = (str(uuid4()) for _ in range(3))
    psql(
        f"""
        ALTER TABLE auth.users ADD COLUMN email text,
          ADD COLUMN email_confirmed_at timestamptz,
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
    psql((ROOT / "database/supabase/migrations/004_workspace_session.sql").read_text())
    assert scalar(owner_request + verify) == "denied"
    psql(
        f"""
        INSERT INTO smartcampus_private.workspace_owner (owner_key, google_email, issuer)
        VALUES ('{owner}', 'owner@example.test', '{issuer}');
        """
    )
    assert scalar(owner_request + verify) == "active"
    psql((ROOT / "database/supabase/migrations/005_workspace_session_rls.sql").read_text())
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
    # The staging-like check above runs with the baseline workspace migrations.
    # Projects that also install uploads inherit the same active-session gate.
    psql((ROOT / "database/supabase/migrations/003_uploads.sql").read_text())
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

    psql(f"DELETE FROM auth.sessions WHERE id = '{owner_session}';")
    assert scalar(owner_request + verify) == "invalid"
    assert scalar(owner_request + permitted) == "f"
    assert scalar(owner_request + "SELECT count(*) FROM public.courses;") == "0"
    assert scalar(owner_request + "SELECT count(*) FROM public.auth_profiles;") == "0"
    assert scalar(owner_request + "SELECT count(*) FROM storage.objects WHERE bucket_id = 'smartcampus-documents';") == "0"
    psql(owner_request + "SELECT public.create_owned_course('Revoked write');", expect_success=False)
    assert scalar(as_session(owner, second_session) + verify) == "active"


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

    def wait_for_activity(application_name):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if scalar(
                f"""
                SELECT count(*) FROM pg_stat_activity
                WHERE application_name = '{application_name}'
                  AND state = 'active'
                  AND query LIKE 'SELECT pg_sleep%';
                """
            ) == "1":
                return
            time.sleep(0.02)
        pytest.fail(f"database session {application_name} did not reach its pause")

    def run_ordered_race(writer_sql, delete_sql, *, writer_first, writer_error=None):
        writer_app = f"f03-writer-{uuid4().hex[:8]}"
        delete_app = f"f03-delete-{uuid4().hex[:8]}"
        results = {}

        def run_delete():
            results["delete"] = psql(
                f"""
                SET application_name = '{delete_app}';
                BEGIN;
                {delete_sql}
                SELECT pg_sleep(0.5);
                COMMIT;
                """,
                expect_success=None,
            )

        if writer_first:
            def run_writer():
                results["writer"] = psql(
                    f"""
                    SET application_name = '{writer_app}';
                    BEGIN;
                    {writer_sql}
                    SELECT pg_sleep(0.5);
                    COMMIT;
                    """,
                    expect_success=None,
                )

            writer_thread = threading.Thread(target=run_writer)
            writer_thread.start()
            wait_for_activity(writer_app)
            run_delete()
            writer_thread.join(timeout=10)
            assert not writer_thread.is_alive(), "writer transaction did not finish"
            assert results["writer"].returncode == 0, (
                results["writer"].stdout + results["writer"].stderr
            )
        else:
            delete_thread = threading.Thread(target=run_delete)
            delete_thread.start()
            wait_for_activity(delete_app)
            results["writer"] = psql(writer_sql, expect_success=None)
            delete_thread.join(timeout=10)
            assert not delete_thread.is_alive(), "delete transaction did not finish"
            if writer_error is None:
                assert results["writer"].returncode == 0, (
                    results["writer"].stdout + results["writer"].stderr
                )
            else:
                assert writer_error in results["writer"].stderr, (
                    results["writer"].stdout + results["writer"].stderr
                )

        assert results["delete"].returncode == 0, (
            results["delete"].stdout + results["delete"].stderr
        )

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
              raw_user_meta_data jsonb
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
        for migration in (
            "database/supabase/migrations/001_workspace.sql",
            "database/supabase/migrations/002_grants.sql",
            "database/supabase/migrations/003_uploads.sql",
        ):
            psql((ROOT / migration).read_text())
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
        for migration in (
            "database/supabase/migrations/001_workspace.sql",
            "database/supabase/migrations/002_grants.sql",
            "database/supabase/migrations/003_uploads.sql",
        ):
            psql((ROOT / migration).read_text())

        owner_a = "00000000-0000-0000-0000-000000000001"
        owner_b = "00000000-0000-0000-0000-000000000002"
        psql(
            f"""
            INSERT INTO auth.users VALUES
              ('{owner_a}', '{{"name":"Synthetic A"}}'),
              ('{owner_b}', '{{"name":"Synthetic B"}}');
            """
        )
        assert scalar(
            """
            SELECT count(*) || ':' ||
              bool_and(not is_admin and not verified_consent
                       and account_class = 'registered')
            FROM public.auth_profiles;
            """
        ) == "2:true"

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
        psql(
            "UPDATE public.consent_policy SET current_version = 'privacy-v3' WHERE policy_key = 1;"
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
            SELECT public.accept_current_user_consent('privacy-v2');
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
        psql(
            f"""
            UPDATE public.documents
            SET source_bytes = 7499992
            WHERE owner_key = '{owner_a}'
              AND source_key LIKE 'synthetic/%capacity-source-%';
            """
        )
        psql(
            f"""
            UPDATE public.upload_intents
            SET created_at = now() - interval '1 day'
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
              FOR n IN 1..66 LOOP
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
                  10000000,
                  repeat('c', 64), 'pdf', 1, 'ready'
                );
              END LOOP;
            END $$;
            """
        )
        assert scalar(
            "SELECT sum(source_bytes) FROM public.documents WHERE source_key like 'synthetic/global/%';"
        ) == "660000000"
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
              FROM generate_series(1, 66) n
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
            except URLError:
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
                f"{api_root}/courses?select=id,title",
                headers={"Authorization": f"Bearer {authenticated_token(subject)}"},
            )
            with urlopen(request, timeout=10) as response:
                assert response.status == 200
                return json.loads(response.read())

        courses_a = postgrest_courses(owner_a)
        courses_b = postgrest_courses(owner_b)
        assert courses_a and all(row["title"] != "B course" for row in courses_a)
        assert [row["title"] for row in courses_b] == ["B course"]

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

        workspace_database = "workspace_session_check"
        command(["docker", "exec", container, "createdb", "-U", "postgres", workspace_database])
        psql(auth_and_storage_schema, database=workspace_database)
        for migration in ("001_workspace.sql", "002_grants.sql"):
            psql((ROOT / "database/supabase/migrations" / migration).read_text(), database=workspace_database)
        psql(
            f"""
            INSERT INTO auth.users (id) VALUES ('{owner_a}'), ('{owner_b}');
            INSERT INTO public.courses (owner_key, title) VALUES
              ('{owner_a}', 'Workspace owner course'), ('{owner_b}', 'Other owner course');
            """,
            database=workspace_database,
        )
        check_workspace_session_rls(
            lambda sql, **kwargs: psql(sql, database=workspace_database, **kwargs),
            lambda sql: scalar(sql, database=workspace_database),
            owner_a,
            owner_b,
        )

    finally:
        if postgrest_started:
            command(["docker", "rm", "-f", postgrest_container], check=False)
        command(["docker", "rm", "-f", container], check=False)
        command(["docker", "network", "rm", network], check=False)
