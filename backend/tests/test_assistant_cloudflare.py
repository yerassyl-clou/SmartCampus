"""Mock-only fixtures for the direct Workers AI adapter and Neuron estimates."""

from dataclasses import replace

import pytest

from app.services.assistant.contracts import AdmissionError, PromptEnvelope, RoutePolicy, WireReply
from app.services.assistant.providers.cloudflare import (
    MODEL,
    build_request,
    neuron_reservation,
    parse_response,
)


FIXTURE_ACCOUNT = "1234567890abcdef" * 2
FIXTURE_KEY = "test-only-not-a-token"
FIXTURE_NOW = 100


def _policy() -> RoutePolicy:
    return RoutePolicy(
        provider="cloudflare", model=MODEL, operator="Cloudflare",
        verified_free=True, privacy_verified=True, account_verified=True,
        max_input_tokens=23_000, context_tokens=131_072,
        max_output_tokens=2_000, valid_until=FIXTURE_NOW + 100,
    )


def _prompt() -> PromptEnvelope:
    return PromptEnvelope("System instructions", '{"syllabus_text":"Алматы\u0020қала","question":"When?"}', 21_000, 2_000)


def _response(**overrides) -> WireReply:
    result = {
        "model": MODEL,
        "choices": [{
            "finish_reason": "stop",
            "message": {
                "role": "assistant",
                "content": '{"status":"missing","claims":[],"note":""}',
                "reasoning_content": "Never expose this private field",
            },
        }],
        "usage": {
            "prompt_tokens": 21_000,
            "completion_tokens": 650,
            "completion_tokens_details": {"reasoning_tokens": 100},
        },
    }
    result.update(overrides)
    return WireReply(status_code=200, body={"success": True, "result": result})


def test_build_preserves_entire_context_and_direct_no_storage_route():
    prompt, policy = _prompt(), _policy()
    request = build_request(prompt, policy, secret=FIXTURE_KEY, now=FIXTURE_NOW, account_id=FIXTURE_ACCOUNT)
    assert request.url == f"https://api.cloudflare.com/client/v4/accounts/{FIXTURE_ACCOUNT}/ai/run/{MODEL}"
    assert request.headers["Authorization"] == f"Bearer {FIXTURE_KEY}"
    assert request.payload["messages"] == [
        {"role": "system", "content": prompt.system},
        {"role": "user", "content": prompt.user},
    ]
    assert request.payload["max_completion_tokens"] == 2_000
    assert request.payload["store"] is request.payload["stream"] is False
    assert {"response_format", "tools", "model", "metadata"}.isdisjoint(request.payload)
    assert FIXTURE_KEY not in repr(request)
    assert request.prompt is prompt and request.policy is policy


@pytest.mark.parametrize("policy", [
    replace(_policy(), verified_free=False),
    replace(_policy(), privacy_verified=False),
    replace(_policy(), account_verified=False),
    replace(_policy(), valid_until=FIXTURE_NOW),
    replace(_policy(), model="@cf/no/other-model"),
    replace(_policy(), max_input_tokens=20_999),
])
def test_fails_closed_without_recent_specific_account_evidence(policy):
    with pytest.raises(AdmissionError):
        build_request(_prompt(), policy, secret=FIXTURE_KEY, now=FIXTURE_NOW, account_id=FIXTURE_ACCOUNT)


@pytest.mark.parametrize("account_id,secret", [("not-an-account-id", FIXTURE_KEY), (FIXTURE_ACCOUNT, "invalid key")])
def test_invalid_configuration_does_not_echo_inputs(account_id, secret):
    with pytest.raises(AdmissionError) as caught:
        build_request(_prompt(), _policy(), now=FIXTURE_NOW, secret=secret, account_id=account_id)
    assert account_id not in str(caught.value) and secret not in str(caught.value)


def test_usage_normalized_without_double_count_or_hidden_reasoning():
    result = parse_response(_response(), _policy())
    assert result.finish_reason == "stop" and result.error_class is None
    assert result.usage_known and (result.input_tokens, result.output_tokens, result.reasoning_tokens) == (21_000, 650, 100)
    assert "Never expose" not in repr(result)
    assert result.content == '{"status":"missing","claims":[],"note":""}'


def test_unknown_usage_preserves_result_and_cannot_settle_as_zero():
    result = parse_response(_response(usage={"prompt_tokens": True, "completion_tokens": 500}), _policy())
    assert result.error_class is None and not result.usage_known
    assert result.input_tokens is None and result.output_tokens == 500


@pytest.mark.parametrize("status,codes,klass,uncertain", [
    (429, [3036], "rate_limit", False),
    (429, [3040], "rate_limit", False),
    (403, [5035], "skipped_billing", False),
    (401, [], "auth", False),
    (403, [5018], "auth", False),
    (410, [5028], "provider_unavailable", False),
    (413, [3006], "provider_unavailable", False),
    (429, [3036, 9999], "uncertain", True),
    (429, [], "uncertain", True),
    (403, [9999], "uncertain", True),
    (408, [3007], "uncertain", True),
    (502, [], "uncertain", True),
])
def test_only_documented_technical_rejections_are_fallback_candidates(status, codes, klass, uncertain):
    body = {"success": False, "errors": [{"code": c, "message": "do not expose"} for c in codes]}
    result = parse_response(WireReply(status_code=status, body=body, retry_after_seconds=27), _policy())
    assert result.error_class == klass and result.delivery_uncertain is uncertain
    assert result.content is None and "do not expose" not in repr(result)
    assert result.retry_after_seconds == (27 if klass == "rate_limit" else None)


@pytest.mark.parametrize("finish,klass", [
    ("content_filter", "provider_blocked"),
    ("length", "invalid_output"),
    ("tool_calls", "invalid_output"),
    ("unknown", "invalid_output"),
])
def test_never_publish_incomplete_model_output(finish, klass):
    result = parse_response(_response(choices=[{"finish_reason": finish}]), _policy())
    assert result.error_class == klass and result.content is None
    assert result.usage_known and not result.delivery_uncertain


def test_rejects_unverified_substitution_and_incomplete_wire():
    assert parse_response(_response(model="other"), _policy()).error_class == "invalid_output"
    result = parse_response(WireReply(status_code=200, body={"result": {}}), _policy())
    assert result.error_class == "uncertain" and result.delivery_uncertain


@pytest.mark.parametrize("input_tokens,output_tokens,neurons", [
    (0, 0, 0), (1, 1, 1), (1000, 2000, 79), (11_000, 1000, 97),
    (11_000, 2000, 134), (21_000, 2000, 189), (23_000, 2000, 200),
    (24_000, 2000, 205), (25_000, 2000, 211),
])
def test_neuron_quota_uses_ceil_only_once(input_tokens, output_tokens, neurons):
    assert neuron_reservation(input_tokens, output_tokens) == neurons


def test_reported_output_cap_violation_does_not_publish_or_hide_spend():
    result = parse_response(_response(usage={"prompt_tokens": 21_000, "completion_tokens": 2_001}), _policy())
    assert result.error_class == "invalid_output" and result.content is None
    assert result.usage_known and result.output_tokens == 2_001


def test_unambiguous_connect_failure_is_the_only_transport_fallback():
    available = parse_response(WireReply(error_class="connect_failed"), _policy())
    ambiguous = parse_response(WireReply(error_class="unknown"), _policy())
    assert available.error_class == "provider_unavailable" and not available.delivery_uncertain
    assert ambiguous.error_class == "uncertain" and ambiguous.delivery_uncertain
