"""Offline display projection; neither admission nor permission to send.

All evidence is built by trusted server code after checking exact routing,
authorization, privacy, quota topology, and linked account-level reservations.
Do not populate it with UI values, model catalogs, or published free ceilings.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

Resource = Literal["requests_minute", "input_tokens_minute", "tokens_minute",
                   "requests_day", "tokens_day", "neurons_utc_day", "tokens_cycle"]
_REQUIRED = {
    "gemini": {"requests_minute", "input_tokens_minute", "requests_day"},
    "cloudflare": {"neurons_utc_day"},
    "groq": {"requests_minute", "tokens_minute", "requests_day", "tokens_day"},
    "axforge": {"tokens_cycle"},
}
_RESOURCES = set.union(*_REQUIRED.values())
_MAX_AGE = timedelta(minutes=5)


@dataclass(frozen=True)
class Workload:
    """One exact audience+data class+request shape with attested wire bounds."""
    profile: str
    audience: str
    data_class: str


@dataclass(frozen=True)
class BucketId:
    provider: str
    # Canonical physical quota owner/scope (never a key or display label).
    # Include shared parent buckets on *all* dependent models.
    scope: str = field(repr=False)
    resource: Resource


@dataclass(frozen=True)
class Bucket:
    identity: BucketId
    starts_at: datetime
    resets_at: datetime
    observed_at: datetime
    valid_until: datetime
    # Same-window conservative upper debit headroom, net of all actual
    # usage and unsettled/unmatched reservations. Zero is known exhaustion.
    remaining: int
    reconciled: bool = False


@dataclass(frozen=True)
class Need:
    bucket: BucketId
    # Route-specific full serialized request upper cost in this bucket's
    # own resource. Response/reasoning reserve included when applicable.
    units: int


@dataclass(frozen=True)
class Route:
    provider: str
    model: str
    workload: Workload
    needs: tuple[Need, ...]
    valid_until: datetime
    # Each assertion is verified by the trusted runtime composition.
    enabled: bool = False
    eligible_for_workload_and_actor: bool = False
    free_only: bool = False
    exact_build_wire_bounds_verified: bool = False
    quota_topology_verified_and_complete: bool = False


@dataclass(frozen=True)
class Projection:
    # A conservative feasible assignment of identical additional requests
    # against ALL current verified windows. Not a throughput guarantee, an
    # accumulated RPD forecast, a sum of vendor units, or an admission limit.
    known_additional_slots_now: int | None
    known_actor_slots_now: int | None
    included_routes: int
    unqualified_routes: int
    valid_until: datetime | None


def _utc(value):
    if type(value) is not datetime or value.tzinfo is None:
        return None
    try:
        if value.utcoffset() is not None:
            return value.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        pass
    return None


def _units(value, minimum):
    return type(value) is int and minimum <= value <= 10**12


def project_capacity(*, workload: Workload, routes: tuple[Route, ...], buckets: tuple[Bucket, ...],
                     now: datetime, personal_daily_remaining: int | None = None,
                     personal_rolling_remaining: int | None = None) -> Projection:
    """Greedily allocate workload-equivalent slots against canonical buckets.

    Consume a shared bucket once, no matter how many models list it. Dedicated
    buckets can add slots only after evidence establishes their independence
    or includes *all* parent windows. Input order is the server's stable route
    priority; the result is feasible under the snapshot, not necessarily maximal.
    """
    now = _utc(now)
    if now is None or type(workload) is not Workload:
        raise ValueError("capacity_evidence_invalid")
    if ((personal_daily_remaining is not None and not (
         type(personal_daily_remaining) is int and 0 <= personal_daily_remaining <= 15))
        or (personal_rolling_remaining is not None and not (
            type(personal_rolling_remaining) is int and 0 <= personal_rolling_remaining <= 5))):
        raise ValueError("capacity_evidence_invalid")
    snapshots = {}
    for bucket in buckets:
        if (type(bucket) is not Bucket or type(bucket.identity) is not BucketId
                or not bucket.identity.scope or bucket.identity.resource not in _RESOURCES
                or bucket.identity in snapshots):
            raise ValueError("ambiguous_budget_snapshot")
        snapshots[bucket.identity] = bucket
    left = {}
    freshness = {}
    for key, bucket in snapshots.items():
        start, observed, valid, reset = map(_utc, (bucket.starts_at, bucket.observed_at,
                                                    bucket.valid_until, bucket.resets_at))
        if (bucket.reconciled is True and _units(bucket.remaining, 0)
                and None not in (start, observed, valid, reset)
                and start <= observed <= now < min(valid, reset)
                and now - observed < _MAX_AGE):
            left[key] = bucket.remaining
            expiry = min(valid, reset)
            freshness[key] = observed + _MAX_AGE if expiry - observed > _MAX_AGE else expiry

    seen = set()
    slots = included = unqualified = 0
    expires = None
    for route in routes:
        if type(route) is not Route:
            raise ValueError("capacity_evidence_invalid")
        if route.workload != workload or route.enabled is not True:
            continue
        identity = (route.provider, route.model)
        if identity in seen:
            raise ValueError("ambiguous_route_snapshot")
        seen.add(identity)
        required = _REQUIRED.get(route.provider)
        route_valid_until = _utc(route.valid_until)
        if (not required or not route.model or route_valid_until is None or now >= route_valid_until
                or not all(proof is True for proof in (route.eligible_for_workload_and_actor, route.free_only,
                                                       route.exact_build_wire_bounds_verified,
                                                       route.quota_topology_verified_and_complete))):
            unqualified += 1
            continue
        needs = {}
        for need in route.needs:
            if (type(need) is not Need or type(need.bucket) is not BucketId
                    or need.bucket.provider != route.provider or need.bucket in needs
                    or not _units(need.units, 1)):
                raise ValueError("ambiguous_route_budget")
            if need.bucket.resource.startswith("requests_") and need.units != 1:
                raise ValueError("ambiguous_route_budget")
            needs[need.bucket] = need.units
        if not required.issubset({key.resource for key in needs}) or needs.keys() - left.keys():
            unqualified += 1
            continue
        remaining_count = min(left[key] // units for key, units in needs.items())
        for key, units in needs.items():
            left[key] -= remaining_count * units
        slots += remaining_count
        included += 1
        route_expiry = min(route_valid_until, *(freshness[key] for key in needs))
        expires = route_expiry if expires is None else min(expires, route_expiry)

    personal = (min(slots, personal_daily_remaining, personal_rolling_remaining)
                if included and personal_daily_remaining is not None and personal_rolling_remaining is not None
                else None)
    return Projection(slots if included else None, personal, included, unqualified, expires)
