from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.assistant.catalog import ServerRouteCatalog, VerifiedCapacity
from app.services.assistant.contracts import PromptEnvelope, ProviderResult, RoutePolicy, WireReply, WireRequest
from app.services.assistant.orchestrator import ProviderRoute, RoutingHooks, RoutingSkip, run_assistant
from app.services.assistant.routing_v2 import CANDIDATES, SyntheticRouteEvidence, SyntheticRoutingPlan

ACCOUNT = "a" * 32
CF, OR = "cloudflare", "openrouter"
SYSTEM, SOURCE = "Synthetic system", '{"syllabus_text":"The full synthetic text"}'


def catalog_rows(providers=(OR, CF), *, bound=12_000):
    rows, proof, evidence = [], {}, {}
    for provider in providers:
        entry = CANDIDATES[provider]
        rows.append({
            "recipient_id": f"sync.{provider}", "provider": provider, "model": entry.model, "operator": entry.operator,
            "synthetic_only": True, "verified_free": True, "privacy_verified": True, "account_verified": True,
            "max_input_tokens": 24_000, "context_tokens": 26_000, "max_output_tokens": 2_000,
            "valid_until": datetime.fromtimestamp(700, timezone.utc),
        })
        proof[f"sync.{provider}"] = VerifiedCapacity(provider, entry.model, entry.operator, 24_000, 26_000, 2_000,
                                                       600, lambda _s, _u: bound,
                                                       expected_account_id=ACCOUNT if provider == CF else None)
        evidence[f"sync.{provider}"] = SyntheticRouteEvidence(entry, f"sync.{provider}", "b" * 64, 50, 500,
                                                               True, True, True)
    return rows, proof, evidence


def select(rows, manifest, evidence, *, prepared=None):
    keys = Mock(side_effect={"OPENROUTER_API_KEY": "synthetic-do-not-send",
                            "CLOUDFLARE_ACCOUNT_ID": ACCOUNT,
                            "CLOUDFLARE_API_TOKEN": "synthetic-do-not-send"}.get)
    read = Mock(return_value=rows)
    catalog = ServerRouteCatalog(manifest=manifest, get_secret=keys, read_policies=read,
                                 clock=lambda: 100, monotone=lambda: 1,
                                 synthetic_v2_evidence=evidence, synthetic_v2_allow_fallback=True)
    prepared = prepared if prepared is not None else SimpleNamespace(
        recipient_ids=tuple(manifest), production_scope=False, synthetic_approved=True,
        source=SimpleNamespace(coverage="manifest_verified")
    )
    return catalog(actor="synthetic", prepared=prepared, system=SYSTEM, user=SOURCE, deadline=28), keys, read


def test_exact_synthetic_v2_catalog_reorders_without_discovering_candidates():
    plan, keys, _ = select(*catalog_rows((OR, "zai", "axforge", CF)))
    assert tuple(plan.routes) == (CF, OR) and plan.allow_fallback
    assert [call.args[0] for call in keys.call_args_list] == [
        "OPENROUTER_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
    ]
    assert all(r.build().prompt.user == SOURCE for r in plan.routes.values())
    with pytest.raises(TypeError):
        plan.routes["zai"] = None


@pytest.mark.parametrize("changes", [
    {"expires_at": 100}, {"free_only": False}, {"recipient_id": "unmatched"},
    {"synthetic_data_allowed": False}, {"entitlement_and_bounds_verified": False},
])
def test_unverified_account_window_privacy_entitlement_or_recipient_never_reads_secret(changes):
    rows, manifest, evidence = catalog_rows((CF,))
    evidence["sync.cloudflare"] = replace(evidence["sync.cloudflare"], **changes)
    picked, key, _ = select(rows, manifest, evidence)
    assert not picked.routes and not picked.has_oversize_only
    key.assert_not_called()


def test_only_fully_proved_oversize_gets_a_size_classification():
    plan, keys, _ = select(*catalog_rows((CF,), bound=24_001))
    assert not plan.routes and plan.has_oversize_only
    keys.assert_not_called()


@pytest.mark.parametrize("synthetic,production,coverage", [
    (False, False, "manifest_verified"), (True, True, "manifest_verified"), (True, False, "unverified"),
])
def test_no_v2_sources_outside_exact_synthetic_manifest(synthetic, production, coverage):
    picked, keys, read = select(*catalog_rows((CF,)), prepared=SimpleNamespace(
        recipient_ids=("sync.cloudflare",), synthetic_approved=synthetic, production_scope=production,
        source=SimpleNamespace(coverage=coverage)
    ))
    assert not picked.routes
    keys.assert_not_called()
    read.assert_not_called()


def dispatch(*, first="success", skip=None, durable=True, allow=True):
    events = []
    quota = {"success": None, "rate_limit": WireReply(429, {"quota": "synthetic"}),
             "status_only": WireReply(429), "upstream": WireReply(503),
             "uncertain": WireReply(429, delivery_uncertain=True), "auth": WireReply(401)}
    plan = {}
    for provider in (OR, CF):
        identity = CANDIDATES[provider]
        policy = RoutePolicy(provider, identity.model, identity.operator, True, True, True,
                             24_000, 26_000, 2_000, 2**40)
        prompt = PromptEnvelope(SYSTEM, SOURCE, 1_000, 500)

        def build(p=policy, envelope=prompt):
            events.append(("build", p.provider))
            return WireRequest(p.provider, p.model, "https://local.invalid/", {}, {}, p, envelope)

        def parse(wire, p):
            if wire.status_code == 429:
                result = ProviderResult(p.provider, p.model, error_class="rate_limit")
            elif wire.status_code == 503:
                result = ProviderResult(p.provider, p.model, error_class="provider_unavailable")
            elif wire.status_code == 401:
                result = ProviderResult(p.provider, p.model, error_class="auth")
            else:
                result = ProviderResult(p.provider, p.model, finish_reason="stop", content='{"status":"missing"}')
            return result

        plan[provider] = ProviderRoute(policy, prompt, build, parse)

    def send(request, *, timeout_seconds):
        events.append(("send", request.provider))
        return (quota[first] or WireReply(200)) if request.provider == CF else WireReply(200)

    def begin(request):
        events.append(("reserve", request.provider))
        if request.provider == CF and skip:
            raise RoutingSkip(skip)
        return request.provider

    hooks = RoutingHooks(
        revalidate=lambda p: events.append(("check", p)), begin=begin,
        abandon_before_send=lambda p: events.append(("abandon", p)),
        settle=lambda *_: pytest.fail("classified settlement required"),
        settle_classified=(lambda p, result, definite:
                           events.append(("settle", p, result.error_class, definite))) if durable else None,
        mark=(lambda p, _: events.append(("mark", p))) if durable else None,
        skip=lambda p, reason: events.append(("skip", p, reason)), cooldown=lambda p, _: events.append(("cooldown", p)),
        disable=lambda p: events.append(("disable", p)),
        validate_and_commit=lambda p, _: events.append(("publish", p)) or {"receipt": "synthetic"},
    )
    return run_assistant(SyntheticRoutingPlan(plan, allow_fallback=allow), hooks, send=send, monotonic=lambda: 0), events


def test_definitive_documented_quota_is_the_only_retry_with_two_marked_distinct_providers():
    result, events = dispatch(first="rate_limit")
    assert result.code == "completed" and result.attempted == (CF, OR)
    assert events.index(("mark", CF)) < events.index(("send", CF))
    assert events.index(("settle", CF, "rate_limit", True)) < events.index(("check", OR))
    assert events.index(("check", OR)) < events.index(("mark", OR)) < events.index(("send", OR))
    assert events[-1] == ("publish", OR)


@pytest.mark.parametrize("reason", ["status_only", "upstream", "uncertain", "auth"])
def test_ambiguous_or_nonquota_error_never_forwards(reason):
    result, events = dispatch(first=reason)
    assert result.attempted == (CF,)
    assert ("send", OR) not in events and ("reserve", OR) not in events


def test_pre_send_skip_does_not_consume_a_mark_and_allow_is_not_implicit():
    result, events = dispatch(skip="skipped_daily_limit", allow=False)
    assert result.code == "completed" and result.attempted == (OR,)
    assert ("mark", CF) not in events and ("send", CF) not in events
    result, events = dispatch(first="rate_limit", allow=False)
    assert result.code == "provider_limit" and result.attempted == (CF,)
    assert ("mark", OR) not in events


def test_without_durable_hooks_no_reservation_mark_or_send():
    result, events = dispatch(durable=False)
    assert result.code == "operation_pending" and not result.attempted
    assert events == [("check", None)]
