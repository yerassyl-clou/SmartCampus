"""Offline/read-only capacity reporting. Never grants a route or reserves a send.

All account facts are server-side, independently reconciled observations. A
key, model catalogue entry, configured ceiling or old observation is not an
account balance. This module does not query provider APIs and must not be
used in place of the authoritative PostgreSQL reservation and dispatch guard.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
from typing import Literal

from .budget import CF_FREE_CEILING, CF_SAFE_CEILING, cloudflare_neurons, total_reservation, window

AXFORGE_PUBLIC_GRANT_CEILING = 3_000_000
# Reports expose when the view stops being current. Route activation needs
# separate fresh provider/account checks, not this display-oriented maximum.
MAX_SNAPSHOT_AGE = timedelta(minutes=5)
_MAX_UNITS = 10**12
_SLUG = re.compile(r"[a-z0-9][a-z0-9._:-]{0,95}\Z", re.ASCII)

# Report only a documented model/unit design. A different model or provider
# needs an independently reviewed framing, cost model and quota-window rule.
_MODEL_LIMITS = {
    "cloudflare": ("@cf/zai-org/glm-4.7-flash", "neurons", 131_072, CF_FREE_CEILING, CF_SAFE_CEILING),
    "axforge": ("qwen3.8-27b", "input_plus_output_tokens", 262_144,
                AXFORGE_PUBLIC_GRANT_CEILING, AXFORGE_PUBLIC_GRANT_CEILING),
}
_FUNDING_PROOFS = {
    "cloudflare": frozenset({"workers_free_hard_stop", "provider_enforced_zero_spend"}),
    "axforge": frozenset({"zero_paid_and_bonus_hard_stop", "provider_enforced_zero_spend"}),
}
_Scenario = Literal["12k", "23k"]
_Audience = Literal["preview_synthetic", "production_canary", "production_ordinary"]


class CapacityEvidenceError(ValueError):
    """A stable reason, never a credential, account label or document detail."""


@dataclass(frozen=True)
class ProviderPool:
    provider: str
    # Canonical stable provider-account quota scope, not a key/model/alias.
    # An account shared across environments still represents one pool.
    # Keep it server-only and emit no credentials or account IDs in reports.
    account_scope: str = field(repr=False)


@dataclass(frozen=True)
class QuotaWindow:
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class Charge:
    """One uniquely reconciled exposure within the exact account window.

    For a settled charge, units is final booked usage; for a reserved or
    uncertain attempt, it is the original hold. metered_units is the part
    independently matched to this charge in the provider's snapshot, not
    an estimate. Known provider overrun on a held attempt remains charged.
    """

    pool: ProviderPool
    period: QuotaWindow
    receipt: str = field(repr=False)
    state: Literal["settled", "held"]
    units: int
    metered_units: int


@dataclass(frozen=True)
class AccountSnapshot:
    """Reconciled provider/account snapshot for this particular free window.

    external_metered_units excludes the provider-metered portions of charges.
    All provider metered use in this account/period must be assigned to
    exactly one of those two partitions. Include previously known distinct
    unmetered external exposures as holds; if incomplete, do not attest.
    A stricter reported remaining balance excludes unmatched local holds.
    remaining_requests is optional and, if present, already net of known
    operations/holds for this pool/window. Minute or concurrency limits must
    not be passed as a remaining quota for the entire provider window.
    """

    pool: ProviderPool
    period: QuotaWindow
    observed_at: datetime
    valid_until: datetime
    funding_proof: str | None = None
    complete: bool = False
    grant_units: int | None = None
    provider_metered_units: int | None = None
    external_metered_units: int | None = None
    ledger: tuple[Charge, ...] = ()
    account_policy_cap_units: int | None = None
    stricter_provider_remaining_units: int | None = None
    remaining_requests: int | None = None


@dataclass(frozen=True)
class AccountHeadroom:
    pool: ProviderPool
    period: QuotaWindow
    unit: str
    effective_cap_units: int
    observed_at: datetime
    expires_at: datetime
    external_metered_units: int
    metered_units: int
    unmetered_settled_units: int
    uncovered_holds_units: int
    remaining_units: int
    remaining_requests: int | None


@dataclass(frozen=True)
class Workload:
    """One estimated *full serialized request*, including framing and schema.

    The estimate and completion reserve are not the provider's actual usage.
    The ready-until assertion must come from exact-build 12K AND 23K hosted
    receipts for this account/model, with no secret or student content.
    """

    pool: ProviderPool
    model: str
    scenario: _Scenario
    input_upper_bound: int
    completion_cap: int
    wire_bound_verified: bool = False
    model_input_limit: int | None = None
    hosted_qa_ready_until: datetime | None = None
    audience: _Audience = "preview_synthetic"


@dataclass(frozen=True)
class PoolCapacityRow:
    pool: ProviderPool
    period: QuotaWindow | None
    unit: str
    units_per_reserved_request: int
    advertised_budget_slots: int  # Hypothetical published allowance, zero usage.
    verified_remaining_units: int | None
    verified_budget_slots: int | None  # None is unknown/unqualified, not exhaustion.
    reason: str
    valid_until: datetime | None


@dataclass(frozen=True)
class CapacityReport:
    scenario: _Scenario
    audience: _Audience
    rows: tuple[PoolCapacityRow, ...]
    total_verified_budget_slots: int
    unknown_pool_count: int
    valid_until: datetime | None
    # Sum is additional scenario-equivalent reservations at this snapshot.
    # It is not a daily/monthly total across unlike windows or a latency SLA.


def _utc(value) -> datetime:
    if type(value) is not datetime or value.tzinfo is None:
        raise CapacityEvidenceError("time_unverified")
    try:
        if value.utcoffset() is None:
            raise CapacityEvidenceError("time_unverified")
        return value.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        raise CapacityEvidenceError("time_unverified") from None


def _uint(value, reason="meter_unverified") -> int:
    if type(value) is not int or not 0 <= value <= _MAX_UNITS:
        raise CapacityEvidenceError(reason)
    return value


def _pin(pool: ProviderPool) -> tuple[str, str, int, int, int]:
    if (type(pool) is not ProviderPool or type(pool.provider) is not str
            or type(pool.account_scope) is not str or not _SLUG.fullmatch(pool.account_scope)):
        raise CapacityEvidenceError("account_scope_unverified")
    pin = _MODEL_LIMITS.get(pool.provider)
    if pin is None:
        raise CapacityEvidenceError("provider_unverified")
    return pin


def _period(period: QuotaWindow) -> QuotaWindow:
    if type(period) is not QuotaWindow:
        raise CapacityEvidenceError("quota_window_unverified")
    start, end = _utc(period.starts_at), _utc(period.ends_at)
    if start >= end:
        raise CapacityEvidenceError("quota_window_unverified")
    return QuotaWindow(start, end)


def _charges(snapshot, period) -> tuple[int, int, int]:
    seen = set()
    metered = additional_settled = additional_held = 0
    if type(snapshot.ledger) is not tuple:
        raise CapacityEvidenceError("meter_unverified")
    for row in snapshot.ledger:
        if type(row) is not Charge or row.pool != snapshot.pool or _period(row.period) != period:
            raise CapacityEvidenceError("exposure_scope_mismatch")
        if type(row.receipt) is not str or not _SLUG.fullmatch(row.receipt):
            raise CapacityEvidenceError("exposure_receipt_unverified")
        if row.receipt in seen:
            raise CapacityEvidenceError("duplicate_exposure")
        seen.add(row.receipt)
        units, already_metered = _uint(row.units), _uint(row.metered_units)
        metered += already_metered
        if row.state == "settled" and units >= already_metered:
            additional_settled += units - already_metered
        elif row.state == "held" and units > 0:
            additional_held += max(0, units - already_metered)
        else:
            raise CapacityEvidenceError("exposure_meter_conflict")
    return _uint(metered), _uint(additional_settled), _uint(additional_held)


def account_headroom(snapshot: AccountSnapshot, *, now: datetime) -> AccountHeadroom:
    """Return the independently verified, conservatively remaining account quota.

    Fail closed on missing scope, funding guarantee, partition or quota
    timestamps. Never synthesize a new AxForge grant at month boundaries.
    """
    if type(snapshot) is not AccountSnapshot:
        raise CapacityEvidenceError("account_scope_unverified")
    _, unit, _, public_ceiling, safe_ceiling = _pin(snapshot.pool)
    current = _utc(now)
    period = _period(snapshot.period)
    if not period.starts_at <= current < period.ends_at:
        raise CapacityEvidenceError("quota_window_expired")
    if snapshot.pool.provider == "cloudflare":
        if window(provider="cloudflare", when=current) != (period.starts_at, period.ends_at):
            raise CapacityEvidenceError("quota_window_unverified")
    elif period.ends_at - period.starts_at != timedelta(days=30):
        raise CapacityEvidenceError("quota_window_unverified")

    observed, review_expiry = _utc(snapshot.observed_at), _utc(snapshot.valid_until)
    if not period.starts_at <= observed <= current or not observed < review_expiry:
        raise CapacityEvidenceError("snapshot_timing_unverified")
    expiry = min(review_expiry, period.ends_at)
    if expiry - observed > MAX_SNAPSHOT_AGE:
        expiry = observed + MAX_SNAPSHOT_AGE
    if current >= expiry:
        raise CapacityEvidenceError("snapshot_expired")
    if (type(snapshot.funding_proof) is not str
            or snapshot.funding_proof not in _FUNDING_PROOFS[snapshot.pool.provider]):
        raise CapacityEvidenceError("free_only_unverified")
    if snapshot.complete is not True:
        raise CapacityEvidenceError("meter_unverified")

    grant = _uint(snapshot.grant_units, "allowance_unverified")
    if grant > public_ceiling:
        raise CapacityEvidenceError("allowance_unverified")
    cap = min(grant, safe_ceiling)
    if snapshot.account_policy_cap_units is not None:
        cap = min(cap, _uint(snapshot.account_policy_cap_units, "allowance_unverified"))
    metered = _uint(snapshot.provider_metered_units)
    external = _uint(snapshot.external_metered_units)
    local_meter, pending_settlement, pending_holds = _charges(snapshot, period)
    if metered != external + local_meter:
        raise CapacityEvidenceError("meter_partition_conflict")

    additional = pending_settlement + pending_holds
    left = max(0, cap - metered - additional)
    if snapshot.stricter_provider_remaining_units is not None:
        stricter = _uint(snapshot.stricter_provider_remaining_units, "allowance_unverified")
        if stricter > max(0, grant - metered):
            raise CapacityEvidenceError("allowance_meter_conflict")
        left = min(left, max(0, stricter - additional))
    count_cap = snapshot.remaining_requests
    if count_cap is not None:
        count_cap = _uint(count_cap, "allowance_unverified")
    return AccountHeadroom(
        snapshot.pool, period, unit, cap, observed, expiry, external, metered, pending_settlement,
        pending_holds, left, count_cap,
    )


def _wire_budget(demand, scenario) -> tuple[str, int, int]:
    if type(demand) is not Workload or demand.scenario != scenario:
        raise CapacityEvidenceError("scenario_mismatch")
    model, unit, context, public_ceiling, _ = _pin(demand.pool)
    if demand.model != model:
        raise CapacityEvidenceError("model_unverified")
    inp = _uint(demand.input_upper_bound, "bound_unverified")
    out = _uint(demand.completion_cap, "bound_unverified")
    try:
        total = total_reservation(inp, out)
    except ValueError:
        raise CapacityEvidenceError("bound_unverified") from None
    if total > context:
        raise CapacityEvidenceError("context_exceeded")
    if demand.model_input_limit is not None:
        limit = _uint(demand.model_input_limit, "bound_unverified")
        if limit > context or inp > limit:
            raise CapacityEvidenceError("context_exceeded")
    reserve = cloudflare_neurons(inp, out) if demand.pool.provider == "cloudflare" else total
    return unit, reserve, public_ceiling


def _route_valid_until(demand, current) -> datetime:
    if demand.wire_bound_verified is not True or demand.model_input_limit is None:
        raise CapacityEvidenceError("bound_unverified")
    if demand.hosted_qa_ready_until is None:
        raise CapacityEvidenceError("hosted_qa_unverified")
    expiry = _utc(demand.hosted_qa_ready_until)
    if expiry <= current:
        raise CapacityEvidenceError("hosted_qa_expired")
    return expiry


def report_capacity(
    scenario: _Scenario, *, snapshots: tuple[AccountSnapshot, ...], workloads: tuple[Workload, ...],
    now: datetime, audience: _Audience = "preview_synthetic",
) -> CapacityReport:
    """One report for one workload scenario, not an addition of 12K and 23K.

    Distinct keys/model aliases on the same physical quota scope never add
    capacity. Duplicate account snapshots are rejected; duplicate claims
    for a pinned model are bounded by their most conservative reservation.
    Unknown/expired pools are excluded, contributing zero to the known
    aggregate while their rows still say unknown, rather than exhausted.
    """
    if scenario not in ("12k", "23k"):
        raise CapacityEvidenceError("scenario_mismatch")
    if audience not in ("preview_synthetic", "production_canary", "production_ordinary"):
        raise CapacityEvidenceError("audience_mismatch")
    current = _utc(now)
    evidence = {}
    for snapshot in snapshots:
        if type(snapshot) is not AccountSnapshot:
            raise CapacityEvidenceError("account_scope_unverified")
        _pin(snapshot.pool)
        if snapshot.pool in evidence:
            raise CapacityEvidenceError("duplicate_pool_snapshot")
        evidence[snapshot.pool] = snapshot

    groups = {}
    for demand in workloads:
        units, required, public_ceiling = _wire_budget(demand, scenario)
        if demand.audience != audience:
            raise CapacityEvidenceError("audience_mismatch")
        if demand.pool not in groups:
            groups[demand.pool] = [units, required, public_ceiling, []]
        group = groups[demand.pool]
        group[1] = max(group[1], required)
        group[3].append(demand)

    rows = []
    for pool, (unit, reserve, public_ceiling, aliases) in groups.items():
        period = left = slots = until = None
        reason = "verified"
        try:
            snap = evidence.get(pool)
            if snap is None:
                raise CapacityEvidenceError("account_snapshot_missing")
            headroom = account_headroom(snap, now=current)
            period, left = headroom.period, headroom.remaining_units
            route_until = min(_route_valid_until(alias, current) for alias in aliases)
            slots = left // reserve
            if headroom.remaining_requests is not None:
                slots = min(slots, headroom.remaining_requests)
            until = min(headroom.expires_at, route_until)
            if slots == 0:
                reason = "insufficient_verified_budget"
        except CapacityEvidenceError as exc:
            reason = str(exc)
        rows.append(PoolCapacityRow(pool, period, unit, reserve, public_ceiling // reserve, left, slots, reason, until))

    expiry = min((row.valid_until for row in rows if row.valid_until is not None), default=None)
    return CapacityReport(
        scenario, audience, tuple(rows), sum(row.verified_budget_slots or 0 for row in rows),
        sum(row.verified_budget_slots is None for row in rows), expiry,
    )
