"""No I/O: these numbers describe reporting math, not live provider capacity."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.services.assistant.capacity_reporting import (
    AccountSnapshot, CapacityEvidenceError, Charge, ProviderPool, QuotaWindow, Workload,
    account_headroom, report_capacity,
)

UTC = timezone.utc
NOW = datetime(2026, 12, 22, 15, 10, tzinfo=UTC)
CF_DAY = QuotaWindow(datetime(2026, 12, 22, tzinfo=UTC), datetime(2026, 12, 23, tzinfo=UTC))
AX_GRANT = QuotaWindow(datetime(2026, 12, 9, 10, 32, tzinfo=UTC), datetime(2027, 1, 8, 10, 32, tzinfo=UTC))
CF = ProviderPool("cloudflare", "cf-scenario-account")
AX = ProviderPool("axforge", "ax-scenario-account")
CF_MODEL = "@cf/zai-org/glm-4.7-flash"
AX_MODEL = "qwen3.8-27b"
UNTIL = NOW + timedelta(minutes=2)


def cf_snapshot():
    # External: 50; settled total 120 with 100 matched; one in-flight hold
    # of 200 with 80 matched; a known overrun of 20 on a 90-unit hold.
    items = (
        Charge(CF, CF_DAY, "settled-1", "settled", 120, 100),
        Charge(CF, CF_DAY, "held-1", "held", 200, 80),
        Charge(CF, CF_DAY, "overrun-1", "held", 90, 110),
    )
    return AccountSnapshot(
        CF, CF_DAY, NOW - timedelta(seconds=30), UNTIL, "workers_free_hard_stop",
        True, 10_000, 340, 50, items,
    )


def ax_snapshot(*, funding="zero_paid_and_bonus_hard_stop"):
    return AccountSnapshot(
        AX, AX_GRANT, NOW - timedelta(seconds=30), UNTIL, funding,
        True, 3_000_000, 300_000, 300_000,
    )


def workload(pool, scenario="12k", *, ready=True):
    return Workload(
        pool, CF_MODEL if pool.provider == "cloudflare" else AX_MODEL, scenario,
        12_000 if scenario == "12k" else 23_000, 2_000,
        True, 80_000, NOW + timedelta(hours=1) if ready else None,
    )


def test_partial_and_overrun_holds_metered_once():
    got = account_headroom(cf_snapshot(), now=NOW)
    assert got.period == CF_DAY and got.expires_at == UNTIL
    assert got.unit == "neurons" and got.effective_cap_units == 9_000
    assert (got.external_metered_units, got.metered_units) == (50, 340)
    assert got.unmetered_settled_units == 20 and got.uncovered_holds_units == 120
    assert got.remaining_units == 9_000 - (50 + 120 + 200 + 110)
    assert "cf-scenario-account" not in repr(got)


def test_provider_and_application_caps_do_not_create_new_capacity():
    limited = replace(
        cf_snapshot(), stricter_provider_remaining_units=1_040, account_policy_cap_units=2_000,
    )
    result = account_headroom(limited, now=NOW)
    assert result.remaining_units == 900
    exhausted = account_headroom(replace(limited, account_policy_cap_units=450), now=NOW)
    assert exhausted.remaining_units == 0
    # Note this upper bound is net of the reported meter (before pending).
    assert account_headroom(
        replace(limited, stricter_provider_remaining_units=100), now=NOW,
    ).remaining_units == 0


@pytest.mark.parametrize("bad,reason", [
    ({"funding_proof": None}, "free_only_unverified"),
    ({"funding_proof": "workers_paid_with_prepaid_balance"}, "free_only_unverified"),
    ({"funding_proof": "zero_paid_and_bonus_hard_stop"}, "free_only_unverified"),
    ({"complete": False}, "meter_unverified"),
    ({"complete": 1}, "meter_unverified"),
    ({"grant_units": None}, "allowance_unverified"),
    ({"grant_units": True}, "allowance_unverified"),
    ({"grant_units": 10_001}, "allowance_unverified"),
    ({"external_metered_units": None}, "meter_unverified"),
    ({"external_metered_units": 51}, "meter_partition_conflict"),
    ({"provider_metered_units": 339}, "meter_partition_conflict"),
    ({"provider_metered_units": -1}, "meter_unverified"),
    ({"remaining_requests": True}, "allowance_unverified"),
    ({"stricter_provider_remaining_units": 9_661}, "allowance_meter_conflict"),
    ({"observed_at": NOW + timedelta(seconds=1)}, "snapshot_timing_unverified"),
    ({"observed_at": NOW - timedelta(minutes=6)}, "snapshot_expired"),
    ({"valid_until": NOW}, "snapshot_expired"),
])
def test_incomplete_or_inconsistent_evidence_cannot_authorize_a_number(bad, reason):
    with pytest.raises(CapacityEvidenceError, match=f"^{reason}$"):
        account_headroom(replace(cf_snapshot(), **bad), now=NOW)


def test_exact_account_and_exact_window_per_charge():
    snapshot = cf_snapshot()
    blank = snapshot.ledger[0]
    cases = [
        replace(blank, pool=replace(CF, account_scope="another-project")),
        replace(blank, pool=AX),
        replace(blank, period=AX_GRANT),
    ]
    for outside in cases:
        with pytest.raises(CapacityEvidenceError, match="exposure_scope_mismatch"):
            account_headroom(replace(snapshot, ledger=(outside,)), now=NOW)
    duplicate = replace(blank, state="held")
    with pytest.raises(CapacityEvidenceError, match="duplicate_exposure"):
        account_headroom(replace(snapshot, ledger=(blank, duplicate)), now=NOW)
    impossible = replace(blank, units=50, metered_units=100)
    with pytest.raises(CapacityEvidenceError, match="exposure_meter_conflict"):
        account_headroom(replace(snapshot, ledger=(impossible,)), now=NOW)


def test_cloudflare_reset_is_utc_not_student_midnight_and_reuses_no_ledger():
    tz = ZoneInfo("Asia/Almaty")
    local = QuotaWindow(
        NOW.astimezone(tz).replace(hour=0, minute=0),
        NOW.astimezone(tz).replace(hour=0, minute=0) + timedelta(days=1),
    )
    with pytest.raises(CapacityEvidenceError, match="quota_window_unverified"):
        account_headroom(replace(cf_snapshot(), period=local), now=NOW)
    # Local midnight does not refresh the selected provider UTC allowance.
    local_midnight = datetime(2026, 12, 23, 0, 0, tzinfo=tz)
    got = account_headroom(
        replace(cf_snapshot(), observed_at=local_midnight, valid_until=CF_DAY.ends_at),
        now=local_midnight,
    )
    assert got.period == CF_DAY and got.remaining_units == 8_520
    with pytest.raises(CapacityEvidenceError, match="quota_window_expired"):
        account_headroom(cf_snapshot(), now=CF_DAY.ends_at)


def test_axforge_uses_stated_30d_cycle_on_its_exact_epoch_only():
    got = account_headroom(ax_snapshot(), now=NOW)
    assert got.period == AX_GRANT and got.unit == "input_plus_output_tokens"
    assert got.remaining_units == 2_700_000
    # A calendar-month reset is not inferred from the advertised quota.
    generic_month = QuotaWindow(datetime(2026, 12, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC))
    with pytest.raises(CapacityEvidenceError, match="quota_window_unverified"):
        account_headroom(replace(ax_snapshot(), period=generic_month), now=NOW)
    with pytest.raises(CapacityEvidenceError, match="quota_window_expired"):
        account_headroom(ax_snapshot(), now=AX_GRANT.ends_at)
    with pytest.raises(CapacityEvidenceError, match="free_only_unverified"):
        account_headroom(ax_snapshot(funding=None), now=NOW)


@pytest.mark.parametrize("scenario, cf_units, ax_units, cf_advertised, ax_advertised", [
    ("12k", 139, 14_000, 71, 214),
    ("23k", 200, 25_000, 50, 120),
])
def test_independent_pool_sum_scoped_to_one_scenario(scenario, cf_units, ax_units, cf_advertised, ax_advertised):
    out = report_capacity(
        scenario, snapshots=(cf_snapshot(), ax_snapshot()),
        workloads=(workload(CF, scenario), workload(AX, scenario)), now=NOW,
    )
    cf, ax = out.rows
    assert (cf.units_per_reserved_request, ax.units_per_reserved_request) == (cf_units, ax_units)
    assert (cf.advertised_budget_slots, ax.advertised_budget_slots) == (cf_advertised, ax_advertised)
    assert (cf.period, ax.period) == (CF_DAY, AX_GRANT)
    assert out.total_verified_budget_slots == 8_520 // cf_units + 2_700_000 // ax_units
    assert out.unknown_pool_count == 0 and out.valid_until == UNTIL


def test_duplicate_routes_never_double_count_same_provider_account():
    cf = workload(CF)
    noisy_bound = replace(cf, input_upper_bound=13_000)
    inputs = (cf, cf, noisy_bound, cf)
    out = report_capacity("12k", snapshots=(cf_snapshot(),), workloads=inputs, now=NOW)
    assert len(out.rows) == 1 and out.rows[0].units_per_reserved_request == 145
    assert out.total_verified_budget_slots == 8_520 // 145
    with pytest.raises(CapacityEvidenceError, match="duplicate_pool_snapshot"):
        report_capacity("12k", snapshots=(cf_snapshot(), cf_snapshot()), workloads=inputs, now=NOW)


def test_absent_gate_or_meter_not_reported_as_exhaustion_or_available():
    out = report_capacity(
        "12k", snapshots=(cf_snapshot(), ax_snapshot(funding=None)),
        workloads=(workload(CF, ready=False), workload(AX)), now=NOW,
    )
    cf, ax = out.rows
    assert cf.verified_remaining_units == 8_520 and cf.verified_budget_slots is None
    assert ax.verified_remaining_units is None and ax.verified_budget_slots is None
    assert cf.reason == "hosted_qa_unverified" and ax.reason == "free_only_unverified"
    assert out.total_verified_budget_slots == 0 and out.unknown_pool_count == 2 and out.valid_until is None
    missed = report_capacity("12k", snapshots=(cf_snapshot(),), workloads=(workload(AX),), now=NOW)
    assert missed.rows[0].reason == "account_snapshot_missing" and missed.unknown_pool_count == 1


def test_optional_remaining_request_count_limits_pool_and_preserves_known_zero():
    for count in (4, 0):
        snap = replace(cf_snapshot(), remaining_requests=count)
        got = report_capacity("12k", snapshots=(snap,), workloads=(workload(CF),), now=NOW)
        assert got.rows[0].verified_budget_slots == count and not got.unknown_pool_count
        assert got.total_verified_budget_slots == count
        assert (got.rows[0].reason == "verified") == (count > 0)


def test_no_mixing_size_classes_unknown_routes_or_oversize_workloads():
    tests = (
        (workload(CF, "23k"), "scenario_mismatch"),
        (replace(workload(CF), input_upper_bound=90_000), "context_exceeded"),
        (replace(workload(CF), completion_cap=2001), "bound_unverified"),
        (replace(workload(CF), model="mutable-alias"), "model_unverified"),
        (replace(workload(CF), pool=ProviderPool("zai", "not-approved")), "provider_unverified"),
    )
    for demand, why in tests:
        with pytest.raises(CapacityEvidenceError, match=why):
            report_capacity("12k", snapshots=(cf_snapshot(),), workloads=(demand,), now=NOW)


def test_expired_live_qa_and_unbound_input_dont_appear_current():
    for demand, why in (
        (replace(workload(CF), hosted_qa_ready_until=NOW), "hosted_qa_expired"),
        (replace(workload(CF), model_input_limit=None), "bound_unverified"),
        (replace(workload(CF), wire_bound_verified=1), "bound_unverified"),
    ):
        out = report_capacity("12k", snapshots=(cf_snapshot(),), workloads=(demand,), now=NOW)
        assert out.rows[0].reason == why and out.rows[0].verified_budget_slots is None


def test_synthetic_preview_is_not_eligible_for_a_production_capacity_report():
    preview = workload(CF)
    production = replace(preview, audience="production_canary")
    with pytest.raises(CapacityEvidenceError, match="audience_mismatch"):
        report_capacity("12k", snapshots=(cf_snapshot(),), workloads=(preview,), now=NOW, audience="production_canary")
    got = report_capacity("12k", snapshots=(cf_snapshot(),), workloads=(production,), now=NOW, audience="production_canary")
    assert got.audience == "production_canary" and got.total_verified_budget_slots == 8_520 // 139
