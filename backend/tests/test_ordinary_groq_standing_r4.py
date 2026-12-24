"""Groq-only exact static authority, real ephemeral Ed25519, no HTTP/DB."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from backend.app.routes.v2 import pg_chat as p
from backend.app.services.ordinary_groq_authority import verify_recipient_row, CapsuleNotVerified
from backend.app.services.ordinary_groq_standing import GroqStandingBase,GroqStandingPin,MODE,GATE,VERSION
from backend.tests.test_ordinary_groq_professional_help_r2 import ProfessionalHelpRecipientTests

class StandingRecipientTests(ProfessionalHelpRecipientTests):
    def setUp(self):
        super().setUp()
        self.target=replace(self.target,production_supabase_ref="xfixvobhhzdvxajjwjlj")
        self.base=GroqStandingBase(self.target.vercel_deployment_id,self.target.git_sha,
          self.target.production_supabase_ref,4,2,"b"*64,"c"*64,"d"*64,"fixture-issue","fixture-revoke")
        assert self.base.valid(self.target)
        self.standing={**self.manifest,"canonical_standing":self.base.native(),"canonical_expires_epoch":self.now+900}

    def standing_verify(self,row,base=None):
        return verify_recipient_row(row,expected=self.target,public_keys=self.keyring,
           writer_account="fixture_account",writer_key="c"*64,standing=base or self.base)

    def test_standing_manifest_and_same_signed_provider_pair(self):
        row=self.row(self.standing)
        grant=self.standing_verify(row)
        assert grant.standing_base==self.base
        pin=GroqStandingPin(self.base,grant.sequence,grant.capsule_sha256,grant.manifest_sha256,grant.expires_at,lambda:True)
        writer=SimpleNamespace(deployment_id=self.target.vercel_deployment_id,git_sha=self.target.git_sha,
                  production_ref=self.target.production_supabase_ref,tag="fixture_account",key_digest="c"*64)
        assert pin.matches(writer) and pin.accepts(grant)
        assert not pin.accepts(replace(grant,sequence=grant.sequence+1))
        assert not pin.accepts(replace(grant,manifest_sha256="f"*64))
        assert not pin.matches(SimpleNamespace(**{**vars(writer),"git_sha":"f"*40}))
        with patch.dict("os.environ",{"SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE":MODE,GATE:VERSION},clear=False):
            assert p._ordinary_release_pin_matches(writer,pin)
            assert not p._ordinary_release_pin_matches(writer,p.ReleaseSequencePin(pin.deployment_id,4,2,pin.expires_at))
        with patch.dict("os.environ",{"SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE":MODE,GATE:"off"},clear=False):
            assert not p._ordinary_release_pin_matches(writer,pin)

    def test_standing_mismatch_and_legacy_cannot_cross_modes(self):
        row=self.row(self.standing)
        with self.assertRaises(CapsuleNotVerified):self.verify(row)
        with self.assertRaises(CapsuleNotVerified):self.standing_verify(self.row(self.manifest))
        for changed in ({"canonical_expires_epoch":self.now+901},{"canonical_expires_epoch":str(self.now+900)},
             {"canonical_standing":{**self.base.native(),"issue":1}},
             {"canonical_standing":{**self.base.native(),"generation":99}},
             {"canonical_standing":{**self.base.native(),"mode":"standing-v2"}},
             {"canonical_standing":{**self.base.native(),"revoke_capsule":"0"*64}},
             {"operator":"Groq, Inc."},{"professional_use_class":"consumer"},{"free_no_paid":False},
             {"inference_zdr":False}):
            with self.subTest(changed=changed),self.assertRaises(CapsuleNotVerified):
                self.standing_verify(self.row({**self.standing,**changed}))
        with self.assertRaises(CapsuleNotVerified):
            self.standing_verify(row,replace(self.base,source_sha="f"*40))

    def test_wire_expired_platform_identity_never_opens_native_transport_check(self):
        grant=self.standing_verify(self.row(self.standing))
        pin=GroqStandingPin(self.base,grant.sequence,grant.capsule_sha256,grant.manifest_sha256,grant.expires_at,lambda:True)
        writer=SimpleNamespace(deployment_id=self.target.vercel_deployment_id,git_sha=self.target.git_sha,
                  production_ref=self.target.production_supabase_ref,tag="fixture_account",key_digest="c"*64)
        with patch.dict("os.environ",{"SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE":MODE,GATE:VERSION},clear=False),\
             patch.object(p,"_ordinary_groq_writer",return_value=writer),\
             patch.object(p,"transaction",side_effect=AssertionError("no physical-check transaction")) as db:
            assert not p._ordinary_release_still_live("actor","operation",writer,replace(pin,identity_alive=lambda:False),grant)
            db.assert_not_called()


    def test_standing_disabled_does_not_read_dedicated_credential(self):
        env={"VERCEL":"1","VERCEL_ENV":"production","VERCEL_TARGET_ENV":"production",
             "SMARTCAMPUS_RELEASE_MODE":"workspace","SMARTCAMPUS_WORKSPACE_SERVICE":"1",
             "SMARTCAMPUS_WORKSPACE_AUTH":"1","SMARTCAMPUS_AI_MODE":"groq",
             "SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE":"prod-shared-personal-v1",
             "SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE":MODE,GATE:"off"}
        def getenv(key,default=None):
            assert key not in ("SMARTCAMPUS_GROQ_PRODUCTION_KEY","GROQ_API_KEY")
            return env.get(key,default)
        with patch.object(p.os,"getenv",side_effect=getenv),patch.object(p,"groq_request_logging_safe",return_value=True):
            assert p._ordinary_groq_writer() is None
