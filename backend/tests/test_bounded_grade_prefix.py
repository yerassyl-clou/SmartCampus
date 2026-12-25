"""Current grade before an actual benign cutoff; original synthetic bytes only."""
import os
import pytest
import psycopg
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa:F401
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa:F401
from backend.tests.test_auto_compose import _send,_history,_empty_wire
from backend.tests.test_auto_natural import _cf_consent
from backend.tests.test_d4_prereq_grade import (
    _persist_fixture,_verify_history_citations,_native_pdf,FRONT,LABELS,WEIGHTS,POLICY,
)
from backend.tests.test_neutral_assessment_scope import _fixture,LABELLED,COMPLETE
from backend.tests.test_s16_grade_safety import _configured

QUESTIONS=(("en","How is the final grade calculated?"),("ru","Как рассчитывается итоговая оценка?"))
HEADERED=(("Component","Weight (%)"),*COMPLETE)
SAMPLE=("Sample exercise: compare maps.","Students compare maps.")
ROOT=LABELLED+("Course grading",)


def _grade_fixture(kind):
    if kind=="pdf_sample_late":
        lines=(*FRONT,*[l+" "+w for l,w in zip(LABELS,WEIGHTS)],"Итого 100%",POLICY,*SAMPLE)
        return ingest_document(_native_pdf(lines),"synthetic-prefix.pdf","application/pdf",
                               include_source_proof=True,partial_ocr=True)
    if kind=="docx_sample_late":
        return _fixture(ROOT,HEADERED,SAMPLE)
    return _fixture(ROOT,HEADERED,("Week 1: prerequisite review","Students compare maps."))


def _persist(stage,fixture):
    _persist_fixture(stage,fixture)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title='Selected syllabus' WHERE owner_key=%s",(stage[2],))


@pytest.mark.parametrize("kind",("docx_sample_late","docx_prereq_late","pdf_sample_late"))
def test_native_bounded_current_grade_before_benign_suffix(monkeypatch,stage,kind):
    _persist(stage,_grade_fixture(kind));observed=_configured(monkeypatch);_cf_consent(stage)
    before=os.getenv("SC_BOUNDED_EXPECT")=="held"
    for locale,q in QUESTIONS:
        receipt=_send(stage,locale,q,local_only=False,include_recent_context=True)
        print("BOUNDED",kind,locale,observed[-1].outcome,receipt["state"],receipt["route"],flush=True)
        if before:
            assert (receipt["state"],receipt["route"],receipt["budget"])==("needs_input","none","none")
        else:
            assert (receipt["state"],receipt["route"],receipt["budget"])==("completed","local","local_zero")
            assert observed[-1].outcome=="partial"
        assert not observed[-1].external_eligible and observed[-1].source_fingerprint is None
    items=_history(stage)
    if before:
        assert not items
    else:
        assert len(items)==4
        for item in items[1::2]:
            assert all(v in item["text"] for v in ("25%","35%","40%"))
            assert "70%" not in item["text"] and "Sample exercise" not in item["text"]
        _verify_history_citations(stage,items)
    _empty_wire(stage)


NEGATIVE={
    "grade_behind_sample":(LABELLED+SAMPLE+("Course grading",),HEADERED,()),
    "grade_behind_unit":(LABELLED+("Unit 01: Map practice","Students compare maps.","Course grading"),HEADERED,()),
    "foreign_after_sample":(ROOT,HEADERED,(*SAMPLE,"Course title: Fictional Zoology")),
    "foreign_lowercase_code_after_sample":(ROOT,HEADERED,(*SAMPLE,"math 201 Zoology")),
    "stale_after_sample":(ROOT,HEADERED,(*SAMPLE,"Materials from the previous semester:")),
    "role_after_sample":(ROOT,HEADERED,(*SAMPLE,"This table is for project grading only.")),
    "foreign_grade_after_sample":(ROOT,HEADERED,(*SAMPLE,"The assessment weights belong to another course.")),
    "named_foreign_grade_after_sample":(ROOT,HEADERED,(*SAMPLE,"The assessment weights belong to Fictional Zoology.")),
    "replaced_grade_after_sample":(ROOT,HEADERED,(*SAMPLE,"This grading was replaced.")),

    "unproved_root":(("Syllabus","Assessment"),HEADERED,SAMPLE),
    "historical_before_grade":(LABELLED+("Materials from previous semester:","Course grading"),HEADERED,SAMPLE),
}


@pytest.mark.parametrize("key",NEGATIVE)
def test_native_bounded_grade_never_reopens_unknown_or_contradicted_scope(monkeypatch,stage,key):
    front,rows,suffix=NEGATIVE[key]
    _persist(stage,_fixture(front,rows,suffix));observed=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,"en",QUESTIONS[0][1],local_only=False,include_recent_context=True)
    assert receipt["state"] in ("needs_input","rejected") and receipt["route"]=="none"
    assert not observed[-1].external_eligible and observed[-1].source_fingerprint is None
    assert not _history(stage);_empty_wire(stage)


def test_native_bounded_current_grade_exact_complete_without_context(monkeypatch,stage):
    _persist(stage,_grade_fixture("docx_sample_late"))
    observed=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,"en","What is the grading breakdown?",local_only=False,include_recent_context=False)
    assert (receipt["state"],receipt["route"],receipt["budget"])==("completed","local","local_zero")
    assert observed[-1].outcome=="complete" and observed[-1].covered==("grading",)
    assert not observed[-1].external_eligible and observed[-1].source_fingerprint is None
    items=_history(stage);assert len(items)==2 and all(v in items[-1]["text"] for v in ("25%","35%","40%"))
    _verify_history_citations(stage,items);_empty_wire(stage)
