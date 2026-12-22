from dataclasses import replace

import pytest

from app.services.assistant.contracts import PromptEnvelope, RoutePolicy, WireReply
from app.services.assistant.providers import gemini

NOW = 1797937200
MODEL = gemini.MODEL
POLICY = RoutePolicy(
    provider="gemini", model=MODEL, operator="google", verified_free=True,
    privacy_verified=True, account_verified=True, max_input_tokens=60_000,
    context_tokens=1_048_576, max_output_tokens=2000, valid_until=NOW + 3600,
)
DOCUMENT = '{"question":"Соңғы жол?","syllabus_text":"Алғашқы жол\\nСоңғы жол: 64%"}'
PROMPT = PromptEnvelope(system="Read the whole text.", user=DOCUMENT, input_tokens=23500, max_output_tokens=2000)
SCHEMA = {"type": "object", "properties": {"status": {"type": "string"}}, "required": ["status"]}


def wire(body=None, status=200, uncertain=False, retry_after=None):
    return WireReply(
        status_code=status, body=body, retry_after_seconds=retry_after,
        error_class=None, delivery_uncertain=uncertain,
    )


def response(**kwargs):
    body = {
        "modelVersion": MODEL,
        "candidates": [
            {"finishReason": "STOP", "content": {"role": "model", "parts": [{"text": '{"status":"missing"}'}]}}
        ],
        "usageMetadata": {"promptTokenCount": 23500, "candidatesTokenCount": 26,
                          "thoughtsTokenCount": 4, "totalTokenCount": 23530},
    }
    body.update(kwargs)
    return body


def test_full_rendered_text_and_key_only_in_header():
    req = gemini.build_request(PROMPT, POLICY, secret="mock-secret", now=NOW, schema=SCHEMA)
    assert req.url == f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    assert req.headers["x-goog-api-key"] == "mock-secret"
    assert req.payload["contents"] == [{"role": "user", "parts": [{"text": DOCUMENT}]}]
    assert set(req.payload) == {"systemInstruction", "contents", "generationConfig"}
    gen = req.payload["generationConfig"]
    assert gen["candidateCount"] == 1 and gen["maxOutputTokens"] == 2000
    assert gen["responseMimeType"] == "application/json" and gen["responseJsonSchema"] == SCHEMA
    assert "mock-secret" not in repr(req.payload)


@pytest.mark.parametrize("changes", [
    {"verified_free": False}, {"privacy_verified": False}, {"account_verified": False},
    {"valid_until": NOW}, {"model": "gemini-3.5-flash-lite"}, {"max_input_tokens": 1000},
])
def test_unverified_settings_fail_closed_before_build(changes):
    with pytest.raises(ValueError):
        gemini.build_request(PROMPT, replace(POLICY, **changes), secret="mock-secret", now=NOW, schema=SCHEMA)


def test_token_accounting_keeps_thoughts_separate():
    got = gemini.parse_response(wire(response()), POLICY)
    assert not got.error_class and got.usage_known
    assert (got.input_tokens, got.output_tokens, got.reasoning_tokens) == (23500, 30, 4)
    assert got.content == '{"status":"missing"}'


@pytest.mark.parametrize("status,body,uncertain,error", [
    (429, {"error": {"status": "RESOURCE_EXHAUSTED"}}, False, "rate_limit"),
    (429, {}, False, "provider_blocked"),
    (503, {"error": {"status": "UNAVAILABLE"}}, True, "uncertain"),
    (401, {"error": {"status": "UNAUTHENTICATED"}}, False, "auth"),
    (403, {"error": {"status": "PERMISSION_DENIED"}}, False, "provider_blocked"),
    (200, {"promptFeedback": {"blockReason": "SAFETY"}}, False, "provider_blocked"),
    (200, response(modelVersion="gemini-3.5-flash-lite"), False, "invalid_output"),
    (200, response(usageMetadata=["invalid"]), False, "invalid_output"),
])
def test_classified_responses(status, body, uncertain, error):
    got = gemini.parse_response(wire(body, status, retry_after=17), POLICY)
    assert got.error_class == error and got.delivery_uncertain is uncertain and got.content is None
    assert got.retry_after_seconds == (17 if error == "rate_limit" else None)


def test_no_usage_does_not_imply_free_tokens_or_retry():
    body = response()
    del body["usageMetadata"]
    got = gemini.parse_response(wire(body), POLICY)
    assert not got.usage_known and got.content == '{"status":"missing"}' and got.error_class is None


@pytest.mark.parametrize("kind,outcome", [("RECITATION", "provider_blocked"), ("MAX_TOKENS", "invalid_output")])
def test_generation_not_repeatable(kind, outcome):
    body = response()
    body["candidates"][0]["finishReason"] = kind
    got = gemini.parse_response(wire(body), POLICY)
    assert got.error_class == outcome and got.usage_known and got.content is None
