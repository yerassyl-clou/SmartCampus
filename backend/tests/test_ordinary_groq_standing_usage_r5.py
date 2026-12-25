"""Ordinary usage API remains actor-owned and truthful during Standing V2."""
import os
from contextlib import contextmanager
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException
from psycopg import Error as DatabaseError
from backend.app.routes.v2 import pg_chat as chat

TARGET=("dpl_FixtureReviewedHost","a"*40,"xfixvobhhzdvxajjwjlj")
NOW="2026-12-24T16:00:00+00:00"
RESET="2026-12-24T19:00:00+00:00"
COMMON={"used":15,"daily_limit":15,"server_time":NOW,"resets_at":RESET}
LEGACY={**COMMON,"used":0}
PROD=dict(SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE=chat.GROQ_STANDING_MODE,
          VERCEL_ENV="production",VERCEL_TARGET_ENV="production",
          VERCEL_DEPLOYMENT_ID=TARGET[0],VERCEL_GIT_COMMIT_SHA=TARGET[1],
          SMARTCAMPUS_PRODUCTION_SUPABASE_REF=TARGET[2])

class Database:
    def __init__(self,rows):
        self.rows=iter(rows)
        self.queries=[]
    def execute(self,query,args=None):
        self.queries.append((query,args))
        row=next(self.rows)
        if isinstance(row,Exception):
            raise row
        self.row=row
        return self
    def fetchone(self):
        return self.row

class StandingUsageTests(TestCase):
    def invoke(self,rows,env=None,expected=None,unavailable=False):
        db=Database(rows)
        actor="verified-own-actor"
        @contextmanager
        def transaction(user):
            self.assertEqual(user,actor)
            yield db
        with patch.dict(os.environ,PROD if env is None else env,clear=True), \
             patch.object(chat,"transaction",transaction), \
             patch.object(chat,"response",side_effect=lambda _,row:row):
            if unavailable:
                with self.assertRaises(HTTPException) as hit:
                    chat.chat_usage(object(),actor=actor)
                self.assertEqual((hit.exception.status_code,hit.exception.detail),(503,"usage_unavailable"))
            else:
                self.assertEqual(chat.chat_usage(object(),actor=actor),expected)
        return db.queries

    def test_standing_uses_exact_shared_actor_read_not_ordinary_counter(self):
        queries=self.invoke([{"ok":True},COMMON],expected=COMMON)
        self.assertEqual(len(queries),2)
        self.assertIn("ordinary_standing_personal_usage",queries[0][0])
        self.assertIn("ordinary_standing_personal_usage(%s,%s,%s)",queries[1][0])
        self.assertEqual(queries[1][1],TARGET)
        self.assertNotIn("chat_usage()",str(queries))

    def test_missing_or_unmounted_rpc_is_explicitly_unavailable(self):
        for rows in ([{"ok":False}], [None], [{"ok":True},None],
                     [DatabaseError("fixture")],[{"ok":True},DatabaseError("fixture")]):
            with self.subTest(rows=rows):
                queries=self.invoke(rows,unavailable=True)
                self.assertEqual(len(queries),len(rows))
                self.assertNotIn("chat_usage()",str(queries))

    def test_malformed_native_count_cannot_show_false_usage(self):
        for row in ({**COMMON,"used":None},{**COMMON,"used":-1},
                    {**COMMON,"used":True},{**COMMON,"daily_limit":150}):
            with self.subTest(row=row):
                self.assertEqual(len(self.invoke([{"ok":True},row],unavailable=True)),2)

    def test_standing_preview_or_missing_host_fails_closed(self):
        for env in ({**PROD,"VERCEL_ENV":"preview"},{**PROD,"VERCEL_TARGET_ENV":"preview"},
                    {**PROD,"VERCEL_DEPLOYMENT_ID":""},{**PROD,"VERCEL_GIT_COMMIT_SHA":""},
                    {**PROD,"SMARTCAMPUS_PRODUCTION_SUPABASE_REF":""}):
            with self.subTest(env=env):
                self.assertFalse(self.invoke([],env,unavailable=True))

    def test_v1_shared_and_legacy_usage_semantics_are_unchanged(self):
        env={**PROD,"SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE":"v1"}
        q=self.invoke([{"ok":True},COMMON],env,expected=COMMON)
        self.assertIn("personal_usage()",q[1][0])
        q=self.invoke([{"ok":True},None,LEGACY],env,expected=LEGACY)
        self.assertIn("chat_usage()",q[-1][0])
        q=self.invoke([{"ok":False},LEGACY],env,expected=LEGACY)
        self.assertEqual(len(q),2)
