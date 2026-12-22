"""Only local synthetic inputs; no DB, browser or provider."""
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from types import MappingProxyType, SimpleNamespace
from uuid import UUID

import pytest

from backend.app.data.assistant_pg import PreparedRequest
from backend.app.routes.v2.assistant import AssistantFailure, AssistantQuestion
from backend.app.services.assistant import preview_fixture_v2 as fixture
from backend.app.services.assistant.audience import SYNTHETIC_CANARY_QUESTIONS
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.orchestrator import RoutingStop
from backend.app.services.assistant.prompt import SYSTEM, render
from backend.app.services.assistant.routing_v2 import SyntheticRoutingPlan

OWNER = "22222222-2222-4222-8222-222222222222"
OTHER = "33333333-3333-4333-8333-333333333333"
REF = "abcdefghijklmnopqrst"
COMMIT = "a" * 40
DOCUMENT = UUID(int=77)
NOW = 1797948000
WHEN = datetime.fromtimestamp(NOW, timezone.utc)
HELLO = "This is fictional QA evidence."
ORIGINAL = sha256(b"synthetic bytes").hexdigest()
EXTRACTED = sha256(HELLO.encode()).hexdigest()


def env():
    return {
        "VERCEL": "1", "VERCEL_ENV": "preview", "VERCEL_TARGET_ENV": "preview",
        "VERCEL_GIT_COMMIT_REF": "integration/smartcampus-course-ai-v2", "VERCEL_GIT_COMMIT_SHA": COMMIT,
        "SMARTCAMPUS_RELEASE_MODE": "workspace", "SMARTCAMPUS_WORKSPACE_SERVICE": "1", "SMARTCAMPUS_WORKSPACE_AUTH": "1",
        "SMARTCAMPUS_PREVIEW_SUPABASE_REF": REF, "SMARTCAMPUS_SUPABASE_URL": f"https://{REF}.supabase.co",
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE": "protected-synthetic-v2",
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER": OWNER, "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_SHA": COMMIT,
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL": str(NOW + 20),
    }


def payload(**changes):
    return AssistantQuestion.model_validate({
        "question": fixture.QUESTION, "document_id": str(DOCUMENT), "locale": "en", **changes,
    })


def source(*, original=ORIGINAL, text=HELLO, manifest=True):
    rows = [{"chunk_id": UUID(int=10), "chunk_index": 0, "locator": "paragraph:3", "excerpt": text}]
    agreed = {"expected_chunk_count": 1, "expected_text_sha256": sha256(text.encode()).hexdigest()} if manifest else {}
    return assemble_context(DOCUMENT, rows, source_sha256=original, **agreed)


def prepared(*, document=None, **changes):
    base = PreparedRequest("safe", ("cloudflare.qa",), False, False, "a" * 64, document or source(),
                           WHEN, True, None, "allowlist", True)
    return replace(base, **changes)


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(fixture, "_FIXTURES", MappingProxyType({
        EXTRACTED: fixture.FixturePin(ORIGINAL, EXTRACTED, 1),
    }))
    gate = fixture.held_preview_v2_fixture_guard(env(), clock=lambda: NOW)
    assert gate and gate.ready(OWNER)
    return gate


@pytest.mark.parametrize(("key", "value"), [
    ("VERCEL_ENV", "production"),
    ("VERCEL_TARGET_ENV", "custom"),
    ("VERCEL_GIT_COMMIT_REF", "main"),
    ("VERCEL_GIT_COMMIT_SHA", "b" * 40),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_SHA", None),
    ("SMARTCAMPUS_PRODUCTION_SUPABASE_REF", REF),
    ("SMARTCAMPUS_PRODUCTION_WORKSPACE", "1"),
    ("SMARTCAMPUS_SUPABASE_URL", "https://other.supabase.co"),
    ("SMARTCAMPUS_WORKSPACE_AUTH", "0"),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_GATE", "protected-synthetic-v1"),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE", None),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER", "00000000-0000-0000-0000-000000000000"),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER", "not-a-uuid"),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL", str(NOW)),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL", str(NOW + 10801)),
])
def test_wrong_or_missing_server_pin_holds(key, value):
    assert fixture.held_preview_v2_fixture_guard({**env(), key: value}, clock=lambda: NOW) is None


def test_clock_or_live_env_change_requires_a_new_reviewed_guard():
    clock, values = [NOW], env()
    gate = fixture.held_preview_v2_fixture_guard(values, clock=lambda: clock[0])
    assert gate.ready(OWNER)
    assert not gate.ready(OTHER)
    values["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER"] = OTHER
    assert not gate.ready(OWNER)
    assert not gate.ready(OTHER)
    values["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER"] = OWNER
    clock[0] = NOW + 20
    assert not gate.ready(OWNER)
    assert OWNER not in repr(gate)


def test_v1_and_production_canary_set_is_not_widened():
    assert fixture.QUESTION not in SYNTHETIC_CANARY_QUESTIONS
    assert "What does the final line say about the capstone?" in SYNTHETIC_CANARY_QUESTIONS


@pytest.mark.parametrize("case", [
    "original", "text", "manifest", "unintroduced_document", "untagged", "non_syllabus", "rollout",
    "production", "recent", "tasks", "wrong_question", "recent_payload", "wrong_actor", "missing_epoch",
])
def test_source_and_request_bound_before_routing(live, case):
    actor, req, draft = OWNER, payload(), prepared()
    variants = {
        "original": lambda: prepared(document=source(original="f" * 64)),
        "text": lambda: prepared(document=source(text="Different synthetic text.")),
        "manifest": lambda: prepared(document=source(manifest=False)),
        "untagged": lambda: prepared(synthetic_approved=False),
        "non_syllabus": lambda: prepared(declared_syllabus=False),
        "rollout": lambda: prepared(rollout="all"),
        "production": lambda: prepared(production_scope=True),
        "recent": lambda: prepared(include_recent_context=True),
        "tasks": lambda: prepared(include_tasks=True),
        "missing_epoch": lambda: prepared(consent_epoch=None),
    }
    if case in variants:
        draft = variants[case]()
    elif case == "unintroduced_document":
        req = payload(document_id=str(UUID(int=88)))
    elif case == "wrong_question":
        req = payload(question="Please summarize this syllabus.")
    elif case == "recent_payload":
        req = payload(include_recent_context=True)
    else:
        actor = OTHER
    assert not live.allows_prepared(actor, req, draft)
    assert live.allows_prepared(OWNER, payload(), prepared())


@pytest.mark.parametrize("change", ["extra_fields", "body", "question", "locale", "system", "original", "actor", "duplicate"])
def test_denied_catalog_never_looks_up_a_provider(change, live):
    runs = []

    def base(**kwargs):
        runs.append(kwargs)
        return SyntheticRoutingPlan({})

    system, user = render(full_text=HELLO, question=fixture.QUESTION, locale="en", now=WHEN)
    draft, actor = prepared(), OWNER
    args = json.loads(user)
    if change == "extra_fields":
        args["syllabus_reference_lines"] = [[1, 1]]
    elif change == "body":
        args["syllabus_text"] = "Different synthetic text."
    elif change == "question":
        args["question"] = "What is the final exam weight?"
    elif change == "locale":
        args["locale"] = "ru"
    elif change == "system":
        system = "different"
    elif change == "original":
        draft = prepared(document=source(original="f" * 64))
    elif change == "actor":
        actor = OTHER
    serialized = json.dumps(args)
    if change == "duplicate":
        serialized = serialized[:-1] + ', "question":' + json.dumps(fixture.QUESTION) + '}'
    wrap = live.wrap_catalog(base)
    assert not wrap(actor=actor, prepared=draft, system=system, user=serialized, deadline=1).routes
    assert runs == []
    assert isinstance(wrap(actor=OWNER, prepared=prepared(), system=SYSTEM, user=user, deadline=1),
                      SyntheticRoutingPlan)
    assert len(runs) == 1


def test_mark_and_post_response_revalidate_deny_expired_and_delegate_cleanup(live):
    events = []

    class Runtime:
        def revalidate(self, provider):
            events.append(provider)

        def begin(self, request):
            events.append("begin")
            return "attempt"

        def mark(self, attempt, request):
            events.append("mark")

        def abandon_before_send(self, attempt):
            events.append(attempt)

    route = live.wrap_runtime(lambda **_: Runtime())(actor=OWNER, payload=payload(), prepared=prepared())
    assert route.begin("synthetic-request") == "attempt"
    live._env["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE"] = ""
    with pytest.raises(RoutingStop, match="assistant_disabled"):
        route.mark("attempt", "synthetic-request")
    with pytest.raises(RoutingStop, match="assistant_disabled"):
        route.revalidate("cloudflare")
    route.abandon_before_send("attempt")
    assert events == ["begin", "attempt"]


def test_held_service_preserves_revocation_and_requires_question_before_any_call(live):
    events = []

    class Service:
        def status(self, **kw):
            events.append(("status", kw["actor"]))
            return "status"

        def consent(self, **kw):
            events.append(("consent", kw["payload"].accepted))
            return "consent"

        def ask(self, **_):
            events.append(("ask",))
            return "grounded"

    engine = fixture.HeldPreviewV2Assistant(live, Service(), Service())
    req = payload()
    assert engine.ask(actor=OWNER, key="opaque", thread_id="opaque", payload=req) == "grounded"
    disallowed = SimpleNamespace(accepted=True, include_recent_context=False, include_tasks=False)
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        engine.consent(actor=OTHER, key="opaque", payload=disallowed)
    live._env["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE"] = ""
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        engine.ask(actor=OWNER, key="opaque", thread_id="opaque", payload=req)
    assert engine.status(actor=OWNER) == "status"
    revoked = SimpleNamespace(accepted=False, include_recent_context=False, include_tasks=False)
    assert engine.consent(actor=OWNER, key="opaque", payload=revoked) == "consent"
    assert events == [("ask",), ("status", OWNER), ("consent", False)]
