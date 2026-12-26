"""Synthetic no-I/O R3 result, closed grammar and Preview authority negatives."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace
from unittest import TestCase
from uuid import uuid4
from backend.app.services import ordinary_groq_local_recovery as recovery

class RecoveryShapeTests(TestCase):
    def row(self,state="settled"):
        return dict(document_id=str(uuid4()),chunk_id=str(uuid4()),page_or_section="paragraph:1",
                    quote=recovery.QUOTE,delivery_state=state)
    def test_closed_pair_and_local_only(self):
        self.assertTrue(recovery.exact_question(SimpleNamespace(locale="en",question=recovery.QUESTION)))
        for body in (
            SimpleNamespace(locale="en",question=recovery.QUESTION+" private"),
            SimpleNamespace(locale="ru",question=recovery.QUESTION),
            SimpleNamespace(locale="en",question=recovery.QUESTION,local_only=True),
            SimpleNamespace(locale="en",question=recovery.QUESTION,local_document_id=uuid4()),
        ):
            self.assertFalse(recovery.exact_question(body))
    def test_exact_known_or_volatile_not_a_fabricated_message(self):
        r=self.row()
        self.assertEqual(recovery.known_local(r)["citations"][0]["quote"],recovery.QUOTE)
        self.assertIn("local answer",recovery.known_local(r)["text"])
        for state in ("sending","uncertain"):
            r=self.row(state)
            self.assertIsNone(recovery.known_local(r))
            temporary=recovery.temporary(r)
            self.assertFalse(temporary["saved"])
            self.assertTrue(temporary["delivery_unconfirmed"])
            self.assertNotIn("id",temporary)
            self.assertEqual(temporary["citations"][0]["quote"],recovery.QUOTE)
        r=self.row("settled")
        self.assertFalse(recovery.temporary(r)["delivery_unconfirmed"])
        for changes in ({"quote":recovery.QUOTE+" private"},{"document_id":"not-id"},{"page_or_section":"paragraph:2"},{"delivery_state":"reserved"}):
            self.assertIsNone(recovery.temporary({**r,**changes}))
            self.assertIsNone(recovery.known_local({**r,**changes}))

    def test_idempotency_fingerprint_exact_method_path_and_data(self):
        b={"locale":"en","question":recovery.QUESTION}
        self.assertEqual(recovery.fingerprint("/threads/id/messages",b),
                         recovery.fingerprint("/threads/id/messages",dict(reversed(list(b.items())))))
        for path,body in (("/threads/other/messages",b),("/threads/id/messages",{**b,"local_only":True})):
            self.assertNotEqual(recovery.fingerprint("/threads/id/messages",b),recovery.fingerprint(path,body))

    def test_preview_scope_is_distinct_and_no_provider_env(self):
        try:
            from backend.app.routes.v2 import groq_professional_recovery_preview as p
        except ImportError as exc:
            self.skipTest(str(exc))
        import json
        fixture={"schema":p.SCHEMA,"tenant":p.TENANT,"branch":p.BRANCH,"actor":str(uuid4()),
            "course":str(uuid4()),"thread":str(uuid4()),"document":str(uuid4()),"chunk":str(uuid4()),
            "operation":str(uuid4()),"deployment":"dpl_FixturePreview1","host":"smartcampus-backend-abc123def-yerassyl-clous-projects.vercel.app",
            "team":"team_FixtureTeam1","project":"prj_FixtureProject1","repo":"12345","git_sha":"a"*40,
            "fault":"timeout_uncertain","issued_at":100,"expires_at":200,"notice_sha256":p.NOTICE_SHA,"synthetic_only":True}
        def env(obj):
            raw=json.dumps(obj,sort_keys=True,separators=(",",":"))
            return {"VERCEL":"1","VERCEL_ENV":"preview","VERCEL_TARGET_ENV":"preview","VERCEL_GIT_COMMIT_REF":p.BRANCH,
                p.FLAG:p.MODE,p.PROFILE:raw,p.PROFILE+"_SHA256":sha256(raw.encode()).hexdigest(),
                "SMARTCAMPUS_RELEASE_MODE":"workspace","SMARTCAMPUS_WORKSPACE_SERVICE":"1","SMARTCAMPUS_WORKSPACE_AUTH":"1",
                "SMARTCAMPUS_AI_MODE":"extractive","SMARTCAMPUS_PREVIEW_SUPABASE_REF":p.TENANT,
                "SMARTCAMPUS_SUPABASE_URL":f"https://{p.TENANT}.supabase.co",
                "VERCEL_DEPLOYMENT_ID":fixture["deployment"],"VERCEL_URL":fixture["host"],"VERCEL_PROJECT_ID":fixture["project"],
                "VERCEL_GIT_REPO_ID":fixture["repo"],"VERCEL_GIT_COMMIT_SHA":fixture["git_sha"],
                "VERCEL_GIT_PROVIDER":"github","VERCEL_GIT_REPO_OWNER":"yerassyl-clou","VERCEL_GIT_REPO_SLUG":"SmartCampus"}
        actual=env(fixture)
        self.assertIsNotNone(p._fixture(actual,150))
        for vals in ({"VERCEL_ENV":"production"},{"VERCEL_TARGET_ENV":"production"},
            {"SMARTCAMPUS_PRODUCTION_REF":"fixture"},{"GROQ_API_KEY":"synthetic"},
            {"SMARTCAMPUS_GROQ_PREVIEW_GATE":"protected-one-shot-v1"},{"SMARTCAMPUS_AI_MODE":"groq"},
            {"VERCEL_DEPLOYMENT_ID":"dpl_OtherFixture1"},{"VERCEL_GIT_COMMIT_REF":"dev"}):
            self.assertIsNone(p._fixture({**actual,**vals},150))
        for vals in ({"fault":"actual_provider"},{"synthetic_only":False},{"tenant":"other"},
                     {"operation":fixture["chunk"]},{"expires_at":151,"notice_sha256":"0"*64}):
            self.assertIsNone(p._fixture(env({**fixture,**vals}),150))
        self.assertIsNone(p._fixture(actual,200))
        self.assertIsNone(p._fixture({**actual,p.PROFILE:actual[p.PROFILE]+" "},150))
