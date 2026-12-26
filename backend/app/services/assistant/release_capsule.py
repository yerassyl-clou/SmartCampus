"""Pure verifier for externally authorized SmartCampus deployment capsules.

No env, database, files, key discovery, network, signing, or runtime binding.
Trusted callers supply the already-verified Vercel/control-plane identity,
the current private authority sequence, and the reviewed public-only keyring.
This module does not attest an environment or decide if a capsule is active.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import re
from typing import Literal
from uuid import UUID

Purpose = Literal["issue", "revoke", "groq-ordinary"]
ISSUER = "smartcampus-release-authority-v1"
AUDIENCES = {
    "issue": "https://smartcampus.live/assistant-authority/inference",
    "revoke": "https://smartcampus.live/assistant-authority/revocation",
    "groq-ordinary": "https://smartcampus.live/chat-authority/groq-ordinary",
}
HEADER_TYPES = {
    "issue": "smartcampus-inference+jwt",
    "revoke": "smartcampus-revocation+jwt",
    "groq-ordinary": "smartcampus-groq-ordinary+jwt",
}
_MAX_TTL = {"issue": 86_400, "revoke": 90 * 86_400, "groq-ordinary": 86_400}
_MAX_CLOCK_CLAIM = 4_102_444_800  # 2100-01-01 UTC
_MAX_SEQUENCE = 2**63 - 1
_MAX_TOKEN = 32_768
_BRANCHES = frozenset(("main", "chore/cloud-deployment"))
_COMMON = frozenset(("aud", "iss", "sub", "iat", "nbf", "exp", "jti", "schema", "purpose", "sequence",
                     "target", "review_ref"))
_SAFE_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,95}\Z", re.ASCII)
_B64 = re.compile(r"[A-Za-z0-9_-]+\Z", re.ASCII)
_SHA = re.compile(r"[0-9a-f]{40}\Z", re.ASCII)
_DIGEST = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_REF = re.compile(r"[a-z0-9]{20}\Z", re.ASCII)
_FEATURE_HOST = re.compile(r"smartcampus-backend-[a-z0-9]{9}-yerassyl-clous-projects\.vercel\.app\Z", re.ASCII)
_TEAM = re.compile(r"team_[A-Za-z0-9]{8,64}\Z", re.ASCII)
_PROJECT = re.compile(r"prj_[A-Za-z0-9]{8,64}\Z", re.ASCII)
_DEPLOYMENT = re.compile(r"dpl_[A-Za-z0-9]{8,64}\Z", re.ASCII)
_GIT_REPO = re.compile(r"[1-9][0-9]{0,29}\Z", re.ASCII)


class CapsuleNotVerified(ValueError):
    """One fixed exception; no signature, claim, key, or input in diagnostics."""
    def __init__(self):
        super().__init__("release_capsule_unverified")


@dataclass(frozen=True, slots=True)
class DeploymentIdentity:
    vercel_team_id: str
    vercel_project_id: str
    vercel_deployment_id: str
    backend_hostname: str
    git_repo_id: str
    git_branch: str
    git_sha: str
    production_supabase_ref: str
    preview_supabase_ref: str
    metrics_workspace_id: str
    metrics_release_id: str

    @property
    def subject(self):
        return f"{self.vercel_project_id}/{self.vercel_deployment_id}"

    def target_claim(self):
        return {
            "vercel": {"environment": "production", "team_id": self.vercel_team_id,
                       "project_id": self.vercel_project_id, "deployment_id": self.vercel_deployment_id,
                       "backend_hostname": self.backend_hostname, "origin": "https://smartcampus.live"},
            "git": {"provider": "github", "owner": "yerassyl-clou", "repository": "SmartCampus",
                    "repo_id": self.git_repo_id, "branch": self.git_branch, "sha": self.git_sha},
            "workspace": {"production_supabase_ref": self.production_supabase_ref,
                          "preview_supabase_ref": self.preview_supabase_ref,
                          "metrics_workspace_id": self.metrics_workspace_id,
                          "metrics_release_id": self.metrics_release_id},
        }


@dataclass(frozen=True, slots=True)
class PinnedPublicKey:
    purpose: Purpose
    public_key: object = field(repr=False)
    valid_from: int
    valid_until: int


@dataclass(frozen=True, slots=True)
class VerifiedCapsule:
    purpose: Purpose
    sequence: int
    deployment: DeploymentIdentity
    expires_at: int
    review_ref: str
    attestation_sha256: str | None = field(default=None, repr=False)


def _reject():
    raise CapsuleNotVerified()


def _match(rule, value):
    return type(value) is str and rule.fullmatch(value) is not None


def _uuid(value):
    if type(value) is not str or len(value) != 36:
        return False
    try:
        number = UUID(value)
        return bool(number.int) and str(number) == value
    except ValueError:
        return False


def _epoch(value):
    return type(value) is int and 0 < value <= _MAX_CLOCK_CLAIM


def _sequence(value):
    return type(value) is int and 0 < value <= _MAX_SEQUENCE


def _expected_identity(identity):
    return type(identity) is DeploymentIdentity and (
        _match(_TEAM, identity.vercel_team_id) and _match(_PROJECT, identity.vercel_project_id)
        and _match(_DEPLOYMENT, identity.vercel_deployment_id) and _match(_FEATURE_HOST, identity.backend_hostname)
        and _match(_GIT_REPO, identity.git_repo_id) and _match(_SHA, identity.git_sha)
        and type(identity.git_branch) is str and identity.git_branch in _BRANCHES
        and _match(_REF, identity.production_supabase_ref) and _match(_REF, identity.preview_supabase_ref)
        and identity.production_supabase_ref != identity.preview_supabase_ref
        and _uuid(identity.metrics_workspace_id) and _match(_SAFE_ID, identity.metrics_release_id)
    )


def _unique_pairs(items):
    result = {}
    for key, value in items:
        if not key or key in result:
            _reject()
        result[key] = value
    return result


def _json_segment(segment, decode, encode):
    if not _match(_B64, segment):
        _reject()
    decoded = decode(segment.encode("ascii"))
    if encode(decoded).decode("ascii") != segment:
        _reject()
    return json.loads(decoded.decode("utf-8", "strict"), object_pairs_hook=_unique_pairs,
                      parse_constant=lambda _: _reject())


def _lookup_key(public_keys, kid, purpose, public_key_type):
    if not isinstance(public_keys, Mapping) or not 1 <= len(public_keys) <= 8:
        _reject()
    seen = set()
    for key_id, pin in public_keys.items():
        # The registry is a reviewed configuration, not a token-supplied key
        # map. Reusing even a public key across purposes invalidates the map.
        if (not _match(_SAFE_ID, key_id) or type(pin) is not PinnedPublicKey
                or type(pin.purpose) is not str or pin.purpose not in AUDIENCES
                or not isinstance(pin.public_key, public_key_type)
                or not _epoch(pin.valid_from) or not _epoch(pin.valid_until)
                or not pin.valid_from < pin.valid_until):
            _reject()
        raw = pin.public_key.public_bytes_raw()
        if raw in seen:
            _reject()
        seen.add(raw)
    chosen = public_keys.get(kid)
    if chosen is None or chosen.purpose != purpose:
        _reject()
    return chosen


def verify_release_capsule(capsule: str, *, purpose: Purpose, expected: DeploymentIdentity,
                           sequence: int, public_keys: Mapping[str, PinnedPublicKey]) -> VerifiedCapsule:
    """Verify a bounded JWS with PyJWT's fixed EdDSA API; miss or error is closed.

    Inference additionally binds an already-reviewed canonical proof digest.
    Revocation must not carry any provider proof or inference permission.
    Release consumers must independently check active/purpose/current row and
    the verified hosting identity, not derive them from this JWS's contents.
    """
    if (type(purpose) is not str or purpose not in AUDIENCES or not _expected_identity(expected)
            or not _sequence(sequence) or type(capsule) is not str
            or not 0 < len(capsule) <= _MAX_TOKEN or not capsule.isascii()):
        _reject()

    # A missing approved verifier dependency is never a successful fallback.
    try:
        from jwt import PyJWTError, decode as verify_jwt
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from jwt.utils import base64url_decode, base64url_encode
    except ImportError:
        raise CapsuleNotVerified() from None

    try:
        head, body, signature = capsule.split(".")
        if not _match(_B64, signature) or len(signature) != 86:
            _reject()
        signature_bytes = base64url_decode(signature.encode("ascii"))
        if len(signature_bytes) != 64 or base64url_encode(signature_bytes).decode("ascii") != signature:
            _reject()
        header = _json_segment(head, base64url_decode, base64url_encode)
        if (not isinstance(header, dict) or set(header) != {"alg", "typ", "kid"} or header["alg"] != "EdDSA"
                or header["typ"] != HEADER_TYPES[purpose] or not _match(_SAFE_ID, header["kid"])):
            _reject()
        pin = _lookup_key(public_keys, header["kid"], purpose, Ed25519PublicKey)
        required = _COMMON | ({"attestation_sha256"} if purpose != "revoke" else set())
        parsed = _json_segment(body, base64url_decode, base64url_encode)
        if (not isinstance(parsed, dict) or set(parsed) != required or parsed["purpose"] != purpose
                or parsed["iss"] != ISSUER or parsed["aud"] != AUDIENCES[purpose] or parsed["sub"] != expected.subject
                or type(parsed["schema"]) is not int or parsed["schema"] != 1
                or not _sequence(parsed["sequence"]) or parsed["sequence"] != sequence
                or parsed["target"] != expected.target_claim()
                or not _uuid(parsed["jti"]) or not _match(_SAFE_ID, parsed["review_ref"])):
            _reject()
        proof = parsed.get("attestation_sha256")
        if purpose != "revoke" and not _match(_DIGEST, proof):
            _reject()

        issued, not_before, expires = (parsed[key] for key in ("iat", "nbf", "exp"))
        if (not all(_epoch(value) for value in (issued, not_before, expires))
                or not pin.valid_from <= issued <= not_before < expires <= pin.valid_until
                or expires - issued > _MAX_TTL[purpose]):
            _reject()
        verified = verify_jwt(
            capsule, pin.public_key, algorithms=["EdDSA"], issuer=ISSUER,
            audience=AUDIENCES[purpose], subject=expected.subject, leeway=0,
            options={"require": sorted(required), "strict_aud": True},
        )
        now = datetime.now(timezone.utc).timestamp()
        if (verified != parsed or not issued <= not_before <= now < expires
                or not pin.valid_from <= now < pin.valid_until):
            _reject()
        return VerifiedCapsule(purpose, sequence, expected, expires, verified["review_ref"], proof)
    except (PyJWTError, ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
        raise CapsuleNotVerified() from None
