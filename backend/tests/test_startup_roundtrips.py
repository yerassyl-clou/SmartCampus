"""Startup query equivalence. Synthetic data and a DB contract double only."""
import os
import sqlite3
import sys
from contextlib import contextmanager
from types import ModuleType, SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID

from fastapi import HTTPException

from backend.app.data import workspace_pg as pg
from backend.app.routes.session import verified_claims
from backend.app.routes.v2.workspace import page, pg_courses


ACTOR = str(UUID(int=100))
OTHER = str(UUID(int=200))


class PageDB:
    """Exercise real batching SQL minus Postgres's UUID text cast."""
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("ATTACH DATABASE ':memory:' AS public")
        self.db.executescript("""
            CREATE TABLE public.courses
               (id TEXT, owner_key TEXT, title TEXT, created_at TEXT, deleted_at TEXT);
            CREATE TABLE public.documents
               (owner_key TEXT, course_id TEXT, deleted_at TEXT);
        """)
        self.roundtrips = 0

    def execute(self, sql, args):
        self.roundtrips += 1
        return self.db.execute(sql.replace("p.id::text", "p.id").replace("%s", "?"),
                               tuple(str(x) if isinstance(x, UUID) else x for x in args))


class StartupPageTest(TestCase):
    def setUp(self):
        self.store = PageDB()
        self.addCleanup(self.store.db.close)
        c1, c2, c3, c4 = (str(UUID(int=i)) for i in range(1, 5))
        self.store.db.executemany("INSERT INTO public.courses VALUES(?,?,?,?,?)", (
            (c1, ACTOR, "A", "2026-01-01", None),
            (c2, ACTOR, "B", "2026-01-02", None),
            (c3, ACTOR, "Deleted", "2026-01-03", "2026-01-04"),
            (c4, OTHER, "Foreign", "2026-01-04", None),
        ))
        self.store.db.executemany("INSERT INTO public.documents VALUES(?,?,?)", (
            (ACTOR, c1, None), (ACTOR, c1, None), (ACTOR, c1, "2026-01-02"),
            (ACTOR, c3, None), (OTHER, c4, None),
            # Defense in depth against a same-course foreign row, independent
            # of the native FK and RLS which also reject this in production.
            (OTHER, c1, None),
        ))

    def test_startup_route_uses_one_statement_and_keeps_cursor_and_fields(self):
        calls = []
        @contextmanager
        def transaction(actor):
            calls.append(actor)
            yield self.store
        request = SimpleNamespace(state=SimpleNamespace(request_id="synthetic-request"))
        with patch.object(pg, "transaction", transaction):
            payload = pg_courses(request, cursor=None, limit=1, actor=ACTOR)
        self.assertEqual(payload, {
            "request_id":"synthetic-request",
            "data": {
                "items":[{"id":str(UUID(int=1)), "name":"A", "created_at":"2026-01-01", "document_count":2}],
                "next_cursor":str(UUID(int=1)), "owned_count":2, "course_limit":10
            }
        })
        self.assertEqual((calls, self.store.roundtrips), ([ACTOR], 1))

    def test_next_and_empty_page_maintain_total_and_zero_documents(self):
        rows, total = pg.course_page(self.store, ACTOR, UUID(int=1), 1)
        self.assertEqual(total, 2)
        self.assertEqual(page(rows, 1), {"items":[{
            "id":str(UUID(int=2)), "name":"B", "created_at":"2026-01-02", "document_count":0
        }], "next_cursor":None})
        self.assertEqual(pg.course_page(self.store, ACTOR, UUID(int=2), 1), ([], 2))
        self.assertEqual(pg.course_page(self.store, str(UUID(int=300)), UUID(int=0), 1), ([], 0))
        self.assertEqual(self.store.roundtrips, 3)


class WorkspaceDB:
    def __init__(self, access="active"):
        self.access = access
        self.trace = []
        self.consent = "v2.0.0"

    def execute(self, sql, args=None):
        self.trace.append(sql)
        if "workspace_access_status() AS access" in sql:
            return SimpleNamespace(fetchone=lambda: {"access":self.access})
        if "api_profile()" in sql:
            return SimpleNamespace(fetchone=lambda: {
                "current_version":"v2.0.0", "consent_version":self.consent, "declined_version":None, "admin":False
            })
        if "profile_names(" in sql:
            return SimpleNamespace(fetchall=lambda: [{
                "account_id":ACTOR, "manual_name":None, "google_name":"Synthetic QA"
            }])
        if sql.lstrip().startswith(("SET LOCAL ", "SELECT set_config(")):
            return None
        raise AssertionError(sql)


class StartupProfileTest(TestCase):
    @contextmanager
    def fake_connection(self, db, actor=ACTOR):
        driver = ModuleType("psycopg")
        driver.Error = type("SyntheticPostgresError", (Exception,), {})
        driver.connect = lambda dsn, **kw: self.db_context(db, dsn, kw)
        rows = ModuleType("psycopg.rows")
        rows.dict_row = object()
        stamp = verified_claims.set({"sub":actor})
        try:
            with patch.dict(sys.modules, {"psycopg":driver, "psycopg.rows":rows}), patch.dict(
                    os.environ, {"SMARTCAMPUS_DATABASE_URL":"host=/tmp/synthetic-not-a-live-database"}, clear=True):
                yield
        finally:
            verified_claims.reset(stamp)

    @contextmanager
    def db_context(self, db, dsn, options):
        self.assertEqual(dsn, "host=/tmp/synthetic-not-a-live-database")
        self.assertIsNone(options["prepare_threshold"])
        yield db

    def test_session_queries_one_live_profile_in_each_verified_transaction(self):
        db = WorkspaceDB()
        with self.fake_connection(db):
            result = pg.session_info(ACTOR)
            self.assertEqual(result["consent_state"], "accepted")
            self.assertEqual(result["display_name"], "Synthetic QA")
            self.assertTrue(result["verified"])
            self.assertIn("SET LOCAL ROLE smartcampus_workspace_api", db.trace)
            self.assertEqual(sum("api_profile()" in sql for sql in db.trace), 1)
            self.assertEqual(len(db.trace), 7)
            db.consent = None
            self.assertEqual(pg.session_info(ACTOR)["consent_state"], "missing")
            self.assertEqual(sum("api_profile()" in sql for sql in db.trace), 2)

    def test_denied_session_does_not_get_profile_or_names(self):
        db = WorkspaceDB(access="denied")
        with self.fake_connection(db), self.assertRaises(HTTPException) as exc:
            pg.session_info(ACTOR)
        self.assertEqual(exc.exception.status_code, 403)
        self.assertFalse(any("api_profile()" in sql or "profile_names(" in sql for sql in db.trace))

    def test_existing_consent_bound_transaction_still_fails_closed(self):
        db = WorkspaceDB()
        db.consent = "old"
        with self.fake_connection(db), self.assertRaises(HTTPException) as exc:
            with pg.transaction(ACTOR):
                self.fail("stale consent must not expose DB")
        self.assertEqual((exc.exception.status_code, exc.exception.detail), (403, "consent_required"))
