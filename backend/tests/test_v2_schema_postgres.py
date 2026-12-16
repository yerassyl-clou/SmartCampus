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

    finally:
        if postgrest_started:
            command(["docker", "rm", "-f", postgrest_container], check=False)
        command(["docker", "rm", "-f", container], check=False)
        command(["docker", "network", "rm", network], check=False)
