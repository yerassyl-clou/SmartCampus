"""Synchronous service tests with real orchestration and injected external boundaries."""
from dataclasses import replace
from datetime import datetime, timezone
import json
import time
from uuid import uuid4

import pytest

from backend.app.data.assistant_pg import ExistingOperation, PreparedRequest, RecipientNotice
from backend.app.routes.v2.assistant import AssistantFailure, AssistantMessage, AssistantQuestion
from backend.app.services.assistant import service as sut
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.contracts import PromptEnvelope, ProviderResult, RoutePolicy, WireReply, WireRequest
from backend.app.services.assistant.orchestrator import ProviderRoute, RoutingStop

OR = "z-ai/glm-5.3:free"
CF = "@cf/zai-org/glm-4.7-flash"
NOTICES = {"synthetic-or": RecipientNotice("openrouter", OR, "OR", "Local fixture."),
           "synthetic-cf": RecipientNotice("cloudflare", CF, "CF", "Local fixture.")}


@pytest.fixture
def lab(monkeypatch):
    events = []
    ids = [uuid4() for _ in range(6)]
    actor, key, thread_id, doc, chunk, operation = ids
    raw = "Synthetic document with final exam 40%.\nСиллабус теста.\n"
    snapshot = assemble_context(doc, [{"id":chunk,"chunk_index":0,"locator":"p1","excerpt":raw}])
    prepared = PreparedRequest("v1", tuple(NOTICES), False, False, "f"*64,
                               snapshot, datetime.now(timezone.utc))
    payload = AssistantQuestion(question="Сколько баллов даёт экзамен?", locale="en", document_id=str(doc))

    def prepare(**kw):
        events.append("prepare")
        assert kw["payload"].locale == "ru"
        return prepared

    def claim(**kw):
        events.append("claim")
        assert kw["payload"].locale == "ru"
        return operation, "pending", True

    monkeypatch.setattr(sut, "prepare_request", prepare)
    monkeypatch.setattr(sut, "claim_prepared", claim)

    class Runtime:
        def __init__(self, **kw):
            self.marked = set()

        def revalidate(self, provider):
            events.append(("revalidate",provider))

        def begin(self, request):
            events.append(("hold",request.provider))
            return request.provider

        def mark(self, attempt, request):
            assert attempt == request.provider
            self.marked.add(attempt)
            events.append(("mark-committed",attempt))

        def abandon_before_send(self, attempt):
            events.append(("abandon",attempt))
            assert attempt not in self.marked

        def settle_failed(self, attempt, result, *, definite_rejection, latency_ms):
            assert attempt in self.marked and result.content is None
            events.append(("settlement",attempt,result.error_class,definite_rejection))

        def terminal(self, code):
            events.append(("terminal",code))

        def replay(self, existing):
            events.append(("replay",existing.state))
            raise AssistantFailure("send_pending")

        def cooldown(self, provider, seconds):
            events.append(("cooldown",provider,seconds))

        def disable(self, provider):
            events.append(("disable",provider))

    def routes_factory(**kw):
        events.append("routes")
        assert json.loads(kw["user"])["syllabus_text"] == raw
        assert json.loads(kw["user"])["question"] == payload.question
        assert json.loads(kw["user"])["locale"] == "ru"
        assert "recent_context" not in json.loads(kw["user"])
        prompt = PromptEnvelope(kw["system"],kw["user"],100,50)
        routes = {}
        for provider,model in {"openrouter": OR, "cloudflare": CF}.items():
            policy = RoutePolicy(provider,model,provider,True,True,True,1024,2048,100,int(time.time())+3600)
            def bind(p=policy):
                return WireRequest(p.provider,p.model,"https://fixture.invalid",{}, {}, p, prompt)
            def parse(r,p):
                return ProviderResult(p.provider,p.model,
                    finish_reason="stop" if r.status_code == 200 else None,
                    content='{"status":"social","claims":[],"note":""}' if r.status_code == 200 else None,
                    error_class=r.error_class, retry_after_seconds=r.retry_after_seconds)
            routes[provider] = ProviderRoute(policy,prompt,bind,parse)
        return routes

    def publish(**kw):
        events.append(("atomic-publish",kw["checked"].provider))
        assert kw["payload"].locale == "ru" and kw["checked"].body.status == "social"
        return AssistantMessage(id=operation,role="assistant",text="Здравствуйте",locale=kw["payload"].locale,
            kind="insufficient",citations=[],outcome="social",provider=kw["checked"].provider,
            model=kw["checked"].model)

    monkeypatch.setattr(sut, "publish_external", publish)
    return events, dict(actor=str(actor),key=key,thread_id=thread_id,payload=payload), Runtime, routes_factory


def test_service_closed_by_default_no_prepare_or_sender(lab):
    events, args, Runtime, factory = lab
    svc = sut.SynchronousAssistant(NOTICES, factory, hooks_factory=Runtime, send=lambda *_: pytest.fail("HTTP"))
    with pytest.raises(AssistantFailure) as exc:
        svc.ask(**args)
    assert exc.value.code == "assistant_disabled" and not events


def test_service_mark_then_fallback_then_atomic_success(lab):
    events,args,Runtime,factory = lab
    def send(request, **kwargs):
        events.append(("HTTP",request.provider))
        if request.provider == "openrouter":
            return WireReply(429,retry_after_seconds=7,error_class="rate_limit")
        return WireReply(200, {})
    svc = sut.SynchronousAssistant(NOTICES, factory, hooks_factory=Runtime, enabled=True, send=send)
    answer = svc.ask(**args)
    assert answer.provider == "cloudflare" and answer.locale == "ru"
    assert [event for event in events if isinstance(event,tuple) and event[0] != "revalidate"] == [
        ("hold","openrouter"),("mark-committed","openrouter"),("HTTP","openrouter"),
        ("settlement","openrouter","rate_limit",True),("cooldown","openrouter",7),
        ("hold","cloudflare"),("mark-committed","cloudflare"),("HTTP","cloudflare"),
        ("atomic-publish","cloudflare")]


@pytest.mark.parametrize("failure", [RoutingStop("assistant_consent_required"), RuntimeError("ambiguous marker")])
def test_marker_denial_or_unknown_commit_never_sends(lab, failure):
    events,args,Runtime,factory = lab
    class Blocked(Runtime):
        def mark(self, attempt, request):
            events.append(("mark-denied",attempt))
            raise failure
    svc = sut.SynchronousAssistant(NOTICES, factory, hooks_factory=Blocked, enabled=True,
                                   send=lambda *_args,**_kw: pytest.fail("HTTP"))
    with pytest.raises(AssistantFailure) as exc:
        svc.ask(**args)
    assert exc.value.code == ("assistant_consent_required" if isinstance(failure, RoutingStop) else "send_pending")
    assert ("hold","openrouter") in events and ("hold","cloudflare") not in events
    assert ("abandon","openrouter") in events if isinstance(failure,RoutingStop) else ("replay","pending") in events


def test_ambiguous_network_terminal_and_no_fallback(lab):
    events,args,Runtime,factory = lab
    def send(request, **kwargs):
        events.append(("HTTP",request.provider))
        raise TimeoutError()
    svc = sut.SynchronousAssistant(NOTICES, factory, hooks_factory=Runtime, enabled=True, send=send)
    with pytest.raises(AssistantFailure) as exc:
        svc.ask(**args)
    assert exc.value.code == "assistant_unavailable"
    assert ("settlement","openrouter","uncertain",False) in events
    assert ("terminal","uncertain") in events and ("hold","cloudflare") not in events


def test_duplicate_key_goes_to_readback_only(lab, monkeypatch):
    events,args,Runtime,factory = lab
    monkeypatch.setattr(sut,"prepare_request",lambda **_kw:ExistingOperation("succeeded",uuid4()))
    svc = sut.SynchronousAssistant(NOTICES, factory, hooks_factory=Runtime, enabled=True,
                                   send=lambda *_args,**_kw: pytest.fail("HTTP"))
    with pytest.raises(AssistantFailure) as exc:
        svc.ask(**args)
    assert exc.value.code == "send_pending" and events == [("replay","succeeded")]


def test_catalog_cannot_shorten_syllabus(lab):
    events,args,Runtime,factory = lab
    def altered(**kw):
        routes = factory(**kw)
        route = routes["openrouter"]
        routes["openrouter"] = replace(route,prompt=replace(route.prompt,user='{"syllabus_text":"shortened"}'))
        return routes
    svc = sut.SynchronousAssistant(NOTICES, altered, hooks_factory=Runtime, enabled=True,
                                   send=lambda *_args,**_kw: pytest.fail("HTTP"))
    with pytest.raises(AssistantFailure) as exc:
        svc.ask(**args)
    assert exc.value.code == "assistant_unavailable" and "claim" not in events
