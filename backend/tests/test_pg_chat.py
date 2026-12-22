"""Offline chat checks. The integration test uses an isolated, migrated Unix-socket cluster."""
import os
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.routes.v2 import pg_chat


def test_extractive_answer_requires_match_and_retains_exact_utf8():
    text = "Задание " * 100 + "Research brief due 2026-12-01."
    rows = [{"quote": text, "chunk_id": "1"}]
    result = pg_chat.extract_answer(pg_chat.Question(question="When is the brief due?", locale="ru"), rows)
    quote = result["citations"][0]["quote"]
    assert quote in text and "brief" in quote and len(quote.encode()) <= 600
    other = pg_chat.extract_answer(pg_chat.Question(question="What is the cafeteria menu?"), rows)
    assert other["kind"] == "insufficient" and not other["citations"]


@pytest.fixture
def synthetic_chat_cluster(monkeypatch):
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    if os.environ.get("SMARTCAMPUS_CHAT_TEST") != "1":
        pytest.skip("set SMARTCAMPUS_CHAT_TEST=1 with local PostgreSQL 16")
    script = Path(__file__).resolve().parents[2] / "tools/closed_stage/stage.py"
    with tempfile.TemporaryDirectory(prefix="sc-chat.", dir="/tmp") as home:
        monkeypatch.setenv("HOME", str(Path(home).resolve()))
        def stage(action):
            return subprocess.check_output([sys.executable, str(script), action], text=True).strip()
        try:
            stage("start")
            yield stage("dsn")
        finally:
            if (Path(home) / ".smartcampus-closed-stage/cluster/postmaster.pid").exists():
                stage("stop")


def test_chat_roundtrip(monkeypatch, synthetic_chat_cluster):
    import time
    import psycopg
    from backend.app.routes.session import verified_claims

    monkeypatch.setenv("SMARTCAMPUS_AI_MODE", "extractive")
    dsn = synthetic_chat_cluster
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", dsn)
    monkeypatch.delenv("SMARTCAMPUS_METRICS_RELEASE_ID", raising=False)
    course, document, chunk = [str(uuid4()) for _ in range(3)]
    with psycopg.connect(dsn) as db:
        owner, other = [str(r[0]) for r in db.execute("SELECT id FROM auth.users WHERE email IN ('student@example.test','operator@example.test') ORDER BY email DESC")]
        sessions = {user: str(uuid4()) for user in [owner, other]}
        for user in (owner, other):
            db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (sessions[user],user))
            db.execute("""UPDATE auth_profiles SET verified_consent=true,consent_accepted_at=now(),
                consent_version=(SELECT current_version FROM consent_policy) WHERE owner_key=%s""", (user,))
        db.execute("INSERT INTO courses(id,owner_key,title) VALUES (%s,%s,'Math')", (course, owner))
        db.execute("""INSERT INTO documents(id,owner_key,course_id,title,ingestion_status)
            VALUES (%s,%s,%s,'Outline','ready')""", (document, owner, course))
        db.execute("""INSERT INTO document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
            VALUES (%s,%s,%s,0,'p1','Quiz due 2027-01-10. Week 3')""", (chunk, owner, document))

    app = FastAPI()
    app.include_router(pg_chat.router)
    actor = owner
    async def signed_actor():
        now = int(time.time())
        verified_claims.set(dict(sub=actor, session_id=sessions[actor], exp=now+3600, iat=now,
            role="authenticated", aud="authenticated", iss="https://staging.supabase.co/auth/v1",
            is_anonymous=False, amr=[{"method": "oauth", "timestamp": now}]))
        return actor
    app.dependency_overrides[pg_chat.require_actor] = signed_actor

    @app.middleware("http")
    async def trace(request, call_next):
        request.state.request_id = "test"
        return await call_next(request)

    client = TestClient(app)

    def post(path, body=None, key=None):
        return client.post(path, json=body, headers={"Idempotency-Key": key or str(uuid4())})

    path = f"/courses/{course}"
    thread = post(path + "/threads").json()["data"]["id"]
    endpoint = f"/threads/{thread}/messages"
    question, key = {"question": "When is the quiz?"}, str(uuid4())
    first = post(endpoint, question, key)
    assert first.status_code == 200, first.text
    result = first.json()["data"]
    assert result["kind"] == "grounded"
    assert post(endpoint, question, key).json()["data"] == result
    assert post(endpoint, {"question": "different"}, key).status_code == 409
    empty = post(path + "/threads").json()["data"]["id"]
    listing = client.get(path + "/threads").json()["data"]["items"]
    latest, unused = sorted(listing, key=lambda row: row["activity_rank"])
    assert latest["id"] == thread and latest["preview"] == question["question"]
    assert unused["id"] == empty and unused["preview"] is None
    history = client.get(endpoint).json()["data"]["items"]
    assert [item["role"] for item in history] == ["user", "assistant"]
    assert history[-1] == result
    check = {"Idempotency-Key": key}
    assert client.get(endpoint, headers=check).json()["data"]["acknowledged_id"] == result["id"]
    assert "acknowledged_id" not in client.get(endpoint + "?limit=1", headers=check).json()["data"]
    assert "acknowledged_id" not in client.get(f"/threads/{empty}/messages", headers=check).json()["data"]
    source = f"/documents/{document}/source?chunk_id="
    full = client.get(source + chunk).json()["data"]
    assert full["quote"] == "Quiz due 2027-01-10. Week 3"
    citation = result["citations"][0]
    assert citation == {**full, "quote": "Quiz due 2027-01-10."}
    assert citation["quote"] in full["quote"]
    assert client.get(source + str(uuid4())).status_code == 404
    actor = other
    for url in (endpoint, source + chunk, path + "/candidates", path + "/threads"):
        assert client.get(url).status_code == 404
    actor = owner
    explicit, vague = client.get(path + "/candidates").json()["data"]["items"]
    assert post(f"/candidates/{vague['id']}/confirm").status_code == 422
    assert post(f"/candidates/{vague['id']}/reject").status_code == 200
    url = f"/candidates/{explicit['id']}/confirm"
    assert post(url).json()["data"]["date"] == "2027-01-10"
    assert post(url).status_code == 404
    assert client.get(path + "/candidates").json()["data"]["items"] == []
    with psycopg.connect(dsn) as db:
        db.execute("UPDATE documents SET deleted_at=now() WHERE id=%s", (document,))
    assert client.get(source + chunk).status_code == 404
    assert post(endpoint, question, key).json()["data"]["text"] == "[Source removed]"
    for _ in range(3):
        assert post(endpoint, question).json()["data"]["kind"] == "insufficient"
    assert post(endpoint, question).status_code == 429
    # A full general-search window must not prevent local admission.
    local = {"question": "What is the grading breakdown?"}
    for _ in range(6):
        assert post(endpoint, local).status_code == 200
    assert post(endpoint, local).status_code == 429
    assert post(endpoint, question, key).json()["data"]["text"] == "[Source removed]"


def test_named_assignment_must_match_in_the_returned_quote():
    unrelated = "Quiz is due in April."
    target = "Orchid fieldwork is due on 2027-02-18."
    ask = pg_chat.Question(question="When is Orchid fieldwork due?")
    for text in (unrelated, "Fieldwork for another course is due soon.", "Orchid. Fieldwork is due soon."):
        result = pg_chat.extract_answer(ask, [{"quote": text, "chunk_id": "a"}])
        assert result["kind"] == "insufficient" and result["citations"] == []
    long = unrelated + " " + "Текст " * 170 + target
    result = pg_chat.extract_answer(ask, [{"quote": unrelated, "chunk_id": "a"},
                                          {"quote": long, "chunk_id": "b"}])
    item, = result["citations"]
    assert item["chunk_id"] == "b" and target in item["quote"] and item["quote"] in long
    assert len(item["quote"].encode()) <= 600 and unrelated not in item["quote"]
