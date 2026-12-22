"""Synthetic local component integration; no DB, remote credentials or live inference."""
from datetime import datetime, timezone
import json
from uuid import UUID

import httpx
import pytest

from app.services.assistant.context import assemble_context
from app.services.assistant.contracts import PromptEnvelope, RoutePolicy
from app.services.assistant.orchestrator import ProviderRoute, RoutingHooks, run_assistant
from app.services.assistant.prompt import render
from app.services.assistant.providers._http import send_once
from app.services.assistant.providers import openrouter
from app.services.assistant.validate import response_schema, validate_answer


@pytest.mark.parametrize(("records", "input_estimate", "completion_cap"), [
    (90, 11_000, 1_000), (170, 21_000, 2_000), (195, 24_000, 2_000),
])
def test_one_full_syllabus_wire_and_tail_citation(records, input_estimate, completion_cap):
    doc = UUID(int=4)
    tail = "Final exam | 40%"
    lines = ["Risk management and collaboration"] + [
        f"Section {i:03d}. Команда анализирует тәуекелдер. "
        f"The independently assigned team compares evidence in exercise {i * 7 + 1}."
        for i in range(records)
    ] + [tail]
    rows = [
        dict(chunk_id=UUID(int=i+10), chunk_index=i, locator=f"page:{i+1}", excerpt=line)
        for i, line in enumerate(lines)
    ]
    context = assemble_context(doc, rows)
    timestamp = datetime.now(timezone.utc)
    system, user = render(full_text=context.full_text, question="Сколько даёт финал?",
                          locale="ru", now=timestamp)
    p = PromptEnvelope(system, user, input_estimate, completion_cap)
    model = "nvidia/nemotron-3.5-super-vl:free"
    policy = RoutePolicy("openrouter", model, "nvidia", True, True, True,
                         30_000, 37_000, 2_000, int(timestamp.timestamp()) + 300)
    route = ProviderRoute(policy, p, lambda: openrouter.build_request(
        p, policy, secret="synthetic-only", now=int(timestamp.timestamp()), schema=response_schema(),
    ), openrouter.parse_response)
    verified_answer = json.dumps({"status":"grounded","claims":[
        {"text":"Итоговый экзамен составляет 40%", "quotes":[tail]},
    ],"note":""}, ensure_ascii=False)
    calls = []
    receipts = []
    completed = []

    def provider(request):
        calls.append(str(request.url))
        body = json.loads(request.content)
        assert json.loads(body["messages"][1]["content"])["syllabus_text"] == "\n".join(lines)
        assert len(body["messages"]) == 2
        assert body["model"] == model
        return httpx.Response(200, json={
            "model":model,"provider":"Nvidia","usage":{
                "cost":0,"prompt_tokens":input_estimate,"completion_tokens":125,
            }, "choices":[{"finish_reason":"stop","message":{
                "role":"assistant","content":verified_answer,
            }}],
        })

    def validate(attempt, result):
        res = validate_answer(result.content, context, locale="ru", question="Сколько даёт финал?")
        completed.append(attempt)
        return res

    hooks = RoutingHooks(
        lambda _p: None, lambda request: request.provider,
        lambda _: pytest.fail("unexpected abandon"),
        lambda attempt, outcome: receipts.append((attempt, outcome.usage_known)),
        lambda *args: pytest.fail("unexpected provider skip"),
        lambda *args: pytest.fail("unexpected cooldown"),
        lambda *args: pytest.fail("unexpected disable"), validate,
    )
    result = run_assistant({"openrouter": route}, hooks, send=lambda request, timeout_seconds:
                     send_once(request, timeout_seconds=timeout_seconds, transport=httpx.MockTransport(provider)))
    assert result.code == "completed"
    assert not receipts and completed == ["openrouter"]
    assert calls == [openrouter.URL]
    assert result.value.citations[0].chunk_id == rows[-1]["chunk_id"]
    assert result.value.citations[0].quote_end == len(tail)
