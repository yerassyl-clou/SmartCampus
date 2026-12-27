"""Real local PG, generated DOCX, no provider or user data."""

from io import BytesIO

import psycopg
import pytest
from backend.app.routes.v2 import auto_turns
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_auto_compose import _empty_wire, _history, _send
from backend.tests.test_d4_prereq_grade import (
    _persist_fixture,
    _verify_history_citations,
)
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401
from docx import Document


def _usage(fixture):
    with psycopg.connect(fixture[0]) as db:
        return tuple(
            db.execute(statement).fetchall()
            for statement in (
                "SELECT to_jsonb(t)::text FROM public.ai_usage_ledger t ORDER BY 1",
                "SELECT to_jsonb(t)::text FROM smartcampus_private.assistant_usage_daily t ORDER BY 1",
                "SELECT to_jsonb(t)::text FROM smartcampus_private.assistant_provider_backoff t ORDER BY 1",
                "SELECT count(*) FROM smartcampus_private.auto_chat_turns WHERE child_fingerprint IS NOT NULL",
            )
        )


def test_native_compound_history_replay_and_isolation(monkeypatch, stage):  # noqa: F811
    title = "Optical Systems"
    goal = "Course objective: Learn to compare optical signals."
    document = Document()
    document.add_paragraph("Course title: " + title)
    document.add_paragraph("Course description: This course introduces optical systems.")
    document.add_paragraph(goal)
    table = document.add_table(rows=0, cols=2)
    for k, v in (
        ("Assessment component", "Weight (%)"),
        ("Project", "62"),
        ("Final exam", "38"),
        ("Total", "100"),
    ):
        first, second = table.add_row().cells
        first.text, second.text = k, v
    stream = BytesIO()
    document.save(stream)
    _persist_fixture(
        stage,
        ingest_document(
            stream.getvalue(),
            "signals.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
    )
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s", (title, stage[2]))
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF", "1")
    monkeypatch.setattr(auto_turns, "get_assistant_service", lambda *_: pytest.fail("unexpected sender"))
    ledger = _usage(stage)
    pairs = []
    for locale, question in [
        ("en", "What is this course about and how is it graded?"),
        ("ru", "Какая разбалловка и когда финальный экзамен?"),
        ("kk", "Пәннің мақсаты қандай және бағалау жүйесі қандай?"),
    ]:
        receipt = _send(stage, locale, question, include_recent_context=False)
        assert (receipt["state"], receipt["route"], receipt["budget"]) == ("completed", "local", "local_zero")
        pairs.extend([receipt["user_message_id"], receipt["assistant_message_id"]])
    history = _history(stage)
    assert [m["id"] for m in history] == pairs
    assert "introduces optical systems" in history[1]["text"]
    assert "дата финального экзамена" in history[3]["text"]
    assert goal in history[5]["text"]
    assert all("62%" in m["text"] and "38%" in m["text"] for m in history[1::2])
    _verify_history_citations(stage, history)
    _empty_wire(stage)
    assert ledger == _usage(stage)
    stage[4][0] = stage[3]
    denied = stage[1].get(f"/threads/{stage[5]}/messages")
    assert denied.status_code in (403, 404) and goal not in denied.text
