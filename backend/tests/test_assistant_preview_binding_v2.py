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


@pytest.fixture(params=(
    "integration/smartcampus-course-ai-v2", "integration/smartcampus-assistant-multi-v1",
    "integration/smartcampus-assistant-reliability",
), ids=("existing-branch", "combined-branch", "reliability-branch"))
def lab(monkeypatch, request):
    now = int(time.time())
    env, row = values(now)
    env["VERCEL_GIT_COMMIT_REF"] = request.param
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

    def mock_send(wire, *, timeout_seconds):
        assert wire.provider == "cloudflare" and wire.model == row["model"]
        assert wire.url == f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai/run/{row['model']}"
        assert timeout_seconds > 0
        envelope = json.loads(wire.payload["messages"][1]["content"])
        assert envelope["syllabus_text"] == "\n".join(SOURCE)
        assert envelope["question"] == preview_fixture_v2.QUESTION
        assert set(envelope) == {"locale", "today_almaty", "syllabus_text", "question"}
        assert wire.payload["response_format"] == {"type": "json_object"}
        events.append("send")
        if state.get("reject_quota"):
            return WireReply(429, {"success": False, "errors": [{"code": 3036}]}, 20)
        if state.get("expire_after_send"):
            clock[0] = row["expires_at"]
        return WireReply(200, {"success": True, "result": {"model": row["model"],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 140},
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps({
                "status": "grounded", "note": "",
                "claims": [{"text": text, "quotes": [proof]} for text, proof in PROOFS],
            })}}]}})

    def mock_publish(**kw):
        checked = kw["checked"]
        assert checked.input_tokens == 1000 and checked.output_tokens == 140
        assert checked.body.status == "grounded" and len(checked.body.citations) == len(PROOFS)
        events.append("publish")
        citations = []
        for citation in checked.body.citations:
            span = next(x for x in snapshot.spans if citation.chunk_id == x.chunk_id)
            value = span.excerpt[citation.quote_start:citation.quote_end]
            citations.append({"document_id": DOC, "chunk_id": citation.chunk_id,
                              "page_or_section": citation.locator, "quote": value})
        result = AssistantMessage(id=MESSAGE, role="assistant", text=checked.body.text,
                                  locale="en", kind="grounded", citations=citations,
                                  outcome="grounded", provider="cloudflare", model=row["model"])
        state["result"] = result
        return result

    class MockRuntime:
        def __init__(self, **_):
            self.held = self.marked = False

        def revalidate(self, provider=None):
            assert provider in (None, "cloudflare")

        def begin(self, request):
            assert request.provider == "cloudflare" and not self.held
            self.held = True
            events.append("hold")
            return "fake-receipt"

        def mark(self, attempt, request):
            assert attempt == "fake-receipt" and self.held and not self.marked
            self.marked = True
            events.append("mark")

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
