"""Synthetic native DOCX assessment evidence; no real documents or sender."""
import os
from io import BytesIO
import pytest
import psycopg
from docx import Document
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa:F401
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa:F401
from backend.tests.test_auto_compose import _send,_history,_empty_wire
from backend.tests.test_d4_prereq_grade import _persist_fixture,_verify_history_citations
from backend.tests.test_s16_grade_safety import _configured

TITLE="Synthetic Contour Atlas"
ROOT=("Syllabus",TITLE)
LABELLED=("Syllabus","Course title: "+TITLE)
COMPLETE=(("Labs","25%"),("Project","35%"),("Final exam","40%"),("Total","100%"))
PARTIAL=(("Labs","25%"),("Project","35%"))
QUESTIONS=(("en","What is the grading breakdown?"),("ru","Как распределяются баллы по курсу?"))
POSITIVE={
    "neutral_bare_complete": (ROOT+("Assessment",),COMPLETE,"partial",False),
    "neutral_bare_partial": (ROOT+("Assessment",),PARTIAL,"partial",False),
    "labelled_neutral_partial": (LABELLED+("Assessment",),PARTIAL,"partial",False),
    "explicit_course_complete": (LABELLED+("Course grading",),COMPLETE,"complete",True),
    "explicit_course_partial": (LABELLED+("Course grading",),PARTIAL,"partial",False),
}


def _fixture(front,rows,suffix=(),second=None):
    d=Document()
    for x in front:d.add_paragraph(x)
    def add_table(cells):
        table=d.add_table(rows=len(cells),cols=2)
        for row,values in zip(table.rows,cells):
            for cell,value in zip(row.cells,values):
                cell.text=value
    add_table(rows)
    for x in suffix:d.add_paragraph(x)
    if second:
        d.add_paragraph("Assessment")
        add_table(second)
    out=BytesIO();d.save(out)
    return ingest_document(out.getvalue(),"synthetic-neutral-assessment.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def _persist(stage,fixture):
    _persist_fixture(stage,fixture)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title='Selected syllabus' WHERE owner_key=%s",(stage[2],))


@pytest.mark.parametrize("key",POSITIVE)
def test_native_neutral_assessment_headerless_literal_grade(monkeypatch,stage,key):
    front,rows,expected,old_useful=POSITIVE[key]
    _persist(stage,_fixture(front,rows));observed=_configured(monkeypatch)
    before=os.getenv("SC_NEUTRAL_EXPECT")=="before"
    for locale,q in QUESTIONS:
        receipt=_send(stage,locale,q,local_only=True)
        print("NEUTRAL",key,locale,observed[-1].outcome,receipt["state"],receipt["route"],flush=True)
        if before and not old_useful:
            assert (receipt["state"],receipt["route"])==("needs_input","none")
        else:
            assert (receipt["state"],receipt["route"],receipt["budget"])==("completed","local","local_zero")
            assert observed[-1].outcome==expected
            assert observed[-1].missing==(("grading",) if expected=="partial" else ())
        assert not observed[-1].external_eligible and observed[-1].source_fingerprint is None
    hist=_history(stage)
    if before and not old_useful:
        assert not hist
    else:
        assert len(hist)==4
        for item in hist[1::2]:
            assert all(v in item["text"] for v in ("25%","35%"))
            assert ("40%" in item["text"])==(rows==COMPLETE)
            assert "70%" not in item["text"]
            if expected=="partial":
                assert "sum 100%" not in item["text"] and "сумма 100%" not in item["text"]
        _verify_history_citations(stage,hist)
    _empty_wire(stage)


NEGATIVE={
    "bare_unrooted":((TITLE,"Assessment"),COMPLETE,(),None),
    "semantic_old":(ROOT+("Materials from the previous semester:","Assessment"),COMPLETE,(),None),
    "foreign_course":(LABELLED+("Examples for another course","Course title: Fictional Zoology","Assessment"),COMPLETE,(),None),
    "task_role":(LABELLED+("Grading of the final project","Assessment"),COMPLETE,(),None),
    "direct_suffix":(ROOT+("Assessment",),COMPLETE,("The preceding table covers lab assessment only.",),None),
    "distant_direct_suffix":(ROOT+("Assessment",),COMPLETE,("Weekly activities","Reading notes","Supplementary tools","This table is for project grading only."),None),
    "historical_table_suffix":(ROOT+("Assessment",),COMPLETE,("Weekly activities","Reading notes","The preceding table is from last year."),None),
    "named_foreign_table_suffix":(ROOT+("Assessment",),COMPLETE,("Reading notes","The preceding table is from Fictional Zoology."),None),
    "replaced_table_suffix":(ROOT+("Assessment",),COMPLETE,("Reading notes","This table was replaced."),None),
    "illustrative_table_suffix":(ROOT+("Assessment",),COMPLETE,("Reading notes","The preceding table is merely illustrative."),None),


    "mismatched_total":(ROOT+("Assessment",),COMPLETE[:-1]+(("Total","90%"),),(),None),
    "duplicate_category":(ROOT+("Assessment",),(("Labs","25%"),("Laboratory work","35%"),("Final exam","40%")),(),None),
    "missing_unit":(ROOT+("Assessment",),(("Labs","25"),("Project","35%"),("Final exam","40%")),(),None),
    "arbitrary_label":(ROOT+("Assessment",),(("Fictional Zoology","25%"),("Project","35%"),("Final exam","40%")),(),None),
    "competing_table":(ROOT+("Assessment",),COMPLETE,(),(("Labs","35%"),("Project","65%"),("Total","100%"))),
    "malformed_competing_table":(ROOT+("Assessment",),COMPLETE,(),(("Labs","10"),)),
}


@pytest.mark.parametrize("key",NEGATIVE)
def test_native_neutral_assessment_bad_scope_or_structure_no_wire(monkeypatch,stage,key):
    from backend.tests.test_auto_natural import _cf_consent
    _persist(stage,_fixture(*NEGATIVE[key]));observed=_configured(monkeypatch);_cf_consent(stage)
    result=_send(stage,"en",QUESTIONS[0][1],local_only=False,include_recent_context=True)
    assert result["state"] in ("needs_input","rejected") and result["route"]=="none"
    assert not _history(stage) and observed and all(not a.external_eligible and a.source_fingerprint is None for a in observed)
    _empty_wire(stage)


def test_native_neutral_partial_with_consent_and_recent_is_local_only(monkeypatch,stage):
    from backend.tests.test_auto_natural import _cf_consent
    _persist(stage,_fixture(ROOT+("Assessment",),PARTIAL));observed=_configured(monkeypatch);_cf_consent(stage)
    result=_send(stage,"en",QUESTIONS[0][1],local_only=False,include_recent_context=True)
    assert (result["state"],result["route"],result["budget"])==("completed","local","local_zero")
    assert observed[-1].outcome=="partial" and observed[-1].missing==("grading",)
    assert not observed[-1].external_eligible and observed[-1].source_fingerprint is None
    hist=_history(stage);assert len(hist)==2 and all(x in hist[-1]["text"] for x in ("25%","35%"))
    _verify_history_citations(stage,hist);_empty_wire(stage)
