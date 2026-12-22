from datetime import datetime, timezone

import pytest

from app.services.assistant.contracts import PromptEnvelope, RoutePolicy, WireReply
from app.services.assistant.providers import openrouter

NOW = int(datetime(2026, 12, 22, tzinfo=timezone.utc).timestamp())
MODEL = "nvidia/nemotron-3.5-super-vl:free"
SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}
PROMPT = PromptEnvelope(system="Bounded output.", user='{"syllabus_text":"Қазақ Русский English END-42"}',
                        input_tokens=22_500, max_output_tokens=2_000)


def policy(**overrides):
    args = dict(provider="openrouter", model=MODEL, operator="nvidia", verified_free=True,
                privacy_verified=True, account_verified=True, max_input_tokens=868928,
                context_tokens=1_000_000, max_output_tokens=131_072,
                valid_until=NOW + 1800)
    args.update(overrides)
    return RoutePolicy(**args)


def reply(body, *, status=200, uncertain=False, error=None, retry=None):
    return WireReply(status_code=status, body=body, retry_after_seconds=retry,
                     error_class=error, delivery_uncertain=uncertain)


def healthy():
    return {"model": MODEL, "provider": "Nvidia",
            "choices": [{"finish_reason": "stop",
                         "message": {"role": "assistant", "content": '{"status":"social","claims":[]}'}}],
            "usage": {"cost": 0, "prompt_tokens": 22500, "completion_tokens": 321,
                      "total_tokens": 22821,
                      "completion_tokens_details": {"reasoning_tokens": 123}}}


def test_request_retains_whole_ocr_text_and_pins_free_endpoint():
    wire = openrouter.build_request(PROMPT, policy(), secret="local-test-key", now=NOW, schema=SCHEMA)
    assert wire.url == "https://openrouter.ai/api/v1/chat/completions"
    assert wire.payload["messages"][1]["content"] == PROMPT.user
    assert wire.payload["model"] == MODEL
    rules = wire.payload["provider"]
    assert rules["only"] == ["nvidia"]
    assert rules["allow_fallbacks"] is False
    assert rules["require_parameters"] is True
    assert rules["data_collection"] == "deny" and rules["zdr"] is True
    assert rules["max_price"] == {"prompt": 0, "completion": 0, "request": 0, "image": 0}
    assert not any(k in wire.payload for k in ("models", "plugins", "tools", "preset"))
    assert wire.payload["transforms"] == [] and wire.payload["stream"] is False
    assert wire.payload["response_format"]["json_schema"]["strict"] is True


@pytest.mark.parametrize("overrides", [
    {"operator": "decart/fp4"}, {"model": MODEL.removesuffix(":free")},
    {"verified_free": False}, {"privacy_verified": False}, {"account_verified": False},
    {"max_input_tokens": 0}, {"valid_until": NOW - 1},
])
def test_rejects_unverified_or_mismatched_preflight(overrides):
    with pytest.raises((ValueError, RuntimeError, PermissionError)):
        openrouter.build_request(PROMPT, policy(**overrides), secret="local-test-key", now=NOW, schema=SCHEMA)


def test_counts_reasoning_once_and_require_verified_provider():
    parsed = openrouter.parse_response(reply(healthy()), policy())
    assert parsed.error_class is None and parsed.finish_reason == "stop"
    assert (parsed.input_tokens, parsed.output_tokens, parsed.reasoning_tokens) == (22_500, 321, 123)
    assert parsed.usage_known
    altered = healthy()
    altered["provider"] = "Unexpected"
    assert openrouter.parse_response(reply(altered), policy()).error_class == "provider_blocked"


@pytest.mark.parametrize("key,value,category", [
    ("cost", None, "provider_blocked"),
    ("cost", 0.01, "provider_blocked"),
    ("cost", False, "provider_blocked"),
])
def test_cost_has_to_be_known_zero(key, value, category):
    body = healthy()
    body["usage"][key] = value
    result = openrouter.parse_response(reply(body), policy())
    assert result.error_class == category and result.content is None


@pytest.mark.parametrize("finish,category", [
    ("length", "invalid_output"), ("tool_calls", "invalid_output"),
    ("content_filter", "provider_blocked"), ("error", "invalid_output"),
])
def test_truncated_or_non_answer_response_is_not_delivered(finish, category):
    body = healthy()
    body["choices"][0]["finish_reason"] = finish
    result = openrouter.parse_response(reply(body), policy())
    assert result.error_class == category and result.content is None


@pytest.mark.parametrize("body,status,uncertain,category", [
    ({"error": {"code": 429, "message": "Rate limited"}}, 429, False, "rate_limit"),
    ({"error": {"code": 429, "metadata": {"provider_name": "Nvidia"}}}, 429, True, "uncertain"),
    ({"error": {"code": 502}}, 502, True, "uncertain"),
    ({"error": {"code": 403}}, 403, False, "provider_blocked"),
    ({"error": {"code": 500}}, 200, True, "uncertain"),
    ({"error": {"code": 503, "message": "No endpoints found that can handle the requested parameters."}},
     503, False, "provider_unavailable"),
])
def test_error_sources_are_conservatively_classified(body, status, uncertain, category):
    result = openrouter.parse_response(reply(body, status=status, retry=30), policy())
    assert result.error_class == category
    assert result.delivery_uncertain is uncertain
    assert result.content is None
    assert result.retry_after_seconds == (30 if category in {"rate_limit", "provider_unavailable"} else None)


def test_transport_delivery_uncertain_eclipses_any_body_success():
    result = openrouter.parse_response(reply(healthy(), uncertain=True), policy())
    assert result.error_class == "uncertain" and result.delivery_uncertain
    assert result.content is None
