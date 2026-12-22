"""Validation reason categories use only synthetic syllabus excerpts."""
import json
from uuid import UUID

import pytest

from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.validate import AnswerRejection, ValidationError, validate_answer

EXAM = "The final exam is worth 40%."
DEADLINE = "The project deadline is 2026-11-10."
OVERVIEW = "The course covers teamwork."
REPEATED = "The instructor reviews the rubric."


def source():
    doc = UUID("11111111-1111-4111-8111-111111111111")
    return assemble_context(doc, [
        {"document_id":doc,"chunk_id":UUID("22222222-2222-4222-8222-222222222222"),
         "chunk_index":0,"locator":"page:1","excerpt":"\n".join((EXAM, DEADLINE, OVERVIEW, REPEATED))},
        {"document_id":doc,"chunk_id":UUID("33333333-3333-4333-8333-333333333333"),
         "chunk_index":1,"locator":"page:2","excerpt":REPEATED},
    ])


def answer(text, quote, status="grounded"):
    return json.dumps({"status":status,"claims":[{"text":text,"quotes":[quote]}],"note":""})


@pytest.mark.parametrize("content,expected", [
    ('{"status":"grounded",', AnswerRejection.JSON),
    ('{"status":"grounded","status":"partial","claims":[],"note":""}', AnswerRejection.JSON),
    (json.dumps({"status":"grounded","claims":[],"note":"","extra":True}), AnswerRejection.SCHEMA),
    (answer(EXAM, "The final exam is worth 40 percent."), AnswerRejection.QUOTE),
    (answer(REPEATED, REPEATED), AnswerRejection.QUOTE),
    (answer("The final exam is worth 42%.", EXAM), AnswerRejection.NUMERIC_DATE),
    (answer("The project deadline is 2026-11-11.", DEADLINE), AnswerRejection.NUMERIC_DATE),
    (answer("The course covers visual design.", OVERVIEW), AnswerRejection.SEMANTIC),
    (answer(EXAM, EXAM, status="missing"), AnswerRejection.DEFAULT),
])
def test_reason_marks_only_the_failed_stage(content, expected):
    with pytest.raises(ValidationError) as rejected:
        validate_answer(content, source(), locale="en")
    assert rejected.value.reason is expected
    assert rejected.value.args == ("assistant_unverified_answer",)


def test_verbatim_answer_and_reopenable_citation_unaffected():
    result = validate_answer(answer(EXAM, EXAM), source(), locale="en")
    assert result.kind == "grounded" and EXAM in result.text
    citation, = result.citations
    assert citation.locator == "page:1" and citation.quote_start == 0 and citation.quote_end == len(EXAM)
