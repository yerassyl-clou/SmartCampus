"""Dormant pure standing CF release profile; no app registration or egress.

Only a trusted, current DB registration metadata reader may construct the
registration. This is not a bearer token or a replacement for a daily gate.
Legacy release_capsule.verify_release_capsule remains unmodified.
"""
from dataclasses import dataclass, field
from hashlib import sha256
from collections.abc import Mapping
import base64
import json
import re

from .release_capsule import (
    CapsuleNotVerified, DeploymentIdentity, PinnedPublicKey,
    _expected_identity, _epoch, _sequence, _uuid, _lookup_key, _unique_pairs,
)

ISSUER = "smartcampus-release-authority-v2-standing"
_AUD = {
    "issue": "https://smartcampus.live/assistant-authority/standing-inference-v2",
    "revoke": "https://smartcampus.live/assistant-authority/standing-withdrawal-v2",
}
_TYP = {
    "issue": "smartcampus-standing-inference-v2+jws",
    "revoke": "smartcampus-standing-withdrawal-v2+jws",
}
_COMMON = frozenset({"schema", "purpose", "iss", "aud", "sub", "sequence",
                     "iat", "nbf", "accept_by", "jti", "target", "review_ref"})
_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,95}\Z", re.ASCII)
_HEX = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_ACCOUNT = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)
_B64 = re.compile(r"[A-Za-z0-9_-]+\Z", re.ASCII)
MAX_ACCEPT_SECONDS = 600


def _reject():
    raise CapsuleNotVerified()


def _matches(rule, v):
    return type(v) is str and rule.fullmatch(v) is not None


def _canon(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _b64_decode(segment):
    if not _matches(_B64, segment):
        _reject()
    raw = base64.urlsafe_b64decode(segment.encode("ascii") + b"=" * (-len(segment) % 4))
    if base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=") != segment:
        _reject()
    return raw


def _json_segment(segment):
    raw = _b64_decode(segment)
    parsed = json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=_unique_pairs,
                        parse_constant=lambda _: _reject())
    if _canon(parsed) != raw:
        _reject()
    return parsed


@dataclass(frozen=True, slots=True)
class StandingRegistration:
    """Metadata from exact latest purpose row and current key-state reader.

    accepted_at is immutable server-generated DB commit/acceptance time;
    key_state comes from current owner-only key status, not capsule claims.
    Missing/current-disabled/stale data must not construct this record.
    """
    purpose: str
    sequence: int
    accepted_at: int
    kid: str
    capsule_sha256: str = field(repr=False)
    key_state: str
    enabled: bool
    format: str = "standing-v2"


@dataclass(frozen=True, slots=True)
class StandingGrant:
    purpose: str
    sequence: int
    deployment: DeploymentIdentity
    kid: str
    accepted_at: int
    review_ref: str
    attestation_sha256: str | None = field(repr=False)
    capsule_sha256: str = field(repr=False)


def verify_standing_scope(capsule: str, *, purpose: str, expected: DeploymentIdentity,
                          latest: StandingRegistration, public_keys: Mapping[str, PinnedPublicKey],
                          now: int) -> StandingGrant:
    """Verify exact current standing registration under original key epoch.

    Time-limited *registration*, not time-limited standing authorization.
    A retired issuance key may authenticate its already-registered historical
    attestations; an explicitly revoked key must never be passed as active.
    An independently live host/row/key lookup and a daily guard remain required
    for every operation. No historical lookup, cache, or format fallback here.
    """
    if (type(purpose) is not str or purpose not in _AUD
            or not _expected_identity(expected) or type(latest) is not StandingRegistration
            or latest.format != "standing-v2" or latest.purpose != purpose
            or latest.enabled is not True or latest.key_state not in ("active", "retired")
            or not _sequence(latest.sequence) or not _epoch(latest.accepted_at)
            or not _epoch(now) or latest.accepted_at > now
            or not _matches(_SAFE, latest.kid) or not _matches(_HEX, latest.capsule_sha256)
            or type(capsule) is not str or not 0 < len(capsule) <= 32768 or not capsule.isascii()):
        _reject()
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        _reject()
    try:
        if sha256(capsule.encode("ascii")).hexdigest() != latest.capsule_sha256:
            _reject()
        head, body, sig = capsule.split(".")
        signature = _b64_decode(sig)
        if len(signature) != 64 or len(sig) != 86:
            _reject()
        header = _json_segment(head)
        if (type(header) is not dict or set(header) != {"alg", "typ", "kid"}
                or header != {"alg": "EdDSA", "typ": _TYP[purpose], "kid": latest.kid}):
            _reject()
        pin = _lookup_key(public_keys, latest.kid, purpose, Ed25519PublicKey)
        claims = _json_segment(body)
        fields = _COMMON | ({"attestation_sha256"} if purpose == "issue" else set())
        if (type(claims) is not dict or set(claims) != fields or claims["purpose"] != purpose
                or type(claims["schema"]) is not int or claims["schema"] != 2
                or claims["iss"] != ISSUER or claims["aud"] != _AUD[purpose]
                or claims["sub"] != expected.subject or claims["target"] != expected.target_claim()
                or not _sequence(claims["sequence"]) or claims["sequence"] != latest.sequence
                or not _uuid(claims["jti"]) or not _matches(_SAFE, claims["review_ref"])):
            _reject()
        iat, nbf, accept_by = (claims[k] for k in ("iat", "nbf", "accept_by"))
        if (not all(_epoch(x) for x in (iat, nbf, accept_by))
                or not pin.valid_from <= iat <= nbf <= latest.accepted_at < accept_by <= pin.valid_until
                or accept_by - iat > MAX_ACCEPT_SECONDS):
            _reject()
        digest = claims.get("attestation_sha256")
        if purpose == "issue" and not _matches(_HEX, digest):
            _reject()
        pin.public_key.verify(signature, (head + "." + body).encode("ascii"))
        return StandingGrant(purpose, latest.sequence, expected, latest.kid, latest.accepted_at,
                             claims["review_ref"], digest, latest.capsule_sha256)
    except (InvalidSignature, ValueError, TypeError, AttributeError, KeyError, OverflowError,
            RecursionError, UnicodeError):
        _reject()


# Explicit, one-model, direct CF standing policy. No dynamic daily facts.
_CF_FIELDS = frozenset({
    "recipient_id", "provider", "model", "operator", "privacy_summary", "evidence_id",
    "provider_policy_id", "terms_review_id", "token_bound_id", "writer_fence_id",
    "account_id", "credential_fingerprint", "ordinary_student_data_allowed",
    "provider_policy_verified", "no_paid_fallback", "direct_rest_only",
    "profile_totals_verified", "max_input_tokens", "max_context_tokens", "max_output_tokens",
    "max_neurons_day", "max_requests_day", "max_requests_minute", "max_input_tokens_minute",
    "input_neurons_per_m", "output_neurons_per_m", "account_free_ceiling", "safety_margin",
})
_STATIC = {
    "recipient_id": "cloudflare.glm47.flash.production-v1", "provider": "cloudflare",
    "model": "@cf/zai-org/glm-4.7-flash", "operator": "cloudflare",
    "max_input_tokens": 80000, "max_context_tokens": 131072, "max_output_tokens": 2000,
    "max_neurons_day": 7000, "max_requests_day": 100, "max_requests_minute": 5,
    "max_input_tokens_minute": 250000, "input_neurons_per_m": 5500,
    "output_neurons_per_m": 36400, "account_free_ceiling": 10000, "safety_margin": 300,
}
_FLAGS = ("ordinary_student_data_allowed", "provider_policy_verified",
          "no_paid_fallback", "direct_rest_only")
_LABELS = ("evidence_id", "provider_policy_id", "terms_review_id", "token_bound_id",
           "writer_fence_id")


@dataclass(frozen=True, slots=True)
class StandingCloudflareRoute:
    """Verified immutable route. Daily Free/budget, consent and wire not implied."""
    deployment: DeploymentIdentity
    issue_sequence: int
    proof_sha256: str = field(repr=False)
    account_id: str = field(repr=False)
    credential_fingerprint: str = field(repr=False)
    recipient_id: str
    model: str
    operator: str
    privacy_summary: str = field(repr=False)
    evidence_id: str
    provider_policy_id: str
    terms_review_id: str
    token_bound_id: str
    writer_fence_id: str


def verify_standing_cf_proof(raw: str, grant: StandingGrant, *,
                             expected_account: str, expected_credential_fingerprint: str,
                             expected_token_bound_id: str) -> StandingCloudflareRoute:
    """Exact canonical signed *static* ordinary CF proof, never a budget witness."""
    try:
        if (type(grant) is not StandingGrant or grant.purpose != "issue"
                or not _matches(_HEX, grant.attestation_sha256)
                or type(raw) is not str or not 0 < len(raw.encode("utf-8")) <= 12000
                or not _matches(_ACCOUNT, expected_account)
                or not _matches(_HEX, expected_credential_fingerprint)
                or not _matches(_SAFE, expected_token_bound_id)
                or sha256(raw.encode("utf-8")).hexdigest() != grant.attestation_sha256):
            _reject()
        proof = json.loads(raw, object_pairs_hook=_unique_pairs,
                           parse_constant=lambda _: _reject())
        if (_canon(proof).decode("utf-8") != raw or type(proof) is not dict
                or set(proof) != {"schema","route"} or proof["schema"] != "ordinary-v2-standing-cf"):
            _reject()
        r = proof["route"]
        if (type(r) is not dict or set(r) != _CF_FIELDS
                or any(type(r[k]) is not type(value) or r[k] != value for k,value in _STATIC.items())
                or any(r[k] is not True for k in _FLAGS)
                or any(not _matches(_SAFE, r[k]) for k in _LABELS)
                or r["account_id"] != expected_account
                or r["credential_fingerprint"] != expected_credential_fingerprint
                or r["token_bound_id"] != expected_token_bound_id
                or type(r["privacy_summary"]) is not str
                or not 0 < len(r["privacy_summary"]) <= 1500 or not r["privacy_summary"].strip()
                or any(ord(ch)<32 or ord(ch)==127 for ch in r["privacy_summary"])
                or type(r["profile_totals_verified"]) is not list
                or any(type(v) is not int for v in r["profile_totals_verified"])
                or r["profile_totals_verified"] != [12000,23000]):
            _reject()
        return StandingCloudflareRoute(grant.deployment, grant.sequence, grant.attestation_sha256,
              expected_account, expected_credential_fingerprint, r["recipient_id"], r["model"],
              r["operator"],r["privacy_summary"],r["evidence_id"], r["provider_policy_id"],
              r["terms_review_id"], r["token_bound_id"], r["writer_fence_id"])
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError, UnicodeError):
        _reject()
