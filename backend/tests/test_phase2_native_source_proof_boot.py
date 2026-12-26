"""Actual local signed ASGI/TUS finalization and genuine native text; no network or live DB."""
from contextlib import contextmanager
from importlib import reload
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch
from uuid import UUID
import os
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from fastapi import FastAPI
from fastapi.testclient import TestClient
import jwt

from backend.app.auth_v2 import require_actor
from backend.app.routes.v2 import files
from backend.app.services.assistant import phase2_axforge_preview as ax
from backend.app.services.assistant import phase2_native_source_proof as native
from backend.app.services.assistant import production_bootstrap as platform
from backend.app.services.assistant import vercel_identity as v
from backend.app.services.assistant.preview_source_proof_runtime import PreviewPdfFixture, PreviewSourceProofRuntime

PDF=Path(__file__).with_name("fixtures").joinpath("phase2-native-river-qa.pdf").read_bytes()
ACTOR=str(UUID(int=24))
COURSE,DOC,UPLOAD,IDEMP=(UUID(int=x) for x in (25,26,27,28))
KID="phase2-axforge-preview-fixture"
PLATFORM_ID="fixture-platform"
TEAM="team_"+"t"*16
PROJECT="prj_"+"p"*16
HOST="smartcampus-backend-a12345678-yerassyl-clous-projects.vercel.app"
TEST_SHA="a"*40
DEP="dpl_TestTarget001"
ENV={native.GATE:native.SCOPE,"VERCEL":"1","VERCEL_ENV":"preview","VERCEL_TARGET_ENV":"preview",
     "VERCEL_GIT_COMMIT_REF":ax.BRANCH,"VERCEL_DEPLOYMENT_ID":DEP,"VERCEL_GIT_COMMIT_SHA":TEST_SHA,
     "VERCEL_URL":HOST,"SMARTCAMPUS_PREVIEW_SUPABASE_REF":ax.TENANT,
     "SMARTCAMPUS_SUPABASE_URL":f"https://{ax.TENANT}.supabase.co",
     "SMARTCAMPUS_WORKSPACE_SERVICE":"1","SMARTCAMPUS_WORKSPACE_AUTH":"1","SMARTCAMPUS_RELEASE_MODE":"workspace"}


class Result:
    def __init__(self,row=None):
        self.row=row

    def fetchone(self):
        return self.row


class NativeProofTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review=Ed25519PrivateKey.generate()
        cls.vercel=generate_private_key(public_exponent=65537,key_size=2048)

    def setUp(self):
        self.now=int(time.time())
        self.env=dict(ENV)
        self.pins={KID:ax.ScopedReviewKey(self.review.public_key(),self.now-100,self.now+950)}
        self.plat={PLATFORM_ID:self.vercel.public_key()}
        self.runtime=native.Phase2NativeSourceProofRuntime(native.target_from_env(self.env),self.plat,self.pins)
        self.active=True
        self.grant=True
        self.change=""
        self.claims=0
        self.proof_reads=0
        self.proof_writes=[]
        self.legacy_writes=[]
        self.failed=[]
        self.before=SimpleNamespace(id=UPLOAD,course_id=COURSE,status="reserved",expired=False,
            reserved_bytes=len(PDF),original_filename="fixture.pdf",media_type="application/pdf",
            expected_sha256=native.ORIGINAL,is_syllabus=True)
        self.capsule=self.caps()
        self.auth_token=self.oidc()

    def caps(self,typ=native.TYP,signer=None,**fields):
        return jwt.encode({"iss":native.ISSUER,"aud":native.AUDIENCE,"sub":ACTOR,"iat":self.now-2,"nbf":self.now-1,
            "exp":self.now+120,"scope":native.SCOPE,"vercel_team":TEAM,"vercel_project":PROJECT,
            "deployment":DEP,"git_sha":TEST_SHA,"branch":ax.BRANCH,"hostname":HOST,"tenant":ax.TENANT,
            "course":str(COURSE),"document":str(DOC),"original_sha":native.ORIGINAL,"protected_evidence_sha":"4"*64,
            **fields},signer or self.review,algorithm="EdDSA",headers={"kid":KID,"typ":typ})

    def oidc(self,signer=None,environment="preview",**fields):
        return jwt.encode({"iss":v._ISSUER,"aud":v._AUDIENCE,"sub":f"owner:{v._TEAM}:project:{v._PROJECT}:environment:{environment}",
            "iat":self.now-2,"nbf":self.now-2,"exp":self.now+120,"owner":v._TEAM,"owner_id":TEAM,"project":v._PROJECT,
            "project_id":PROJECT,"deployment_id":DEP,"environment":environment,**fields},
            signer or self.vercel,algorithm="RS256",headers={"kid":PLATFORM_ID})

    def execute(self,sql,args=(),**_):
        if "phase2_native_pdf_upload_capsule" in sql:
            self.proof_reads+=1
            if self.change=="expire_at_completion" and self.proof_reads>=3:
                self.active=False
            if tuple(args)==(DEP,TEST_SHA,ax.TENANT,COURSE,DOC) and self.active:
                return Result({"capsule":self.capsule})
            return Result({"capsule":None})
        if "claim_document_upload" in sql:
            self.claims+=1
            self.before.status="processing"
            self.before.lease_token=args[2]
            return Result()
        if "consume_upload_parts" in sql:
            return Result({"payload":PDF})
        if "SET LOCAL statement_timeout='1500ms'" in sql:
            return Result()
        if "settle_processing_cpu" in sql:
            return Result()
        if "fail_document_upload" in sql:
            self.failed.append(args[-1])
            return Result()
        if "has_function_privilege" in sql:
            return Result({"ready":self.grant})
        if "complete_document_upload_with_source_proof" in sql:
            self.proof_writes.append(args)
            return Result()
        if "complete_document_upload(" in sql:
            self.legacy_writes.append(args)
            return Result()
        self.fail_unexpected(sql)

    def fail_unexpected(self,sql):
        raise AssertionError("unexpected database boundary: "+sql)

    @contextmanager
    def tx(self,actor,consent=True):
        assert actor==ACTOR and consent is True
        yield SimpleNamespace(execute=self.execute)

    def asgi(self,token,*,actual_boot=False,document=DOC,expect_bound=True):
        if actual_boot:
            from backend.app.routes.v2 import application
            app=reload(application).api
            active=getattr(app.state,"preview_source_proof_runtime",None)
            self.assertIs(type(active),native.Phase2NativeSourceProofRuntime if expect_bound else type(None))
        else:
            app=FastAPI()
            app.state.preview_source_proof_runtime=self.runtime
            app.include_router(files.router)
            app.add_middleware(platform.FunctionIdentityBoundary)
            @app.middleware("http")
            async def request_id(req, next_call):
                req.state.request_id=str(IDEMP)
                return await next_call(req)
        app.dependency_overrides[require_actor]=lambda:ACTOR
        headers=[("idempotency-key",str(IDEMP))]
        if isinstance(token,(list, tuple)):
            headers.extend(("x-vercel-oidc-token",s) for s in token)
        elif token is not None:
            headers.append(("x-vercel-oidc-token",token))
        with TestClient(app) as browser:
            return browser.post(f"/documents/{document}/finalize",headers=headers,json={"version":1})

    @contextmanager
    def guards(self):
        with patch.dict(os.environ,self.env,clear=True), patch.object(native,"_public_keys",return_value=(self.plat,{})), \
             patch.object(native,"load_public_review_pins",return_value=self.pins), patch.object(native,"transaction",self.tx), \
             patch.object(files.pg,"transaction",self.tx), patch.object(files.pg,"mutate",side_effect=lambda *a:a[-1]()), \
             patch.object(files,"intent",side_effect=lambda *a:vars(self.before).copy()), \
             patch.object(files,"received",return_value=len(PDF)), patch.object(files,"record"), \
             patch.object(files,"cpu_sample",return_value=None):
            yield

    def test_only_exact_phase2_boot_not_old_or_production(self):
        self.assertIsNotNone(native.target_from_env(self.env))
        for field,value in [
            (native.GATE,""),("VERCEL_ENV","production"),("VERCEL_TARGET_ENV","production"),
            ("VERCEL_GIT_COMMIT_REF","feature/full-syllabus-assistant"),("VERCEL_GIT_COMMIT_REF","main"),
            ("SMARTCAMPUS_PREVIEW_SUPABASE_REF","p"*20),("SMARTCAMPUS_PRODUCTION_SUPABASE_REF","q"*20),
            ("SMARTCAMPUS_SUPABASE_URL","https://other.example"),("VERCEL_URL","smartcampus.live"),
            ("VERCEL_DEPLOYMENT_ID","counterfeit"),("VERCEL_GIT_COMMIT_SHA","x"*40),("SMARTCAMPUS_WORKSPACE_AUTH","0"),
        ]:
            with self.subTest(field=field):
                self.assertIsNone(native.target_from_env(self.env|{field:value}))
        original=PreviewSourceProofRuntime(DEP,TEST_SHA,ax.TENANT,self.now-2,self.now+150,
                  (PreviewPdfFixture(UUID(ACTOR),COURSE,native.ORIGINAL),))
        self.assertFalse(original.host_matches(self.env))
        self.assertTrue(original.host_matches(self.env|{"VERCEL_GIT_COMMIT_REF":"feature/full-syllabus-assistant"}))

    def test_actual_boot_authenticated_request_signed_on_both_sides_and_real_parser(self):
        from backend.app.routes.v2 import application
        try:
            with self.guards():
                response=self.asgi(self.auth_token,actual_boot=True)
            self.assertEqual(response.status_code,200,response.text)
        finally:
            reload(application)
        self.assertEqual(self.claims,1)
        self.assertEqual(self.proof_reads,3)
        self.assertEqual(len(self.proof_writes),1)
        self.assertEqual(self.legacy_writes,[])
        import json
        sent=self.proof_writes[0]
        self.assertEqual(sent[:6],(UPLOAD,self.before.lease_token,2339,native.ORIGINAL,"pdf",1))
        self.assertEqual(json.loads(sent[-1]),{"version":1,"format":"pdf","source_sha256":native.ORIGINAL,"pages":["native_text"]})
        chunks=json.loads(sent[-2]); self.assertEqual(chunks[0]["locator"],"page:1")
        self.assertTrue(chunks[0]["excerpt"].endswith("Final line: The capstone is a folded river basin poster."))

    def test_missing_signed_capsule_or_invalid_platform_never_claims_exact_source(self):
        for supplied in (None,"a.b.c",[self.auth_token,self.auth_token],
                         self.oidc(environment="production"),self.oidc(deployment_id="dpl_WrongTarget")):
            with self.subTest(supplied=type(supplied).__name__), self.guards():
                self.assertEqual(self.asgi(supplied).status_code,409)
                self.assertEqual(self.claims,0)
        self.active=False
        with self.guards():
            self.assertEqual(self.asgi(self.auth_token).status_code,409)
        self.assertEqual(self.proof_writes,[])

    def test_explicit_phase2_intent_with_missing_or_conflicting_binding_does_not_downgrade(self):
        from backend.app.routes.v2 import application
        try:
            with self.guards(),patch.object(native,"load_public_review_pins",return_value={}):
                self.assertEqual(self.asgi(None,actual_boot=True,expect_bound=False).status_code,409)
                self.assertEqual(self.claims,0)
            self.env.update({"VERCEL_URL":"malformed.example"})
            with self.guards():
                self.assertEqual(self.asgi(None,actual_boot=True,expect_bound=False).status_code,409)
                self.assertEqual(self.claims,0)
            self.runtime=PreviewSourceProofRuntime(DEP,TEST_SHA,ax.TENANT,self.now-2,self.now+150,
                       (PreviewPdfFixture(UUID(ACTOR),COURSE,native.ORIGINAL),))
            with self.guards():
                self.assertEqual(self.asgi(None).status_code,409)
                self.assertEqual(self.claims,0)
            # The same prior pipeline with flag absent never takes the new strict lane.
            self.env.pop(native.GATE)
            self.runtime=None
            with self.guards():
                self.assertEqual(self.asgi(None).status_code,200)
                self.assertEqual(len(self.legacy_writes),1)
            self.assertEqual(self.proof_writes,[])
        finally:
            reload(application)

    def test_exact_bytes_cannot_downgrade_on_unbound_or_wrong_reservation_hash(self):
        for expected in (None,"d"*64):
            self.before.expected_sha256=expected
            self.before.status="reserved"
            with self.subTest(expected=expected),self.guards(),patch.object(files,"ingest_document") as parser:
                self.assertEqual(self.asgi(self.auth_token).status_code,409)
                parser.assert_not_called()
            self.assertEqual(self.legacy_writes,[])
            self.assertEqual(self.proof_writes,[])

    def test_same_pin_cannot_cross_ax_canary_issuer_aud_type_or_purpose(self):
        base={"actor":ACTOR,"course":COURSE,"document":DOC,"original_sha256":native.ORIGINAL,
              "mime":"application/pdf","env":self.env,"db":SimpleNamespace(execute=self.execute)}
        token=platform._TOKENS.set((self.auth_token,))
        try:
            self.assertTrue(self.runtime.allows(**base))
            for changes in (
                {"typ":ax.REVIEW_TYPE},{"iss":ax.REVIEW_ISSUER},{"aud":ax.REVIEW_AUDIENCE},{"scope":ax.MODE},
                {"sub":str(UUID(int=299))},{"course":str(UUID(int=277))},{"document":str(UUID(int=266))},
                {"tenant":"q"*20},{"original_sha":"9"*64},{"git_sha":"b"*40},{"hostname":"wrong.example"},
                {"branch":"main"},{"deployment":"dpl_WrongTarget"},{"exp":self.now-3},{"exp":self.now+901},
                {"signer":Ed25519PrivateKey.generate()},{"protected_evidence_sha":"0"*64}):
                with self.subTest(change=tuple(changes)):
                    self.capsule=self.caps(**changes)
                    self.assertFalse(self.runtime.allows(**base))
            self.capsule=self.caps()
            for change in ({"actor":str(UUID(int=32))},{"course":UUID(int=33)},{"document":UUID(int=34)},
                           {"original_sha256":"8"*64},{"mime":"application/docx"}):
                self.assertFalse(self.runtime.allows(**(base|change)))
        finally:
            platform._TOKENS.reset(token)

    def test_selected_fixture_lost_or_writer_missing_never_finishes_legacy(self):
        for mode in ("expire_at_completion","missing_writer","wrong_extracted_hash"):
            self.change=mode
            self.grant=mode!="missing_writer"
            self.active=True
            self.before.status="reserved"
            self.proof_reads=0
            self.failed.clear()
            from backend.app.services.document_ingestion import ingest_document
            def drift(*args,**kwargs):
                from dataclasses import replace
                parsed=ingest_document(*args,**kwargs)
                return replace(parsed,chunks=(("page:1","different parser truth"),)) if mode=="wrong_extracted_hash" else parsed
            with self.subTest(mode=mode), self.guards(), patch.object(files,"ingest_document",side_effect=drift):
                self.assertEqual(self.asgi(self.auth_token).status_code,200)
            self.assertEqual(self.failed,["document_source_proof_unavailable"])
            self.assertEqual(self.proof_writes,[])
            self.assertEqual(self.legacy_writes,[])

    def test_ordinary_upload_path_has_no_new_authority_and_no_proof(self):
        # Ordinary actual ingestion is tested above; here only the intended
        # successful legacy completion routing with a separate synthetic digest.
        from backend.app.services.document_ingestion import IngestedDocument
        def digest(p):
            from hashlib import sha256
            return sha256(p).hexdigest()
        self.before.expected_sha256=digest(PDF+b"different")
        orig=self.execute
        def other2(sql,args=(),**kw):
            return Result({"payload":PDF+b"different"}) if "consume_upload_parts" in sql else orig(sql,args,**kw)
        self.execute=other2
        self.before.reserved_bytes=len(PDF)+9
        parsed=IngestedDocument("pdf",self.before.reserved_bytes,self.before.expected_sha256,1,(("page:1","Synthetic"),))
        with self.guards(),patch.object(files,"ingest_document",return_value=parsed) as parser, \
             patch.object(files,"received",return_value=self.before.reserved_bytes):
            self.assertEqual(self.asgi(None).status_code,200)
            # Partial OCR's local parsing flag adds no source-proof or
            # provider capability to an ordinary successful upload.
            self.assertEqual(parser.call_args.kwargs,{"partial_ocr":True})
        self.assertEqual(len(self.legacy_writes),1)
        self.assertEqual(self.proof_writes,[])
        self.assertEqual(self.proof_reads,0)


if __name__=="__main__":
    main()
