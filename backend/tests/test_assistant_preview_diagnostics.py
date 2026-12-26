"""Diagnostics must never change send/settle behavior or retain provider data."""
from contextlib import nullcontext
from dataclasses import replace
import json
import logging
import re
import time

import httpx
import pytest

from backend.app.routes.v2.assistant import AssistantFailure
from backend.app.services.assistant import preview_binding as binding, service
from backend.app.services.assistant import diagnostics, prompt
from backend.app.services.assistant.validate import AnswerRejection, _decode
from backend.app.services.assistant.contracts import PromptEnvelope, ProviderResult, RoutePolicy, WireReply
from backend.app.services.assistant.providers import cloudflare, openrouter
from backend.app.services.assistant.providers._http import send_once
from backend.tests.test_assistant_preview_binding import fixture as preview_env
from backend.tests.test_assistant_service import NOTICES, lab  # noqa: F401

PRIVATE = "diagnostic-must-not-record-this-private-sentinel"
ACCOUNT = "89" * 16
_LINE = re.compile(
    r"assistant_preview_diagnostic provider=(openrouter|cloudflare) stage=[a-z_]+ "
    r"reason=[a-z_]+ status=[0-9]{1,3} usage=(n/a|known|unknown)\Z"
)


def logs(caplog):
    records = [r for r in caplog.records if r.name == diagnostics.__name__]
    assert all(r.exc_info is None and r.stack_info is None for r in records)
    assert all(_LINE.fullmatch(r.getMessage()) for r in records)
    assert PRIVATE not in caplog.text and ACCOUNT not in caplog.text
    return [r.getMessage() for r in records]


def wire(adapter):
    is_or = adapter is openrouter
    now = int(time.time())
    model = "z-ai/glm-5.3:free" if is_or else cloudflare.MODEL
    policy = RoutePolicy(adapter.PROVIDER, model, "decart/fp4" if is_or else "cloudflare", True, True, True,
                         30000, 34000, 512, now + 3600)
    prompt = PromptEnvelope("Rules " + PRIVATE, json.dumps({"question": PRIVATE, "syllabus_text": PRIVATE}), 100, 256)
    kw = {} if is_or else {"account_id": ACCOUNT}
    return adapter.build_request(prompt, policy, secret=PRIVATE, now=now, schema={"type": "object"}, **kw), policy


@pytest.mark.parametrize("kind,status,reason", [
    ("edge_503", 503, "http_status"),
    ("stream_read_error", 0, "read_error"),
    ("read_timeout", 0, "read_timeout"),
    ("malformed_json_success_status", 200, "invalid_json"),
    ("wrong_encoding", 200, "unsupported_encoding"),
    ("upstream_429", 429, "upstream_or_usage_shape"),
])
def test_openrouter_ambiguous_stages_are_distinct_and_do_not_change_classification(caplog, kind, status, reason):
    request, policy = wire(openrouter)
    attempts = []

    def handler(req):
        attempts.append(req)
        if kind == "stream_read_error":
            raise httpx.ReadError(PRIVATE, request=req)
        if kind == "read_timeout":
            raise httpx.ReadTimeout(PRIVATE, request=req)
        if kind == "malformed_json_success_status":
            return httpx.Response(200, content=PRIVATE.encode("utf-8"), headers={"x-request-id": PRIVATE})
        if kind == "wrong_encoding":
            return httpx.Response(200, content=PRIVATE.encode("utf-8"), headers={"content-encoding": "unknown", "x-private":PRIVATE})
        return httpx.Response(status, json={"error": {"code": status, "message": PRIVATE,
                                                      "metadata": {"provider_name": PRIVATE}}},
                              headers={"x-private": PRIVATE})

    def dispatch():
        reply = send_once(request, timeout_seconds=1, transport=httpx.MockTransport(handler))
        return reply, openrouter.parse_response(reply, policy)

    original = dispatch()
    assert logs(caplog) == []
    with diagnostics.capture_preview_diagnostics():
        observed = dispatch()
    assert observed == original and len(attempts) == 2
    assert observed[1].delivery_uncertain and not observed[1].usage_known
    found = logs(caplog)
    assert any(f"reason={reason} status={status} " in line for line in found)
    assert all("provider=openrouter" in line for line in found)
    assert dispatch() == original and logs(caplog) == found  # capture never survives the request


@pytest.mark.parametrize("reason", [
    "model_missing", "model_mismatch", "completion_cap_exceeded", "alternate_response_without_choices",
    "alternate_json_object_without_choices", "choices_shape_invalid", "finish_length", "finish_not_stop",
    "message_shape_invalid", "content_field_missing", "content_null", "content_empty", "content_non_text",
    "content_too_large", "parsed_completion",
])
def test_cloudflare_keeps_usage_while_logging_only_fixed_diagnosis(caplog, reason):
    request, policy = wire(cloudflare)
    result = {"model": cloudflare.MODEL, "usage": {"prompt_tokens": 190, "completion_tokens": 40},
              "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": PRIVATE}}]}
    if reason == "model_missing":
        result.pop("model")
    elif reason == "model_mismatch":
        result["model"] = PRIVATE
    elif reason == "completion_cap_exceeded":
        result["usage"]["completion_tokens"] = 513
    elif reason == "alternate_response_without_choices":
        result.pop("choices")
        result["response"] = PRIVATE
    elif reason == "alternate_json_object_without_choices":
        result.pop("choices")
        result["response"] = {PRIVATE: PRIVATE}
    elif reason == "choices_shape_invalid":
        result["choices"] = [PRIVATE]
    elif reason == "finish_length":
        result["choices"][0]["finish_reason"] = "length"
    elif reason == "finish_not_stop":
        result["choices"][0]["finish_reason"] = PRIVATE
    elif reason == "message_shape_invalid":
        result["choices"][0]["message"]["role"] = PRIVATE
    elif reason == "content_field_missing":
        result["choices"][0]["message"].pop("content")
    elif reason in {"content_null", "content_empty", "content_non_text", "content_too_large"}:
        result["choices"][0]["message"]["content"] = {
            "content_null": None, "content_empty": " \t\n", "content_non_text": {PRIVATE: PRIVATE},
            "content_too_large": "ң" * 24_000 + PRIVATE,
        }[reason]

    def dispatch():
        transport = httpx.MockTransport(lambda _: httpx.Response(200, headers={"x-provider-id": PRIVATE},
                                        json={"id":PRIVATE,"success":True,"result":result,"errors":[]}))
        return cloudflare.parse_response(send_once(request, timeout_seconds=1, transport=transport), policy)

    original = dispatch()
    assert logs(caplog) == []
    with diagnostics.capture_preview_diagnostics():
        observed = dispatch()
    assert observed == original and observed.usage_known
    assert observed.input_tokens == 190
    assert observed.error_class == (None if reason == "parsed_completion" else "invalid_output")
    assert logs(caplog) == ["assistant_preview_diagnostic provider=cloudflare stage=reasoning "
                            "reason=reasoning_unreported status=200 usage=known",
                            f"assistant_preview_diagnostic provider=cloudflare stage=adapter reason={reason} "
                            "status=200 usage=known"]


@pytest.mark.parametrize("detail,reason,known", [
    (None, "reasoning_unreported", True), ({}, "reasoning_unreported", True),
    ({"reasoning_tokens": 0}, "reasoning_zero", True),
    ({"reasoning_tokens": 17}, "reasoning_some", True),
    ({"reasoning_tokens": 40}, "reasoning_all", True),
    ({"reasoning_tokens": 41}, "reasoning_usage_invalid", False),
    ({"reasoning_tokens": PRIVATE}, "reasoning_usage_invalid", True),
    (PRIVATE, "reasoning_usage_invalid", True),
])
def test_cloudflare_reasoning_category_is_bounded_and_does_not_change_adjudication(caplog, detail, reason, known):
    _, policy = wire(cloudflare)
    result = {"model": cloudflare.MODEL,
              "usage": {"prompt_tokens": 190, "completion_tokens": 40, "completion_tokens_details": detail},
              "choices": [{"finish_reason": "stop", "message":
                           {"role": "assistant", "content": None, "reasoning_content": PRIVATE}}]}
    reply = WireReply(200, {"success": True, "result": result})
    baseline = cloudflare.parse_response(reply, policy)
    assert logs(caplog) == []
    with diagnostics.capture_preview_diagnostics():
        observed = cloudflare.parse_response(reply, policy)
    assert observed == baseline and observed.usage_known is known
    assert observed.error_class == "invalid_output" and observed.content is None
    verdict = "known" if known else "unknown"
    assert logs(caplog) == [f"assistant_preview_diagnostic provider=cloudflare stage=reasoning "
                            f"reason={reason} status=200 usage={verdict}",
                            "assistant_preview_diagnostic provider=cloudflare stage=adapter "
                            f"reason=content_null status=200 usage={verdict}"]


def test_explicit_preview_scope_only_and_restored_even_when_service_errors(monkeypatch, caplog):
    def emit_then_fail(*_args, **_kwargs):
        diagnostics.diagnostic("openrouter", "transport", "read_error")
        raise AssistantFailure("assistant_unavailable")

    monkeypatch.setattr(service.SynchronousAssistant, "ask", emit_then_fail)
    service_args = dict(actor=PRIVATE, key=PRIVATE, thread_id=PRIVATE, payload=PRIVATE)
    # Unscoped SynchronousAssistant is the ordinary Production composition.
    ordinary = service.SynchronousAssistant({}, lambda **_: {}, hooks_factory=lambda **_: None)
    with pytest.raises(AssistantFailure):
        ordinary.ask(**service_args)
    assert logs(caplog) == []
    env = preview_env()
    assert binding.preview_assistant({**env, "VERCEL_ENV":"production"}, clock=lambda:100) is None
    protected = binding.preview_assistant(env, clock=lambda:100)
    with pytest.raises(AssistantFailure):
        protected.ask(**service_args)
    found = logs(caplog)
    assert found == ["assistant_preview_diagnostic provider=openrouter stage=transport reason=read_error status=0 usage=n/a"]
    with pytest.raises(AssistantFailure):
        ordinary.ask(**service_args)
    assert logs(caplog) == found


def test_allowlist_rejects_raw_values_and_sink_failure_is_nonmaterial(monkeypatch, caplog):
    class Untrusted(str):
        def __str__(self):
            raise AssertionError("Never stringify untrusted values.")

    with diagnostics.capture_preview_diagnostics():
        diagnostics.diagnostic("openrouter", "transport", PRIVATE, status=537)
        diagnostics.diagnostic(PRIVATE, "transport", "read_error", status=537)
        diagnostics.diagnostic("openrouter", PRIVATE, "read_error", status=537)
        diagnostics.diagnostic(Untrusted("openrouter"), "transport", "read_error")
        assert logs(caplog) == []
        diagnostics.diagnostic("cloudflare", "validation", "answer_rejected",
                               status=Untrusted(PRIVATE), usage_known=Untrusted(PRIVATE))
        assert logs(caplog) == ["assistant_preview_diagnostic provider=cloudflare stage=validation "
                               "reason=answer_rejected status=0 usage=n/a"]
        def broken(*_args, **_kw):
            raise RuntimeError(PRIVATE)
        monkeypatch.setattr(logging.getLogger(diagnostics.__name__), "warning", broken)
        request, policy = wire(openrouter)
        sent = send_once(request, timeout_seconds=1, transport=httpx.MockTransport(
            lambda _: httpx.Response(503, json={"error": {"message": PRIVATE}})))
        assert sent.delivery_uncertain and openrouter.parse_response(sent, policy).delivery_uncertain


@pytest.mark.parametrize("reason", tuple(AnswerRejection))
def test_answer_validation_label_keeps_normalized_terminal_behavior(lab, monkeypatch, caplog, reason):
    events, args, Runtime, factory = lab
    def reject(*_args, **_kwargs):
        error = service.ValidationError(reason)
        error.args = (PRIVATE,)
        raise error
    monkeypatch.setattr(service, "validate_delivery", reject)
    sut = service.SynchronousAssistant(NOTICES, factory, hooks_factory=Runtime,
                                       enabled=True, send=lambda *_args, **_kw: WireReply(200, {}))
    outputs = []
    for scoped in (False, True):
        saved = len(events)
        with (diagnostics.capture_preview_diagnostics() if scoped else nullcontext()), pytest.raises(AssistantFailure) as fail:
            sut.ask(**args)
        outputs.append((fail.value.code, events[saved:]))
    assert outputs[0] == outputs[1]
    assert ("settlement", "openrouter", "invalid_output", False) in outputs[1][1]
    assert ("hold", "cloudflare") not in outputs[1][1]
    assert logs(caplog) == ["assistant_preview_diagnostic provider=openrouter stage=validation "
                           f"reason={reason.value} status=0 usage=unknown"]



@pytest.mark.parametrize(("content", "detail"), [
    (json.dumps([PRIVATE]), "schema_root_type"),
    (json.dumps({"claims": [], "note": PRIVATE}), "schema_status_missing"),
    (json.dumps({"status": "grounded", "note": PRIVATE}), "schema_claims_missing"),
    (json.dumps({"status": "grounded", "claims": []}), "schema_note_missing"),
    (json.dumps({"status": PRIVATE, "claims": [], "note": ""}), "schema_status"),
    (json.dumps({"status": "grounded", "claims": PRIVATE, "note": ""}), "schema_claims_shape"),
    (json.dumps({"status": "grounded", "claims": [PRIVATE], "note": ""}), "schema_claim_shape"),
    (json.dumps({"status": "grounded", "claims": [{"text": PRIVATE, "quotes": PRIVATE}], "note": ""}),
     "schema_quotes_shape"),
    (json.dumps({"status": "grounded", "claims": [{"text": PRIVATE, "quotes": [7]}], "note": ""}),
     "schema_quotes_shape"),
    (json.dumps({"status": "grounded", "claims": [], "note": {PRIVATE: PRIVATE}}), "schema_note_shape"),
    (json.dumps({"status": "grounded", "claims": [], "note": "", PRIVATE: PRIVATE}), "schema_extra_field"),
    (json.dumps({"status": "grounded", "claims": [{"text": PRIVATE * 100, "quotes": [PRIVATE]}], "note": ""}),
     "schema_claim_text_too_long"),
    (json.dumps({"status": "grounded", "claims": [{"text": "", "quotes": [PRIVATE]}], "note": ""}),
     "schema_claim_text_empty"),
    (json.dumps({"status": "grounded", "claims": [{"text": PRIVATE, "quotes": []}], "note": ""}),
     "schema_quotes_empty"),
    (json.dumps({"status": "grounded", "claims": [{"text": PRIVATE, "quotes": [""]}], "note": ""}),
     "schema_quote_empty"),
    (json.dumps({"status": "grounded", "claims": [{"text": PRIVATE, "quotes": [PRIVATE * 10]}], "note": ""}),
     "schema_quote_too_long"),
    (json.dumps({"status": "grounded", "claims": [{"text": PRIVATE, "quotes": [PRIVATE] * 4}], "note": ""}),
     "schema_quotes_too_many"),
    (json.dumps({"status": "grounded", "claims": [{"text": PRIVATE, "quotes": [PRIVATE]}] * 13, "note": ""}),
     "schema_claims_too_many"),
    (json.dumps({"status": "missing", "claims": [], "note": PRIVATE * 100}), "schema_note_too_long"),
    (f'{{"{PRIVATE}":', None),
])
def test_schema_details_are_private_and_never_enable_fallback_or_publish(lab, caplog, content, detail):
    events, args, runtime, make_routes = lab

    def normalized(reply, policy):
        return ProviderResult(policy.provider, policy.model, finish_reason="stop", content=content,
                              input_tokens=300, output_tokens=30, usage_known=True)

    def routes(**kw):
        return {provider: replace(route, parse=normalized) for provider, route in make_routes(**kw).items()}

    sut = service.SynchronousAssistant(NOTICES, routes, hooks_factory=runtime, enabled=True,
                                       send=lambda *_args, **_kw: WireReply(200, {}))
    outcomes = []
    for scoped in (False, True):
        before = len(events)
        with (diagnostics.capture_preview_diagnostics() if scoped else nullcontext()), pytest.raises(AssistantFailure) as error:
            sut.ask(**args)
        outcomes.append((error.value.code, events[before:]))
        if not scoped:
            assert logs(caplog) == []
    assert outcomes[0] == outcomes[1]
    assert outcomes[1][0] == "assistant_invalid_output"
    assert ("settlement", "openrouter", "invalid_output", False) in outcomes[1][1]
    assert ("hold", "cloudflare") not in outcomes[1][1]
    assert ("atomic-publish", "openrouter") not in outcomes[1][1]
    top = "answer_schema_invalid" if detail else "answer_json_invalid"
    expected = [f"assistant_preview_diagnostic provider=openrouter stage=validation reason={top} status=0 usage=known"]
    if detail:
        expected.append("assistant_preview_diagnostic provider=openrouter stage=validation_schema "
                        f"reason={detail} status=0 usage=known")
    assert logs(caplog) == expected


def test_v8_prompt_covers_multipart_questions_and_retains_the_strict_output_contract():
    exemplar = prompt.SYSTEM.split("Format example (do not copy placeholders):\n", 1)[1].splitlines()[0]
    assert prompt.SYSTEM_VERSION == "full-syllabus-v8"
    assert "identify each requested field" in prompt.SYSTEM
    assert "Do not stop after the first match" in prompt.SYSTEM
    assert "grounded only if every requested field is covered" in prompt.SYSTEM
    assert "one short exact quote per fact" in prompt.SYSTEM
    assert "Never use empty text, empty quotes" in prompt.SYSTEM
    assert _decode(exemplar).model_dump() == {
        "status": "grounded", "claims": [{"text": "<source clause>", "quotes": ["<source clause>"]}], "note": "",
    }
