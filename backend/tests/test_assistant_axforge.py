"""Offline wire contract only: no account/card/token use, network or routing activation."""
from copy import deepcopy
from dataclasses import replace
import time

import httpx
import pytest

from app.services.assistant.contracts import AdmissionError, PromptEnvelope, ROUTES, RoutePolicy, WireReply
from app.services.assistant.providers import axforge
from app.services.assistant.providers._http import send_once
from app.services.assistant.validate import response_schema


NOW = int(time.time())
PROMPT = PromptEnvelope("fixed system prompt", "fictional full syllabus", 23020, 500)
POLICY = RoutePolicy(
    axforge.PROVIDER, axforge.MODEL, axforge.OPERATOR, True, True, True, 80_000, 262_144, 500, NOW + 60,
)


@pytest.fixture
def make(monkeypatch):
    # Isolated local compiler exercise, not registration or deployment.
    monkeypatch.setitem(ROUTES, axforge.PROVIDER, frozenset({axforge.MODEL}))

    def build(*, policy=POLICY, prompt=PROMPT, secret="synthetic-secret", schema=None):
        return axforge.build_request(
            prompt, policy, secret=secret, now=NOW, schema=response_schema() if schema is None else schema,
        )

    return build


def test_unregistered_route_rejected_by_real_default_registry():
    assert axforge.PROVIDER not in ROUTES
    with pytest.raises(AdmissionError, match="route_unverified"):
        axforge.build_request(PROMPT, POLICY, secret="synthetic-secret", now=NOW, schema=response_schema())


def test_exact_pinned_wire_but_real_transport_refuses_unregistered_destination(make):
    req = make()
    assert req.url == "https://api.axforge.ai/v1/chat/completions"
    assert req.payload["model"] == "qwen3.8-27b"
    assert req.payload["messages"] == [
        {"role": "system", "content": PROMPT.system},
        {"role": "user", "content": PROMPT.user},
    ]
    assert req.payload["max_tokens"] == 500
    assert req.payload["stream"] is False
    assert req.payload["chat_template_kwargs"] == {"enable_thinking": False}
    assert req.payload["response_format"]["json_schema"]["schema"] == response_schema()
    assert not ({"tools", "tool_choice", "store", "metadata", "user"} & set(req.payload))
    assert "synthetic-secret" not in repr(req)
    assert PROMPT.user not in repr(req)
    traffic = []

    def mock(request):
        traffic.append(request.method)
        return httpx.Response(200, json={"unexpected": True})

    out = send_once(req, timeout_seconds=1, transport=httpx.MockTransport(mock))
    assert out.error_class == "skipped_policy"
    assert traffic == []


@pytest.mark.parametrize("patch", [
    {"model": "chat"}, {"operator": "untrusted"}, {"verified_free": False},
    {"account_verified": False}, {"privacy_verified": False}, {"valid_until": NOW},
    {"context_tokens": 1}, {"context_tokens": 262_145}, {"max_input_tokens": 20},
])
def test_rejects_wrong_identity_unknown_capacity_or_expired_evidence(make, patch):
    with pytest.raises(AdmissionError):
        make(policy=replace(POLICY, **patch))


@pytest.mark.parametrize("secret", ["", "a b", "a\nb", "a\x00b", "ö", None])
def test_rejects_non_bearer_like_secret(make, secret):
    with pytest.raises(AdmissionError, match="axforge_secret_missing"):
        make(secret=secret)


def test_fails_closed_on_unreviewed_schema_or_payload(make):
    with pytest.raises(AdmissionError, match="invalid_payload"):
        make(schema={"type": "object"})
    good = make().payload
    for key, value in (
        ("model", "qwen3.8-27b-nvfp4"), ("tools", []), ("stream", 0),
        ("chat_template_kwargs", {"enable_thinking": 0}), ("max_tokens", True),
    ):
        changed = {**good, key: value}
        with pytest.raises(AdmissionError, match="invalid_payload"):
            axforge.validate_payload(changed, POLICY, PROMPT)


def reply_body():
    return {
        "model": axforge.MODEL,
        "choices": [{"finish_reason": "stop", "message": {
            "role": "assistant",
            "content": '{"answer":"synthetic fact"}',
            "reasoning_content": "private mocked reasoning",
        }}],
        "usage": {"prompt_tokens": 23020, "completion_tokens": 120, "total_tokens": 23140,
                  "completion_tokens_details": {"reasoning_tokens": 25}},
    }


def test_reads_normalized_tokens_once_and_ignores_reasoning_text():
    out = axforge.parse_response(WireReply(200, reply_body()), POLICY)
    assert out.error_class is None and out.finish_reason == "stop"
    assert out.usage_known and (out.input_tokens, out.output_tokens, out.reasoning_tokens) == (23020, 120, 25)
    assert out.content == '{"answer":"synthetic fact"}'
    assert "private mocked reasoning" not in repr(out) and "synthetic fact" not in repr(out)


@pytest.mark.parametrize("edit", [
    {"prompt_tokens": True}, {"completion_tokens": 121}, {"total_tokens": "23140"},
    {"completion_tokens_details": {"reasoning_tokens": 121}}, {"completion_tokens_details": []},
])
def test_unknown_or_inconsistent_metering_never_publishes(edit):
    body = reply_body()
    body["usage"].update(edit)
    out = axforge.parse_response(WireReply(200, body), POLICY)
    assert out.error_class == "uncertain" and out.delivery_uncertain and not out.usage_known
    assert out.content is None


@pytest.mark.parametrize("finish", ["length", "tool_calls", "content_filter", None])
def test_nonterminal_or_refused_completion_not_published(finish):
    body = reply_body()
    body["choices"][0]["finish_reason"] = finish
    out = axforge.parse_response(WireReply(200, body), POLICY)
    assert out.error_class in ("provider_blocked", "invalid_output") and out.usage_known
    assert out.content is None


@pytest.mark.parametrize("value", ["", "<raw>", "[]", '{"x":1,"x":2}', '{"x":NaN}', "\ud800", {}])
def test_malformed_or_nonobject_json_not_published(value):
    body = reply_body()
    body["choices"][0]["message"]["content"] = value
    out = axforge.parse_response(WireReply(200, body), POLICY)
    assert out.error_class == "invalid_output" and out.usage_known and out.content is None


def test_rejects_mismatched_model_conflicting_cost_and_output_overrun():
    for mutate in (
        lambda body: body.update(model="chat"),
        lambda body: body["usage"].update(cost="0.000001"),
        lambda body: body.update(total_cost="unverified"),
    ):
        body = deepcopy(reply_body())
        mutate(body)
        out = axforge.parse_response(WireReply(200, body), POLICY)
        assert out.error_class == "provider_blocked" and out.usage_known and out.content is None

    body = reply_body()
    body["usage"].update(completion_tokens=501, total_tokens=23521)
    out = axforge.parse_response(WireReply(200, body), POLICY)
    assert out.error_class == "invalid_output" and out.usage_known and out.output_tokens == 501


@pytest.mark.parametrize("status,code,expected,uncertain", [
    (429, "rate_limit_error", "rate_limit", False), (429, None, "uncertain", True),
    (429, "overloaded", "uncertain", True), (402, "insufficient_quota", "skipped_billing", False),
    (401, "invalid_api_key", "auth", False), (403, "scope_denied", "provider_blocked", False),
    (503, "model_not_hot", "uncertain", True), (500, "rate_limit_error", "uncertain", True),
])
def test_status_not_sufficient_and_no_provider_error_leak(status, code, expected, uncertain):
    body = {"error": {"code": code, "message": "private body not returned"}}
    out = axforge.parse_response(WireReply(status, body, retry_after_seconds=3), POLICY)
    assert (out.error_class, out.delivery_uncertain) == (expected, uncertain)
    assert out.retry_after_seconds == (3 if expected == "rate_limit" else None)
    assert out.content is None and "private body" not in repr(out)


def test_partial_or_ambiguous_failure_retains_reservation():
    body = {"error": {"code": "rate_limit_error"}, "usage": {"completion_tokens": 0}}
    cases = [
        WireReply(429, body, retry_after_seconds=1),
        WireReply(429, {"error": {"code": "rate_limit_error"}}, delivery_uncertain=True),
        WireReply(429, error_class="rate_limit"),
        WireReply(error_class="uncertain", delivery_uncertain=True),
    ]
    for wire in cases:
        out = axforge.parse_response(wire, POLICY)
        assert out.error_class == "uncertain" and out.delivery_uncertain and out.retry_after_seconds is None
