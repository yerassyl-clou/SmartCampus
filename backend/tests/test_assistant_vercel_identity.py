"""Offline runtime-identity contract; no hosting tokens or network."""
from dataclasses import replace
from time import time

import pytest

jwt = pytest.importorskip("jwt")
rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")

from backend.app.services.assistant.release_capsule import DeploymentIdentity
from backend.app.services.assistant import vercel_identity as platform


@pytest.fixture(scope="module")
def identity_fixture():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    expected = DeploymentIdentity(
        "team_" + "T"*24, "prj_" + "P"*24, "dpl_" + "D"*24,
        "smartcampus-backend-abc123def-yerassyl-clous-projects.vercel.app",
        "12345", "main", "a"*40, "a"*20, "z"*20,
        "33333333-3333-4333-8333-333333333333", "fixture-release",
    )
    return private, expected


def token_for(identity_fixture, **overrides):
    private, expected = identity_fixture
    now = int(time())
    payload = dict(iss=platform._ISSUER, aud=platform._AUDIENCE, sub=platform._SUBJECT,
                   iat=now-60, nbf=now-55, exp=now+300, owner=platform._TEAM, project=platform._PROJECT,
                   owner_id=expected.vercel_team_id, project_id=expected.vercel_project_id,
                   deployment_id=expected.vercel_deployment_id, environment="production")
    return jwt.encode({**payload, **overrides}, private, algorithm="RS256", headers={"kid":"synthetic"})


def test_platform_verifies_exact_trusted_deployment(identity_fixture):
    key, expected = identity_fixture
    assert platform.verify_vercel_identity(token_for(identity_fixture), expected=expected,
        public_keys={"synthetic": key.public_key()}) is expected
    assert platform.verify_vercel_identity(token_for(identity_fixture), expected=expected, public_keys={}) is None
    other = replace(expected, vercel_deployment_id="dpl_" + "Q"*24)
    assert platform.verify_vercel_identity(token_for(identity_fixture), expected=other,
        public_keys={"synthetic": key.public_key()}) is None


@pytest.mark.parametrize("changes", [
    {"environment":"preview"}, {"owner":"other-team"}, {"project":"other-project"},
    {"iss":"https://oidc.vercel.com"}, {"aud":[platform._AUDIENCE]}, {"sub":"not-the-reviewed-project"},
    {"owner_id":"team_otheridentity"}, {"exp":1}, {"iat":"2"},
])
def test_platform_refuses_different_scope_or_bad_lifetime(identity_fixture, changes):
    key, expected = identity_fixture
    assert platform.verify_vercel_identity(token_for(identity_fixture, **changes), expected=expected,
        public_keys={"synthetic":key.public_key()}) is None
