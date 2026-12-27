"""Cloudflare-only mounted component tests, no real DB, credentials or network."""
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import time
from types import MappingProxyType
from uuid import UUID

import pytest

from backend.app.data.assistant_pg import ExistingOperation, PreparedRequest
from backend.app.routes.v2.assistant import AssistantFailure, AssistantMessage, AssistantQuestion, ConsentWrite
from backend.app.services.assistant import preview_binding, preview_binding_v2 as mount, preview_fixture_v2, service
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.contracts import WireReply
from backend.app.services.assistant.prompt import SYSTEM, SYSTEM_VERSION, CLOUDFLARE_COMPACT_SYSTEM, CLOUDFLARE_COMPACT_SYSTEM_VERSION


OWNER = "22222222-2222-4222-8222-222222222222"
OTHER = "33333333-3333-4333-8333-333333333333"
ACCOUNT = "b" * 32
COMMIT = "c" * 40
REF = "abcdefghijklmnopqrst"
RECIPIENT = "cloudflare.glm47.flash.v2qa"
DOC, KEY, THREAD, OPERATION, MESSAGE = (UUID(int=i) for i in range(1, 6))
ORIGINAL = sha256(b"fictitious fixture original").hexdigest()
SOURCE = (
    "Course objectives: This course teaches paper map reading.",
    "Assessment Breakdown",
    "Labs | 24%", "Project | 33%", "Final exam | 43%",
    "Project deadline: 20 May 2027.",
    "Final line: The capstone is a folded river basin poster.",
)
PROOFS = (
    (SOURCE[0], SOURCE[0]), ("Labs 24%", SOURCE[2]), ("Project 33%", SOURCE[3]),
    ("Final exam 43%", SOURCE[4]), (SOURCE[5], SOURCE[5]), (SOURCE[6], SOURCE[6]),
)
EXTRACTED = sha256("\n".join(SOURCE).encode()).hexdigest()


class SpyEnv(dict):
    def __init__(self, values):
        super().__init__(values)
        self.secret_reads = []

    def get(self, key, default=None):
        if key in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
                    "OPENROUTER_API_KEY", "GROQ_API_KEY", "ZAI_API_KEY", "AXFORGE_API_KEY"):
            self.secret_reads.append(key)
        return super().get(key, default)


def values(now):
    row = {
        "recipient_id": RECIPIENT, "provider": "cloudflare", "model": "@cf/zai-org/glm-4.7-flash",
        "operator": "Cloudflare", "expected_account_id": ACCOUNT,
        "privacy_summary": mount.PRIVACY_SUMMARY,
        "verified_at": now - 10, "expires_at": now + 120, "evidence_digest": "d" * 64,
        "max_input_tokens": 80_000, "context_tokens": 131_072, "max_output_tokens": 2_000,
        "account_free_verified": True, "synthetic_data_allowed": True, "token_bound_verified": True,
    }
    env = SpyEnv({
        "VERCEL": "1", "VERCEL_ENV": "preview", "VERCEL_TARGET_ENV": "preview",
        "VERCEL_GIT_COMMIT_REF": "integration/smartcampus-course-ai-v2", "VERCEL_GIT_COMMIT_SHA": COMMIT,
        "SMARTCAMPUS_RELEASE_MODE": "workspace", "SMARTCAMPUS_WORKSPACE_SERVICE": "1",
        "SMARTCAMPUS_WORKSPACE_AUTH": "1", "SMARTCAMPUS_PREVIEW_SUPABASE_REF": REF,
        "SMARTCAMPUS_SUPABASE_URL": f"https://{REF}.supabase.co",
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE": "protected-synthetic-v2",
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER": OWNER, "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_SHA": COMMIT,
        "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL": str(now+130),
        "SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE": "protected-synthetic-revocation-v1",
        mount.PROOF_ENV: json.dumps(row), "CLOUDFLARE_ACCOUNT_ID": ACCOUNT,
        "CLOUDFLARE_API_TOKEN": "test-fake-not-a-real-token",
        "OPENROUTER_API_KEY": "unapproved-local-dummy-key",
    })
    return env, row


@pytest.mark.parametrize("change", [
    {"provider": "openrouter"}, {"recipient_id": "cloudflare.glm47.flash"},
    {"privacy_summary": "Stale wording without the exact question."}, {"operator": "cloudflare"}, {"model": "otherwise-free"},
    {"expected_account_id": "A" * 32}, {"expected_account_id": None},
    {"evidence_digest": "bogus"}, {"account_free_verified": False},
    {"token_bound_verified": "true"}, {"synthetic_data_allowed": 1},
    {"max_input_tokens": 80001}, {"context_tokens": 131073}, {"max_output_tokens": 2001},
    {"context_tokens": 81999}, {"extra_route": "openrouter"},
])
def test_only_exact_cloudflare_proof_and_bounds(change):
    now = int(time.time())
    env, row = values(now)
    env[mount.PROOF_ENV] = json.dumps({**row, **change})
    assert mount.preview_assistant_v2(env, clock=lambda: now) is None
    assert not env.secret_reads


@pytest.mark.parametrize("case", ["multi_row", "wrong_sha", "expired", "expiry_after_cohort", "too_old",
                                  "missing_revoke", "production", "both_gates", "empty_v1_gate", "duplicate"])
def test_boot_fails_closed(case):
    now = int(time.time())
    env, row = values(now)
    if case == "multi_row":
        env[mount.PROOF_ENV] = json.dumps([row, row])
    if case == "wrong_sha":
        env["VERCEL_GIT_COMMIT_SHA"] = "a" * 40
    if case == "expired":
        env[mount.PROOF_ENV] = json.dumps({**row, "expires_at": now})
    if case == "expiry_after_cohort":
        env[mount.PROOF_ENV] = json.dumps({**row, "expires_at": now + 131})
    if case == "too_old":
        env[mount.PROOF_ENV] = json.dumps({**row, "verified_at": now - 11_000})
    if case == "missing_revoke":
        del env["SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE"]
    if case == "production":
        env["VERCEL_ENV"] = "production"
    if case in ("both_gates", "empty_v1_gate"):
        env["SMARTCAMPUS_ASSISTANT_PREVIEW_GATE"] = "protected-synthetic-v1" if case == "both_gates" else ""
    if case == "duplicate":
        env[mount.PROOF_ENV] = json.dumps(row)[:-1] + ', "provider":"cloudflare"}'
    assert mount.preview_assistant_v2(env, clock=lambda: now) is None
    assert not env.secret_reads


@pytest.fixture(params=tuple(
    (branch, compact) for branch in ("integration/smartcampus-course-ai-v2",
        "integration/smartcampus-assistant-multi-v1", "integration/smartcampus-assistant-reliability")
    for compact in (False, True)
))
def lab(monkeypatch, request):
    now = int(time.time())
    env, row = values(now)
    branch, compact = request.param
    env["VERCEL_GIT_COMMIT_REF"] = branch
    if compact:
        row["prompt_version"] = CLOUDFLARE_COMPACT_SYSTEM_VERSION
        env[mount.PROOF_ENV] = json.dumps(row)
    clock = [now]
    approvals = []
    payload = AssistantQuestion(question=preview_fixture_v2.QUESTION, locale="ru", document_id=str(DOC))
    expected = {EXTRACTED: preview_fixture_v2.FixturePin(ORIGINAL, EXTRACTED, len(SOURCE))}
    monkeypatch.setattr(preview_fixture_v2, "_FIXTURES", MappingProxyType(expected))
    snapshot = assemble_context(
        DOC,
        [{"id": UUID(int=100+i), "chunk_index": i, "locator": f"paragraph:{i+1}", "excerpt": line}
         for i, line in enumerate(SOURCE)],
        source_sha256=ORIGINAL, expected_chunk_count=len(SOURCE), expected_text_sha256=EXTRACTED,
    )
    t = datetime.fromtimestamp(now, timezone.utc)
    admitted = PreparedRequest("qa", (RECIPIENT,), False, False, "e" * 64,
                               snapshot, t, True, None, "allowlist", True)
    events, state = [], {}

    def mock_prepare(**kw):
        events.append("prepare")
        assert kw["actor"] == OWNER and kw["payload"].locale == "en"
        guard = kw["preview_fixture_guard"]
        assert type(guard) is preview_fixture_v2.PreviewV2FixtureGuard
        if "result" in state:
            return ExistingOperation("succeeded", MESSAGE)
        draft = replace(admitted, preview_fixture_guard=guard)
        state["prepared"] = draft
        return draft

    def mock_claim(**kw):
        assert kw["routing_policy_version"] == 2 and kw["routing_fallback_permitted"] is False
        events.append("claim")
        return OPERATION, "pending", True

    def mock_policies(actor, prepared, *, v2=False):
        assert actor == OWNER and prepared is state["prepared"] and v2 is True
        events.append("read_policy")
        return [{
            **{k: row[k] for k in ("recipient_id", "provider", "model", "operator",
                                   "max_input_tokens", "context_tokens", "max_output_tokens")},
            "valid_until": datetime.fromtimestamp(row["expires_at"], timezone.utc),
            "approved": True, "verified_free": True, "privacy_verified": True,
            "account_verified": True, "synthetic_only": not state.get("ordinary_only"),
        }, {
            "recipient_id": "openrouter.unapproved", "provider": "openrouter",
        }]

    def mock_send(wire, *, timeout_seconds, body_admission=None, deadline_alive=None):
        if compact:
            assert callable(body_admission) and callable(deadline_alive)
            assert body_admission() and deadline_alive()
            if state.get("expire_at_transport_body"):
                # Real transport pre-body seam, but a mock HTTP handler that
                # must never be reached. No actual network or credentials.
                import httpx
                from backend.app.services.assistant.providers._http import send_once as real_send
                checks = [0]
                def gate():
                    checks[0] += 1
                    if checks[0] == 2:
                        clock[0] = row["expires_at"]
                    return body_admission()
                def unexpected(_):
                    pytest.fail("expired compact proof reached a transport handler")
                reply = real_send(wire,timeout_seconds=timeout_seconds,
                    body_admission=gate,deadline_alive=deadline_alive,transport=httpx.MockTransport(unexpected))
                assert checks[0] == 2 and reply.delivery_uncertain
                events.append("fence_denied")
                return reply
        else:
            assert body_admission is None and deadline_alive is None
        assert wire.provider == "cloudflare" and wire.model == row["model"]
        assert wire.url == f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai/run/{row['model']}"
        assert timeout_seconds > 0
        envelope = json.loads(wire.payload["messages"][1]["content"])
        assert envelope["syllabus_text"] == "\n".join(SOURCE)
        assert envelope["question"] == preview_fixture_v2.QUESTION
        assert set(envelope) == {"locale", "today_almaty", "syllabus_text", "question"}
        assert wire.payload["response_format"] == {"type": "json_object"}
        assert wire.payload["messages"][0]["content"] == (CLOUDFLARE_COMPACT_SYSTEM if compact else SYSTEM)
        assert wire.prompt.max_output_tokens == 2000
        events.append("send")
        if state.get("reject_quota"):
            return WireReply(429, {"success": False, "errors": [{"code": 3036}]}, 20)
        if state.get("expire_after_send"):
            clock[0] = row["expires_at"]
        if state.get("force_length"):
            return WireReply(200, {"success": True, "result": {"model": row["model"],
                "usage":{"prompt_tokens":1000,"completion_tokens":2000},
                "choices":[{"finish_reason":"length","message":{"role":"assistant","content":'{"status":"partial"'}}]}})
        claims = [{"text": text, "quotes": [proof]} for text, proof in PROOFS]
        if state.get("quote_overflow"):
            claims = [{"text": " ".join(text.rstrip(".") + "." for text, _ in PROOFS[:4]),
                       "quotes": [proof for _, proof in PROOFS[:4]]}, *claims[4:]]
        content = json.dumps({"status": "grounded", "note": "", "claims": claims})
        if state.get("encoded"):
            content = json.dumps(content)
        return WireReply(200, {"success": True, "result": {"model": row["model"],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 140},
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": content}}]}})

    def mock_publish(**kw):
        checked = kw["checked"]
        assert checked.input_tokens == 1000 and checked.output_tokens == 140
        expected_status = "partial" if state.get("quote_overflow") else "grounded"
        assert checked.body.status == expected_status and len(checked.body.citations) == len(PROOFS)
        events.append("publish")
        citations = []
        for citation in checked.body.citations:
            span = next(x for x in snapshot.spans if citation.chunk_id == x.chunk_id)
            value = span.excerpt[citation.quote_start:citation.quote_end]
            citations.append({"document_id": DOC, "chunk_id": citation.chunk_id,
                              "page_or_section": citation.locator, "quote": value})
        result = AssistantMessage(id=MESSAGE, role="assistant", text=checked.body.text,
                                  locale="en", kind="grounded", citations=citations,
                                  outcome=checked.body.status, provider="cloudflare", model=row["model"])
        state["result"] = result
        return result

    class MockRuntime:
        def __init__(self, **kw):
            self.held = self.marked = False
            self.actor,self.payload,self.prepared=kw["actor"],kw["payload"],kw["prepared"]

        def revalidate(self, provider=None):
            assert provider in (None, "cloudflare")

        def begin(self, request):
            assert request.provider == "cloudflare" and not self.held
            self.held = True
            events.append("hold")
            if state.get("rotate_proof_after_hold"):
                other = dict(row)
                if compact:
                    other.pop("prompt_version")
                else:
                    other["prompt_version"] = CLOUDFLARE_COMPACT_SYSTEM_VERSION
                env[mount.PROOF_ENV] = json.dumps(other)
            return "fake-receipt"

        def mark(self, attempt, request):
            assert attempt == "fake-receipt" and self.held and not self.marked
            self.marked = True
            events.append("mark")
            if state.get("expire_after_mark"):
                clock[0]=row["expires_at"]
            elif state.get("rotate_after_mark"):
                rotated={**row,"evidence_digest":"e"*64}
                env[mount.PROOF_ENV]=json.dumps(rotated)

        def abandon_before_send(self, attempt):
            assert attempt == "fake-receipt" and self.held and not self.marked
            events.append("abandon")

        def settle_failed(self, attempt, result, **kw):
            assert self.marked and result.content is None
            events.append(("settle", result.error_class))

        def cooldown(self, provider, seconds):
            assert provider == "cloudflare" and seconds == 20
            events.append("cooldown")

        def terminal(self, code):
            events.append(("terminal", code))

        def replay(self, existing):
            assert existing.state == "succeeded"
            events.append("replay")
            return state["result"]

    class MockRevokeStore:
        def status(self, *, actor):
            approvals.append(("status",actor))
            return "revoke-only"

        def consent(self, *, actor, key, payload):
            assert payload.accepted is False
            approvals.append(("revoked",actor))
            return "revoked"

    monkeypatch.setattr(mount, "ExternalRuntime", MockRuntime)
    monkeypatch.setattr(mount, "send_once", mock_send)
    monkeypatch.setattr(preview_binding, "PostgresAssistant", MockRevokeStore)
    monkeypatch.setattr(mount.ServerRouteCatalog, "_policies", staticmethod(mock_policies))
    monkeypatch.setattr(service, "claim_prepared", mock_claim)
    monkeypatch.setattr(service, "prepare_request", mock_prepare)
    monkeypatch.setattr(service, "publish_external", mock_publish)
    assistant = mount.preview_assistant_v2(env, clock=lambda: clock[0])
    assert assistant and not env.secret_reads
    return env, row, clock, state, events, approvals, assistant, payload


def ask(assistant, payload, actor=OWNER):
    return assistant.ask(actor=actor, key=KEY, thread_id=THREAD, payload=payload)


def test_existing_catalog_adapter_validator_and_held_wiring_publish_one_grounded_answer(lab):
    env, _, _, _, events, _, assistant, payload = lab
    result = ask(assistant, payload)
    assert result.provider == "cloudflare" and len(result.citations) == 6
    assert ask(assistant, payload) == result
    assert events == ["prepare", "read_policy", "claim", "hold", "mark", "send", "publish", "prepare", "replay"]
    assert env.secret_reads == ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"]


def test_only_exact_compact_preview_recovers_bounded_quote_overflow(lab):
    _,row,_,state,events,_,assistant,payload=lab
    state["quote_overflow"]=True
    if "prompt_version" in row:
        result=ask(assistant,payload)
        assert result.provider=="cloudflare" and result.outcome=="partial" and len(result.citations)==6
        assert ask(assistant,payload)==result
        assert events.count("publish")==events.count("replay")==1
        assert not any(isinstance(event,tuple) and event[0]=="settle" for event in events)
    else:
        with pytest.raises(AssistantFailure,match="assistant_invalid_output"):
            ask(assistant,payload)
        assert ("settle","invalid_output") in events and "publish" not in events
    assert events.count("send")==events.count("mark")==1


def test_known_rate_limit_has_one_attempt_and_no_legacy_fallback(lab):
    env, _, _, state, events, _, assistant, payload = lab
    state["reject_quota"] = True
    with pytest.raises(AssistantFailure, match="assistant_provider_limit"):
        ask(assistant, payload)
    assert events == ["prepare", "read_policy", "claim", "hold", "mark", "send",
                      ("settle", "rate_limit"), "cooldown", ("terminal", "provider_limit")]
    assert env.secret_reads == ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"]


def test_account_mismatch_never_loads_api_token_or_claims(lab):
    env, _, _, _, events, _, assistant, payload = lab
    env["CLOUDFLARE_ACCOUNT_ID"] = "e" * 32
    with pytest.raises(AssistantFailure, match="assistant_unavailable"):
        ask(assistant, payload)
    assert events == ["prepare", "read_policy"]
    assert env.secret_reads == ["CLOUDFLARE_ACCOUNT_ID"]


def test_other_actor_and_other_question_block_before_any_operation(lab):
    env, _, _, _, events, _, assistant, payload = lab
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        ask(assistant, payload, actor=OTHER)
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        ask(assistant, payload.model_copy(update={"question": "What is the final exam weight?"}))
    assert events == [] and not env.secret_reads


def test_proof_expiry_after_send_does_not_publish(lab):
    env, _, _, state, events, _, assistant, payload = lab
    state["expire_after_send"] = True
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        ask(assistant, payload)
    assert events == ["prepare", "read_policy", "claim", "hold", "mark", "send",
                      ("settle", "publication_denied"), ("terminal", "assistant_disabled")]
    assert env.secret_reads == ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"]


def test_proof_changes_and_revoke_independently(lab):
    env, row, _, _, events, approvals, assistant, payload = lab
    env[mount.PROOF_ENV] = json.dumps({**row, "max_input_tokens": row["max_input_tokens"] - 1})
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        ask(assistant, payload)
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        assistant.consent(actor=OWNER, key=KEY, payload=ConsentWrite(accepted=True, notice_version="qa"))
    assert assistant.status(actor=OWNER) == "revoke-only"
    assert assistant.consent(actor=OWNER, key=KEY, payload=ConsentWrite(accepted=False, notice_version="qa")) == "revoked"
    assert events == [] and not env.secret_reads
    assert approvals == [("status",OWNER), ("revoked",OWNER)]


def test_ordinary_provider_policy_is_never_reused_for_held_fixture(lab):
    env, _, _, state, events, _, assistant, payload = lab
    state["ordinary_only"] = True
    with pytest.raises(AssistantFailure, match="assistant_unavailable"):
        ask(assistant, payload)
    assert events == ["prepare", "read_policy"]
    assert env.secret_reads == []


def test_revision_without_typed_fixture_seam_stays_off(monkeypatch):
    now = int(time.time())
    env, _ = values(now)

    class LegacyEngine:
        def __init__(self, *, synthetic_routing_v2=False):
            pytest.fail("old engine was instantiated")

    monkeypatch.setattr(mount, "SynchronousAssistant", LegacyEngine)
    assert mount.preview_assistant_v2(env, clock=lambda: now) is None
    assert env.secret_reads == []

def test_actual_finite_boot_is_resolved_by_fastapi_and_not_in_production(monkeypatch):
    from types import SimpleNamespace

    from starlette.requests import Request

    from backend.app.routes.v2.application import _bind_hosted_preview_assistant
    from backend.app.routes.v2.assistant import DisabledAssistant, get_assistant_service

    env, _ = values(int(time.time()))
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("SMARTCAMPUS_ASSISTANT_PREVIEW_GATE", raising=False)
    bound = _bind_hosted_preview_assistant(env)
    assert type(bound) is mount._DiagnosedFixtureAssistant
    app = SimpleNamespace(state=SimpleNamespace(bound_syllabus_assistant=bound))
    request = Request({"type": "http", "app": app})
    assert get_assistant_service(request) is bound
    monkeypatch.setenv("VERCEL_TARGET_ENV", "production")
    assert isinstance(get_assistant_service(request), DisabledAssistant)
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert isinstance(get_assistant_service(request), DisabledAssistant)
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("VERCEL_TARGET_ENV", "preview")
    monkeypatch.delenv("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE")
    assert isinstance(get_assistant_service(request), DisabledAssistant)
    env.pop(mount.PROOF_ENV)
    revoke = _bind_hosted_preview_assistant(env)
    assert type(revoke) is preview_binding.PreviewRevocationAssistant
    app.state.bound_syllabus_assistant = revoke
    assert get_assistant_service(request) is revoke


@pytest.mark.parametrize("approved_branch", (
    "integration/smartcampus-course-ai-v2", "integration/smartcampus-assistant-multi-v1",
    "integration/smartcampus-assistant-reliability",
))
def test_integration_never_issues_v1_or_reuses_another_branch_approval(approved_branch):
    from backend.app.routes.v2.application import _bind_hosted_preview_assistant

    env, _ = values(int(time.time()))
    env["VERCEL_GIT_COMMIT_REF"] = "feature/full-syllabus-assistant"
    assert mount.preview_assistant_v2(env) is None
    env["VERCEL_GIT_COMMIT_REF"] = approved_branch
    env.pop("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE")
    env["SMARTCAMPUS_ASSISTANT_PREVIEW_GATE"] = "protected-synthetic-v1"
    assert type(_bind_hosted_preview_assistant(env)) is preview_binding.PreviewRevocationAssistant
    assert not env.secret_reads


def test_held_gate_does_not_advertise_follow_up(monkeypatch):
    from backend.app.routes.v2.assistant import DisabledAssistant

    env, _ = values(int(time.time()))
    assistant = mount.preview_assistant_v2(env)
    advertised = DisabledAssistant().status(actor=OWNER).model_copy(update={"follow_up_references": True})
    monkeypatch.setattr(assistant._assistant, "status", lambda **kw: advertised)
    monkeypatch.setattr(assistant._assistant, "consent", lambda **kw: advertised)
    assert not assistant.status(actor=OWNER).follow_up_references
    assert not assistant.consent(actor=OWNER, key=KEY,
                                 payload=ConsentWrite(accepted=True, notice_version="qa")).follow_up_references


@pytest.mark.parametrize("approved_branch", (
    "integration/smartcampus-assistant-multi-v1", "integration/smartcampus-assistant-reliability",
))
@pytest.mark.parametrize(("key", "value", "revoke_only"), [
    ("VERCEL_GIT_COMMIT_REF", "main", False),
    ("VERCEL_GIT_COMMIT_REF", "integration/smartcampus-assistant-multi-v1-extra", False),
    ("VERCEL_GIT_COMMIT_REF", "integration/smartcampus-assistant-reliability-extra", False),
    ("VERCEL_GIT_COMMIT_REF", "integration/smartcampus-assistant-phase2", False),
    ("SMARTCAMPUS_SUPABASE_URL", "https://wrong-preview-tenant.supabase.co", False),
    ("VERCEL_GIT_COMMIT_SHA", "a" * 40, True),
    ("VERCEL_ENV", "production", False),
    ("VERCEL_TARGET_ENV", "production", False),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE", None, False),
])
def test_held_branch_requires_exact_role_pins_and_independent_revocation(approved_branch, key, value, revoke_only):
    from backend.app.routes.v2.application import _bind_hosted_preview_assistant

    env, _ = values(int(time.time()))
    env["VERCEL_GIT_COMMIT_REF"] = approved_branch
    if value is None:
        del env[key]
    else:
        env[key] = value
    assert mount.preview_assistant_v2(env) is None
    bound = _bind_hosted_preview_assistant(env)
    if revoke_only:
        assert type(bound) is preview_binding.PreviewRevocationAssistant
        with pytest.raises(AssistantFailure, match="assistant_disabled"):
            bound.consent(actor=OWNER, key=KEY, payload=ConsentWrite(accepted=True, notice_version="qa"))
        with pytest.raises(AssistantFailure, match="assistant_disabled"):
            bound.ask(actor=OWNER, key=KEY, thread_id=THREAD, payload=None)
    else:
        assert bound is None
    assert not env.secret_reads


def test_combined_host_change_invalidates_an_existing_issue_guard():
    now = int(time.time())
    env, _ = values(now)
    env["VERCEL_GIT_COMMIT_REF"] = "integration/smartcampus-assistant-multi-v1"
    bound = mount.preview_assistant_v2(env, clock=lambda: now)
    assert type(bound) is mount._DiagnosedFixtureAssistant
    assert bound._guard.ready(OWNER)
    env["VERCEL_GIT_COMMIT_REF"] = "integration/smartcampus-course-ai-v2"
    assert not bound._guard.ready(OWNER)
    assert not env.secret_reads


@pytest.mark.parametrize("version", [None, "", SYSTEM_VERSION, True, 2, ["full-syllabus-v8-cf-compact-v1"],
                                     "full-syllabus-v8-cf-compact-v1-extra", "full-syllabus-v8-cf-compact-v2"])
def test_only_explicit_exact_compact_proof_version_accepted(version):
    now = int(time.time())
    env, row = values(now)
    env[mount.PROOF_ENV] = json.dumps({**row, "prompt_version":version})
    assert mount.preview_assistant_v2(env, clock=lambda:now) is None
    assert not env.secret_reads


def test_no_flag_can_broaden_legacy_or_unapproved_branch():
    now=int(time.time())
    env,row=values(now)
    env["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_PROMPT_VERSION"]=CLOUDFLARE_COMPACT_SYSTEM_VERSION
    bound=mount.preview_assistant_v2(env,clock=lambda:now)
    assert bound is not None and bound._guard.system==SYSTEM
    assert preview_fixture_v2.held_preview_v2_fixture_guard(env,clock=lambda:now,
        prompt_version=CLOUDFLARE_COMPACT_SYSTEM_VERSION) is None
    env[mount.PROOF_ENV]=json.dumps({"prompt_version":CLOUDFLARE_COMPACT_SYSTEM_VERSION})
    assert preview_fixture_v2.held_preview_v2_fixture_guard(env,clock=lambda:now,
        prompt_version=CLOUDFLARE_COMPACT_SYSTEM_VERSION,prompt_proof=env[mount.PROOF_ENV]) is None
    env[mount.PROOF_ENV]=json.dumps({**row,"prompt_version":CLOUDFLARE_COMPACT_SYSTEM_VERSION})
    for branch in ("integration/smartcampus-assistant-phase2","main","integration/smartcampus-assistant-reliability-extra"):
        env["VERCEL_GIT_COMMIT_REF"]=branch
        assert mount.preview_assistant_v2(env,clock=lambda:now) is None
    assert not env.secret_reads


def test_real_catalog_and_locked_runtime_bind_only_selected_prompt(lab,monkeypatch):
    from backend.app.data.assistant_pg import _hash
    from backend.app.data.assistant_runtime_pg import ExternalRuntime
    from backend.app.services.assistant.prompt import render
    from backend.app.services.assistant.contracts import PromptEnvelope
    from backend.app.services.assistant.providers import cloudflare
    from backend.app.services.assistant.orchestrator import RoutingStop

    env,row,clock,state,events,_,_,payload=lab
    # Remove the mock runtime, retain only synthetic DB policy/prepare fixtures.
    monkeypatch.setattr(mount,"ExternalRuntime",ExternalRuntime)
    bound=mount.preview_assistant_v2(env,clock=lambda:clock[0])
    guard=bound._guard
    req=payload.model_copy(update={"locale":"en"})
    draft=service.prepare_request(actor=OWNER,payload=req,preview_fixture_guard=guard)
    draft=replace(draft,request_fingerprint=_hash(["POST",f"/api/v2/threads/{THREAD}/assistant/messages",req.model_dump(mode="json")]))
    state["prepared"]=draft
    sys,user=render(full_text=draft.source.full_text,question=req.question,locale="en",
                    now=datetime.fromtimestamp(clock[0],timezone.utc),compact_cloudflare=guard.compact_cloudflare)
    wrong=SYSTEM if guard.compact_cloudflare else CLOUDFLARE_COMPACT_SYSTEM
    kw=dict(actor=OWNER,prepared=draft,user=user,deadline=float("inf"))
    assert not bound._assistant._routes_factory(**kw,system=wrong).routes
    assert events==["prepare"] and not env.secret_reads
    plan=bound._assistant._routes_factory(**kw,system=sys)
    assert set(plan.routes)=={"cloudflare"} and not plan.allow_fallback
    chosen=plan.routes["cloudflare"].build()
    runtime=bound._assistant._hooks_factory(actor=OWNER,key=KEY,operation=OPERATION,thread=THREAD,payload=req,
                                          prepared=draft,approved_notices=bound._assistant._approved_notices)
    assert runtime._runtime._check_wire(chosen)==json.loads(user)["today_almaty"]
    if guard.compact_cloudflare:
        # An otherwise exact built candidate cannot send without a marked receipt.
        assert bound._assistant._send(chosen,timeout_seconds=1).delivery_uncertain
    for alternative in (wrong,sys+" extra"):
        prompt=PromptEnvelope(alternative,user,cloudflare.utf8_token_bound(alternative,user),2000)
        wire=cloudflare.build_request(prompt,chosen.policy,secret="test-fake-not-a-real-token",account_id=ACCOUNT)
        with pytest.raises(RoutingStop):
            runtime._runtime._check_wire(wire)
    state_before=list(events)
    env[mount.PROOF_ENV]=json.dumps({**row,"extra":1})
    with pytest.raises(RoutingStop):
        runtime.begin(chosen)
    assert events==state_before


def test_proof_rotation_after_hold_never_marks_or_sends(lab):
    _,_,_,state,events,_,assistant,payload=lab
    state["rotate_proof_after_hold"]=True
    with pytest.raises(AssistantFailure,match="assistant_disabled"):
        ask(assistant,payload)
    assert events[:4]==["prepare","read_policy","claim","hold"]
    assert "abandon" in events and "mark" not in events and "send" not in events


def test_compact_preview_observes_cap_and_finish_never_accepts_truncation(lab,caplog):
    from backend.app.services.assistant.diagnostics import extended_cloudflare_diagnostics_enabled
    _,row,_,state,events,_,assistant,payload=lab
    state["force_length"]=True
    with pytest.raises(AssistantFailure,match="assistant_invalid_output"):
        ask(assistant,payload)
    assert events.count("send")==events.count("mark")==1 and "publish" not in events
    assert ("settle","invalid_output") in events
    log=caplog.text
    assert "assistant_production_cloudflare_diagnostic" not in log
    assert "reason=finish_length" in log
    assert ("reason=completion_at_cap" in log)==("prompt_version" in row)
    assert all(x not in log for x in (OWNER,ACCOUNT,RECIPIENT,SOURCE[0],"2000","test-fake-not-a-real-token"))
    assert not extended_cloudflare_diagnostics_enabled()


@pytest.mark.parametrize("change",["rotate_after_mark","expire_after_mark"])
def test_committed_mark_then_proof_loss_keeps_uncertain_hold_without_wire(lab,change):
    _,_,_,state,events,_,assistant,payload=lab
    state[change]=True
    with pytest.raises(AssistantFailure,match="assistant_delivery_uncertain"):
        ask(assistant,payload)
    assert events.count("mark")==1 and ("settle","uncertain") in events
    assert all(x not in events for x in ("send","publish","abandon"))
    assert mount._compact_marked_request.get() is None


@pytest.mark.parametrize("change",["rotate","expire","request_identity"])
def test_compact_physical_boundary_after_service_preflight_stops_without_wire(lab,monkeypatch,change):
    env,row,clock,_,events,_,assistant,payload=lab
    if "prompt_version" not in row:
        return  # Legacy paths are intentionally unchanged by this narrow physical fence.
    send=assistant._assistant._send
    def intercept(request,*,timeout_seconds):
        if change=="rotate":
            env[mount.PROOF_ENV]=json.dumps({**row,"evidence_digest":"e"*64})
        elif change=="expire":
            clock[0]=row["expires_at"]
        else:
            request=replace(request)  # Equal values, but not the actual marked request.
        denied=send(request,timeout_seconds=timeout_seconds)
        assert denied.delivery_uncertain and denied.error_class=="uncertain"
        return denied
    monkeypatch.setattr(assistant._assistant,"_send",intercept)
    with pytest.raises(AssistantFailure,match="assistant_delivery_uncertain"):
        ask(assistant,payload)
    assert events.count("mark")==1 and ("settle","uncertain") in events
    assert all(x not in events for x in ("send","publish","abandon"))
    assert mount._compact_marked_request.get() is None


def test_compact_native_mark_receipt_is_single_use(lab,monkeypatch):
    _,row,_,_,events,_,assistant,payload=lab
    if "prompt_version" not in row:
        return
    send=assistant._assistant._send
    def twice(request,*,timeout_seconds):
        first=send(request,timeout_seconds=timeout_seconds)
        second=send(request,timeout_seconds=timeout_seconds)
        assert first.status_code==200 and second.delivery_uncertain
        return first
    monkeypatch.setattr(assistant._assistant,"_send",twice)
    assert ask(assistant,payload).provider=="cloudflare"
    assert events.count("mark")==events.count("send")==events.count("publish")==1
    assert mount._compact_marked_request.get() is None


def test_compact_transport_body_fence_rechecks_proof_and_never_retries(lab):
    _,row,_,state,events,_,assistant,payload=lab
    if "prompt_version" not in row:
        return
    state["expire_at_transport_body"]=True
    with pytest.raises(AssistantFailure,match="assistant_delivery_uncertain"):
        ask(assistant,payload)
    assert events.count("mark")==events.count("fence_denied")==1
    assert ("settle","uncertain") in events
    assert all(x not in events for x in ("send","publish","abandon"))
    assert mount._compact_marked_request.get() is None


def test_http_single_dispatch_and_replay_with_compact_wrapper(lab, monkeypatch):
    from runpy import run_path
    from backend.app.routes.v2 import application
    from fastapi.testclient import TestClient
    from backend.app.routes.v2 import assistant as api

    _, row, _, state, events, _, assistant, payload = lab
    state["encoded"] = "prompt_version" in row
    monkeypatch.setenv("SMARTCAMPUS_WORKSPACE_SERVICE", "1")
    app = run_path(application.__file__, run_name="backend.app.routes.v2.test_application")["api"]
    app.dependency_overrides[api.require_actor] = lambda: OWNER
    app.dependency_overrides[api.get_assistant_service] = lambda: assistant
    with TestClient(app) as client:
        for _ in range(2):
            response = client.post(f"/threads/{THREAD}/assistant/messages",
                                   headers={"Idempotency-Key": str(KEY)},
                                   json=payload.model_dump(mode="json"))
            assert response.status_code == 200
            data = response.json()["data"]
            assert data["provider"] == "cloudflare" and data["outcome"] == "grounded"
            assert len(data["citations"]) == 6
            assert all(c["quote"] in SOURCE for c in data["citations"])
    assert events == ["prepare", "read_policy", "claim", "hold", "mark", "send", "publish", "prepare", "replay"]
