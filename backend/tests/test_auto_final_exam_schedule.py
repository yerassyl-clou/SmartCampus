"""Exact Dot4 synthetic s04 and narrowly altered, wholly fictional variants."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import psycopg
import pytest
from docx import Document

from backend.app.data import auto_chat_turns_pg as turns
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_auto_compose import _send, _history
from backend.tests.test_auto_natural import _cf_consent
from backend.tests.test_d4_prereq_grade import _persist_fixture, _verify_history_citations
from backend.tests.test_p0_prototype_followups import _configure, _record
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401

S04 = Path(__file__).with_name("fixtures") / "auto_final_exam_s04.docx"
S04_SHA = "e915475917d84c07d9f8469c609ced6a66de0dcecd5b33b5f8289cd0a8a15440"
COURSE = "Synthetic Coast Mapping"
DATE = "Final exam: scheduled 8 April 2027."
WEIGHT = "Final exam | 40%"
PROJECT = "Project deadline: 18 March 2027."
WHEN = (("en", "When is the final exam?"), ("ru", "Когда будет итоговый экзамен?"),
        ("kk", "Қорытынды емтихан қашан болады?"))
WEEK = (("en", "Which week is the final exam?"), ("ru", "На какой неделе будет итоговый экзамен?"),
        ("kk", "Қорытынды емтихан қай аптада өтеді?"))
DATE_QUESTIONS = (("en", "What date is the final exam?"), ("ru", "Какая дата итогового экзамена?"),
                  ("kk", "Қорытынды емтиханның күні қандай?"))


def _persist(stage, *, replacement=None, tail=(), title=COURSE):
    raw = S04.read_bytes()
    assert len(raw) == 36959 and sha256(raw).hexdigest() == S04_SHA
    if replacement is not None or tail or title != COURSE:
        doc = Document(BytesIO(raw))
        if replacement is not None:
            event = next(p for p in doc.paragraphs if p.text == DATE)
            event.text = replacement
        if title != COURSE:
            next(p for p in doc.paragraphs if p.text == "Course title: " + COURSE).text = "Course title: " + title
        for line in tail:
            doc.add_paragraph(line)
        out = BytesIO()
        doc.save(out)
        raw = out.getvalue()
    ingested = ingest_document(raw, "s04.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    _persist_fixture(stage, ingested)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s", (COURSE, stage[2]))
    return ingested


def _assert_event(stage, receipt, data, question, locale, expected, locator=None):
    assert _record(stage, receipt, data, question) == ("completed", "local", None, "local_zero")
    items = _history(stage)
    answer = items[-1]
    assert answer["locale"] == locale and answer["id"] == receipt["assistant_message_id"]
    cite, = answer["citations"]
    assert cite["quote"] == expected and cite["document_id"] == str(stage[7])
    if locator is not None:
        assert cite["page_or_section"] == locator
    assert expected in answer["text"] and WEIGHT not in answer["text"] and PROJECT not in answer["text"]
    assert "40%" not in answer["text"] and "18 March" not in answer["text"] and "17:00" not in answer["text"]
    _verify_history_citations(stage, items)
    return answer


def _no_response(stage, receipt, data, question):
    state = _record(stage, receipt, data, question)
    assert state[0] in ("needs_input", "rejected") and state[1] == state[3] == "none"
    assert receipt["assistant_message_id"] is None


@pytest.mark.parametrize("locale,question", (*WHEN, *DATE_QUESTIONS))
def test_native_exact_s04_date_not_weight(monkeypatch, stage, locale, question):
    data = _persist(stage)
    assert ("paragraph:7", DATE) in data.chunks and ("table:1,row:4", WEIGHT) in data.chunks
    _configure(monkeypatch)
    _cf_consent(stage)
    seen = []
    real = turns.evaluate_local
    def observe(*args, **kwargs):
        assessment = real(*args, **kwargs)
        seen.append(assessment)
        return assessment
    monkeypatch.setattr(turns, "evaluate_local", observe)
    baseline = question == WHEN[0][1]
    if baseline:
        # Same flag/default and exact binary as the decisive old local run.
        monkeypatch.delenv("SMARTCAMPUS_AUTO_BROAD_CF", raising=False)
    response = _send(stage, locale, question, include_recent_context=not baseline)
    _assert_event(stage, response, data, question, locale, DATE, "paragraph:7")
    assert seen[-1].outcome == "partial" and not seen[-1].external_eligible and seen[-1].source_fingerprint is None
    assert "8 April 2027" in _history(stage)[-1]["text"]


@pytest.mark.parametrize("locale,question,event", [
    (*WEEK[0], "Week 15: Final exam."),
    (*WEEK[1], "Неделя 15: Итоговый экзамен."),
    (*WEEK[2], "15-апта: Қорытынды емтихан."),
])
def test_native_final_exam_week_is_not_calendar_date(monkeypatch, stage, locale, question, event):
    data = _persist(stage, replacement=event)
    _configure(monkeypatch)
    _cf_consent(stage)
    answer = _assert_event(stage, _send(stage, locale, question, include_recent_context=True), data, question, locale, event, "paragraph:7")
    assert "8 April" not in answer["text"]
    date_question = dict(DATE_QUESTIONS)[locale]
    _no_response(stage, _send(stage, locale, date_question, include_recent_context=True), data, date_question)
    assert len(_history(stage)) == 2


@pytest.mark.parametrize("replacement,tail,title", [
    ("", (), COURSE),  # actual weight and unrelated project date are retained
    ("Midterm exam: scheduled 8 April 2027.", (), COURSE),
    ("Final exam: scheduled 30 February 2027.", (), COURSE),
    ("Final exam: scheduled 8 April 2027, 27:99.", (), COURSE),
    ("Final exam: tentatively scheduled 8 April 2027.", (), COURSE),
    ("Reference materials:\nTeaching notes\n" + DATE, (), COURSE),
    ("Выдержка из силлабуса прошлого семестра:\nTeaching notes\n" + DATE, (), COURSE),
    ("MATH 201 Quantum Mechanics\nTeaching notes\n" + DATE, (), COURSE),
    (DATE, ("Final exam: scheduled 15 April 2027.",), COURSE),
    (DATE, ("One separate note", "The exam is cancelled."), COURSE),
    (DATE, ("Schedule for Group B:", "Other instructions"), COURSE),
    (DATE, (), "Foreign Course"),
])
def test_native_exam_schedule_unproved_no_weight_no_wire(monkeypatch, stage, replacement, tail, title):
    data = _persist(stage, replacement=replacement, tail=tail, title=title)
    _configure(monkeypatch)
    _cf_consent(stage)
    for locale, question in WHEN:
        _no_response(stage, _send(stage, locale, question, include_recent_context=True), data, question)
    assert not _history(stage)


def test_native_exam_week_not_inferred_and_foreign_query_denied(monkeypatch, stage):
    data = _persist(stage)
    _configure(monkeypatch)
    _cf_consent(stage)
    for locale, question in (*WEEK, ("en", "When is the final exam in Physics?"),
                             ("ru", "Когда итоговый экзамен другого курса?"),
                             ("kk", "Қорытынды емтихан қашан болады басқа пәнде?")):
        _no_response(stage, _send(stage, locale, question, include_recent_context=True), data, question)
    assert not _history(stage)


def test_native_existing_final_exam_weight_control(monkeypatch, stage):
    data = _persist(stage)
    _configure(monkeypatch)
    _cf_consent(stage)
    question = "What is the final exam weight?"
    receipt = _send(stage, "en", question)
    assert _record(stage, receipt, data, question) == ("completed", "local", None, "local_zero")
    answer = _history(stage)[-1]
    assert "40%" in answer["text"] and DATE not in answer["text"]
    assert answer["citations"][0]["quote"] == WEIGHT
    _verify_history_citations(stage, _history(stage))

@pytest.mark.parametrize("question,event", [
    ("On what date is the final exam?", DATE),
    ("In which week is the final exam?", "Week 15: Final exam."),
])
def test_native_final_exam_timing_preposition(monkeypatch, stage, question, event):
    data = _persist(stage, replacement=None if event == DATE else event)
    _configure(monkeypatch)
    _cf_consent(stage)
    _assert_event(stage, _send(stage, "en", question, include_recent_context=True), data, question, "en", event, "paragraph:7")


# Decisive follow-up on the unchanged owner-supplied exact s04. Only
# these whole temporal frames are newly recognized; not an exam topic,
# weight or a provider intent.
NATURAL_DATE_ALIASES = (
    ("en", "What day is the final exam?"),
    ("en", "What’s the final exam date?"),
    ("en", "What's the final exam date?"),
    ("en", "What is the final exam date?"),
    ("ru", "Какого числа итоговый экзамен?"),
)


@pytest.mark.parametrize("locale,question", NATURAL_DATE_ALIASES)
def test_native_s04_natural_day_date_aliases(monkeypatch, stage, locale, question):
    data = _persist(stage)
    _configure(monkeypatch)
    _cf_consent(stage)
    # Preserve the precise original diagnostic flags for the reproduced
    # curly-apostrophe case. Other forms exercise the consented broad gate.
    local_diagnostic = question == NATURAL_DATE_ALIASES[1][1]
    if local_diagnostic:
        monkeypatch.delenv("SMARTCAMPUS_AUTO_BROAD_CF", raising=False)
    receipt = _send(stage, locale, question, include_recent_context=not local_diagnostic)
    _assert_event(stage, receipt, data, question, locale, DATE, "paragraph:7")


@pytest.mark.parametrize("replacement,title", [("", COURSE), (DATE, "Foreign Course")])
def test_native_exam_natural_day_date_aliases_unproved(monkeypatch, stage, replacement, title):
    data = _persist(stage, replacement=replacement, title=title)
    _configure(monkeypatch)
    _cf_consent(stage)
    for locale, question in NATURAL_DATE_ALIASES:
        _no_response(stage, _send(stage, locale, question, include_recent_context=True), data, question)
    assert not _history(stage)


def test_native_exam_natural_day_date_aliases_foreign_question(monkeypatch, stage):
    data = _persist(stage)
    _configure(monkeypatch)
    _cf_consent(stage)
    for locale, question in (
        ("en", "What day is the final exam in Physics?"),
        ("en", "What’s the final exam date for another course?"),
        ("en", "What's the final exam date and weight?"),
        ("ru", "Какого числа итоговый экзамен другого курса?"),
    ):
        _no_response(stage, _send(stage, locale, question, include_recent_context=True), data, question)
    assert not _history(stage)


def test_native_conversational_exam_cross_ui_and_history(monkeypatch, stage):
    data = _persist(stage)
    _configure(monkeypatch)
    _cf_consent(stage)
    for ui, locale, question in (
        ("kk", "en", "Can you tell me when the final exam is?"),
        ("en", "ru", "Подскажи, когда у нас итоговый экзамен?"),
        ("en", "ru", "Когда финал?"),
        ("ru", "kk", "Айтыңызшы, қорытынды емтихан қашан болады?"),
        ("en", "kk", "Когда финал? Ответь на казахском."),
    ):
        receipt = _send(stage, ui, question, include_recent_context=True)
        _assert_event(stage, receipt, data, question, locale, DATE, "paragraph:7")
