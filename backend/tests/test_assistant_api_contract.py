from contextlib import contextmanager
from datetime import datetime
from runpy import run_path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.app.auth_v2 import require_actor
from backend.app.routes.v2 import application
from backend.app.routes.v2.assistant import (
    AssistantFailure, AssistantMessage, DisabledAssistant, get_assistant_service,
)

ACTOR = "f1000000-0000-4000-9000-000000000001"
THREAD = "f1000000-0000-4000-9000-000000000002"
DOC = "f1000000-0000-4000-9000-000000000003"
KEY = "f1000000-0000-4000-9000-000000000004"
BODY = {"question": "Привет, о чём этот курс?", "locale": "ru", "document_id": DOC}
PATH = f"/threads/{THREAD}/assistant/messages"
HEAD = {"Idempotency-Key": KEY}


@contextmanager
def client(monkeypatch, *, workspace=True, authenticated=True, service=None):
    if workspace:
        monkeypatch.setenv("SMARTCAMPUS_WORKSPACE_SERVICE", "1")
    else:
        monkeypatch.delenv("SMARTCAMPUS_WORKSPACE_SERVICE", raising=False)
    app = run_path(application.__file__, run_name="backend.app.routes.v2.test_application")["api"]
    if authenticated:
        app.dependency_overrides[require_actor] = lambda: ACTOR
    if service:
        app.dependency_overrides[get_assistant_service] = lambda: service
    with TestClient(app) as test_client:
        yield test_client


def assert_error(reply, status, code):
    assert reply.status_code == status
    assert reply.json()["error"]["code"] == code
    assert reply.json()["request_id"]
    assert reply.headers["Cache-Control"] == "no-store"


def test_ai_routes_never_in_public_demo_or_fixture(monkeypatch):
    with client(monkeypatch, workspace=False) as c:
        assert c.get("/assistant/status").status_code == 404
        assert c.post("/assistant/consent", headers=HEAD, json={"accepted": True, "notice_version": "v1"}).status_code == 404
        assert c.post(PATH, headers=HEAD, json=BODY).status_code == 404
        assert c.get("/demo").status_code == 200
    assert TestClient(application.make_fixture_api()).get("/assistant/status").status_code == 404


def test_ai_routes_require_actual_session(monkeypatch):
    with client(monkeypatch, authenticated=False) as c:
        assert_error(c.get("/assistant/status"), 401, "session_required")
        assert_error(c.post(PATH, headers=HEAD, json=BODY), 401, "session_required")


def test_off_no_quota_result_or_consent_write_claim(monkeypatch):
    monkeypatch.setenv("SMARTCAMPUS_ASSISTANT_MODE", "public")
    with client(monkeypatch) as c:
        r = c.get("/assistant/status")
        assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
        data = r.json()["data"]
        assert data["available"] is False and data["used"] is None and data["daily_limit"] == 15
        assert data["consent"]["accepted"] is False and data["recipients"] == []
        assert datetime.fromisoformat(data["resets_at"]) > datetime.fromisoformat(data["server_time"])
        assert_error(c.post(PATH, headers=HEAD, json=BODY), 409, "assistant_disabled")
        assert_error(c.post("/assistant/consent", headers=HEAD, json={"accepted": True, "notice_version": "v1"}),
                     409, "assistant_disabled")
        assert_error(c.post("/assistant/consent", headers=HEAD, json={"accepted": False, "notice_version": "v1"}),
                     503, "assistant_unavailable")
        assert c.get("/demo").status_code == 200


@pytest.mark.parametrize("patch", [
    {"provider": "test"}, {"actor": ACTOR}, {"model": "free"}, {"syllabus_text": "test"}, {"document_id": "wrong"},
    {"include_recent_context": "false"}, {"locale": "xx"}, {"question": False}, {"question": "   "},
    {"question": "x"*601}, {"question": "safe\0case"}, {"question": "safe\ud800"},
])
def test_strict_validation_does_not_call_service(monkeypatch, patch):
    class NoCalls(DisabledAssistant):
        def ask(self, **_):
            pytest.fail("invalid request crossed service boundary")

    with client(monkeypatch, service=NoCalls()) as c:
        body = {**BODY, **patch}
        # TestClient's UTF-8 encoder rejects a bare surrogate, so use escaped JSON.
        import json
        r = c.post(PATH, headers={**HEAD,"Content-Type":"application/json"}, content=json.dumps(body))
        assert_error(r, 422, "invalid_request")


def test_key_required_and_revocation_scopes_are_rejected(monkeypatch):
    with client(monkeypatch) as c:
        assert_error(c.post(PATH, json=BODY), 422, "invalid_request")
        r = c.post("/assistant/consent", headers=HEAD,
                   json={"accepted": False, "notice_version": "v1", "include_recent_context": True})
        assert_error(r, 422, "invalid_request")


def test_binding_uses_verified_actor_and_existing_message_envelope(monkeypatch):
    class Installed(DisabledAssistant):
        def ask(self, **kw):
            assert kw["actor"] == ACTOR and kw["key"] == UUID(KEY) and kw["thread_id"] == UUID(THREAD)
            assert kw["payload"].question == BODY["question"] and kw["payload"].document_id == UUID(DOC)
            assert kw["payload"].include_recent_context is False
            return AssistantMessage(id=UUID(KEY), role="assistant", text="Какой вопрос у вас о курсе?",
                                    locale="ru", kind="insufficient", citations=[], outcome="social",
                                    provider="openrouter", model="z-ai/glm-5.3:free")

    with client(monkeypatch, service=Installed()) as c:
        r = c.post(PATH, headers=HEAD, json={**BODY, "question": " " + BODY["question"] + "\n"})
        assert r.status_code == 200 and r.json()["data"]["id"] == KEY
        assert r.json()["data"]["role"] == "assistant" and r.json()["data"]["provider"] == "openrouter"


def test_service_can_revoke_while_disabled_and_stable_errors(monkeypatch):
    class Installed(DisabledAssistant):
        def consent(self, *, actor, key, payload):
            assert actor == ACTOR and key == UUID(KEY) and payload.accepted is False
            return super().status(actor=actor)

        def ask(self, **kw):
            raise AssistantFailure("assistant_daily_limit", retry_after_seconds=60)

    with client(monkeypatch, service=Installed()) as c:
        r = c.post("/assistant/consent", headers=HEAD, json={"accepted": False, "notice_version": "v1"})
        assert r.status_code == 200 and r.json()["data"]["available"] is False
        r = c.post(PATH, headers=HEAD, json=BODY)
        assert_error(r, 429, "assistant_daily_limit")
        assert r.headers["Retry-After"] == "60" and r.json()["error"]["retry_after_seconds"] == 60
