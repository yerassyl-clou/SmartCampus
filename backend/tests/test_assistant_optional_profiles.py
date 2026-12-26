"""Offline adapter + grounding checks. No network, credentials, grants or registrations."""
from datetime import datetime, timezone
import json
from uuid import UUID

import pytest

from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.contracts import RoutePolicy, WireReply
from backend.app.services.assistant.prompt import render
from backend.app.services.assistant.providers import axforge, gemini, openrouter, zai
from backend.app.services.assistant.validate import ValidationError, validate_answer
from tools.full_syllabus.generate_cloudflare_syllabus_fixtures import QUESTION, count_tokens, syllabus


def _mock_reply(adapter, model, content, tokens):
    if adapter is gemini:
        return WireReply(200, {
            "modelVersion": model,
            "candidates": [{"finishReason": "STOP", "content": {
                "role": "model", "parts": [{"text": content}],
            }}],
            "usageMetadata": {"promptTokenCount": tokens, "candidatesTokenCount": 100,
                              "totalTokenCount": tokens + 100},
        })
    body = {
        "model": model,
        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": tokens, "completion_tokens": 100, "total_tokens": tokens + 100},
    }
    if adapter is openrouter:
        body["provider"] = "Decart"
        body["usage"]["cost"] = 0
    return WireReply(200, body)


@pytest.mark.parametrize(("provider", "adapter", "model", "operator"), [
    ("zai", zai, "glm-4.7-flash", "Z.AI"),
    ("axforge", axforge, "qwen3.8-27b", "AxForge"),
    ("gemini", gemini, "gemini-3.1-flash-lite", "google"),
    ("openrouter", openrouter, "z-ai/glm-5.3:free", "decart/fp4"),
])
@pytest.mark.parametrize(("size", "records"), [(12_000, 103), (23_000, 209)])
def test_mock_optional_receipt_and_exact_last_citation(provider, adapter, model, operator, size, records):
    rows = syllabus(size, records)
    doc = assemble_context(UUID(int=1), [
        {"chunk_id": UUID(int=i+2), "chunk_index": i, "locator": f"paragraph:{i+1}", "excerpt": text}
        for i, (_, text) in enumerate(rows)
    ])
    system, user = render(full_text=doc.full_text, question=QUESTION, locale="en",
                          now=datetime(2026, 12, 22, tzinfo=timezone.utc))
    # This is an approximate fixture size, never a provider billing estimate.
    estimate, _ = count_tokens(None)
    tokens = estimate(system, user)
    assert abs(tokens - size) < 500
    assert json.loads(user)["syllabus_text"] == "\n".join(text for _, text in rows)
    # The parser's mock identity is never passed to a route builder or transport.
    policy = RoutePolicy(provider, model, operator, False, False, False, 80_000, 100_000, 2_000, 0)
    tail = rows[-1][1]

    def parse(quote):
        raw = json.dumps({"status": "grounded", "claims": [{"text": tail, "quotes": [quote]}], "note": ""})
        reply = _mock_reply(adapter, model, raw, tokens)
        result = adapter.parse_response(reply, policy)
        assert result.error_class is None and result.usage_known
        assert (result.input_tokens, result.output_tokens) == (tokens, 100)
        return validate_answer(result.content, doc, question=QUESTION, locale="en")

    verified = parse(tail)
    assert verified.text == tail + " [1]"
    cite, = verified.citations
    assert (cite.chunk_id, cite.quote_start, cite.quote_end) == (doc.spans[-1].chunk_id, 0, len(tail))
    with pytest.raises(ValidationError):
        parse(tail + " invented")
