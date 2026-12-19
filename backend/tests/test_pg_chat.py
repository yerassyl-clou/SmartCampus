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


@pytest.mark.skipif(not os.getenv("SMARTCAMPUS_CHAT_TEST_SOCKET"), reason="needs private PostgreSQL")
def test_chat_roundtrip(monkeypatch):
    import psycopg

    socket_dir = os.environ["SMARTCAMPUS_CHAT_TEST_SOCKET"]
    assert socket_dir.startswith("/") and os.path.exists(socket_dir + "/.s.PGSQL.5432")
    dsn = psycopg.conninfo.make_conninfo(host=socket_dir, dbname="postgres", port=5432)
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", dsn)
    owner, other, course, document, chunk = [str(uuid4()) for _ in range(5)]
    with psycopg.connect(dsn) as db:
        for user in (owner, other):
            db.execute("INSERT INTO auth.users(id,email_confirmed_at) VALUES (%s,now())", (user,))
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
    app.dependency_overrides[pg_chat.require_actor] = lambda: actor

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
    history = client.get(endpoint).json()["data"]["items"]
    assert [item["role"] for item in history] == ["user", "assistant"]
    assert history[-1] == result
    source = f"/documents/{document}/source?chunk_id="
    assert client.get(source + chunk).json()["data"] == result["citations"][0]
    assert client.get(source + str(uuid4())).status_code == 404
    actor = other
    for url in (endpoint, source + chunk, path + "/candidates"):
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
