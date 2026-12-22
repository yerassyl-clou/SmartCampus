"""Pure mocked tests for the shared-ledger-authorized Groq fallback."""

from dataclasses import replace
import json
import time

import httpx
import pytest

from app.services.assistant.contracts import PromptEnvelope, RoutePolicy, WireReply
from app.services.assistant.providers import groq
from app.services.assistant.providers._http import send_once


NOW = 1797930000
SCHEMA = {"type": "object", "properties": {"status": {"type": "string"}},
          "required": ["status"], "additionalProperties": False}


def policy(**changes):
    default = RoutePolicy(
        provider="groq", model=groq.MODEL, operator="Groq",
        verified_free=True, privacy_verified=True, account_verified=True,
        max_input_tokens=8000, context_tokens=131072, max_output_tokens=2000,
        valid_until=NOW + 3600,
    )
    return replace(default, **changes)


def prompt(input_tokens=1000, output_tokens=500):
    return PromptEnvelope(
        system="Return a JSON object; use all syllabus text.",
        user='{"text":"Synthetic syllabus. The last deadline is Week 5."}',
        input_tokens=input_tokens, max_output_tokens=output_tokens,
    )


def wire(status=200, body=None, retry=None, error=None, uncertain=False):
    return WireReply(
        status_code=status, body=body, retry_after_seconds=retry,
        error_class=error, delivery_uncertain=uncertain,
    )


def answer(*, finish="stop", tool_calls=None, refusal=None, model=groq.MODEL, usage=None):
    msg = {"role": "assistant", "content": '{"status":"grounded"}'}
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    if refusal is not None:
        msg["refusal"] = refusal
    return {
        "model": model, "choices": [{"finish_reason": finish, "message": msg}],
        "usage": usage or {
            "prompt_tokens": 1000, "completion_tokens": 300, "total_tokens": 1300,
            "completion_tokens_details": {"reasoning_tokens": 100},
        },
    }


def test_short_full_synthetic_request_respects_ledger_and_can_pass():
    envelope = prompt()
    req = groq.build_request(envelope, policy(), secret="dummy-only", now=NOW, schema=SCHEMA)
    assert req.url == "https://api.groq.com/openai/v1/chat/completions"
    assert req.model == "openai/gpt-oss-120b"
    assert req.headers["Authorization"] == "Bearer dummy-only"
    assert req.payload["messages"] == [
        {"role": "system", "content": envelope.system},
        {"role": "user", "content": envelope.user},
    ]
    assert req.payload["max_completion_tokens"] == 500
    assert req.payload["reasoning_effort"] == "low"
    assert req.payload["include_reasoning"] is False
    assert req.payload["service_tier"] == "on_demand"
    assert req.payload["stream"] is False
    assert req.payload["response_format"]["json_schema"] == {
        "name": "syllabus_answer", "strict": True, "schema": SCHEMA,
    }
    assert not {"tools", "models", "max_tokens"} & req.payload.keys()
    result = groq.parse_response(wire(body=answer()), policy())
    assert result.error_class is None and result.content == '{"status":"grounded"}'
    assert result.usage_known and not result.delivery_uncertain
    assert (result.input_tokens, result.output_tokens, result.reasoning_tokens) == (1000, 300, 100)


@pytest.mark.parametrize("entry,completion,reason", [
    (1001, 500, "skipped_limit"), (12000, 500, "context_too_large"),
    (23000, 2000, "context_too_large"), (100, 2000, "skipped_limit"),
])
def test_does_not_build_request_that_cannot_use_existing_shared_ledger(entry, completion, reason):
    with pytest.raises(ValueError, match=reason):
        groq.build_request(prompt(entry, completion), policy(), secret="dummy-only", now=NOW, schema=SCHEMA)


@pytest.mark.parametrize("changes", [
    {"verified_free": False},
    {"privacy_verified": False},
    {"account_verified": False},
    {"valid_until": NOW - 1},
    {"model": "openai/gpt-oss-20b"},
])
def test_failed_policy_cannot_build_a_request(changes):
    with pytest.raises(ValueError):
        groq.build_request(prompt(), policy(**changes), secret="dummy-only", now=NOW, schema=SCHEMA)


def test_missing_secret_is_provider_auth_not_student_auth():
    with pytest.raises(ValueError, match="auth"):
        groq.build_request(prompt(), policy(), secret="", now=NOW, schema=SCHEMA)


@pytest.mark.parametrize("reply,error,uncertain", [
    (wire(429, retry=23), "rate_limit", False),
    (wire(401), "auth", False),
    (wire(403), "provider_blocked", False),
    (wire(403, {"error": {"code": "model_permission_denied"}}), "auth", False),
    (wire(429, {"error": {"code": "content_policy_violation"}}, error="quota"), "provider_blocked", False),
    (wire(404, {"error": {"code": "model_not_found"}}), "provider_unavailable", False),
    (wire(429), "uncertain", True),
    (wire(429, error="quota"), "rate_limit", False),
    (wire(401, error="provider_auth"), "auth", False),
    (wire(403, error="provider_forbidden"), "provider_blocked", False),
    (wire(None, error="connect_failed"), "provider_unavailable", False),
    (wire(503), "uncertain", True),
    (wire(None, error="provider_unavailable"), "provider_unavailable", False),
    (wire(None, error="provider_unavailable", uncertain=True), "uncertain", True),
    (wire(body=answer(finish="content_filter")), "provider_blocked", False),
    (wire(body=answer(refusal="redacted")), "provider_blocked", False),
    (wire(body=answer(finish="length")), "invalid_output", False),
    (wire(body=answer(tool_calls=[{}])), "invalid_output", False),
    (wire(body=answer(model="an-alternative")), "invalid_output", False),
    (wire(body={**answer(), "service_tier": []}), "invalid_output", False),
])
def test_response_categories_fail_closed(reply, error, uncertain):
    result = groq.parse_response(reply, policy())
    assert result.error_class == error
    assert result.delivery_uncertain is uncertain
    assert result.retry_after_seconds == reply.retry_after_seconds
    assert result.content is None


def test_missing_or_inconsistent_usage_is_never_free_success():
    invalid_usage = {"prompt_tokens": 1000, "completion_tokens": 300, "total_tokens": 0}
    result = groq.parse_response(wire(body=answer(usage=invalid_usage)), policy())
    assert result.content is not None and not result.usage_known
    assert result.input_tokens is result.output_tokens is result.reasoning_tokens is None


def test_one_mock_http_send_preserves_whole_synthetic_payload_and_retry_after():
    now = int(time.time())
    selected = policy(valid_until=now + 600)
    request = groq.build_request(prompt(), selected, secret="dummy-only", now=now, schema=SCHEMA)
    calls = []

    def mock(http_request):
        calls.append(http_request)
        assert str(http_request.url) == groq.URL
        assert json.loads(http_request.content)["messages"][1]["content"] == prompt().user
        return httpx.Response(
            429, headers={"Retry-After": "14"},
            json={"error": {"type": "rate_limit_exceeded"}},
        )

    result = groq.parse_response(send_once(request, timeout_seconds=1,
                                 transport=httpx.MockTransport(mock)), selected)
    assert len(calls) == 1
    assert result.error_class == "rate_limit" and not result.delivery_uncertain
    assert result.retry_after_seconds == 14
