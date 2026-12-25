"""Native HTTP Auto on freshly made, fictional Coast Mapping binaries."""
import pytest
import psycopg

from backend.app.data import auto_chat_turns_pg as turns
from backend.tests.test_assistant_local_broad_deadline import COURSE, EXAM, PROJECT, QUESTIONS, ROOT
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_auto_compose import _history, _send
from backend.tests.test_auto_natural import _cf_consent
from backend.tests.test_d4_prereq_grade import _persist_fixture, _verify_history_citations
from backend.tests.test_p0_prototype_followups import (
    MEDIA, _configure, _record, _reference_fixture,
)
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


def _persist_coast(stage, kind, lines):
    ingested = _reference_fixture(kind, lines)
    _persist_fixture(stage, ingested)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s", (COURSE, stage[2]))
    return ingested


@pytest.mark.parametrize("kind", MEDIA)
@pytest.mark.parametrize("locale,question", QUESTIONS)
def test_native_broad_deadline_actual_extraction_no_egress(monkeypatch, stage, kind, locale, question):
    ingested = _persist_coast(stage, kind, (
        ROOT, "Course description: Students map a fictional coast.",
        "Learning outcomes: Compare cartographic methods.", PROJECT, EXAM,
    ))
    _configure(monkeypatch)
    _cf_consent(stage)
    observed = []
    actual = turns.evaluate_local

    def observe(*args, **kwargs):
        found = actual(*args, **kwargs)
        observed.append(found)
        return found

    monkeypatch.setattr(turns, "evaluate_local", observe)
    receipt = _send(stage, locale, question, include_recent_context=True)
    assert _record(stage, receipt, ingested, question) == ("completed", "local", None, "local_zero")
    assessment = observed[-1]
    assert assessment.outcome == "partial" and assessment.missing == ("deadlines",)
    assert not assessment.covered and not assessment.external_eligible and assessment.source_fingerprint is None
    items = _history(stage)
    answer = items[-1]
    assert answer["locale"] == locale and answer["kind"] == "grounded"
    cite, = answer["citations"]
    assert cite["quote"] == PROJECT and cite["document_id"] == str(stage[7])
    assert PROJECT in answer["text"] and EXAM not in answer["text"]
    _verify_history_citations(stage, items)


@pytest.mark.parametrize("tail", [
    (EXAM,),
    ("Reference materials:", "Teaching format", "Weekly activities", "Research methods", PROJECT, EXAM),
    ("Выдержка из силлабуса прошлого семестра:", "Teaching format", "Weekly activities", "Research methods", PROJECT),
    ("MATH 201 Quantum Mechanics", "Teaching format", "Weekly activities", "Research methods", PROJECT),
    (PROJECT, "Project deadline: 25 March 2027.", EXAM),
])
def test_native_broad_deadline_miss_cannot_egress_with_consent_or_recent_context(monkeypatch, stage, tail):
    ingested = _persist_coast(stage, "docx", (ROOT, "Course description: A fictional coast.", *tail))
    _configure(monkeypatch)
    _cf_consent(stage)
    for locale, question in QUESTIONS:
        receipt = _send(stage, locale, question, include_recent_context=True)
        state = _record(stage, receipt, ingested, question)
        assert state[0] in {"needs_input", "rejected"} and state[1] == state[3] == "none"
    assert not _history(stage)
