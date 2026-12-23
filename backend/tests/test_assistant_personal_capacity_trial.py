from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.services.assistant.personal_capacity_trial import Bucket, BucketId, Need, Route, Workload, project_capacity

NOW = datetime(2026, 12, 23, 6, tzinfo=timezone.utc)
BEFORE = NOW - timedelta(seconds=10)
AFTER = NOW + timedelta(seconds=10)
SHAPE = Workload("23k", "production_students_opt_in", "allowed_public_data")
OTHER = replace(SHAPE, data_class="student_confidential")
CF = BucketId("cloudflare", "canonical", "neurons_utc_day")
COMMON = BucketId("gemini", "project", "requests_day")
GROQ = {k: BucketId("groq", "organization", k)
        for k in ("requests_minute", "tokens_minute", "requests_day", "tokens_day")}


def bucket(key, remaining):
    return Bucket(key, BEFORE, AFTER, BEFORE, AFTER, remaining, reconciled=True)


def route(provider, model, *needs):
    return Route(provider, model, SHAPE, tuple(Need(*need) for need in needs), AFTER,
                 True, True, True, True, True)


def view(routes, buckets, **kwargs):
    return project_capacity(workload=SHAPE, routes=tuple(routes), buckets=tuple(buckets), now=NOW, **kwargs)


def gemini(label, *, shared=True):
    r, t, d = (BucketId("gemini", label, k) for k in (
        "requests_minute", "input_tokens_minute", "requests_day"))
    needs = [(r, 1), (t, 18000), (d, 1)] + ([(COMMON, 1)] if shared else [])
    return route("gemini", label, *needs), [bucket(r, 5), bucket(t, 36000), bucket(d, 15)]


def test_equivalent_slots_only_no_double_counted_shared_quota():
    a, ab = gemini("lite")
    b, bb = gemini("helium")
    cf = route("cloudflare", "glm", (CF, 100))
    actual = view([a, b, cf], [*ab, *bb, bucket(CF, 370), bucket(COMMON, 3)],
                  personal_daily_remaining=2, personal_rolling_remaining=4)
    assert actual.known_additional_slots_now == 3 + 3
    assert actual.known_actor_slots_now == 2
    assert actual.valid_until == AFTER


def test_verified_independence_can_add_requests():
    a, ab = gemini("lite", shared=False)
    b, bb = gemini("helium", shared=False)
    assert view([a, b], [*ab, *bb]).known_additional_slots_now == 4


@pytest.mark.parametrize("option", ("eligible_for_workload_and_actor", "free_only",
                                    "exact_build_wire_bounds_verified", "quota_topology_verified_and_complete"))
def test_nonqualified_is_unknown_not_zero(option):
    a, ab = gemini("lite", shared=False)
    actual = view([replace(a, **{option: False})], ab)
    assert actual.known_additional_slots_now is None and actual.unqualified_routes == 1


def test_disabled_or_other_data_class_never_contribute():
    a = route("cloudflare", "glm", (CF, 100))
    actual = view([replace(a, enabled=False), replace(a, workload=OTHER)], [bucket(CF, 9000)])
    assert actual.included_routes == 0 and actual.known_additional_slots_now is None


def test_openrouter_and_zai_untested_policies_are_unknown_no_synthetic_inference():
    actual = view([route("openrouter", "unverified"), route("zai", "unverified")], [])
    assert actual.included_routes == 0 and actual.unqualified_routes == 2


@pytest.mark.parametrize("field,value", (("resets_at", NOW), ("valid_until", NOW),
                                       ("observed_at", AFTER), ("reconciled", False), ("remaining", True)))
def test_incomplete_snapshot_excluded(field, value):
    a = route("cloudflare", "glm", (CF, 100))
    assert view([a], [replace(bucket(CF, 9000), **{field: value})]).known_additional_slots_now is None


def test_known_exhausted_is_zero():
    a = route("cloudflare", "glm", (CF, 100))
    assert view([a], [bucket(CF, 0)]).known_additional_slots_now == 0


def test_groq_respects_rpm_tpm_rpd_and_tpd_not_an_observed_99_rpd_budget():
    a = route("groq", "oss", *((k, 1 if k.resource.startswith("requests") else 1500) for k in GROQ.values()))
    evidence = [bucket(key, value) for key, value in zip(GROQ.values(), [4, 2999, 90, 165000])]
    assert view([a], evidence).known_additional_slots_now == 1
    assert view([a], evidence[:-1]).known_additional_slots_now is None


def test_shared_cloudflare_multi_model_quota_is_single():
    a, b = [route("cloudflare", name, (CF, 100)) for name in ("model", "other")]
    assert view([a, b], [bucket(CF, 500)]).known_additional_slots_now == 5


def test_bad_duplicates_fail_closed():
    a = route("cloudflare", "glm", (CF, 100))
    with pytest.raises(ValueError, match="ambiguous_budget"):
        view([a], [bucket(CF, 500), bucket(CF, 600)])
    with pytest.raises(ValueError, match="ambiguous_route"):
        view([a, a], [bucket(CF, 500)])
    with pytest.raises(ValueError, match="ambiguous_route_budget"):
        view([replace(a, needs=a.needs * 2)], [bucket(CF, 500)])


def test_workload_never_gets_a_shared_claim_with_missing_or_cross_provider_pool():
    a, ab = gemini("lite")
    assert view([a], ab).known_additional_slots_now is None
    with pytest.raises(ValueError, match="ambiguous_route_budget"):
        view([replace(a, needs=(Need(CF, 1), *a.needs))], ab)


def test_capacity_expired_during_los_angeles_dst_folding():
    from zoneinfo import ZoneInfo
    la = ZoneInfo("America/Los_Angeles")
    start = datetime(2026, 11, 1, 1, 15, tzinfo=la, fold=0)
    observed = start.replace(minute=19)
    valid = start.replace(minute=24)
    now = start.replace(minute=20, fold=1)
    a = replace(route("cloudflare", "glm", (CF, 100)), valid_until=valid)
    receipt = Bucket(CF, start, valid, observed, valid, 9000, reconciled=True)
    assert project_capacity(workload=SHAPE, routes=(a,), buckets=(receipt,), now=now).known_additional_slots_now is None
    with_fresh_route = replace(a, valid_until=start.replace(minute=24, fold=1))
    assert project_capacity(workload=SHAPE, routes=(with_fresh_route,), buckets=(receipt,),
                            now=now).known_additional_slots_now is None


def test_max_datetime_snapshot_does_not_overflow():
    valid = datetime.max.replace(tzinfo=timezone.utc)
    observed = valid - timedelta(minutes=4)
    now = valid - timedelta(minutes=3)
    a = replace(route("cloudflare", "glm", (CF, 100)), valid_until=valid)
    receipt = Bucket(CF, observed - timedelta(seconds=10), valid, observed, valid, 100, reconciled=True)
    got = project_capacity(workload=SHAPE, routes=(a,), buckets=(receipt,), now=now)
    assert got.known_additional_slots_now == 1 and got.valid_until == valid
