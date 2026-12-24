"""Dormant pure Cloudflare v2 daily receipt classifier.

No HTTP, DB, signing, user input/API mounting, secret handling or activation.
Caller is the separately reviewed server control-plane observer with exact
account-scoped Billing Read only token, never a student or inference route.
A native narrow writer must re-read/lock current live heads, exact account
policy, Prod aggregate and no pending operations before installing this pin.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import re

from .release_scope_v2 import StandingCloudflareRoute, StandingGrant

_HEX = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,95}\Z", re.ASCII)
_MAX_EPOCH = 4102444800
_MAX_FRESH_SECONDS = 300
_MAX_LEASE_SECONDS = 1200
_FREE = 10000
_MARGIN = 300
_PROD_MAX = 7000
_DRAIN_SLACK = 180
_CURRENT_CONSERVATIVE_CARRY_FLOOR = 927


class DailyGuardNotVerified(ValueError):
    def __init__(self):
        super().__init__("standing_cf_daily_guard_unverified")


def _bad():
    raise DailyGuardNotVerified()


def _epoch(x):
    return type(x) is int and 0 < x <= _MAX_EPOCH


def _nonnegative(x):
    return type(x) is int and 0 <= x < 2**63


def _matches(rule,x):
    return type(x) is str and rule.fullmatch(x) is not None


def _canon(value):
    return json.dumps(value, sort_keys=True, separators=(",",":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _iso(epoch):
    return datetime.fromtimestamp(epoch,timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(epoch):
    return epoch // 86400 * 86400


@dataclass(frozen=True, slots=True)
class StandingFreeWitness:
    """Positive exact-account dashboard Free review, not a guessed API plan.

    Existing owner/fenced writer account scope expires independently of the
    release. Control-plane key fingerprint is read-only and never used for AI.
    No provider secret, raw screenshot, session or student data is here.
    """
    account_id: str = field(repr=False)
    credential_fingerprint: str = field(repr=False)
    billing_token_fingerprint: str = field(repr=False)
    writer_fence_id: str
    terms_review_id: str
    dashboard_free_sha256: str = field(repr=False)
    dashboard_checked_at: int
    exclusive_until: int
    positive_dashboard_free: bool
    sole_fenced_writer: bool
    no_paid_path: bool


@dataclass(frozen=True, slots=True)
class SubscriptionObservation:
    """Metadata of actual exact-account HTTPS GET /subscriptions on Billing Read.

    Response only, with no header/token. Caller has separately bound actual
    request TLS host/path, permissions, account and complete page.
    """
    account_id: str = field(repr=False)
    billing_token_fingerprint: str = field(repr=False)
    observed_at: int
    http_status: int
    response: dict = field(repr=False)
    exact_readonly_request: bool


@dataclass(frozen=True, slots=True)
class LedgerCut:
    """Actual current-window metadata from both separately fenced DB refs.

    Not a user-submitted ledger and not a replacement for native re-read.
    This pilot supports only dormant/off/drained Preview. Historic Preview
    same-day gross, if any, is counted. Prior uncertainty carries full upper.
    """
    prod_ref: str
    preview_ref: str
    observed_at: int
    window_start: int
    prod_gross: int
    preview_gross: int
    prod_carry: int
    preview_carry: int
    required_carry_floor: int
    prod_pending: int
    preview_pending: int
    preview_receipt_sha256: str = field(repr=False)
    preview_off: bool
    preview_expired: bool
    all_writer_ledger_complete: bool
    no_extra_writer: bool
    external_upper: int
    # Current same-day low-water ceiling from trusted native account/day rows
    # and actual live policy. None only before any current-day ceiling exists.
    same_day_prod_ceiling: int | None = None


@dataclass(frozen=True, slots=True)
class DailyCandidate:
    """Validated candidate only. Native writer attaches monotone generation."""
    fields: dict = field(repr=False)


def _complete_empty_subscription(observation):
    # Actual Dec24 receipt shape. Empty list is not intrinsically a positive
    # Free plan signal. Only combine with a trusted standing positive witness.
    r = observation.response
    if (type(r) is not dict or not {"success","result","result_info"} <= set(r)
            or set(r) - {"success","result","result_info","errors","messages"}
            or r["success"] is not True or type(r["result"]) is not list or r["result"]
            or any(k in r and (type(r[k]) is not list or r[k]) for k in ("errors","messages"))):
        _bad()
    info = r["result_info"]
    if (type(info) is not dict or set(info) != {"page","per_page","next_page"}
            or type(info["page"]) is not int or info["page"] != 1
            or type(info["per_page"]) is not int or info["per_page"] != 25
            or info["next_page"] is not False):
        _bad()
    return sha256(_canon(r)).hexdigest()


def derive_daily_candidate(*, route: StandingCloudflareRoute, withdrawal: StandingGrant,
                           witness: StandingFreeWitness, observation: SubscriptionObservation,
                           cut: LedgerCut, now: int, generation: int) -> DailyCandidate:
    """Independently constrained candidate guarded by actual current-day facts.

    This pilot treats any nonempty/ambiguous subscription response or stale
    observer as HOLD. A positive dashboard witness and complete empty
    subscriptions are separate evidentiary facts; no claimed vendor balance.
    Periodic observer must invalidate existing guard on drift; expiry is the
    actual observation + 20 minutes, UTC day end - safety slack, or earlier owner scope expiry.
    Any existing same-day low-water cap remains conservative; native independently checks.
    Do not schedule speculative future proof. Never call inference.
    """
    try:
        if (type(route) is not StandingCloudflareRoute or type(withdrawal) is not StandingGrant
                or withdrawal.purpose != "revoke" or withdrawal.deployment != route.deployment
                or withdrawal.attestation_sha256 is not None
                or type(witness) is not StandingFreeWitness or type(observation) is not SubscriptionObservation
                or type(cut) is not LedgerCut or not _epoch(now)
                or type(generation) is not int or not 0 < generation < 2**63):
            _bad()
        ident = route.deployment
        if (route.account_id != witness.account_id or route.credential_fingerprint != witness.credential_fingerprint
                or route.writer_fence_id != witness.writer_fence_id
                or route.terms_review_id != witness.terms_review_id
                or not _matches(_HEX,witness.billing_token_fingerprint)
                or witness.billing_token_fingerprint == witness.credential_fingerprint
                or not _matches(_HEX,witness.dashboard_free_sha256)
                or not _epoch(witness.dashboard_checked_at) or not _epoch(witness.exclusive_until)
                or not witness.dashboard_checked_at <= now < witness.exclusive_until
                or witness.positive_dashboard_free is not True or witness.sole_fenced_writer is not True
                or witness.no_paid_path is not True
                or observation.account_id != witness.account_id
                or observation.billing_token_fingerprint != witness.billing_token_fingerprint
                or not _epoch(observation.observed_at) or not 0 <= now-observation.observed_at <= _MAX_FRESH_SECONDS
                or _day(observation.observed_at) != _day(now)
                or type(observation.http_status) is not int or observation.http_status != 200
                or observation.exact_readonly_request is not True):
            _bad()
        subscriptions = _complete_empty_subscription(observation)
        if (cut.prod_ref != ident.production_supabase_ref or cut.preview_ref != ident.preview_supabase_ref
                or cut.prod_ref == cut.preview_ref or not _epoch(cut.observed_at)
                or not 0 <= now-cut.observed_at <= _MAX_FRESH_SECONDS
                or _day(cut.observed_at) != _day(now)
                or not _epoch(cut.window_start) or cut.window_start != _day(now)
                or any(not _nonnegative(v) for v in (cut.prod_gross,cut.preview_gross,cut.prod_carry,
                      cut.preview_carry,cut.required_carry_floor,cut.prod_pending,cut.preview_pending,
                      cut.external_upper))
                or cut.required_carry_floor < _CURRENT_CONSERVATIVE_CARRY_FLOOR
                or cut.prod_carry+cut.preview_carry < cut.required_carry_floor
                or cut.prod_pending != 0 or cut.preview_pending != 0 or cut.external_upper != 0
                or cut.preview_off is not True or cut.preview_expired is not True
                or cut.all_writer_ledger_complete is not True or cut.no_extra_writer is not True
                or (cut.same_day_prod_ceiling is not None and
                    (type(cut.same_day_prod_ceiling) is not int
                     or not 1 <= cut.same_day_prod_ceiling <= _PROD_MAX))
                or not _matches(_HEX,cut.preview_receipt_sha256)):
            _bad()
        preview_total = cut.preview_gross  # no future Preview wire in this pilot
        carry = cut.prod_carry + cut.preview_carry
        prod_total = min(_PROD_MAX,_FREE-_MARGIN-preview_total-carry-cut.external_upper,
                         cut.same_day_prod_ceiling if cut.same_day_prod_ceiling is not None else _PROD_MAX)
        earliest_observed = min(observation.observed_at,cut.observed_at)
        expires = min(_day(now)+86400-_DRAIN_SLACK,witness.exclusive_until,
                      earliest_observed+_MAX_LEASE_SECONDS)
        if prod_total <= 0 or cut.prod_gross > prod_total or expires <= now+300:
            _bad()
        fields = {
            "deployment_id":ident.vercel_deployment_id,"source_sha":ident.git_sha,
            "prod_ref":cut.prod_ref,"preview_ref":cut.preview_ref,
            "issue_sequence":route.issue_sequence,"revoke_sequence":withdrawal.sequence,
            "account_id":route.account_id,"credential_fingerprint":route.credential_fingerprint,
            "static_proof_sha256":route.proof_sha256,"writer_fence_id":route.writer_fence_id,
            "utc_day":_iso(_day(now))[:10],
            "observed_at":earliest_observed,
            "expires_at":expires,"subscriptions_sha256":subscriptions,
            "preview_receipt_sha256":cut.preview_receipt_sha256,
            "prod_gross":cut.prod_gross,"preview_gross":cut.preview_gross,
            "prod_carry":cut.prod_carry,"preview_carry":cut.preview_carry,
            "preview_total":preview_total,"external_upper":cut.external_upper,
            "prod_total":prod_total,"margin":_MARGIN,"generation":generation,
            "preview_off_verified":True,"preview_expired_verified":True,
            "preview_drained_verified":True,"subscriptions_complete_empty":True,
        }
        # Canonical evidence digest includes separate positive/negative facts
        # and their actual observation times. Native writer receives only
        # bounded candidate metadata, keeps owner-reviewed evidence private.
        evidence = {
            "fields":fields,
            "dashboard_free_sha256":witness.dashboard_free_sha256,
            "dashboard_checked_at":_iso(witness.dashboard_checked_at),
            "billing_checked_at":_iso(observation.observed_at),
            "ledger_checked_at":_iso(cut.observed_at),
            "exclusive_until":_iso(witness.exclusive_until),
            "billing_token_fingerprint":witness.billing_token_fingerprint,
            "required_carry_floor":cut.required_carry_floor,
            "same_day_prod_ceiling":cut.same_day_prod_ceiling,
            "proof_mode":"standing_dashboard_free_fenced_ledger_empty_subscriptions_v2",
        }
        fields = {**fields,"proof_sha256":sha256(_canon(evidence)).hexdigest()}
        return DailyCandidate(fields)
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError, UnicodeError):
        _bad()
