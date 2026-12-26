"""Verify platform deployment identity without doing IO or enabling AI.

The caller supplies a trusted deployment record and a vetted key map from
the fixed Vercel issuer. Do not take either from request content or token URLs.
The platform token binds the Vercel IDs only, never a Git SHA or tenant;
those continue to come from the independently reviewed deployment record.
"""
from collections.abc import Mapping
import re
from dataclasses import dataclass

from .release_capsule import DeploymentIdentity, _DEPLOYMENT, _PROJECT as _PROJECT_ID, _TEAM as _TEAM_ID, _expected_identity, _json_segment

_TEAM = "yerassyl-clous-projects"
_PROJECT = "smartcampus-backend"
_ISSUER = "https://oidc.vercel.com/" + _TEAM
_AUDIENCE = "https://vercel.com/" + _TEAM
_SUBJECT = f"owner:{_TEAM}:project:{_PROJECT}:environment:production"
_KEY_ID = re.compile(r"[A-Za-z0-9._-]{1,96}\Z", re.ASCII)
_MAX_TOKEN = 16_384
_REQUIRED = frozenset(("iss", "aud", "sub", "iat", "nbf", "exp", "owner", "owner_id",
                       "project", "project_id", "deployment_id", "environment"))


@dataclass(frozen=True,slots=True)
class VerifiedPreviewIdentity:
    team_id: str
    project_id: str
    deployment_id: str


def verify_vercel_identity(token: str, *, expected: DeploymentIdentity,
                           public_keys: Mapping[str, object]) -> DeploymentIdentity | None:
    if not _expected_identity(expected):
        return None
    return expected if _verify(token,team=expected.vercel_team_id,project=expected.vercel_project_id,
                              deployment=expected.vercel_deployment_id,environment="production",
                              public_keys=public_keys) else None


def verify_vercel_preview_identity(token: str, *, expected: VerifiedPreviewIdentity,
                                   public_keys: Mapping[str, object]) -> VerifiedPreviewIdentity | None:
    if (type(expected) is not VerifiedPreviewIdentity or
            any(type(value) is not str or not rule.fullmatch(value) for value,rule in (
                (expected.team_id,_TEAM_ID),(expected.project_id,_PROJECT_ID),(expected.deployment_id,_DEPLOYMENT)))):
        return None
    return expected if _verify(token,team=expected.team_id,project=expected.project_id,
                              deployment=expected.deployment_id,environment="preview",
                              public_keys=public_keys) else None


def _verify(token, *, team,project,deployment,environment,public_keys):
    if (type(token) is not str or not 0 < len(token) <= _MAX_TOKEN or not token.isascii()
            or not isinstance(public_keys, Mapping)):
        return False
    subject=_SUBJECT if environment=="production" else f"owner:{_TEAM}:project:{_PROJECT}:environment:preview"
    try:
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
        from jwt import PyJWTError, decode
        from jwt.utils import base64url_decode, base64url_encode
    except ImportError:
        return None
    try:
        head, body, _signature = token.split(".")
        header = _json_segment(head, base64url_decode, base64url_encode)
        if (type(header) is not dict or set(header) != {"typ", "alg", "kid"}
                or header["typ"] != "JWT" or header["alg"] != "RS256"
                or type(header["kid"]) is not str or not _KEY_ID.fullmatch(header["kid"])):
            return None
        key = public_keys.get(header["kid"])
        if not isinstance(key, RSAPublicKey) or not 2048 <= key.key_size <= 4096:
            return None
        parsed = _json_segment(body, base64url_decode, base64url_encode)
        if type(parsed) is not dict or not _REQUIRED <= set(parsed):
            return None
        if any(type(parsed[k]) is not int for k in ("iat", "nbf", "exp")):
            return None
        if not 0 < parsed["iat"] <= parsed["nbf"] < parsed["exp"] <= parsed["iat"] + 7200:
            return None
        claims = decode(token, key, algorithms=["RS256"], issuer=_ISSUER, audience=_AUDIENCE,
                        subject=subject, leeway=0, options={"require": sorted(_REQUIRED), "strict_aud": True})
        expected_platform = {
            "owner": _TEAM, "owner_id": team, "project": _PROJECT,
            "project_id": project, "deployment_id": deployment, "environment": environment,
        }
        if claims != parsed or any(claims.get(k) != v for k, v in expected_platform.items()):
            return None
        return True
    except (PyJWTError, ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
        return None
