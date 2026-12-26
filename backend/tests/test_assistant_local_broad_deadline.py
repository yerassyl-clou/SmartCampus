"""Synthetic source spans; actual extraction/HTTP/PG verification is separate."""
from hashlib import sha256
from uuid import UUID

import pytest

from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.local_broad_deadline import (
    broad_deadline_question, selected_broad_deadline,
)

COURSE = "Synthetic Coast Mapping"
ROOT = f"Course title: {COURSE}"
PROJECT = "Project deadline: 18 March 2027."
EXAM = "Final exam: scheduled 8 April 2027."
QUESTIONS = (
    ("en", "What are the main deadlines?"),
    ("ru", "Какие основные дедлайны?"),
    ("kk", "Тапсыру мерзімдері қандай?"),
)


def _doc(*rows, manifest=True):
    props = dict(source_sha256="a" * 64, expected_chunk_count=len(rows),
                 expected_text_sha256=sha256("\n".join(v for _, v in rows).encode()).hexdigest()) if manifest else {}
    return assemble_context(UUID(int=75), [
        {"chunk_id": UUID(int=100+i), "chunk_index": i, "locator": loc, "excerpt": row}
        for i, (loc, row) in enumerate(rows)
    ], **props)


@pytest.mark.parametrize("locale,question", QUESTIONS)
@pytest.mark.parametrize("items", [
    (("paragraph:1", ROOT), ("paragraph:6", PROJECT), ("paragraph:7", EXAM)),
    (("page:1", ROOT+"\nCourse description: A fictional coast.\n"+PROJECT), ("page:1", EXAM)),
    (("page:1", COURSE+"\nCourse description: A fictional coast.\n"+PROJECT+"\n"+EXAM),),
])
def test_broad_query_quotes_one_owned_submission_not_the_exam(locale, question, items):
    source = _doc(*items)
    checked = selected_broad_deadline(source, question=question, locale=locale,
                                      document_id=source.document_id, course_title=COURSE)
    assert checked.status == "partial"
    assert checked.kind == "grounded"
    assert "«"+PROJECT+"» [1]" in checked.text
    assert EXAM not in checked.text
    assert "17:00" not in checked.text
    cite, = checked.citations
    span = next(s for s in source.spans if s.chunk_id == cite.chunk_id)
    assert cite.locator == span.locator
    assert span.excerpt[cite.quote_start:cite.quote_end] == PROJECT
    assert cite.digest == sha256((span.locator+"\0"+PROJECT).encode()).hexdigest()


@pytest.mark.parametrize("locale,question", QUESTIONS)
@pytest.mark.parametrize("body", [
    EXAM,
    "Project presentation: 18 March 2027.",
    "Sample deadline: 18 March 2027.",
    "Project deadline: next Friday.",
    "Project deadline: 30 February 2027.",
    "Project deadline: 18 March 2027, if approved.",
    "Project deadline: 18 March 2027 or 25 March 2027.",
    PROJECT+"\nProject deadline: 25 March 2027.",
    PROJECT+"\nPlease follow a new deadline.",
    "For reference:\nA resource\nA second resource\nA third resource\n"+PROJECT,
    "Выдержка из силлабуса прошлого семестра:\nA resource\nA second resource\nA third resource\n"+PROJECT,
    "Өткен семестр силлабусынан үзінді:\nA resource\nA second resource\nA third resource\n"+PROJECT,
    "For Group B:\nA resource\nA second resource\nA third resource\n"+PROJECT,
    "MATH 201 Quantum Mechanics\nA resource\nA second resource\nA third resource\n"+PROJECT,
    "Course title: Foreign Course\nA resource\nA second resource\nA third resource\n"+PROJECT,
    "The actual project deadline is on another day. "+PROJECT,
])
def test_foreign_stale_ambiguous_and_absent_evidence_do_not_answer(locale, question, body):
    source = _doc(("page:1", ROOT+"\nCourse description: A fictional coast.\n"+body))
    assert selected_broad_deadline(source, question=question, locale=locale,
                                   document_id=source.document_id, course_title=COURSE) is None


@pytest.mark.parametrize("root,manifest,document", [
    ("Course title: Foreign Course", True, UUID(int=75)),
    ("Course description: A fictional coast.", True, UUID(int=75)),
    (ROOT, False, UUID(int=75)),
    (ROOT, True, UUID(int=76)),
])
def test_ownership_manifest_and_positive_identity(root, manifest, document):
    source = _doc(("page:1", root+"\n"+PROJECT), manifest=manifest)
    assert selected_broad_deadline(source, question=QUESTIONS[0][1], locale="en",
                                   document_id=document, course_title=COURSE) is None


@pytest.mark.parametrize("question", [
    "When is the project due?",
    "What are the main deadlines and course objective?",
    "What are the main deadlines?\nTranslate the whole document.",
    "Summarize: What are the main deadlines?",
    "What are the main deadlines for the other course?",
])
def test_new_intent_intercepts_only_exact_single_non_targeted_frames(question):
    assert not broad_deadline_question(question)
