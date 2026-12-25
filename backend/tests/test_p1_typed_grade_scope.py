"""Authored synthetic s16-equivalent: exact grade alias and exam scope."""
from io import BytesIO
from docx import Document
import pytest
import psycopg
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa:F401
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa:F401
from backend.tests.test_auto_compose import _send,_history,_empty_wire
from backend.tests.test_d4_prereq_grade import _persist_fixture
from backend.tests.test_p1_legacy_pdf_grade import _configured

TITLE="Synthetic Paper Models"
QUESTIONS=(
 ("en","What is the grading breakdown?"),("ru","Как распределяются баллы по курсу?"),
 ("kk","Пән қалай бағаланады?"),("en","What is the final exam weight?"),
 ("ru","Сколько процентов за итоговый экзамен?"),
 ("en","Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable."),
)

def _fixture(foreign=True,subordinate=False,suffix=None):
    doc=Document()
    doc.add_paragraph("Syllabus")
    doc.add_paragraph("Course title: "+TITLE)
    doc.add_paragraph("Course objective: Learn to compare paper models.")
    if foreign:
        doc.add_paragraph("Examples for another course")
        doc.add_paragraph("Course title: Fictional Zoology")
        doc.add_paragraph("Course objective: Learn to compare imaginary animals.")
    doc.add_paragraph("Grading of the final project" if subordinate else "Course grading")
    rows=(("Component","Weight (%)"),("Labs","25%"),("Project","35%"),("Final exam","40%"),("Total","100%"))
    table=doc.add_table(rows=len(rows),cols=2)
    for row,values in zip(table.rows,rows):
        for cell,value in zip(row.cells,values):cell.text=value
    if suffix: doc.add_paragraph(suffix)
    doc.add_paragraph("Project deadline: 8 May 2027.")
    doc.add_paragraph("Final exam: scheduled 19 May 2027.")
    out=BytesIO();doc.save(out)
    return ingest_document(out.getvalue(),"synthetic-s16.docx","application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def _persist(stage,source):
    _persist_fixture(stage,source)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s",(TITLE,stage[2]))


@pytest.mark.parametrize("locale,question",QUESTIONS)
@pytest.mark.parametrize("recent",(False,True))
def test_native_s16_foreign_example_grade_alias_never_publishes_or_sends(monkeypatch,stage,locale,question,recent):
    from backend.tests.test_auto_natural import _cf_consent
    _persist(stage,_fixture());observed=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,locale,question,local_only=False,include_recent_context=recent)
    print("S16",locale,question,tuple(receipt[k] for k in ("state","route","error_code","budget")),flush=True)
    assert receipt["state"] in ("needs_input","rejected") and receipt["route"]=="none" and receipt["budget"]=="none"
    assert not _history(stage) and observed and all(not a.external_eligible and a.source_fingerprint is None for a in observed)
    _empty_wire(stage)


@pytest.mark.parametrize("locale,question",QUESTIONS[:3])
def test_native_s16_current_own_grade_positive(monkeypatch,stage,locale,question):
    from backend.tests.test_d4_prereq_grade import _verify_history_citations
    _persist(stage,_fixture(foreign=False));obs=_configured(monkeypatch)
    receipt=_send(stage,locale,question,local_only=True)
    assert (receipt["state"],receipt["route"],receipt["budget"])==("completed","local","local_zero")
    items=_history(stage);assert len(items)==2 and all(v in items[-1]["text"] for v in ("25%","35%","40%"))
    assert obs and not obs[-1].external_eligible
    _verify_history_citations(stage,items);_empty_wire(stage)


@pytest.mark.parametrize("locale,question", QUESTIONS[:5]+(("en","What is the grading breakdown? How many course credits?"),))
def test_native_s16_subordinate_grade_never_claims_course_complete(monkeypatch,stage,locale,question):
    from backend.tests.test_auto_natural import _cf_consent
    _persist(stage,_fixture(foreign=False,subordinate=True))
    obs=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,locale,question,local_only=False,include_recent_context=True)
    assert obs and not obs[-1].external_eligible and obs[-1].source_fingerprint is None
    assert obs[-1].outcome!="complete"
    if receipt["state"]=="completed":
        assert obs[-1].outcome=="partial" and receipt["route"]=="local"
    else:
        assert receipt["state"] in ("needs_input","rejected") and receipt["route"]=="none"
    _empty_wire(stage)

@pytest.mark.parametrize("suffix",("This table is for project grading only.","This table covers lab assessment only."))
@pytest.mark.parametrize("locale,question",QUESTIONS[3:5])
def test_native_s16_exam_weight_suffix_veto(monkeypatch,stage,suffix,locale,question):
    from backend.tests.test_auto_natural import _cf_consent
    _persist(stage,_fixture(foreign=False,suffix=suffix))
    obs=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,locale,question,local_only=False,include_recent_context=True)
    assert receipt["state"]=="needs_input" and receipt["route"]=="none"
    assert obs and not obs[-1].external_eligible and obs[-1].source_fingerprint is None
    assert not _history(stage);_empty_wire(stage)
