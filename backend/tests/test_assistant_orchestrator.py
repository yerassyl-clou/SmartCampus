from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.services.assistant.contracts import (
    PromptEnvelope, ProviderResult, ROUTES, RoutePolicy, WireReply, WireRequest,
)
from app.services.assistant.orchestrator import (
    PROVIDER_ORDER, ProviderRoute, RoutingHooks, RoutingInvalidOutput,
    RoutingSkip, RoutingStop, run_assistant,
)


def harness(actions=None, *, set_hooks=None, conditions=None):
    actions = actions or {}
    conditions = conditions or {}
    logs = []
    clock = SimpleNamespace(now=0)
    routes = {}
    for provider in reversed(PROVIDER_ORDER):
        model = sorted(ROUTES[provider])[0]
        policy = RoutePolicy(provider, model, "approved", True, True, True,
                             24000, 26000, 2000, 2**40)
        prompt = PromptEnvelope("Synthetic system", '{"syllabus_text":"Full text"}', 1000, 500)

        def build(p=policy, envelope=prompt):
            logs.append(("build", p.provider))
            if p.provider in conditions:
                raise conditions[p.provider]
            return WireRequest(p.provider, p.model, "https://local.invalid/", {}, {}, p, envelope)

        def parse(reply, p):
            logs.append(("parse", p.provider))
            action = actions.get(p.provider, {})
            if "parse_error" in action:
                raise ValueError("sensitive parser detail")
            error = action.get("error")
            return ProviderResult(
                p.provider, p.model, finish_reason=action.get("finish", None if error else "stop"),
                content=action.get("content", None if error else '{"status":"missing"}'),
                error_class=error, usage_known=action.get("charged", False),
                delivery_uncertain=action.get("uncertain", False),
                retry_after_seconds=action.get("retry"),
            )

        routes[provider] = ProviderRoute(policy, prompt, build, parse)

    def send(w, *, timeout_seconds):
        logs.append(("send", w.provider, timeout_seconds))
        action = actions.get(w.provider, {})
        if action.get("send_error"):
            raise TimeoutError("sensitive timeout detail")
        clock.now += action.get("takes", 0)
        return WireReply(action.get("status", 200), action.get("body"),
                         error_class=action.get("wire_error"),
                         delivery_uncertain=action.get("wire_uncertain", False))

    def begin(w):
        logs.append(("begin", w.provider))
        return w.provider

    def settle(attempt, result):
        logs.append(("settle", attempt, result.error_class, result.delivery_uncertain))

    hooks = RoutingHooks(
        lambda p: logs.append(("check", p)), begin,
        lambda a: logs.append(("abandon", a)), settle,
        lambda p, c: logs.append(("skip", p, c)),
        lambda p, s: logs.append(("cooldown", p, s)),
        lambda p: logs.append(("disable", p)),
        lambda a, r: logs.append(("commit", a)) or {"receipt": "SYNTHETIC"},
    )
    if set_hooks:
        hooks = set_hooks(hooks, clock, logs)
    return SimpleNamespace(
        logs=logs, clock=clock, hooks=hooks, sender=send, routes=routes,
        run=lambda **kw: run_assistant(routes, hooks, send=send,
                                       monotonic=lambda: clock.now, **kw),
    )


def test_strict_order_and_settlement_before_fallback_and_publish():
    trial = harness({
        "openrouter": {"status": 429, "error": "rate_limit", "retry": 19},
        "gemini": {"status": 401, "error": "auth"},
        "cloudflare": {"status": None, "error": "provider_unavailable", "wire_error": "connect_failed"},
    })
    result = trial.run()
    assert result.code == "completed" and result.value == {"receipt": "SYNTHETIC"}
    assert result.attempted == PROVIDER_ORDER
    assert trial.logs == [
        ("check", None),
        ("check", "openrouter"), ("build", "openrouter"), ("begin", "openrouter"),
        ("send", "openrouter", 24.0), ("parse", "openrouter"),
        ("settle", "openrouter", "rate_limit", False), ("cooldown", "openrouter", 19),
        ("check", "gemini"), ("build", "gemini"), ("begin", "gemini"), ("send", "gemini", 24.0),
        ("parse", "gemini"), ("settle", "gemini", "auth", False), ("disable", "gemini"),
        ("check", "cloudflare"), ("build", "cloudflare"), ("begin", "cloudflare"),
        ("send", "cloudflare", 24.0), ("parse", "cloudflare"),
        ("settle", "cloudflare", "provider_unavailable", False), ("cooldown", "cloudflare", None),
        ("check", "groq"), ("build", "groq"), ("begin", "groq"), ("send", "groq", 24.0),
        ("parse", "groq"), ("check", "groq"), ("commit", "groq"),
    ]


@pytest.mark.parametrize("actions,expected", [
    ({"send_error": True}, "uncertain"), ({"parse_error": True}, "uncertain"),
    ({"wire_uncertain": True}, "uncertain"),
    ({"status": 403, "error": "provider_blocked"}, "provider_blocked"),
    ({"status": 429, "error": "rate_limit", "body": {"promptFeedback": {"blockReason": "SAFETY"}}},
     "rate_limit"),
    ({"status": 429, "error": "rate_limit", "body": {"usage": {"prompt_tokens": 1000}}},
     "rate_limit"),
    ({"status": 429, "error": "rate_limit", "charged": True}, "rate_limit"),
    ({"status": 503, "error": "provider_unavailable", "body": {"choices": [{"partial": True}]}},
     "provider_unavailable"),
    ({"status": 200, "error": "provider_unavailable"}, "provider_unavailable"),
    ({"status": 402, "error": "skipped_billing"}, "skipped_billing"),
    ({"finish": "length"}, "invalid_output"),
])
def test_after_uncertain_refusal_generation_or_invalid_never_forwards(actions, expected):
    trial = harness({"openrouter": actions})
    result = trial.run()
    assert result.code == expected and result.attempted == ("openrouter",)
    assert len([record for record in trial.logs if record[0] == "settle"]) == 1
    assert not any(record[0] in ("commit", "cooldown") for record in trial.logs)


def test_no_more_sends_after_first_success_and_missing_is_valid():
    trial = harness({"openrouter": {"status": 429, "error": "rate_limit"}})
    got = trial.run()
    assert got.code == "completed" and got.attempted == ("openrouter", "gemini")
    assert ("commit", "gemini") in trial.logs


def test_atomic_begin_rejection_can_skip_or_stop_but_never_discounts():
    def hooks(base, clock, logs):
        def begin(w):
            if w.provider == "openrouter":
                raise RoutingSkip("skipped_limit")
            raise RoutingStop("assistant_quota")
        return replace(base, begin=begin)
    trial = harness(set_hooks=hooks)
    got = trial.run()
    assert got.code == "assistant_quota" and got.attempted == ()
    assert got.skipped == (("openrouter", "skipped_limit"),)


def test_ambiguous_begin_does_not_allow_fallback():
    def hooks(base, clock, logs):
        def begin(w):
            raise ValueError("skipped_limit")
        return replace(base, begin=begin)
    trial = harness(set_hooks=hooks)
    got = trial.run()
    assert got.code == "operation_pending" and got.attempted == ()
    assert not any(row[0] == "send" for row in trial.logs)


def test_deadline_never_sends_after_an_expensive_reserve_and_releases_hold():
    def hooks(base, clock, logs):
        def begin(w):
            clock.now = 24
            return "hold"
        return replace(base, begin=begin)
    trial = harness(set_hooks=hooks)
    assert trial.run().code == "deadline"
    assert ("abandon", "hold") in trial.logs
    assert not any(row[0] in ("send", "settle") for row in trial.logs)


def test_absolute_provider_budget_not_restarted_on_fast_fallback():
    trial = harness({"openrouter": {"status": 429, "error": "rate_limit", "takes": 7}})
    assert trial.run(started_at=-3).code == "completed"
    assert ("send", "openrouter", 21.0) in trial.logs
    assert ("send", "gemini", 14.0) in trial.logs


def test_finalize_can_use_reserved_four_seconds_but_never_commit_after_deadline():
    for elapsed, expect in [(26, "completed"), (28, "deadline")]:
        trial = harness({"openrouter": {"takes": elapsed}})
        out = trial.run()
        assert out.code == expect
        assert ("send", "openrouter", 24.0) in trial.logs
        assert ("settle", "openrouter", None, False) not in trial.logs
        assert (("settle", "openrouter", "publication_deadline", False) in trial.logs) == (elapsed >= 28)
        assert (("commit", "openrouter") in trial.logs) == (elapsed < 28)


def test_rechecks_before_atomic_commit_and_revoke_blocks_publish():
    def hooks(base, clock, logs):
        def check(provider):
            if ("parse", "openrouter") in logs:
                raise RoutingStop("consent_revoked")
            logs.append(("check", provider))
        return replace(base, revalidate=check)
    trial = harness(set_hooks=hooks)
    got = trial.run()
    assert got.code == "consent_revoked" and got.attempted == ("openrouter",)
    assert ("commit", "openrouter") not in trial.logs
    assert ("settle", "openrouter", "publication_denied", False) in trial.logs


def test_failed_settlement_stops_before_a_possible_second_disclosure():
    def hooks(base, clock, logs):
        def settle(*args):
            raise TimeoutError("SQL status unknown")
        return replace(base, settle=settle)
    trial = harness({"openrouter": {"status": 429, "error": "rate_limit"}}, set_hooks=hooks)
    got = trial.run()
    assert got.code == "operation_pending" and got.attempted == ("openrouter",)


@pytest.mark.parametrize("exception, expected", [
    (RoutingInvalidOutput("sensitive validator detail"), "invalid_output"),
    (ValueError("possible post-commit failure"), "operation_pending"),
    (RoutingStop("source_changed"), "source_changed"),
])
def test_commit_failures_do_not_retry_or_leak(exception, expected):
    def hooks(base, clock, logs):
        def commit(a, r):
            raise exception
        return replace(base, validate_and_commit=commit)
    trial = harness(set_hooks=hooks)
    got = trial.run()
    assert got.code == expected and got.attempted == ("openrouter",)


def test_all_skips_produce_no_provider_attempt():
    trial = harness(conditions={p: RoutingSkip("skipped_policy") for p in PROVIDER_ORDER})
    got = trial.run()
    assert got.code == "provider_unavailable" and got.attempted == ()
    assert got.skipped == tuple((p, "skipped_policy") for p in PROVIDER_ORDER)
    assert not any(row[0] in ("begin", "send", "settle", "commit") for row in trial.logs)
