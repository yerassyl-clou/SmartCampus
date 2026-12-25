"""Offline real Ed25519 fixture and exact manifest checks. No provider calls."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import time
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

try:
    import jwt
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    jwt = Ed25519PrivateKey = None

from backend.app.services.assistant.release_capsule import (
    AUDIENCES, HEADER_TYPES, ISSUER, CapsuleNotVerified, DeploymentIdentity, PinnedPublicKey,
)
from backend.app.services.ordinary_groq_authority import (
    FIXED, NOTICE_SHA256, PROFESSIONAL_FIXED, PROFESSIONAL_NOTICE, PROFESSIONAL_NOTICE_SHA256,
    PROFESSIONAL_HELP_GATE, PROFESSIONAL_HELP_MODE, PURPOSE, canonical, verify_recipient_row,
)


@skipUnless(jwt and Ed25519PrivateKey, "requires approved signature-verifier dependencies")
class ProfessionalHelpRecipientTests(TestCase):
    def setUp(self):
        self.now=int(time())
        self.target=DeploymentIdentity(
            "team_"+"T"*24,"prj_"+"P"*24,"dpl_"+"D"*24,
            "smartcampus-backend-abc123def-yerassyl-clous-projects.vercel.app",
            "12345","main","a"*40,"x"*20,"p"*20,
            "33333333-3333-4333-8333-333333333333","fixture-release")
        self.signer=Ed25519PrivateKey.generate()
        self.keyring={PURPOSE:PinnedPublicKey(PURPOSE,self.signer.public_key(),
                                             self.now-3600,self.now+7200)}
        self.manifest={**PROFESSIONAL_FIXED,"notice_sha256":PROFESSIONAL_NOTICE_SHA256,
                       "proof_class":"approved_public_nonpersonal","evidence_sha256":"b"*64,
                       "account_tag":"fixture_account","key_sha256":"c"*64,
                       "public_catalog_sha256":"d"*64,"professional_use_class":"institutional_education",
                       "agreement_evidence_sha256":"e"*64}

    def row(self,obj):
        manifest=canonical(obj)
        claims=dict(iss=ISSUER,aud=AUDIENCES[PURPOSE],sub=self.target.subject,
            iat=self.now-30,nbf=self.now-20,exp=self.now+900,jti=str(uuid4()),schema=1,
            purpose=PURPOSE,sequence=3,target=self.target.target_claim(),review_ref="synthetic-reviewed-only",
            attestation_sha256=sha256(manifest.encode("ascii")).hexdigest())
        capsule=jwt.encode(claims,self.signer,algorithm="EdDSA",
                            headers={"kid":PURPOSE,"typ":HEADER_TYPES[PURPOSE]})
        return dict(sequence=3,disabled=False,capsule=capsule,manifest=manifest)

    def verify(self,row,target=None,account="fixture_account",key="c"*64):
        return verify_recipient_row(row,expected=target or self.target,public_keys=self.keyring,
                                    writer_account=account,writer_key=key)

    def test_real_signature_exact_scope(self):
        grant=self.verify(self.row(self.manifest))
        self.assertEqual((grant.proof_class,grant.notice,grant.notice_sha256),
                         ("approved_public_nonpersonal",PROFESSIONAL_NOTICE,PROFESSIONAL_NOTICE_SHA256))
        self.assertEqual((grant.professional_use_class,grant.agreement_evidence_sha256,
                          grant.public_catalog_sha256),("institutional_education","e"*64,"d"*64))
        self.assertEqual(self.verify(self.row({**self.manifest,"professional_use_class":"professional_qa"})).
                         professional_use_class,"professional_qa")

    def test_signed_but_prohibited_scope_still_rejected(self):
        for changes in (
            {"professional_use_class":"consumer"}, {"professional_use_class":"18_plus_self_reported"},
            {"agreement_evidence_sha256":"0"*64},{"agreement_evidence_sha256":None},
            {"operator":"Groq, Inc."},{"notice":"ordinary-groq-nonpersonal-v1"},{"notice_sha256":NOTICE_SHA256},
            {"agreement_version":"2025-12-15"},{"adult_and_nonconsumer_required":False},
            {"eligibility_policy":"ui-checkbox"},{"public_catalog_sha256":"0"*64},
            {"proof_class":"synthetic_nonpersonal"},{"service_tier":"flex"},{"inference_zdr":False},
            {"free_no_paid":False},{"max_input_tokens":1201},{"arbitrary_text":True},
        ):
            with self.subTest(changes=changes),self.assertRaises(CapsuleNotVerified):
                self.verify(self.row({**self.manifest,**changes}))
        for field in ("public_catalog_sha256","professional_use_class","agreement_evidence_sha256"):
            with self.subTest(field=field),self.assertRaises(CapsuleNotVerified):
                self.verify(self.row({k:v for k,v in self.manifest.items() if k!=field}))

    def test_wrong_signed_payload_account_deployment_or_notice(self):
        row=self.row(self.manifest)
        with self.assertRaises(CapsuleNotVerified):
            self.verify({**row,"manifest":canonical({**self.manifest,"professional_use_class":"professional_qa"})})
        for kw in ({"account":"another_account"},{"key":"f"*64},
                   {"target":replace(self.target,git_sha="f"*40)}):
            with self.subTest(kw=kw),self.assertRaises(CapsuleNotVerified):
                self.verify(row,**kw)
        # Legacy remains parseable for synthetic local historical QA, but
        # deliberately lacks the new professional proof fields.
        old={**FIXED,"notice_sha256":NOTICE_SHA256,"proof_class":"approved_public_nonpersonal",
             "evidence_sha256":"b"*64,"account_tag":"fixture_account","key_sha256":"c"*64}
        legacy=self.verify(self.row(old))
        self.assertIsNone(legacy.professional_use_class)
        self.assertIsNone(legacy.agreement_evidence_sha256)

    def test_native_and_browser_pin_same_named_notice(self):
        root=Path(__file__).resolve().parents[2]
        sql=(root/"database/supabase/operations/ordinary_groq_professional_help_r2_candidate.sql").read_text()
        js=(root/"frontend/src/features/chat/chatClient.js").read_text()
        self.assertIn(PROFESSIONAL_NOTICE_SHA256,sql)
        self.assertIn(PROFESSIONAL_NOTICE_SHA256,js)

    def test_real_route_rejects_legacy_and_missing_native_capability(self):
        # Runs in repository CI with normal backend dependencies. No actual
        # database or runtime service is called: only exact SQL call boundary.
        try:
            from backend.app.routes.v2 import pg_chat as p
            from backend.app.services.assistant import production_bootstrap
            from fastapi import HTTPException
        except ImportError as exc:
            self.skipTest(str(exc))
        grant=self.verify(self.row(self.manifest))
        writer=SimpleNamespace(deployment_id=grant.deployment_id,tag=grant.account_tag,key_digest=grant.key_sha256)
        public_legacy=replace(grant,notice="ordinary-groq-nonpersonal-v1",notice_sha256=NOTICE_SHA256,
                             professional_use_class=None,agreement_evidence_sha256=None)
        resolver=SimpleNamespace(ordinary_recipient_pin=lambda *_:public_legacy)
        with patch.dict("os.environ",{PROFESSIONAL_HELP_GATE:PROFESSIONAL_HELP_MODE}), \
             patch.object(production_bootstrap,"resolve_production",return_value=resolver):
            self.assertIsNone(p._ordinary_recipient_grant(str(uuid4()),writer))
            resolver.ordinary_recipient_pin=lambda *_:grant
            self.assertEqual(p._ordinary_recipient_grant(str(uuid4()),writer),grant)

        class DB:
            def __init__(self,installed,epoch):
                self.installed=installed; self.epoch=epoch; self.calls=[]
            def execute(self,sql,args=()):
                self.calls.append((sql,args))
                if "set_config" in sql: result={}
                elif "to_regprocedure" in sql: result={"ok":self.installed}
                elif "ordinary_groq_professional_help_epoch" in sql: result={"epoch":self.epoch}
                else: raise AssertionError("legacy/manual or arbitrary RPC called")
                return SimpleNamespace(fetchone=lambda:result)
        for installed,epoch in ((False,None),(True,None),(True,"not a reviewed native UUID")):
            with self.subTest(installed=installed,epoch=epoch),self.assertRaises(HTTPException):
                p._bind_recipient_credentials(DB(installed,epoch),grant)
        d=DB(True,uuid4())
        p._bind_recipient_credentials(d,grant)
        self.assertEqual(len(d.calls),3)
        # Even a native-scope grant cannot send any other pair or owned text.
        public=p.PUBLIC_HELP[0]
        exact=p._ordinary_payload_pin(public[1],"en",[{"quote":public[2],
                     "document_id":str(uuid4()),"chunk_id":str(uuid4())}])
        altered=p._ordinary_payload_pin(public[1]+" Private modifier.","en",[{
                     "quote":public[2],"document_id":str(uuid4()),"chunk_id":str(uuid4())}])
        self.assertTrue(p._is_catalog_help_pair(grant,exact))
        self.assertFalse(p._is_catalog_help_pair(grant,altered))
