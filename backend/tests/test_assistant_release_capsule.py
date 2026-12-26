"""Pure offline verification with synthetic ephemeral public/private key pairs."""
from dataclasses import replace
from time import time
import sys
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

try:
    import jwt
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    jwt = Ed25519PrivateKey = None

from backend.app.services.assistant.release_capsule import (
    AUDIENCES, HEADER_TYPES, ISSUER, CapsuleNotVerified, DeploymentIdentity, PinnedPublicKey, verify_release_capsule,
)


class CapsuleDependencyTest(TestCase):
    def test_absent_verifier_dependency_is_closed(self):
        target = DeploymentIdentity(
            "team_" + "T"*24, "prj_" + "P"*24, "dpl_" + "D"*24,
            "smartcampus-backend-abc123def-yerassyl-clous-projects.vercel.app",
            "12345", "main", "a"*40, "a"*20, "z"*20,
            "33333333-3333-4333-8333-333333333333", "fixture-release",
        )
        with patch.dict(sys.modules, {"jwt":None}):
            with self.assertRaises(CapsuleNotVerified) as err:
                verify_release_capsule("a.b.c", purpose="issue", expected=target, sequence=1, public_keys={})
        self.assertEqual(str(err.exception), "release_capsule_unverified")


@skipUnless(jwt is not None and Ed25519PrivateKey is not None, "requires approved PyJWT[crypto] verification dependency")
class CapsuleTest(TestCase):
    def setUp(self):
        self.now = int(time())
        self.target = DeploymentIdentity(
            "team_" + "T"*24, "prj_" + "P"*24, "dpl_" + "D"*24,
            "smartcampus-backend-abc123def-yerassyl-clous-projects.vercel.app",
            "12345", "main", "a"*40, "a"*20, "z"*20,
            "33333333-3333-4333-8333-333333333333", "fixture-release",
        )
        self.signers = {purpose: Ed25519PrivateKey.generate() for purpose in ("issue","revoke")}
        self.pins = {
            purpose: PinnedPublicKey(purpose, signer.public_key(), self.now-3600, self.now+91*86400)
            for purpose, signer in self.signers.items()
        }

    def claims(self, purpose):
        result = dict(iss=ISSUER, aud=AUDIENCES[purpose], sub=self.target.subject,
                      iat=self.now-60, nbf=self.now-50, exp=self.now+(3600 if purpose=="issue" else 7*86400),
                      jti=str(uuid4()), schema=1, purpose=purpose, sequence=7,
                      target=self.target.target_claim(), review_ref="synthetic-review")
        if purpose == "issue":
            result["attestation_sha256"] = "b"*64
        return result

    def sign(self, purpose, changes=None, headers=None, signer=None):
        return jwt.encode({**self.claims(purpose), **(changes or {})},
                          signer or self.signers[purpose], algorithm="EdDSA",
                          headers={"typ":HEADER_TYPES[purpose], "kid":purpose, **(headers or {})})

    def verify(self, token, *, purpose="issue", target=None, sequence=7, keys=None):
        return verify_release_capsule(token, purpose=purpose, expected=target or self.target,
                                      sequence=sequence, public_keys=self.pins if keys is None else keys)

    def assert_invalid(self, value, **kw):
        with self.assertRaises(CapsuleNotVerified) as err:
            self.verify(value, **kw)
        self.assertEqual(str(err.exception), "release_capsule_unverified")

    def test_approved_issue_and_longer_purpose_limited_revoke(self):
        for purpose in ("issue","revoke"):
            check = self.verify(self.sign(purpose), purpose=purpose)
            self.assertEqual((check.purpose,check.sequence,check.deployment), (purpose,7,self.target))
            self.assertEqual(check.review_ref, "synthetic-review")
            if purpose == "issue":
                self.assertEqual(check.attestation_sha256, "b"*64)
            else:
                self.assertIsNone(check.attestation_sha256)

    def test_cannot_substitute_exact_deployment_git_or_tenant_target(self):
        proof = self.sign("issue")
        for field, value in {
            "vercel_team_id":"team_"+"X"*24, "vercel_project_id":"prj_"+"X"*24,
            "vercel_deployment_id":"dpl_"+"X"*24,
            "backend_hostname":"smartcampus-backend-abcdef123-yerassyl-clous-projects.vercel.app",
            "git_branch":"chore/cloud-deployment", "git_repo_id":"987654", "git_sha":"e"*40,
            "production_supabase_ref":"x"*20, "preview_supabase_ref":"x"*20,
            "metrics_workspace_id":"55555555-5555-4555-8555-555555555555", "metrics_release_id":"different-release",
        }.items():
            with self.subTest(field=field):
                self.assert_invalid(proof, target=replace(self.target, **{field:value}))
        self.assert_invalid(proof, target=replace(self.target, preview_supabase_ref=self.target.production_supabase_ref))

    def test_purpose_keys_and_claims_never_cross(self):
        self.assert_invalid(self.sign("issue"),purpose="revoke")
        self.assert_invalid(self.sign("revoke"))
        self.assert_invalid(self.sign("issue",headers={"kid":"revoke"},signer=self.signers["revoke"]))
        self.assert_invalid(self.sign("revoke",changes={"attestation_sha256":"a"*64}),purpose="revoke")
        reuses = {**self.pins,"revoke":replace(self.pins["revoke"],public_key=self.signers["issue"].public_key())}
        self.assert_invalid(self.sign("issue"), keys=reuses)

    def test_exact_current_sequence_and_integer_schema(self):
        self.assert_invalid(self.sign("issue"), sequence=8)
        self.assert_invalid(self.sign("issue"), sequence=True)
        for changes in ({"sequence":"7"},{"sequence":7.0},{"schema":True},{"proof":"extra"}):
            self.assert_invalid(self.sign("issue",changes=changes))
        for purpose in ("issue","revoke"):
            target = self.target.target_claim()
            target["vercel"]["environment"] = "preview"
            self.assert_invalid(self.sign(purpose,changes={"target":target}),purpose=purpose)

    def test_deadlines_and_review_reference_policy(self):
        for changes in (
            {"iat":self.now-900, "nbf":self.now-800, "exp":self.now-1},
            {"nbf":self.now+600}, {"iat":self.now+10},
            {"exp":self.now+86400}, {"iat":"100"}, {"exp":True},
            {"review_ref":"https://untrusted review"}, {"attestation_sha256":"bad-proof"},
        ):
            self.assert_invalid(self.sign("issue",changes=changes))
        self.assert_invalid(self.sign("revoke",changes={"exp":self.now+90*86400}),purpose="revoke")
        rotated = {**self.pins,"issue":replace(self.pins["issue"],valid_until=self.now+100)}
        self.assert_invalid(self.sign("issue"),keys=rotated)

    def test_signature_and_issuer_on_trusted_local_key_only(self):
        other = Ed25519PrivateKey.generate()
        self.assert_invalid(self.sign("issue",signer=other))
        self.assert_invalid(self.sign("issue",headers={"kid":"other"},signer=other))
        self.assert_invalid(self.sign("issue",headers={"jku":"https://unconfigured.invalid/jwks"}))
        self.assert_invalid(self.sign("issue",changes={"iss":"other-issuer"}))
        self.assert_invalid(self.sign("issue",changes={"aud":[AUDIENCES["issue"]]}))
        self.assert_invalid(self.sign("issue",changes={"sub":"wrong-project/deployment"}))
        self.assert_invalid("arbitrary.invalid.jwt")
        self.assert_invalid("a"*32769)
        self.assert_invalid(self.sign("issue"),keys={})


def test_authority_pins_deny_same_public_key_across_groq_and_release_purposes(tmp_path):
    import json
    import pytest
    from backend.app.services.assistant.production_bootstrap import _PINS,_public_keys

    pins = json.loads(_PINS.read_text())
    release = pins["release"][0]
    assert release["purpose"] == "issue"
    duplicate = {**release,"purpose":"groq-ordinary","kid":"sc-groq-ordinary-test"}
    pins["release"].append(duplicate)
    location = tmp_path / "test-authority-pins.json"
    location.write_text(json.dumps(pins))
    with pytest.raises(ValueError,match="reused across purposes"):
        _public_keys(location)
