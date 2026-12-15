import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from uuid import uuid4

import pytest


ROOT = Path(__file__).resolve().parents[2]
POSTGRES_TEST = os.getenv("SMARTCAMPUS_POSTGRES_TEST") == "1"


@pytest.mark.skipif(
    not POSTGRES_TEST,
    reason="set SMARTCAMPUS_POSTGRES_TEST=1 to run disposable PostgreSQL integration",
)
def test_v2_schema_on_disposable_postgres():
    if shutil.which("docker") is None:
        pytest.skip("Docker is required for disposable PostgreSQL integration")

    container = f"smartcampus-schema-{uuid4().hex[:10]}"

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

    def psql(sql, *, expect_success=True):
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
                "postgres",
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

    def scalar(sql):
        lines = [
            line
            for line in psql(sql).stdout.splitlines()
            if line and not line.startswith(("SET", "INSERT ", "UPDATE "))
        ]
        assert lines, sql
        return lines[-1]

    command(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            container,
            "-e",
            "POSTGRES_PASSWORD=local-test-only",
            "postgres:16-alpine",
        ]
    )
    try:
        for _ in range(60):
            ready = command(
                ["docker", "exec", container, "pg_isready", "-U", "postgres"],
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
            CREATE SCHEMA auth;
            CREATE TABLE auth.users (
              id uuid PRIMARY KEY,
              raw_user_meta_data jsonb
            );
            CREATE FUNCTION auth.uid() RETURNS uuid
            LANGUAGE sql STABLE
            AS $fn$
              SELECT nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
            $fn$;
            """
        )
        for migration in (
            "database/supabase/migrations/001_workspace.sql",
            "database/supabase/migrations/002_grants.sql",
        ):
            psql((ROOT / migration).read_text())
        for migration in (
            "database/supabase/migrations/001_workspace.sql",
            "database/supabase/migrations/002_grants.sql",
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
            SELECT public.accept_current_user_consent('privacy-v2');
            SELECT public.create_owned_course('Course 1');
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
            SELECT public.accept_current_user_consent('privacy-v2');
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
            SET ROLE authenticated;
            SET request.jwt.claim.sub = '{owner_a}';
            SELECT public.delete_owned_document('{document_a}');
            """
        )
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
        ) == "1"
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
    finally:
        command(["docker", "rm", "-f", container], check=False)
