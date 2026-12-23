"""All optional-route checks use mocks; no network, credentials, or live DB."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from runpy import run_path
import time
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.data import assistant_publish_pg, assistant_runtime_pg
from backend.app.data.assistant_pg import PreparedRequest, _hash
from backend.app.auth_v2 import require_actor
from backend.app.routes.v2 import application
from backend.app.routes.v2.assistant import ALMATY, AssistantMessage, AssistantQuestion, AssistantStatus, Recipient
from backend.app.services.assistant import preview_binding, preview_binding_v2, preview_fixture_v2, service
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant import optional_preview as m
from backend.app.services.assistant.contracts import PromptEnvelope, ProviderResult
from backend.app.services.assistant.orchestrator import RoutingStop
from backend.app.services.assistant.providers._http import WITHHELD_CREDENTIAL, send_once
from backend.app.services.assistant.validate import response_schema


_FAKE = "test-only-no-real-credential"
_ACTOR = str(UUID(int=1))
_DOC = UUID(int=2)
_KEY = UUID(int=3)
_THREAD = UUID(int=4)


def data(provider="zai"):
    candidate = m.CANDIDATES[provider]
    now = int(time.time())
    _, recipient, _, _ = m._ACTIVE[provider]
    return {
        "provider": provider, "model": candidate.model, "operator": candidate.operator, "recipient": recipient,
        "document_id": _DOC, "notice_version": provider + "-notice-current",
        "quota_scope": f"optional-v2-{provider}", "evidence_digest": "a" * 64,
        "key_sha256": sha256(_FAKE.encode()).hexdigest(), "verified_at": now - 1, "expires_at": now + 120,
        "max_input_tokens": 80_000, "max_output_tokens": 128, "context_tokens": 200_000,
    }


def profile(provider="zai"):
    p = data(provider)
    return m._profile(p, time.time(), p["expires_at"])


def frame(p):
    adapter = m._ACTIVE[p.provider][0]
    return adapter.build_request(PromptEnvelope("synthetic system", '{"synthetic":"ORBIT-317"}', 32, 128),
                                 p.policy(), secret=WITHHELD_CREDENTIAL, now=int(time.time()), schema=response_schema())


def env(p, **extra):
    v = {
        "VERCEL": "1", "VERCEL_ENV": "preview", "VERCEL_TARGET_ENV": "preview",
        "VERCEL_GIT_COMMIT_REF": "integration/smartcampus-course-ai-v2", "VERCEL_GIT_COMMIT_SHA": "b" * 40,
        "VERCEL_DEPLOYMENT_ID": "dpl_testonlyfixture",
        "SMARTCAMPUS_RELEASE_MODE": "workspace", "SMARTCAMPUS_WORKSPACE_SERVICE": "1",
        "SMARTCAMPUS_WORKSPACE_AUTH": "1", "SMARTCAMPUS_PREVIEW_SUPABASE_REF": "a" * 20,
        "SMARTCAMPUS_SUPABASE_URL": "https://" + "a" * 20 + ".supabase.co",
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE": "protected-synthetic-v2",
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER": _ACTOR,
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_SHA": "b" * 40,
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL": str(p["expires_at"]),
        "SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE": "protected-synthetic-revocation-v1",
        m.GATE_ENV: m.GATE, m._permit_env("zai"): "a" * 64, m._permit_env("axforge"): "b" * 64,
    }
    v.update(extra)
    return v


@pytest.mark.parametrize("provider", ["zai", "axforge"])
def test_optional_exact_route_and_one_shot_after_mark(provider):
    p = profile(provider)
    lane = m._CommittedLane(profile=p, ready=lambda: True, env={m._ACTIVE[provider][2]: _FAKE})
    request = frame(p)
    calls = []
    def reply(http_request):
        calls.append(http_request)
        assert http_request.headers["Authorization"] == "Bearer " + _FAKE
        assert json.loads(http_request.content) == request.payload
        return httpx.Response(200, json={"ok": True})
    transport = httpx.MockTransport(reply)
    assert send_once(request, timeout_seconds=1, transport=transport).error_class == "skipped_policy"
    assert lane.send(request, timeout_seconds=1, transport=transport).delivery_uncertain
    assert not calls
    lane.committed(request, m._fingerprint(request))
    assert lane.send(request, timeout_seconds=1, transport=transport).status_code == 200
    assert lane.send(request, timeout_seconds=1, transport=transport).delivery_uncertain
    assert len(calls) == 1
    assert str(calls[0].url) == request.url


@pytest.mark.parametrize("why", ["wrong_key", "no_key", "not_ready", "wire_changed", "other_object", "deadline"])
def test_mark_never_grants_a_second_or_different_send(why):
    p = profile()
    key = "wrong" if why == "wrong_key" else None if why == "no_key" else _FAKE
    lane = m._CommittedLane(profile=p, ready=lambda: why != "not_ready", env={"ZAI_API_KEY": key})
    request = frame(p)
    lane.committed(request, m._fingerprint(request))
    if why == "wire_changed":
        request.payload["messages"][1]["content"] = "changed"
    elif why == "other_object":
        request = replace(request)
    def unreachable(**_):
        pytest.fail("not permitted to send")
    intercept = httpx.MockTransport(lambda _: unreachable())
    assert lane.send(request, timeout_seconds=0 if why == "deadline" else 1, transport=intercept).delivery_uncertain
    assert lane._marked.get() is None


@pytest.mark.parametrize(("field", "bad"), [
    ("provider", "gemini"), ("provider", "openrouter"), ("model", "glm-4.7-flashx"),
    ("recipient", "cloudflare.glm47.flash.v2qa"), ("operator", "Some other route"),
    ("quota_scope", "ordinary"), ("document_id", "unbound"), ("notice_version", "/unsafe"),
    ("key_sha256", "not-a-digest"), ("max_input_tokens", 80_001),
    ("max_output_tokens", 2001), ("context_tokens", 1), ("expires_at", 0),
])
def test_proof_fails_closed(field, bad):
    p = data()
    p[field] = bad
    assert m._profile(p, time.time(), int(time.time()) + 120) is None


@pytest.mark.parametrize("change", [
    {"VERCEL_ENV": "production"}, {"VERCEL_TARGET_ENV": "production"},
    {"VERCEL_DEPLOYMENT_ID": "missing"}, {"VERCEL_GIT_COMMIT_SHA": "c" * 40},
    {"SMARTCAMPUS_ASSISTANT_PREVIEW_GATE": ""},
    {"SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE": ""},
    {m.GATE_ENV: "missing"},
    {m._permit_env("zai"): "missing", m._permit_env("axforge"): "missing"},
    {m._permit_env("axforge"): "a" * 64},
])
def test_wrong_host_or_conflicting_gate_unmounted(change):
    assert m.optional_preview_assistant(env(data(), **change)) is None


@pytest.mark.parametrize("provider", ["zai", "axforge"])
def test_catalog_rejects_real_and_mismatched_recipient(provider):
    p = profile(provider)
    valid = {"production_scope": False, "synthetic_approved": True, "recipient_ids": (p.recipient,),
             "notice_version": p.notice_version, "source": SimpleNamespace(document_id=_DOC)}
    args = {"system": "sys", "user": "synthetic"}
    for patch in [{"production_scope": True}, {"synthetic_approved": False},
                  {"recipient_ids": ("wrong",)}, {"recipient_ids": (p.recipient, "other")},
                  {"notice_version": "stale"}, {"source": SimpleNamespace(document_id=UUID(int=90))}]:
        assert not m._routes(p, lambda: True, prepared=SimpleNamespace(**(valid | patch)), **args).routes
    chosen = m._routes(p, lambda: True, prepared=SimpleNamespace(**valid), **args)
    assert not chosen.allow_fallback and tuple(chosen.routes) == (provider,)
    reserved = chosen.routes[provider].prompt.input_tokens
    base = m.cloudflare.utf8_token_bound(args["system"], args["user"])
    assert reserved == base if provider == "zai" else reserved > base


@pytest.mark.parametrize("outcome,commit", [("ok", True), ("ok", False), ("already_marked", True),
                                                 ("route_unverified", True)])
def test_mark_requires_exact_success_after_commit(monkeypatch, outcome, commit):
    p = profile()
    r = frame(p)
    log = []
    lane = SimpleNamespace(committed=lambda req, fp: log.append(("armed", req, fp)))
    runtime = object.__new__(m._OptionalRuntime)
    runtime.actor, runtime.operation = UUID(int=1), UUID(int=2)
    runtime._profile, runtime._lane = p, lane
    runtime._binding = ("dpl_test", "b" * 40, "a" * 20, p.quota_scope, p.evidence_digest, "a" * 64)
    runtime._reserved_fingerprint = m._fingerprint(r)
    runtime.prepared = SimpleNamespace(notice_version="test", source=SimpleNamespace(fingerprint="c" * 64))
    runtime._check_wire, runtime._configure_timeout, runtime._lock = lambda _: "day", lambda _: None, lambda _: None
    runtime._wire_day, runtime._check_current = lambda *_: None, lambda *_, **__: None
    class DB:
        def execute(self, sql, bindings):
            assert "assistant_optional_preview_mark" in sql and len(bindings) == 13
            return SimpleNamespace(fetchone=lambda: {"outcome": outcome})
    @contextmanager
    def tx(*_, **__):
        yield DB()
        if not commit:
            raise RuntimeError("lost commit")
        log.append(("committed",))
    monkeypatch.setattr(m, "transaction", tx)
    attempt = m.ExternalAttempt(runtime.operation, p.provider, p.model, r)
    if outcome == "ok" and commit:
        runtime.mark(attempt, r)
        assert [x[0] for x in log] == ["committed", "armed"]
    else:
        with pytest.raises((RoutingStop, RuntimeError)):
            runtime.mark(attempt, r)
        assert not any(x[0] == "armed" for x in log)


def test_positive_mount_proof_and_unsupported_default():
    p = data()
    assert m.optional_preview_assistant(env(p)) is not None
    assert m.optional_preview_assistant({}) is None


@pytest.mark.parametrize("production_scope,synthetic,fixture,accounted", [
    (True, True, object(), True), (False, False, object(), True),
    (False, True, None, True), (False, True, object(), False),
])
def test_publication_denies_optional_unless_synthetic_and_accounted(production_scope, synthetic, fixture, accounted):
    prepared = SimpleNamespace(production_scope=production_scope, synthetic_approved=synthetic,
                              preview_fixture_guard=fixture, recipient_ids=("zai.glm47.flash.v2qa",))
    with pytest.raises(m.AssistantFailure):
        assistant_publish_pg.validate_delivery(prepared, None, ProviderResult(
            "zai", "glm-4.7-flash", finish_reason="stop", content="test", usage_known=accounted,
            input_tokens=10, output_tokens=5,
        ))


@pytest.mark.parametrize(("known", "inp", "out"), [(False, None, None), (True, 33, 128), (True, 32, 129),
                                                    (True, 0, 1), (True, 1, 0)])
def test_unknown_or_excess_usage_becomes_uncertain(known, inp, out):
    p = profile()
    result = ProviderResult(p.provider, p.model, finish_reason="stop", content="synthetic",
                            usage_known=known, input_tokens=inp, output_tokens=out)
    used = m._check_usage(result, frame(p).prompt)
    assert used.delivery_uncertain and used.error_class == "uncertain" and used.content is None


def test_optional_plan_rejects_fallback_or_a_second_candidate():
    p = profile()
    prepared = SimpleNamespace(production_scope=False, synthetic_approved=True, recipient_ids=(p.recipient,),
                               notice_version=p.notice_version, source=SimpleNamespace(document_id=_DOC))
    selected = m._routes(p, lambda: True, prepared=prepared, system="system", user="synthetic")
    with pytest.raises(ValueError, match="route_unverified"):
        m.SyntheticRoutingPlan(selected.routes, allow_fallback=True)
    with pytest.raises(ValueError, match="route_unverified"):
        m.SyntheticRoutingPlan({**selected.routes, "cloudflare": object()})


@pytest.mark.parametrize("provider", ["zai", "axforge"])
@pytest.mark.parametrize("cost,expected", [(0, True), ("0.00", True), ("NaN", False), (0.01, False)])
def test_optional_cost_and_exact_identity_check(provider, cost, expected):
    p = profile(provider)
    assert m._response_consistent_with_free_route(m.WireReply(200, {"model": p.model, "usage": {"cost": cost}}), p) is expected
    assert not m._response_consistent_with_free_route(m.WireReply(200, {"model": "changed"}), p)
    assert not m._response_consistent_with_free_route(m.WireReply(429, {"total_cost": 1}), p)
    assert not m._response_consistent_with_free_route(m.WireReply(200, {"model": p.model,
        "usage": {"completion_tokens_details": {"reasoning_tokens": 1}}}), p)
    assert not m._response_consistent_with_free_route(m.WireReply(200, {"model": p.model,
        "choices": [{"message": {"reasoning_content": "unexpected"}}]}), p)


def _cloudflare_profile(now):
    return {
        "recipient_id": preview_binding_v2.QA_RECIPIENT, "provider": "cloudflare",
        "model": "@cf/zai-org/glm-4.7-flash", "operator": "Cloudflare", "expected_account_id": "b" * 32,
        "privacy_summary": preview_binding_v2.PRIVACY_SUMMARY, "evidence_digest": "d" * 64,
        "verified_at": now - 10, "expires_at": now + 50, "max_input_tokens": 80_000,
        "context_tokens": 131_072, "max_output_tokens": 2_000, "account_free_verified": True,
        "synthetic_data_allowed": True, "token_bound_verified": True,
    }


@pytest.fixture
def combined_http(monkeypatch):
    now = int(time.time())
    values = env(data(), **{
        preview_binding_v2.PROOF_ENV: json.dumps(_cloudflare_profile(now)),
        # Individual test rows get created later with their own 120s TTL.
        # Keep the fixed deployment deadline beyond them on a second boundary.
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL": str(now + 600),
    })
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    current = {"row": None, "installed": True, "selects": 0, "after_read": None}
    events = []

    class Source:
        def execute(self, sql, bindings):
            if "to_regprocedure" in sql:
                assert bindings == (m._SELECT_SIGNATURE,)
                return SimpleNamespace(fetchone=lambda: {"installed": current["installed"]})
            assert sql == m._SELECT
            assert bindings == ("dpl_testonlyfixture", "b" * 40, "a" * 20)
            current["selects"] += 1
            row = current["row"]
            if current["after_read"] is not None:
                current["after_read"]()
            return SimpleNamespace(fetchall=lambda: [row] if row else [])

    @contextmanager
    def tx(actor, **_):
        assert actor == _ACTOR
        yield Source()

    def status(self, *, actor):
        events.append(("status", actor))
        now = datetime.now(timezone.utc)
        r = next(iter(self._approved_notices.values()))
        return AssistantStatus(server_time=now, resets_at=now, available=True,
                               recipients=[Recipient(provider=r.provider, model=r.model, operator=r.operator,
                                                     privacy_summary=r.summary)],
                               notice_version=r.provider + "-notice-current")

    def write_consent(db, *, actor, key, payload, approved_notices, **_):
        assert actor == _ACTOR and key == _KEY
        r = next(iter(approved_notices.values()))
        events.append(("accepted", r.provider, payload.notice_version))
        return status(SimpleNamespace(_approved_notices=approved_notices), actor=actor)

    def revoke(self, *, actor, key, payload):
        assert actor == _ACTOR and not payload.accepted
        events.append(("revoked", actor))
        return PreviewOff.status(self, actor=actor)

    class PreviewOff:
        def status(self, *, actor):
            now = datetime.now(timezone.utc)
            return AssistantStatus(server_time=now, resets_at=now)

    def ask(self, *, actor, key, thread_id, payload):
        assert actor == _ACTOR and key == _KEY and thread_id == _THREAD
        r = next(iter(self._approved_notices.values()))
        events.append(("asked", r.provider, payload.document_id))
        return AssistantMessage(id=key, role="assistant", text="Synthetic response", locale="en",
                                kind="insufficient", citations=[], outcome="social", provider=r.provider, model=r.model)

    monkeypatch.setattr(m, "transaction", tx)
    monkeypatch.setattr(service, "transaction", tx)
    monkeypatch.setattr(service, "_write_consent", write_consent)
    monkeypatch.setattr(service.SynchronousAssistant, "status", status)
    monkeypatch.setattr(service.SynchronousAssistant, "ask", ask)
    monkeypatch.setattr(preview_binding.PreviewRevocationAssistant, "status", PreviewOff.status)
    monkeypatch.setattr(preview_binding.PreviewRevocationAssistant, "consent", revoke)
    def open_mounted(actor=_ACTOR):
        app = run_path(application.__file__, run_name="backend.app.routes.v2.test_optional_application")["api"]
        app.dependency_overrides[require_actor] = lambda: actor
        return TestClient(app, raise_server_exceptions=True)
    return open_mounted, current, events


def _send(c, doc=_DOC):
    return c.post(f"/threads/{_THREAD}/assistant/messages", headers={"Idempotency-Key": str(_KEY)},
                  json={"question": m.QUESTION, "locale": "en", "document_id": str(doc)})


def _consent(c, provider, accepted=True):
    return c.post("/assistant/consent", headers={"Idempotency-Key": str(_KEY)},
                  json={"accepted": accepted, "notice_version": provider + "-notice-current"})


def test_one_real_api_mount_resolves_cloudflare_and_each_independent_provider(combined_http):
    opened, db, events = combined_http
    with opened() as c:
        mounted = c.app.state.bound_syllabus_assistant
        assert type(mounted) is m._CombinedPreviewAssistant
        for provider in ("cloudflare", "axforge", "zai"):
            db["row"] = {"route_state": "active", **data(provider)} if provider != "cloudflare" else None
            s = c.get("/assistant/status")
            assert s.status_code == 200
            recipients = s.json()["data"]["recipients"]
            assert len(recipients) == 1 and recipients[0]["provider"] == provider
            assert _consent(c, provider).status_code == 200
            assert _send(c).json()["data"]["provider"] == provider
            assert c.app.state.bound_syllabus_assistant is mounted
        assert [(e[0], e[1]) for e in events if e[0] in ("accepted", "asked")] == [
            (kind, provider) for provider in ("cloudflare", "axforge", "zai") for kind in ("accepted", "asked")
        ]


def test_real_api_revoked_invalid_and_wrong_doc_do_not_send_or_fall_through(combined_http):
    opened, db, events = combined_http
    with opened() as c:
        db["row"] = {"route_state": "active", **data("zai")}
        assert _send(c, UUID(int=12345)).json()["error"]["code"] == "assistant_disabled"
        assert _consent(c, "cloudflare").json()["error"]["code"] == "assistant_notice_changed"
        for invalid in ({"route_state": "revoked"},
                        {"route_state": "active", **data(), "expires_at": 1},
                        {"route_state": "active", **data(), "model": "new-model"}):
            db["row"] = invalid
            assert c.get("/assistant/status").json()["data"]["available"] is False
            assert _send(c).json()["error"]["code"] == "assistant_disabled"
        assert _consent(c, "stale", accepted=False).status_code == 200
        assert [e[0] for e in events] == ["revoked"]


@pytest.mark.parametrize("initial", ["cloudflare", "zai"])
def test_atomic_consent_refuses_pointer_changed_after_dispatch_selection(combined_http, initial):
    opened, db, events = combined_http
    db["row"] = None if initial == "cloudflare" else {"route_state": "active", **data("zai")}
    def change():
        db["after_read"] = None
        db["row"] = {"route_state": "active", **data("axforge")}
    db["after_read"] = change
    with opened() as c:
        assert _consent(c, initial).json()["error"]["code"] == "assistant_notice_changed"
    assert events == [] and db["selects"] == 2


def test_invalid_optional_config_does_not_mask_cloudflare(combined_http, monkeypatch):
    opened, db, events = combined_http
    monkeypatch.setenv(m._permit_env("zai"), "invalid")
    monkeypatch.setenv(m._permit_env("axforge"), "invalid")
    db["row"] = {"route_state": "active", **data()}
    with opened() as c:
        assert type(c.app.state.bound_syllabus_assistant) is preview_binding_v2._DiagnosedFixtureAssistant
        assert _send(c).json()["data"]["provider"] == "cloudflare"
    assert db["selects"] == 0 and events == [("asked", "cloudflare", _DOC)]


def test_absent_optional_migration_keeps_base_while_other_actor_is_never_selected(combined_http):
    opened, db, events = combined_http
    db["installed"] = False
    with opened() as c:
        assert _send(c).json()["data"]["provider"] == "cloudflare"
    with opened(str(UUID(int=999))) as c:
        assert _send(c).json()["error"]["code"] == "assistant_disabled"
    assert db["selects"] == 0 and events == [("asked", "cloudflare", _DOC)]


@pytest.mark.parametrize("provider", ["zai", "axforge"])
@pytest.mark.parametrize("outcome", ["success", "nonfree_receipt", "already_marked", "late_commit_loss"])
def test_real_api_engine_compiles_one_exact_send_after_sql_commit(monkeypatch, provider, outcome):
    selected = data(provider)
    values = env(selected, **{m._ACTIVE[provider][2]: _FAKE})
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    lines = (
        "Course objectives: This course teaches paper map reading.",
        "Assessment Breakdown", "Labs | 24%", "Project | 33%", "Final exam | 43%", "Total | 100%",
        "Project deadline: 20 May 2027.", "Final line: The capstone is a folded river basin poster.",
    )
    text = "\n".join(lines)
    original = sha256(b"local synthetic fixture").hexdigest()
    exact_text = sha256(text.encode()).hexdigest()
    pin = preview_fixture_v2.FixturePin(original, exact_text, len(lines))
    monkeypatch.setattr(preview_fixture_v2, "_FIXTURES", {exact_text: pin})
    source = assemble_context(_DOC, [
        {"chunk_id": UUID(int=100 + i), "chunk_index": i, "locator": f"paragraph:{i+1}", "excerpt": line}
        for i, line in enumerate(lines)
    ], source_sha256=original, expected_text_sha256=exact_text, expected_chunk_count=len(lines))
    from backend.app.services.assistant.outline_hints import outline_lines

    # This real optional composition must still send v8 even when the
    # source is eligible to produce v9 numeric locators for Cloudflare.
    assert outline_lines(source, question=m.QUESTION, locale="en") is not None
    operation = UUID(int=78)
    events, checked = [], []

    def prepare(*, key, thread_id, payload, preview_fixture_guard, **_):
        assert key == _KEY and thread_id == _THREAD and payload.document_id == _DOC
        fp = _hash(["POST", "/api/v2/threads/" + str(_THREAD) + "/assistant/messages", payload.model_dump(mode="json")])
        return PreparedRequest(selected["notice_version"], (selected["recipient"],), False, False, fp,
                               source, datetime.now(timezone.utc), True, None, "allowlist", True,
                               require_extraction_proof=False, preview_fixture_guard=preview_fixture_guard)

    class DB:
        phase = None
        def execute(self, sql, params=None):
            if "to_regprocedure" in sql:
                return SimpleNamespace(fetchone=lambda: {"installed": True})
            if sql == m._SELECT:
                return SimpleNamespace(fetchall=lambda: [{"route_state": "active", **selected}])
            if "to_char(clock_timestamp()" in sql:
                return SimpleNamespace(fetchone=lambda: {
                    "day": datetime.now(ALMATY).date().isoformat()})
            if "_preview_reserve(" in sql:
                assert params[:7] == (operation, provider, selected["model"], selected["operator"],
                                      selected["recipient"], selected["notice_version"], source.fingerprint)
                assert params[7] >= len(text) and params[8] == selected["max_output_tokens"]
                self.phase = "hold"
                return SimpleNamespace(fetchone=lambda: {"outcome": "ok"})
            if "_preview_mark(" in sql:
                self.phase = "mark"
                return SimpleNamespace(fetchone=lambda: {"outcome": outcome if outcome == "already_marked" else "ok"})
            if "_preview_settle(" in sql:
                assert params == (operation, provider, "uncertain", None, None, "uncertain", params[-1])
                self.phase = "uncertain"
                return SimpleNamespace(fetchone=lambda: {"outcome": "uncertain"})
            if "_preview_abandon(" in sql:
                self.phase = "abandon"
                expected = "already_marked" if outcome in ("already_marked", "late_commit_loss") else "abandoned"
                return SimpleNamespace(fetchone=lambda: {"outcome": expected})
            assert "set_config" in sql or "pg_advisory_xact_lock" in sql

    @contextmanager
    def tx(*args, **kw):
        db = DB()
        yield db
        if db.phase == "mark" and outcome == "late_commit_loss":
            raise m.AssistantFailure("assistant_unavailable")
        if db.phase is not None:
            events.append(db.phase + "-committed")

    async def simulate_one_external_response(request, seconds, transport):
        assert events == ["hold-committed", "mark-committed"]
        assert request.provider == provider and request.model == selected["model"] and seconds <= 24
        assert request.headers["Authorization"] == "Bearer " + _FAKE
        envelope = json.loads(request.payload["messages"][1]["content"])
        assert envelope["question"] == m.QUESTION and envelope["syllabus_text"] == text
        assert set(envelope) == {"locale", "today_almaty", "syllabus_text", "question"}
        events.append("exact-http-mock")
        answer = {"status": "grounded", "note": "",
                  "claims": [{"text": item, "quotes": [item]} for item in lines
                             if item not in (lines[1], "Total | 100%")]}
        return m.WireReply(200, {
            "model": selected["model"], "usage": {"prompt_tokens": 100, "completion_tokens": 25, "total_tokens": 125},
            "cost": "0.001" if outcome == "nonfree_receipt" else 0,
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(answer)}}],
        })

    def publish(**kw):
        result = kw["checked"]
        assert kw["operation"] == operation and result.provider == provider and result.body.status == "grounded"
        assert kw.get("preview_scope_guard") is not None
        checked.append(result)
        events.append("publication-mock")
        return AssistantMessage(id=_KEY, role="assistant", text=result.body.text, locale="en",
            kind="grounded", citations=[{"document_id": _DOC, "chunk_id": c.chunk_id,
                "page_or_section": c.locator, "quote": next(span.excerpt[c.quote_start:c.quote_end]
                for span in source.spans if span.chunk_id == c.chunk_id)} for c in result.body.citations],
            outcome="grounded", provider=provider, model=selected["model"])

    monkeypatch.setattr(m, "transaction", tx)
    monkeypatch.setattr(assistant_runtime_pg, "transaction", tx)
    monkeypatch.setattr(assistant_runtime_pg.ExternalRuntime, "_check_current", lambda *_, **__: None)
    monkeypatch.setattr(assistant_runtime_pg.ExternalRuntime, "terminal", lambda *_: None)
    monkeypatch.setattr(m, "_post_exact", simulate_one_external_response)
    monkeypatch.setattr(service, "prepare_request", prepare)
    monkeypatch.setattr(service, "claim_prepared", lambda **_: (operation, "pending", True))
    monkeypatch.setattr(service, "publish_external", publish)
    app = run_path(application.__file__, run_name="backend.app.routes.v2.test_optional_e2e")["api"]
    app.dependency_overrides[require_actor] = lambda: _ACTOR
    with TestClient(app) as c:
        response = _send(c)
    if outcome == "success":
        assert response.status_code == 200 and response.json()["data"]["provider"] == provider
        assert events == ["hold-committed", "mark-committed", "exact-http-mock", "publication-mock"]
        assert len(checked) == 1
    elif outcome == "nonfree_receipt":
        assert response.status_code == 409 and response.json()["error"]["code"] == "assistant_delivery_uncertain"
        assert events == ["hold-committed", "mark-committed", "exact-http-mock", "uncertain-committed"]
    else:
        assert response.status_code == 409 and "exact-http-mock" not in events and not checked


@pytest.mark.parametrize("provider,rpc", [("zai", "ok"), ("axforge", "ok"), ("zai", "route_missing"),
                                         ("axforge", "route_missing"), ("cloudflare", "unused")])
def test_atomic_publication_uses_witnessed_history_and_exact_successful_operation(monkeypatch, provider, rpc):
    pub = assistant_publish_pg
    cloud = provider == "cloudflare"
    model = "@cf/zai-org/glm-4.7-flash" if cloud else data(provider)["model"]
    recipient = preview_binding_v2.QA_RECIPIENT if cloud else data(provider)["recipient"]
    question = AssistantQuestion(question=m.QUESTION, locale="en", document_id=str(_DOC))
    source = SimpleNamespace(fingerprint="f" * 64, spans=())
    notice, message, operation = "exact-notice", UUID(int=101), UUID(int=102)
    epoch = datetime.now(timezone.utc)
    fp = _hash(["POST", "/api/v2/threads/" + str(_THREAD) + "/assistant/messages", question.model_dump(mode="json")])
    prepared = PreparedRequest(notice, (recipient,), False, False, fp, source, epoch,
                              synthetic_approved=True, preview_fixture_guard=object())
    checked = pub.CheckedDelivery(provider, model, 100, 25, source.fingerprint, fp,
                                 pub.ValidatedAnswer("social", "insufficient", "Local synthetic answer", ()))
    events, committed = [], []

    def outcome(val):
        return SimpleNamespace(fetchone=lambda: {"outcome": val}, rowcount=1)

    class DB:
        def execute(self, sql, params=None):
            if "SELECT o.state" in sql:
                return SimpleNamespace(fetchone=lambda: {"state": "sending", "message_id": None,
                    "consent_epoch": epoch, "leased": True, "attempt_status": "sending"})
            if "INSERT INTO public.messages" in sql:
                if "RETURNING" in sql:
                    events.append("assistant")
                    return SimpleNamespace(fetchone=lambda: {"id": str(message)})
                events.append("user")
            elif "_settle" in sql:
                assert params == (operation, provider, 100, 25, 12)
                assert ("assistant_optional_preview_settle" in sql) is (not cloud)
                events.append("settle")
                return SimpleNamespace(fetchone=lambda: {"state": "succeeded"})
            elif "INSERT INTO smartcampus_private.assistant_message_metadata" in sql:
                assert cloud
                events.append("direct-legacy")
            elif "UPDATE smartcampus_private.assistant_operations" in sql:
                assert params == (str(message), _ACTOR, operation)
                events.append("succeed-exact-operation")
                return outcome("ok")
            elif "assistant_record_optional_message" in sql:
                assert not cloud and params == (operation, str(message), provider, model, "social")
                assert events[-1] == "succeed-exact-operation"
                events.append("private-history-witness")
                return outcome(rpc)
            elif "UPDATE smartcampus_private.workspace_requests" in sql:
                assert events[-1] == ("succeed-exact-operation" if cloud else "private-history-witness")
                events.append("final-receipt")
                return outcome("ok")
            else:
                assert "set_config" in sql or "pg_advisory_xact_lock" in sql

    @contextmanager
    def tx(*_, **__):
        yield DB()
        committed.extend(events)

    def annotate_read(*_):
        assert events[-1] == "final-receipt"
        events.append("readback")
        return AssistantMessage(id=message, role="assistant", text="Local synthetic answer", locale="en",
            kind="insufficient", citations=[], outcome="social", provider=provider, model=model)

    def required_scope(db, actor, approved_notice):
        assert isinstance(db, DB) and actor == _ACTOR and approved_notice == notice
        events.append("scope-verified")

    monkeypatch.setattr(pub, "transaction", tx)
    monkeypatch.setattr(pub, "_load_saved", annotate_read)
    monkeypatch.setattr(pub, "_fresh_source", lambda *_: source)
    monkeypatch.setattr(pub, "matches_prepared_source", lambda live, current: live is current.source)
    monkeypatch.setattr(pub, "_receipt", lambda *_: {"result": {"pending": True}})
    monkeypatch.setattr(pub, "_notice", lambda *_: SimpleNamespace(rollout="allowlist", version=notice,
        recipient_ids=(recipient,), recipients=(SimpleNamespace(provider=provider, model=model),)))
    monkeypatch.setattr(pub, "_consent_state", lambda *_: SimpleNamespace(accepted=True))
    monkeypatch.setattr(pub, "_current_consent_epoch", lambda *_: epoch)
    monkeypatch.setattr(pub, "_synthetic_allowed", lambda *_: True)
    for name in ("require_pinned_preview_fixture", "check_references", "check_production_audience",
                 "lock_production_release", "record"):
        monkeypatch.setattr(pub, name, lambda *args, **kw: None)

    def publish():
        return pub.publish_external(actor=_ACTOR, key=_KEY, operation=operation, thread=_THREAD,
            payload=question, prepared=prepared, checked=checked, approved_notices={}, latency_ms=12,
            countdown_timeout_ms=1000, preview_scope_guard=None if cloud else required_scope)
    if rpc == "route_missing":
        with pytest.raises(m.AssistantFailure, match="operation_conflict"):
            publish()
        assert events[-1] == "private-history-witness" and not committed
    else:
        assert publish().provider == provider
        assert committed == events
        assert events == (["settle", "user", "assistant", "direct-legacy", "succeed-exact-operation",
                           "final-receipt", "readback"] if cloud else
                          ["scope-verified", "settle", "user", "assistant", "succeed-exact-operation",
                           "private-history-witness", "final-receipt", "readback"])
