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
            pg_chat.select_answer(pg_chat.Question(question="Quiz?"), [{"chunk_id":"1","quote":"Quiz."}], "", None)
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
        def usage():
            data = pg_chat.chat_usage(request, actor)["data"]
            assert data["daily_limit"] == 6
            assert data["resets_at"].timestamp() % 86400 == 19 * 3600  # UTC
            return data["used"]

        assert usage() == 2
        with psycopg.connect(dsn, autocommit=True) as db:
            # An old skipped selection, a local answer and a real call.
            for outcome, tokens in [("groq", 0), ("local_extractive", 0), ("groq", 121)]:
                db.execute("""INSERT INTO ai_usage_ledger(operation_id,actor_class,subject_key,
                    almaty_day,reserved_tokens,state,send_started_at,charged_tokens,outcome_code)
                    VALUES (%s,'registered',%s,(now() at time zone 'Asia/Almaty')::date,
                            1500,'settled',now()-interval '5 minutes',%s,%s)""",
                           (uuid4(), actor, tokens, outcome))
            assert usage() == 3
            for _ in range(2):
                db.execute("""INSERT INTO ai_usage_ledger(operation_id,actor_class,subject_key,
                    almaty_day,reserved_tokens,state,send_started_at)
                    VALUES (%s,'registered',%s,(now() at time zone 'Asia/Almaty')::date,
                            1500,'sending',now()-interval '5 minutes')""", (uuid4(), uuid4()))
            for expected in (4, 5, 6):
                # Advance only the test cluster's rolling windows.
                db.execute("DELETE FROM smartcampus_private.chat_window")
                db.execute("UPDATE ai_usage_ledger SET send_started_at=now()-interval '5 minutes'")
                pg_chat.send(request, thread, question, uuid4(), actor)
                assert usage() == expected
            assert db.execute("""SELECT count(*) FROM ai_usage_ledger WHERE state='uncertain'
                              AND charged_tokens=1500 AND outcome_code='dispatch_interrupted'""").fetchone() == (2,)
            denied = uuid4()
            for _ in range(2):
                with pytest.raises(HTTPException, match="chat_limit"):
                    pg_chat.send(request, thread, question, denied, actor)
            assert len(calls) == 5
            for i in range(9):
                local = pg_chat.Question(question=f"Cafeteria {i}?")
                if i == 6:
                    with pytest.raises(HTTPException, match="chat_rate_limit"):
                        pg_chat.send(request, thread, local, uuid4(), actor)
                    db.execute("UPDATE smartcampus_private.syllabus_window "
                               "SET started_at=now()-interval '61 seconds'")
                assert pg_chat.send(request, thread, local, uuid4(), actor)["data"]["kind"] == "insufficient"
            assert usage() == 6 and len(calls) == 5
            assert db.execute("SELECT count(*) FROM ai_usage_ledger").fetchone() == (10,)
            # A full provider budget must not disable local syllabus answers.
            db.execute("UPDATE smartcampus_private.syllabus_window "
                       "SET started_at=now()-interval '61 seconds'")
            db.execute("UPDATE courses SET title='OTD' WHERE id=%s", (course,))
            for index, text in enumerate((
                "Discipline: Ocean Technology Design\nCourse Description: Students build wave sensors.",
                "Learning Outcomes: Measure tidal currents.",
                "Quizzes | 28%", "Final exam | 72%", "Total | 100%",
            ), 1):
                db.execute("""INSERT INTO document_chunks(owner_key,document_id,chunk_index,locator,excerpt)
                    VALUES (%s,%s,%s,%s,%s)""", (actor, document, index, "page:2", text))
        monkeypatch.delenv("GROQ_API_KEY")
        for question_text, expected in (
            ("Привет, какая разбалловка по дисциплине?", "72%"),
            ("какая разбалловка по дисциплине", "28%"),
            ("что ты знаешь о курсе ocean technology design", "wave sensors"),
            ("О чём OTD?", "tidal currents"),
        ):
            body = pg_chat.Question(question=question_text)
            key = uuid4()
            result = pg_chat.send(request, thread, body, key, actor)["data"]
            assert result["kind"] == "grounded" and result["locale"] == "ru"
            assert expected in result["text"] and len(result["citations"]) == 2
            assert pg_chat.send(request, thread, body, key, actor)["data"] == result
            for citation in result["citations"]:
                source = pg_chat.source_excerpt(request, document, citation["chunk_id"], actor)["data"]
                assert citation["quote"] in source["quote"]
        assert usage() == 6 and len(calls) == 5

    finally:
        verified_claims.reset(token)


@pytest.mark.parametrize("tag,limit,allowed", [
    ("", 15, False), ("invalid tag", 15, False), ("fixture_account", 6, False),
    ("fixture_account", 15, True),
])
def test_hosted_rejects_legacy_groq_admission(monkeypatch, tag, limit, allowed):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("SMARTCAMPUS_ORDINARY_GROQ_ACCOUNT_TAG", tag)
    calls = []

    class Db:
        def execute(self, sql, *args):
            calls.append(sql)
            return SimpleNamespace(fetchone=lambda: {"created": True, "ok": True, "daily_limit": limit})

    assert pg_chat._strict_chat_budget(Db()) is allowed
    if allowed:
        pg_chat.admit(Db(), uuid4(), uuid4(), 1500)
        assert "chat_usage" in calls[-1] and "begin_ai_send" in calls[-2]
    else:
        with pytest.raises(HTTPException, match="provider_unavailable"):
            pg_chat.admit(Db(), uuid4(), uuid4(), 1500)
