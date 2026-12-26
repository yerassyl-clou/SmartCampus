"""Offline fixture keys + synthetic metadata only. No external calls."""
import base64
import datetime
from dataclasses import replace
from hashlib import sha256
import json
import unittest
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.services.assistant.release_capsule import (
    CapsuleNotVerified, DeploymentIdentity, PinnedPublicKey,
)
from app.services.assistant import release_scope_v2 as s
from app.services.assistant import release_daily_guard_v2 as d

N = int(datetime.datetime(2026,12,24,10,12,tzinfo=datetime.timezone.utc).timestamp())
I = DeploymentIdentity("team_fixture123","prj_fixture123","dpl_fixture123",
    "smartcampus-backend-abcde1234-yerassyl-clous-projects.vercel.app","123456","main",
    "a"*40,"b"*20,"c"*20,str(UUID(int=1)),"metrics-fixture")
ACCOUNT = "1"*32
CRED = "2"*64
READ = "3"*64
BOUND = "cf-bound-fixture"
FREE = "4"*64
PREVIEW = "5"*64


def base64url(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def make_token(key,purpose,seq,proof=None,**changes):
    kid=purpose+"-fixture"
    h={"alg":"EdDSA","typ":s._TYP[purpose],"kid":kid}
    p={"schema":2,"purpose":purpose,"iss":s.ISSUER,"aud":s._AUD[purpose],"sub":I.subject,
       "sequence":seq,"iat":N-200,"nbf":N-199,"accept_by":N-50,"jti":str(UUID(int=2)),
       "target":I.target_claim(),"review_ref":"review-fixture"}
    if purpose=="issue": p["attestation_sha256"]=proof
    p.update(changes)
    raw=base64url(s._canon(h))+"."+base64url(s._canon(p))
    return raw+"."+base64url(key.sign(raw.encode("ascii")))


def latest(token,purpose,seq,**changes):
    r=s.StandingRegistration(purpose,seq,N-100,purpose+"-fixture",
        sha256(token.encode("ascii")).hexdigest(),"retired",True)
    return replace(r,**changes)


def proof(**changes):
    r={**s._STATIC,**{f:True for f in s._FLAGS},
       "privacy_summary":"Fixture reviewed non-personal provider policy",
       "evidence_id":"fixture-proof","provider_policy_id":"policy-fixture",
       "terms_review_id":"terms-fixture","token_bound_id":BOUND,"writer_fence_id":"fence-fixture",
       "account_id":ACCOUNT,"credential_fingerprint":CRED,"profile_totals_verified":[12000,23000]}
    r.update(changes)
    return s._canon({"schema":"ordinary-v2-standing-cf","route":r}).decode("utf-8")


class TestStandingPilot(unittest.TestCase):
    def setUp(self):
        self.issue=Ed25519PrivateKey.generate()
        self.revoke=Ed25519PrivateKey.generate()
        self.keys={"issue-fixture":PinnedPublicKey("issue",self.issue.public_key(),N-500,N-10),
                   "revoke-fixture":PinnedPublicKey("revoke",self.revoke.public_key(),N-500,N-10)}
        self.raw=proof()
        self.t=make_token(self.issue,"issue",2,sha256(self.raw.encode()).hexdigest())
        self.r=make_token(self.revoke,"revoke",1)
        self.g=self.verify(self.t,"issue",latest(self.t,"issue",2))
        self.withdraw=self.verify(self.r,"revoke",latest(self.r,"revoke",1))
        self.route=s.verify_standing_cf_proof(self.raw,self.g,expected_account=ACCOUNT,
                      expected_credential_fingerprint=CRED,expected_token_bound_id=BOUND)
        self.w=d.StandingFreeWitness(ACCOUNT,CRED,READ,"fence-fixture","terms-fixture",FREE,
                     N-1000,N+8*86400,True,True,True)
        self.obs=d.SubscriptionObservation(ACCOUNT,READ,N-10,200,{"success":True,
                   "result":[],"result_info":{"page":1,"per_page":25,"next_page":False}},True)
        self.cut=d.LedgerCut(I.production_supabase_ref,I.preview_supabase_ref,N-5,N//86400*86400,
                      585,0,927,0,927,0,0,PREVIEW,True,True,True,True,0)

    def verify(self,token,purpose,registration,**kw):
        args=dict(purpose=purpose,expected=I,latest=registration,public_keys=self.keys,now=N)
        args.update(kw)
        return s.verify_standing_scope(token,**args)

    def candidate(self,**kw):
        args=dict(route=self.route,withdrawal=self.withdraw,witness=self.w,observation=self.obs,
                  cut=self.cut,now=N,generation=1)
        args.update(kw)
        return d.derive_daily_candidate(**args)

    def test_awake_after_signer_issuance_epoch_but_explicit_status_required(self):
        self.assertEqual(self.g.accepted_at,N-100)
        self.assertEqual(self.verify(self.t,"issue",latest(self.t,"issue",2),
                        now=N+30*86400),self.g)
        for changes in ({"key_state":"revoked"},{"key_state":"unknown"},{"enabled":False},
                         {"format":"v1"},{"sequence":3},{"accepted_at":N-49},
                         {"accepted_at":N-300},{"kid":"revoke-fixture"},{"capsule_sha256":"0"*64}):
            with self.subTest(changes=changes),self.assertRaises(CapsuleNotVerified):
                self.verify(self.t,"issue",latest(self.t,"issue",2,**changes))
        with self.assertRaises(CapsuleNotVerified):
            self.verify(self.t,"issue",latest(self.t,"issue",2),
                        expected=replace(I,git_sha="z"*40))
        with self.assertRaises(CapsuleNotVerified):
            self.verify(self.t,"revoke",latest(self.t,"revoke",2))
        with self.assertRaises(CapsuleNotVerified):
            self.verify(self.t,"issue",latest(self.t,"issue",2),public_keys={
                **self.keys,"revoke-fixture":PinnedPublicKey("revoke",self.issue.public_key(),N-500,N-10)})

    def test_wrong_signature_registration_and_claims(self):
        changes=[{"iat":N-900},{"accept_by":N+1},{"nbf":N-99},{"schema":True},
                 {"aud":"wrong"},{"exp":N+1000000},{"target":replace(I,production_supabase_ref="d"*20).target_claim()}]
        for change in changes:
            token=make_token(self.issue,"issue",2,self.g.attestation_sha256,**change)
            with self.subTest(change=change),self.assertRaises(CapsuleNotVerified):
                self.verify(token,"issue",latest(token,"issue",2))
        bad=make_token(self.revoke,"issue",2,self.g.attestation_sha256)
        with self.assertRaises(CapsuleNotVerified):
            self.verify(bad,"issue",latest(bad,"issue",2))

    def test_static_proof_no_other_provider_no_wider_ceiling(self):
        for change in ({"max_output_tokens":4000},{"max_neurons_day":8000},{"provider":"gemini"},
                       {"direct_rest_only":False},{"no_paid_fallback":False},{"credential_fingerprint":"6"*64},
                       {"account_id":"8"*32},{"expires_at":N+100},{"ordinary_student_data_allowed":False}):
            raw=proof(**change)
            t=make_token(self.issue,"issue",2,sha256(raw.encode()).hexdigest())
            grant=self.verify(t,"issue",latest(t,"issue",2))
            with self.subTest(change=change),self.assertRaises(CapsuleNotVerified):
                s.verify_standing_cf_proof(raw,grant,expected_account=ACCOUNT,
                       expected_credential_fingerprint=CRED,expected_token_bound_id=BOUND)
        with self.assertRaises(CapsuleNotVerified):
            s.verify_standing_cf_proof(self.raw+" ",self.g,expected_account=ACCOUNT,
                       expected_credential_fingerprint=CRED,expected_token_bound_id=BOUND)

    def test_actual_day_bound_not_refund(self):
        c=self.candidate().fields
        self.assertEqual(c["prod_total"],7000)
        self.assertEqual(c["prod_gross"],585)
        self.assertEqual(c["prod_carry"],927)
        self.assertEqual(c["observed_at"],N-10)
        self.assertEqual(c["expires_at"],N-10+1200)
        self.assertEqual(self.candidate(cut=replace(self.cut,same_day_prod_ceiling=6100)).fields["prod_total"],6100)
        self.assertEqual(len(c["proof_sha256"]),64)
        self.assertEqual(c,self.candidate().fields)
        self.assertEqual(self.candidate(cut=replace(self.cut,preview_gross=2700)).fields["prod_total"],6073)
        self.assertEqual(self.candidate(cut=replace(self.cut,prod_carry=3500)).fields["prod_total"],6200)

    def test_empty_subscriptions_not_positive_free(self):
        for change in ({"positive_dashboard_free":False},{"sole_fenced_writer":False},
                       {"no_paid_path":False},{"exclusive_until":N},{"billing_token_fingerprint":CRED},
                       {"terms_review_id":"new-terms"}):
            with self.subTest(change=change),self.assertRaises(d.DailyGuardNotVerified):
                self.candidate(witness=replace(self.w,**change))
        for response in ({"success":True,"result":[]}, {"success":True,"result":[],"result_info":
                       {"page":1,"per_page":25,"next_page":True}},{"success":True,"result":[{"plan":"paid"}],
                       "result_info":{"page":1,"per_page":25,"next_page":False}},
                       {"success":False,"result":[],"result_info":{"page":1,"per_page":25,"next_page":False}},
                       {**self.obs.response,"errors":[{"code":10023}]}):
            with self.subTest(response=response),self.assertRaises(d.DailyGuardNotVerified):
                self.candidate(observation=replace(self.obs,response=response))
        for change in ({"observed_at":N-301},{"observed_at":N+1},{"http_status":401},
                       {"exact_readonly_request":False},{"billing_token_fingerprint":"9"*64}):
            with self.subTest(change=change),self.assertRaises(d.DailyGuardNotVerified):
                self.candidate(observation=replace(self.obs,**change))

    def test_day_cut_fence_unknown_and_denials(self):
        for change in ({"prod_ref":I.preview_supabase_ref},{"preview_off":False},
                       {"preview_expired":False},{"all_writer_ledger_complete":False},
                       {"no_extra_writer":False},{"prod_pending":1},{"preview_pending":1},
                       {"prod_carry":926},{"required_carry_floor":0},{"prod_gross":7001},
                       {"external_upper":1},{"same_day_prod_ceiling":True},{"same_day_prod_ceiling":500},
                       {"same_day_prod_ceiling":7001},{"window_start":self.cut.window_start-86400}):
            with self.subTest(change=change),self.assertRaises(d.DailyGuardNotVerified):
                self.candidate(cut=replace(self.cut,**change))
        with self.assertRaises(d.DailyGuardNotVerified):
            self.candidate(generation=0)
        with self.assertRaises(d.DailyGuardNotVerified):
            self.candidate(now=(N//86400+1)*86400)

if __name__ == "__main__":
    unittest.main()
