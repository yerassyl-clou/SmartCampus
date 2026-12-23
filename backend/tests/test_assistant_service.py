"""Synchronous service tests with real orchestration and injected external boundaries."""
from dataclasses import replace
from datetime import datetime, timezone
import json
import time
from uuid import uuid4

import pytest

from backend.app.data.assistant_follow_up_pg import FollowUpReferences
from backend.app.data.assistant_pg import ExistingOperation, PreparedRequest, RecipientNotice
from backend.app.routes.v2.assistant import AssistantFailure, AssistantMessage, AssistantQuestion
from backend.app.services.assistant import service as sut
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.contracts import PromptEnvelope, ProviderResult, RoutePolicy, WireReply, WireRequest
from backend.app.services.assistant.orchestrator import ProviderRoute, RoutingSkip, RoutingStop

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


def test_cloudflare_is_first_send_while_openrouter_is_on_durable_cooldown(lab):
    events,args,Runtime,factory = lab

    class Backoff(Runtime):
        def revalidate(self, provider):
            super().revalidate(provider)
            if provider == "openrouter":
                raise RoutingSkip("cooldown")

    def send(request, **kwargs):
        events.append(("HTTP",request.provider))
        return WireReply(200, {})
    answer = sut.SynchronousAssistant(NOTICES, factory, hooks_factory=Backoff, enabled=True, send=send).ask(**args)
    assert answer.provider == "cloudflare"
    assert [(kind,p) for kind,p,*_ in (event for event in events if isinstance(event,tuple))
            if kind in ("hold","HTTP","atomic-publish")] == [
        ("hold","cloudflare"), ("HTTP","cloudflare"), ("atomic-publish","cloudflare"),
    ]


@pytest.mark.parametrize("preflight_reason,public_code,receipt_code", [
    (None,"assistant_provider_limit","provider_limit"),
    ("skipped_limit","assistant_provider_limit","provider_limit"),
    ("skipped_context_limit","context_too_large","provider_context_limit"),
    ("skipped_minute_limit","assistant_provider_minute_limit","provider_minute_limit"),
    ("skipped_daily_limit","assistant_provider_daily_limit","provider_daily_limit"),
])
def test_single_provider_limit_has_distinct_frontend_state(lab, preflight_reason, public_code, receipt_code):
    preflight_cap = preflight_reason is not None
    events,args,Runtime,factory = lab

    class Caps(Runtime):
        def begin(self, request):
            if preflight_cap:
                raise RoutingSkip(preflight_reason)
            return super().begin(request)

    def one_route(**kw):
        return {"cloudflare":factory(**kw)["cloudflare"]}

    def send(request, **kwargs):
        assert not preflight_cap
        events.append(("HTTP",request.provider))
        return WireReply(429,retry_after_seconds=7,error_class="rate_limit")

    service = sut.SynchronousAssistant({"synthetic-cf": NOTICES["synthetic-cf"]}, one_route,
                                       hooks_factory=Caps, enabled=True, send=send)
    with pytest.raises(AssistantFailure) as exc:
        service.ask(**args)
    assert exc.value.code == public_code
    assert exc.value.retry_after_seconds == (None if preflight_cap else 7)
    assert ("terminal",receipt_code) in events and ("hold","openrouter") not in events
    assert (("HTTP","cloudflare") in events) is not preflight_cap


@pytest.mark.parametrize("failure", [RoutingStop("assistant_consent_required"),
    RoutingStop("assistant_follow_up_changed"), RuntimeError("ambiguous marker")])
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
    assert exc.value.code == (str(failure) if isinstance(failure, RoutingStop) else "send_pending")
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
    assert exc.value.code == "assistant_delivery_uncertain"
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


def test_follow_up_adds_only_verified_numeric_hints_to_provider_wire(lab, monkeypatch):
    events,args,Runtime,factory = lab
    prior = uuid4()
    original_prepare = sut.prepare_request
    def prepare(**kwargs):
        prepared = original_prepare(**kwargs)
        return replace(prepared, include_recent_context=True,
                       follow_up_refs=FollowUpReferences(prior, ((1, 2),)))
    monkeypatch.setattr(sut,"prepare_request",prepare)
    def send(request, **_kwargs):
        data = json.loads(request.prompt.user)
        assert data["syllabus_reference_lines"] == [[1, 2]]
        assert set(data) == {"locale","today_almaty","question","syllabus_text","syllabus_reference_lines"}
        for ident in (args["actor"],args["key"],args["thread_id"],args["payload"].document_id,prior):
            assert str(ident) not in request.prompt.user
        return WireReply(200,{})
    args["payload"] = args["payload"].model_copy(update={"include_recent_context":True})
    svc = sut.SynchronousAssistant(NOTICES,factory,hooks_factory=Runtime,enabled=True,send=send)
    assert svc.ask(**args).provider == "openrouter"


def test_runtime_admits_only_the_exact_source_ranges():
    from backend.app.data.assistant_pg import _hash
    from backend.app.data.assistant_runtime_pg import ExternalRuntime
    from backend.app.services.assistant.prompt import render
    from backend.app.services.assistant.providers.openrouter import build_request

    actor, key, thread, doc, chunk, prior, operation = [uuid4() for _ in range(7)]
    at = datetime.now(timezone.utc)
    raw = "Course overview\nFinal exam 40%\nLast syllabus line"
    snapshot = assemble_context(doc, [{"id":chunk,"chunk_index":0,"locator":"p1","excerpt":raw}])
    question = AssistantQuestion(question="What about it?",locale="en",document_id=str(doc),include_recent_context=True)
    fingerprint = _hash(["POST",f"/api/v2/threads/{thread}/assistant/messages",question.model_dump(mode="json")])
    prepared = PreparedRequest("v1",tuple(NOTICES),True,False,fingerprint,snapshot,at,
                               follow_up_refs=FollowUpReferences(prior,((2,2),)))
    runtime = ExternalRuntime(actor=actor,key=key,operation=operation,thread=thread,payload=question,
                              prepared=prepared,approved_notices=NOTICES)
    system, user = render(full_text=raw,question=question.question,locale="en",now=at,
                          source_references=((2,2),))
    policy = RoutePolicy("openrouter",OR,"decart/fp4",True,True,True,1024,2048,100,int(at.timestamp())+60)
    def request(text):
        return build_request(PromptEnvelope(system,text,100,50),policy,secret="fixture",
                             now=int(at.timestamp()),schema={"type":"object"})
    assert runtime._check_wire(request(user)) == json.loads(user)["today_almaty"]
    for refs in ([[1,2]], [[2.0,2]], [[2,True]], [[2,"text"]]):
        wrong = {**json.loads(user),"syllabus_reference_lines":refs}
        with pytest.raises(RoutingStop, match="^assistant_follow_up_changed$"):
            runtime._check_wire(request(json.dumps(wrong)))
    with pytest.raises(RoutingStop):
        runtime._check_wire(request(json.dumps({**json.loads(user),"recent_context":["not allowed"]})))
    without_refs = replace(prepared, follow_up_refs=None)
    ordinary_ai = ExternalRuntime(actor=actor,key=key,operation=operation,thread=thread,payload=question,
                                  prepared=without_refs,approved_notices=NOTICES)
    with pytest.raises(RoutingStop):
        ordinary_ai._check_wire(request(user))


def test_production_service_holds_same_pin_through_prepare_runtime_and_publish(lab,monkeypatch):
    from backend.app.data.assistant_release_pg import ReleaseSequencePin

    events,args,Runtime,factory = lab
    pin = ReleaseSequencePin("dpl_" + "D"*24, 31, 12, 4_100_000_000)
    observed = []
    claim, publish = sut.claim_prepared, sut.publish_external

    def verify(stage, prepared):
        assert prepared.production_scope is True and prepared.release_pin is pin
        observed.append(stage)

    def check_claim(**kw):
        verify("claim",kw["prepared"])
        return claim(**kw)

    class CheckedRuntime(Runtime):
        def __init__(self, **kw):
            verify("runtime",kw["prepared"])
            super().__init__(**kw)

    def check_publish(**kw):
        verify("publication",kw["prepared"])
        return publish(**kw)

    monkeypatch.setattr(sut,"claim_prepared",check_claim)
    monkeypatch.setattr(sut,"publish_external",check_publish)
    off = sut.SynchronousAssistant(NOTICES,factory,hooks_factory=CheckedRuntime,enabled=True,
                                   production_scope=True,send=lambda **_opts:pytest.fail("missing pin"))
    with pytest.raises(AssistantFailure) as err:
        off.ask(**args)
    assert err.value.code == "assistant_disabled" and not events
    svc = sut.SynchronousAssistant(NOTICES,factory,hooks_factory=CheckedRuntime,enabled=True,
        production_scope=True,release_pin=pin,send=lambda *_a,**_kw:WireReply(200,{}))
    # Production prefers already-authorized Cloudflare to the optional OpenRouter.
    assert svc.ask(**args).provider == "cloudflare"
    assert observed == ["claim","runtime","publication"]
