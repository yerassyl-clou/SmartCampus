"""A grounded overview must not silently drop independently requested fields."""
import json
from hashlib import sha256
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


def proof_pdf(*, manifest_only=False, inactive_gap=False):
    # Synthetic scanned PDF layout with evidence at opening, middle and close.
    filler = [f"Synthetic coastal observation group {group}: " + ("monitor station; " * 51)
              for group in range(38)]
    intro, grading, tail = SOURCE[:1], SOURCE[1:5], SOURCE[5:]
    if inactive_gap:
        intro += ("See https://example.edu/internal before quoting this section.",)
    groups = ["\n".join((*intro, *grading, "Total | 100%")), *filler, *tail]
    rows = [{"chunk_index": i, "chunk_id": UUID(int=i+10), "locator": f"page:{i+1}", "excerpt": group}
            for i, group in enumerate(groups)]
    raw = "\n".join(groups)
    assert len(raw) > 23_000  # fixture's characters, not claimed measured model tokens
    kwargs = {"source_sha256": "e"*64, "expected_chunk_count": len(rows),
              "expected_text_sha256": sha256(raw.encode()).hexdigest()}
    if not manifest_only:
        kwargs.update(source_format="pdf", source_page_count=len(rows), require_extraction_proof=True,
                      source_proof={"version": 1, "format": "pdf", "source_sha256": "e"*64,
                                    "pages": ["ocr_verified"]*len(rows)})
    return assemble_context(UUID(int=1), rows, **kwargs)


def mixed_claims(bad_item=None, **updates):
    data = json.loads(payload((0,5)))
    data["claims"].insert(1, {"text": "", "quotes": []} if bad_item is None else bad_item)
    return json.dumps(data | updates)


def test_recoverable_empty_claim_can_add_only_separately_proven_exact_pdf_excerpts():
    doc = proof_pdf()
    raw = mixed_claims()
    with pytest.raises(ValidationError) as err:
        validate_answer(raw,doc,locale="en",question=QUESTION)
    assert err.value.reason is AnswerRejection.SCHEMA
    answer = validate_for_delivery(raw,doc,locale="en",question=QUESTION)
    assert answer.status=="partial" and answer.withheld is AnswerRejection.SCHEMA
    assert "Additional exact excerpts" in answer.text and all(SOURCE[i] in answer.text for i in ALL)
    by_id = {span.chunk_id: span for span in doc.spans}
    for cite in answer.citations:
        span = by_id[cite.chunk_id]
        excerpt = span.excerpt[cite.quote_start:cite.quote_end]
        assert sha256((span.locator+"\0"+excerpt).encode()).hexdigest() == cite.digest


@pytest.mark.parametrize("doc_factory", [lambda:proof_pdf(manifest_only=True), lambda:proof_pdf(inactive_gap=True)])
def test_recovered_reply_declines_additional_excerpt_without_complete_safe_pdf_evidence(doc_factory):
    answer = validate_for_delivery(mixed_claims(),doc_factory(),locale="en",question=QUESTION)
    assert answer.status=="partial" and answer.withheld is AnswerRejection.SCHEMA
    assert "Additional exact excerpts" not in answer.text
    assert len(answer.citations)==2


@pytest.mark.parametrize("bad_item", [
    {"text": "", "quotes": [SOURCE[0], SOURCE[2], SOURCE[3], SOURCE[4]]},
    {"text": "", "quotes": ["An invented project deadline.", ""]},
    {"text": "claim", "quotes": SOURCE[0]},
    {"text": "claim", "quotes": [SOURCE[0]], "hidden": "never published"},
    {"text": "x"*651, "quotes": []},
])
def test_hard_schema_and_location_failures_still_block_pdf_supplements(bad_item):
    with pytest.raises(ValidationError):
        validate_for_delivery(mixed_claims(bad_item),proof_pdf(),locale="en",question=QUESTION)


def test_without_a_valid_provider_claim_pdf_supplement_is_no_replacement_answer():
    data = {"status":"partial","note":"","claims":[
        {"text":"","quotes":[]}, {"text":"The final exam has a 99% weight.", "quotes":[SOURCE[4]]},
    ]}
    with pytest.raises(ValidationError):
        validate_for_delivery(json.dumps(data),proof_pdf(),locale="en",question=QUESTION)


def test_unsupported_overview_replaced_by_a_quote_does_not_qualify_as_proven_provider_assertion():
    raw = json.dumps({"status":"grounded","note":"","claims":[
        {"text":"","quotes":[]},
        {"text":"Students learn medieval tapestry restoration.","quotes":[SOURCE[0]]},
    ]})
    answer = validate_for_delivery(raw,proof_pdf(),locale="en",question=QUESTION)
    assert answer.status == "partial" and answer.withheld is AnswerRejection.SCHEMA
    assert "medieval tapestry" not in answer.text
    assert SOURCE[0] in answer.text   # keep the existing explicitly labelled original, not the claim
    assert "Additional exact excerpts" not in answer.text
    assert len(answer.citations) == 1
