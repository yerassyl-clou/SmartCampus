"""Offline provider transport against the disposable local chat database."""
import json
import time
from types import SimpleNamespace
from uuid import uuid4

import httpx
import openai
import pytest
from fastapi import HTTPException

from backend.app.routes.session import verified_claims
from backend.app.routes.v2 import pg_chat
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


def test_no_implicit_provider(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    for mode in ("", "groq", "extractive"):
        monkeypatch.setenv("SMARTCAMPUS_AI_MODE", mode)
        with pytest.raises(HTTPException) as error:
            pg_chat.send(None, uuid4(), pg_chat.Question(question="Quiz?"), uuid4(), "fixture")
        assert error.value.status_code == 503


def test_groq_dispatch(monkeypatch, synthetic_chat_cluster):
    import psycopg
    dsn = synthetic_chat_cluster
    monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", dsn)
    monkeypatch.setenv("SMARTCAMPUS_AI_MODE", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    monkeypatch.delenv("SMARTCAMPUS_METRICS_RELEASE_ID", raising=False)
    session, course, document, chunk, thread = [uuid4() for _ in range(5)]
    with psycopg.connect(dsn) as db:
        actor = str(db.execute("SELECT owner_key FROM auth_profiles WHERE NOT is_admin LIMIT 1").fetchone()[0])
        db.execute("INSERT INTO auth.sessions VALUES (%s,%s,now()+interval '1 hour')", (session, actor))
        db.execute("""UPDATE auth_profiles SET verified_consent=true,consent_accepted_at=now(),
            consent_version=(SELECT current_version FROM consent_policy) WHERE owner_key=%s""", (actor,))
        db.execute("INSERT INTO courses(id,owner_key,title) VALUES (%s,%s,'Math')", (course, actor))
        db.execute("INSERT INTO threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Chat')", (thread, actor, course))
        db.execute("""INSERT INTO documents(id,owner_key,course_id,title,ingestion_status)
            VALUES (%s,%s,%s,'Outline','ready')""", (document, actor, course))
        db.execute("""INSERT INTO document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
            VALUES (%s,%s,%s,0,'p1','Quiz due Monday. Week 3')""", (chunk, actor, document))

    calls = []
    def transport(request):
        payload = json.loads(request.content)
        calls.append(payload)
        assert payload["model"] == "openai/gpt-oss-20b"
        assert str(document) not in str(payload)
        with psycopg.connect(dsn) as db:
            assert db.execute("SELECT reserved_tokens FROM ai_usage_ledger WHERE state='sending'").fetchone() == (1500,)
        if len(calls) == 1:
            raise httpx.ReadTimeout("fixture")
        return httpx.Response(200, json={"id":"fixture","object":"chat.completion","created":0,
            "model":payload["model"],"usage":{"total_tokens":117,"prompt_tokens":100,"completion_tokens":17},
            "choices":[{"index":0,"finish_reason":"stop","message":{
                "role":"assistant","content":json.dumps({"chunk_id": str(chunk)})}}]})

    sdk = openai.OpenAI
    monkeypatch.setattr(openai, "OpenAI", lambda **opts: sdk(
        **opts, http_client=httpx.Client(transport=httpx.MockTransport(transport))))
    request = SimpleNamespace(method="POST", url=SimpleNamespace(path=f"/threads/{thread}/messages"),
                              state=SimpleNamespace(request_id="test"))
    question = pg_chat.Question(question="When is the quiz?")
    token = verified_claims.set(dict(sub=actor, session_id=str(session), exp=int(time.time())+600,
        role="authenticated", aud="authenticated", iss="https://staging.supabase.co/auth/v1",
        is_anonymous=False, amr=[{"method":"oauth"}]))
    try:
        key = uuid4()
        for _ in range(2):
            with pytest.raises(HTTPException) as error:
                pg_chat.send(request, thread, question, key, actor)
            assert error.value.detail == "provider_timeout"
        assert len(calls) == 1
        with psycopg.connect(dsn) as db:
            assert db.execute("SELECT state,charged_tokens FROM ai_usage_ledger").fetchall() == [("uncertain",1500)]
            assert db.execute("SELECT count(*) FROM messages").fetchone() == (0,)
        key = uuid4()
        for _ in range(2):
            result = pg_chat.send(request, thread, question, key, actor)["data"]
            assert result["citations"][0]["quote"] == "Quiz due Monday."
        assert len(calls) == 2
        with psycopg.connect(dsn) as db:
            assert db.execute("SELECT charged_tokens FROM ai_usage_ledger WHERE state='settled'").fetchall() == [(117,)]
    finally:
        verified_claims.reset(token)
