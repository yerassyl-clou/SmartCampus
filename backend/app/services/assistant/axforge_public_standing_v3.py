"""Explicit bounded Ax public standing authority and native ledger lease.

The owner signs once per exact deployment and existing bounded account; the
native database, not the signer or HTTP worker, dates each short local ledger
proof. The proof never asserts current vendor wallet balance. Public contract
refresh is a separate authenticated observation of the unchanged approved
contract. No account or quota renewal occurs here.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from hmac import compare_digest
import json
import time
from uuid import UUID

from . import axforge_public_policy as p
from .release_capsule import (
    CapsuleNotVerified, _epoch, _expected_identity, _lookup_key, _sequence, _uuid,
)
from .release_scope_v2 import _b64_decode, _json_segment, _SAFE, _matches

GATE = p.STANDING_V3_GATE
VALUE = p.STANDING_V3_VALUE
SCHEMA = "signed-public-edition-standing-v3"
BASIS = "initial-free-wallet-plus-native-gross-v1"
ISSUER = "smartcampus-axforge-public-standing-authority-v3"
AUD = {purpose: "https://smartcampus.live/assistant-authority/axforge-public-standing-v3/" + purpose
       for purpose in ("issue", "revoke")}
TYP = {purpose: "smartcampus-axforge-public-standing-v3-" + purpose + "+jws"
       for purpose in ("issue", "revoke")}
COMMON = frozenset(("schema", "iss", "aud", "sub", "purpose", "sequence", "iat", "nbf",
                    "accept_by", "not_after", "jti", "target", "review_ref"))
STATIC_FIELDS = p._FIELDS | p._LIVE_FIELDS | p._BOUNDED_FIELDS | {"contract_sha", "wallet_basis"}
LEASE_FIELDS = frozenset(("schema", "dpl", "issue", "revoke", "approval_sha", "aggregate_policy_sha",
    "account_tag", "key_sha256", "contract_sha", "checked_at", "expires_at", "contract_checked_at",
    "contract_expires_at", "wallet_basis", "wallet_reviewed_at", "initial_wallet_evidence_sha",
    "carried_native_gross", "native_gross", "outside_used_upper", "outside_holds_upper",
    "initial_free_remaining_lower", "gross_limit", "remaining_lower", "cutoff"))


@dataclass(frozen=True, slots=True)
class Registration:
    purpose: str
    sequence: int
    kid: str
    capsule_sha: str
    accepted_at: int
    not_after: int


def registration(raw, purpose):
    if (not isinstance(raw, Mapping) or raw.keys() !=
            {"purpose", "sequence", "kid", "capsule_sha", "accepted_at", "not_after"}
            or raw["purpose"] != purpose):
        raise CapsuleNotVerified()
    return Registration(**raw)


def verify_registration(capsule, *, purpose, expected, latest, pins, now):
    """Separate exact purpose-bound profile; refuses V1 and CF Standing JWS."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        if (purpose not in AUD or not _expected_identity(expected) or type(latest) is not Registration
                or latest.purpose != purpose or not _sequence(latest.sequence)
                or not all(_epoch(v) for v in (latest.accepted_at, latest.not_after, now))
                or not latest.accepted_at <= now < latest.not_after
                or not _matches(_SAFE, latest.kid) or not latest.kid.startswith("axforge-public-v1-" + purpose + "-")
                or not p._digest(latest.capsule_sha) or type(capsule) is not str or not capsule.isascii()
                or not 0 < len(capsule) <= 32768
                or not compare_digest(sha256(capsule.encode("ascii")).hexdigest(), latest.capsule_sha)
                or not isinstance(pins, Mapping) or any(not k.startswith("axforge-public-v1-") for k in pins)
                or {pin.purpose for pin in pins.values()} != {"issue", "revoke"}):
            raise CapsuleNotVerified()
        head, body, sig = capsule.split(".")
        signature = _b64_decode(sig)
        if len(signature) != 64 or _json_segment(head) != {"alg": "EdDSA", "kid": latest.kid, "typ": TYP[purpose]}:
            raise CapsuleNotVerified()
        pin = _lookup_key(pins, latest.kid, purpose, Ed25519PublicKey)
        d = _json_segment(body)
        if (type(d) is not dict or d.keys() != COMMON | ({"attestation_sha256"} if purpose == "issue" else set())
                or type(d["schema"]) is not int or d["schema"] != 3
                or (d["purpose"], d["iss"], d["aud"], d["sub"], d["target"], d["sequence"], d["not_after"])
                   != (purpose, ISSUER, AUD[purpose], expected.subject, expected.target_claim(),
                       latest.sequence, latest.not_after)
                or not _sequence(d["sequence"]) or not _uuid(d["jti"]) or not _matches(_SAFE, d["review_ref"])
                or not all(_epoch(d[k]) for k in ("iat", "nbf", "accept_by", "not_after"))
                or not pin.valid_from <= d["iat"] <= d["nbf"] <= latest.accepted_at < d["accept_by"]
                    <= d["not_after"] <= pin.valid_until
                or d["accept_by"] - d["iat"] > 600 or d["not_after"] - d["iat"] > 31*86400
                or (purpose == "issue" and not p._digest(d["attestation_sha256"]))):
            raise CapsuleNotVerified()
        pin.public_key.verify(signature, (head + "." + body).encode("ascii"))
        return d
    except (InvalidSignature, ValueError, AttributeError, TypeError, KeyError, UnicodeError, OverflowError,
            RecursionError):
        raise CapsuleNotVerified() from None


def static_manifest(raw, issue, revoke, *, registered_at):
    """Validate immutable owner proof at registration, not as a fresh wallet receipt."""
    if type(raw) is not str or not raw.isascii() or not 300 <= len(raw) <= 4200:
        raise CapsuleNotVerified()
    digest = sha256(raw.encode("ascii")).hexdigest()
    d = json.loads(raw, object_pairs_hook=p._pairs)
    if (type(d) is not dict or d.keys() != STATIC_FIELDS or p._canonical(d) != raw
            or issue["attestation_sha256"] != digest
            or (d["schema"], d["model"], d["operator"], d["region"], d["notice"], d["recipient"],
                d["terms_profile"], d["delivery_mode"], d["notice_sha"], d["wire_model"], d["funding_mode"],
                d["wallet_basis"])
               != (SCHEMA, p.MODEL, p.OPERATOR, p.REGION, p.NOTICE, p.RECIPIENT, p.TERMS_PROFILE,
                   p.DIRECT, p.NOTICE_SHA, p.REGION_WIRE_MODEL, p.BOUNDED, BASIS)
            or any(d[k] is not True for k in p._POSITIVE + ("same_account_catalog_and_billing",
                "exclusive_current_writer", "no_outstanding_unknown_meter", "recurring_authorized", "no_rollover"))
            or d["long_budget"] is not False or d["period_start"] is not None or d["period_end"] is not None
            or any(not p._digest(d[k]) for k in ("controller_approval_ref_sha", "vendor_terms_snapshot_sha",
                "account_evidence_sha", "account_tag", "key_sha256", "edition_sha", "edition_authority_sha",
                "token_bound_sha", "region_evidence_sha", "region_binding_sha", "wire_binding_sha", "catalog_sha",
                "aggregate_policy_sha", "contract_sha"))
            or not compare_digest(d["region_binding_sha"], p.region_binding_digest(d))
            or any(type(d[k]) is not int for k in ("region_reviewed_at", "terms_reviewed_at", "reviewed_at",
                "expires_at", "grant_tokens", "safe_cap", "outside_used_upper", "outside_holds_upper",
                "actual_vendor_used", "max_input", "nonrenewing_cutoff"))
            or not (0 < d["region_reviewed_at"] <= d["reviewed_at"] <= registered_at
                <= min(d["region_reviewed_at"], d["terms_reviewed_at"], d["reviewed_at"])+900
                and 0 < d["terms_reviewed_at"] <= d["reviewed_at"]
                and registered_at < d["expires_at"] == issue["not_after"] <= revoke["not_after"]
                and d["expires_at"] < d["nonrenewing_cutoff"]
                and d["grant_tokens"] == 3_000_000 and d["safe_cap"] == p.MAX_ACCOUNT
                and 1 <= d["max_input"] <= 7012
                and 0 <= d["actual_vendor_used"] <= d["outside_used_upper"]
                and 0 <= min(d["outside_used_upper"], d["outside_holds_upper"])
                and d["outside_used_upper"]+d["outside_holds_upper"] < p.MAX_ACCOUNT)):
        raise CapsuleNotVerified()
    refill = date.fromisoformat(d["cycle_reset_date_only"])
    cutoff = ((refill-timedelta(days=1))-date(1970,1,1)).days*86400
    if refill.isoformat() != d["cycle_reset_date_only"] or d["nonrenewing_cutoff"] > cutoff or not _uuid(d["edition"]):
        raise CapsuleNotVerified()
    return d


def verify_native_lease(lease, *, d, digest, expected, issue, revoke, now):
    """Native current ledger, without reporting a stale wallet as freshly observed."""
    if (type(lease) is not dict or lease.keys() != LEASE_FIELDS
            or (lease["schema"], lease["wallet_basis"], lease["dpl"], lease["issue"], lease["revoke"],
                lease["approval_sha"], lease["aggregate_policy_sha"], lease["account_tag"], lease["key_sha256"],
                lease["contract_sha"], lease["initial_wallet_evidence_sha"], lease["cutoff"],
                lease["outside_used_upper"], lease["outside_holds_upper"])
                != ("axforge-public-native-ledger-v3", BASIS, expected.vercel_deployment_id, issue["sequence"],
                    revoke["sequence"], digest, d["aggregate_policy_sha"], d["account_tag"], d["key_sha256"],
                    d["contract_sha"], d["account_evidence_sha"], d["nonrenewing_cutoff"],
                    d["outside_used_upper"], d["outside_holds_upper"])
            or any(type(lease[k]) is not int for k in ("issue", "revoke", "cutoff", "checked_at", "expires_at",
                "contract_checked_at", "contract_expires_at", "wallet_reviewed_at", "carried_native_gross",
                "native_gross", "outside_used_upper", "outside_holds_upper", "initial_free_remaining_lower",
                "gross_limit", "remaining_lower"))
            or not (0 < lease["wallet_reviewed_at"] <= d["reviewed_at"]
                and 0 < lease["contract_checked_at"] <= lease["checked_at"] <= now < lease["expires_at"]
                <= min(lease["checked_at"]+900, lease["contract_expires_at"], d["expires_at"],
                       d["nonrenewing_cutoff"]-1)
                and lease["contract_expires_at"] <= lease["contract_checked_at"]+86400
                and now - lease["checked_at"] <= 10
                and 0 <= lease["carried_native_gross"] <= lease["native_gross"]
                and 897 <= lease["initial_free_remaining_lower"] <= 3_000_000
                and lease["gross_limit"] == min(p.MAX_ACCOUNT, lease["carried_native_gross"]
                    + lease["outside_used_upper"] + lease["outside_holds_upper"] + lease["initial_free_remaining_lower"])
                and lease["remaining_lower"] == lease["gross_limit"] - lease["native_gross"]
                    - lease["outside_used_upper"] - lease["outside_holds_upper"]
                and lease["remaining_lower"] >= 0)):
        raise CapsuleNotVerified()


def verify_standing_policy(env, *, expected, capsule, sequence, revoke_capsule, revoke_sequence,
                           public_policy_keys, manifest, native, now=time.time):
    """Called only by verified production static base and trusted scoped DB reader."""
    try:
        if (not isinstance(env, Mapping) or env.get(GATE) != VALUE
                or type(native) is not dict or native.keys() != {"issue", "revoke", "lease"}):
            return None
        t = int(now())
        i, r = registration(native["issue"], "issue"), registration(native["revoke"], "revoke")
        if (i.sequence, r.sequence) != (sequence, revoke_sequence):
            return None
        issue = verify_registration(capsule, purpose="issue", expected=expected, latest=i, pins=public_policy_keys, now=t)
        revoke = verify_registration(revoke_capsule, purpose="revoke", expected=expected, latest=r,
                                     pins=public_policy_keys, now=t)
        d = static_manifest(manifest, issue, revoke, registered_at=i.accepted_at)
        digest = issue["attestation_sha256"]
        lease = native["lease"]
        verify_native_lease(lease, d=d, digest=digest, expected=expected, issue=issue, revoke=revoke, now=t)
        if lease["contract_checked_at"] < i.accepted_at:
            return None
        grant = p.PublicPolicy(expected.vercel_deployment_id, expected.git_sha, expected.production_supabase_ref,
            sequence, revoke_sequence, UUID(d["edition"]), d["edition_sha"], d["edition_authority_sha"], digest,
            d["account_tag"], d["key_sha256"], None, None, d["outside_used_upper"], d["outside_holds_upper"],
            d["reviewed_at"], lease["expires_at"], d["max_input"], d["token_bound_sha"], d["wire_model"],
            d["wire_binding_sha"], p.BOUNDED, False, d["notice_sha"], p.DIRECT, d["aggregate_policy_sha"],
            d["region"], d["terms_profile"], d["region_binding_sha"], d["region_reviewed_at"],
            d["terms_reviewed_at"], standing_ledger_at=lease["checked_at"],
            standing_contract_until=lease["contract_expires_at"], standing_owner_until=d["expires_at"])
        return grant if p.ready(env, expected, grant, now=now) else None
    except (CapsuleNotVerified, ValueError, AttributeError, TypeError, KeyError, UnicodeError, OverflowError,
            RecursionError):
        return None
