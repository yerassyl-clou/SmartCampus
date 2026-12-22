"""A grounded overview must not silently drop independently requested fields."""
import json
from uuid import UUID

import pytest

from app.services.assistant.context import assemble_context
from app.services.assistant.validate import (
    AnswerRejection, ValidationError, validate_answer, validate_for_delivery,
)

QUESTION = "Give a syllabus overview: course objectives, grading breakdown, project deadline and final deliverable."
SOURCE = (
    "Course objectives: Compare coastal water quality.",
    "Assessment Breakdown",
    "Labs | 20%",
    "Project | 35%",
    "Final exam | 45%",
    "Project deadline: 18 May 2027.",
    "Final line: The capstone is a printed tidal atlas.",
)
ALL = (0, 2, 3, 4, 5, 6)

def payload(indices, status="grounded"):
    return json.dumps({"status": status, "note": "", "claims": [
        {"text": SOURCE[i], "quotes": [SOURCE[i]]} for i in indices
    ]})


@pytest.fixture
def source():
    return assemble_context(UUID(int=1), [
        {"chunk_index": i, "chunk_id": UUID(int=i+10), "locator": f"paragraph:{i+1}", "excerpt": line}
        for i,line in enumerate(SOURCE)
    ])


@pytest.mark.parametrize("omitted", ((0,), (2,3,4), (5,), (6,)))
def test_missing_explicit_section_never_publishes_as_fully_grounded(source, omitted):
    indices = tuple(i for i in ALL if i not in omitted)
    with pytest.raises(ValidationError) as err:
        validate_answer(payload(indices),source,locale="en",question=QUESTION)
    assert err.value.reason is AnswerRejection.SEMANTIC
    answer = validate_for_delivery(payload(indices),source,locale="en",question=QUESTION)
    assert answer.status == "partial"
    assert answer.withheld is AnswerRejection.SEMANTIC
    assert len(answer.citations) == len(indices)
    assert all(SOURCE[i] not in answer.text for i in omitted)


def test_complete_outline_keeps_all_six_source_citations(source):
    answer = validate_for_delivery(payload(ALL),source,locale="en",question=QUESTION)
    assert answer.status == "grounded"
    assert [c.chunk_id for c in answer.citations] == [UUID(int=i+10) for i in ALL]


def test_single_objective_question_and_declared_partial_keep_original_behavior(source):
    single = validate_answer(payload((0,)),source,locale="en",question="What are the course objectives?")
    assert single.status == "grounded"
    partial = validate_answer(payload((0,5),"partial"),source,locale="en",question=QUESTION)
    assert partial.status == "partial" and len(partial.citations) == 2


def complete_source(*, ocr=False, extra=(), total="100%"):
    lines = list(SOURCE[:5])+["Total | "+total]+list(SOURCE[5:])+list(extra)
    parts = [[line] for line in lines] if not ocr else [lines[:1],lines[1:6],lines[6:]]
    return assemble_context(UUID(int=1),[
        {"chunk_index": i,"chunk_id":UUID(int=i+10),
         "locator":f"{'page' if ocr else 'paragraph'}:{i+1}","excerpt":"\n".join(group)}
        for i,group in enumerate(parts)
    ])


@pytest.mark.parametrize("ocr",(False,True))
def test_delivery_supplies_labelled_original_excerpts_without_upgrading_provider_result(ocr):
    snapshot=complete_source(ocr=ocr)
    answer=validate_for_delivery(payload((0,5),"partial"),snapshot,locale="en",question=QUESTION)
    assert answer.status=="partial"
    assert "Additional exact excerpts" in answer.text
    assert all(SOURCE[i] in answer.text for i in ALL)
    assert len(answer.citations)==(3 if ocr else 6)
    by_id={s.chunk_id:s for s in snapshot.spans}
    assert all(by_id[c.chunk_id].excerpt[c.quote_start:c.quote_end].strip() for c in answer.citations)


@pytest.mark.parametrize(("extra","total"),[(("Final deliverable: An individual video.",),"100%"),((),"90%")])
def test_ambiguous_or_incoherent_source_never_supplements(extra,total):
    answer=validate_for_delivery(payload((0,5),"partial"),complete_source(extra=extra,total=total),
                                 locale="en",question=QUESTION)
    assert answer.status=="partial"
    assert "Additional exact excerpts" not in answer.text
    assert len(answer.citations)==2


def test_one_weight_does_not_count_as_a_complete_paragraph_table():
    answer=validate_for_delivery(payload((0,2,5,6)),complete_source(),locale="en",question=QUESTION)
    assert answer.status=="partial"


@pytest.mark.parametrize("extra", [("Labs | 30%",),("Project deadline: 03/04/2027",)])
def test_conflicting_or_ambiguous_source_keeps_existing_partial_unchanged(extra):
    answer=validate_for_delivery(payload((0,5),"partial"),complete_source(extra=extra),locale="en",question=QUESTION)
    assert answer.status=="partial" and len(answer.citations)==2
    assert "Additional exact excerpts" not in answer.text


@pytest.mark.parametrize("statement", [
  "Final deliverable: not yet determined.",
  "The capstone is not a printed tidal atlas.",
  "The capstone is a 35% component.",
  "Final deliverable: 18 May 2027.",
])
def test_placeholder_logistics_or_numeric_value_do_not_count_as_artifact(statement):
    from app.services.assistant.validate import _concrete_overview_deliverable
    assert not _concrete_overview_deliverable(statement)


def test_equal_weight_different_project_is_not_the_same_row():
    from app.services.assistant.validate import _overview_weight_asserted
    assert _overview_weight_asserted("Project Alpha | 20%","Project Alpha is worth 20%.")
    assert not _overview_weight_asserted("Project Alpha | 20%","Project Beta is worth 20%.")


def test_explicit_coherent_weight_table_does_not_need_total_to_detect_omission(source):
    answer=validate_for_delivery(payload((0,2,5,6)),source,locale="en",question=QUESTION)
    assert answer.status=="partial"
    assert "Additional exact excerpts" not in answer.text  # Supplement still needs explicit total.


@pytest.mark.parametrize("statement", [
    "Final deliverable: Will be communicated later.",
    "The capstone is a date to be set.",
])
def test_deferred_deliverable_is_not_present(statement):
    from app.services.assistant.validate import _concrete_overview_deliverable
    assert not _concrete_overview_deliverable(statement)


def test_unsafe_intervening_text_does_not_discard_original_safe_citations():
    page1="\n".join([SOURCE[0],"Course resources: https://example.edu/resources",
                     *SOURCE[1:5],"Total | 100%"])
    page2="\n".join(SOURCE[5:])
    snapshot=assemble_context(UUID(int=1),[
        {"chunk_index":i,"chunk_id":UUID(int=i+10),"locator":f"page:{i+1}","excerpt":t}
        for i,t in enumerate((page1,page2))
    ])
    answer=validate_for_delivery(payload((0,5),"partial"),snapshot,locale="en",question=QUESTION)
    assert answer.status=="partial"
    assert "Additional exact excerpts" not in answer.text
    assert [(c.chunk_id,c.quote_start,c.quote_end) for c in answer.citations]==[
        (UUID(int=10),0,len(SOURCE[0])), (UUID(int=11),0,len(SOURCE[5])),
    ]
