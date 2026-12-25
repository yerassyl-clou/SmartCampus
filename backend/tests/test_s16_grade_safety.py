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
from hashlib import sha256
from backend.app.services.document_ingestion import IngestedDocument

def _configured(monkeypatch):
    from backend.app.routes.v2 import auto_turns
    from backend.app.services.assistant import auto_broad_cf
    from backend.app.data import auto_chat_turns_pg as turns
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF","1")
    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_:pytest.fail("unexpected provider resolver"))
    monkeypatch.setattr(auto_broad_cf,"ask_auto_cf_only",lambda *_a,**_kw:pytest.fail("unexpected provider send"))
    observed=[];actual=turns.evaluate_local
    def observe(*args,**kwargs):
        result=actual(*args,**kwargs);observed.append(result);return result
    monkeypatch.setattr(turns,"evaluate_local",observe)
    return observed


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

@pytest.mark.parametrize("locale,question",QUESTIONS[3:5])
def test_native_s16_current_own_exam_positive(monkeypatch,stage,locale,question):
    from backend.tests.test_d4_prereq_grade import _verify_history_citations
    _persist(stage,_fixture(foreign=False))
    observed=_configured(monkeypatch)
    receipt=_send(stage,locale,question,local_only=True)
    assert (receipt["state"],receipt["route"],receipt["budget"])==("completed","local","local_zero")
    items=_history(stage)
    assert len(items)==2 and "40%" in items[-1]["text"] and "70%" not in items[-1]["text"]
    assert observed and not observed[-1].external_eligible
    _verify_history_citations(stage,items);_empty_wire(stage)


LEGACY_TITLE="Студия озёр / Lake Map Studio"
OCR_TITLE="Студия озёр / Lake Мар Studio"
BODY="Студенты изучают карты озёр и сравнивают модели для учебного проекта."
COVER=LEGACY_TITLE+"\nСиллабус\nПререквизиты: не предусмотрены.\nО курсе\n"+BODY
HEAD="2\nОценивание\nКомпонент Вес"
POLICY="Допуск к экзамену: посещаемость более 70%."
ROWS=("Лабораторные 25%","Проект 35%","Финальный экзамен 40%")
WEIGHTS="Вес\n25%\n35%\n40%"
SCAN="Оценивание\nКомпонент\nЛабораторные\nПроект\nФинальный экзамен\n"+POLICY+"\n"+WEIGHTS
TAIL="Сдача\nПрототип проекта: до 18 марта 2027."
NATIVE=(("page:1","1\n"+COVER),("page:2",HEAD),
        *((f"page:2,row:{i+4}",row) for i,row in enumerate(ROWS)),
        ("page:2",POLICY),("page:3","3\n"+TAIL))
OCR=(("page:1",COVER.replace(LEGACY_TITLE,OCR_TITLE)),("page:2",SCAN),("page:3",TAIL))
LEGACY_QUESTIONS=(("ru","Как рассчитывается итоговая оценка?"),("en","How is the final grade calculated?"),("kk","Баллдар қалай есептеледі?"))

def _persist_layout(stage,chunks):
    # Synthetic fixture-only manifest bytes, not a fabricated parser PDF
    # source proof. Actual uploaded binary reingestion tested separately.
    raw="\n".join(t for _,t in chunks).encode()
    page_count=max(int(l.split(":")[1].split(",")[0]) for l,_ in chunks)
    data=IngestedDocument("pdf",len(raw),sha256(raw).hexdigest(),page_count,tuple(chunks))
    _persist_fixture(stage,data)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s",(LEGACY_TITLE,stage[2]))


def _changed(rows,index,text):
    out=list(rows);out[index]=(out[index][0],text);return tuple(out)


@pytest.mark.parametrize("chunks",(NATIVE,OCR))
@pytest.mark.parametrize("recent",(False,True))
def test_native_legacy_pdf_incomplete_layout_no_broad_child(monkeypatch,stage,chunks,recent):
    from backend.tests.test_auto_natural import _cf_consent
    if chunks==NATIVE: rows=tuple(row for row in chunks if row[0]!="page:2,row:5")
    else: rows=_changed(chunks,1,SCAN.replace("\n35%",""))
    _persist_layout(stage,rows);observed=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,"en",LEGACY_QUESTIONS[1][1],local_only=False,include_recent_context=recent)
    assert receipt["state"] in ("needs_input","rejected") and receipt["route"]=="none" and receipt["budget"]=="none"
    assert not _history(stage) and observed and all(not a.external_eligible and a.source_fingerprint is None for a in observed)
    _empty_wire(stage)


@pytest.mark.parametrize("chunks",(NATIVE,OCR))
@pytest.mark.parametrize("body",(
    "Students compare the assessment weights awarded in 2019.",
    "Students study the grading scheme for Fictional Zoology.",
))
def test_native_legacy_pdf_no_new_historical_or_named_foreign_grant(monkeypatch,stage,chunks,body):
    from backend.tests.test_auto_natural import _cf_consent
    _persist_layout(stage,tuple((l,t.replace(BODY,body)) for l,t in chunks))
    observed=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,"en",LEGACY_QUESTIONS[1][1],local_only=False,include_recent_context=True)
    assert receipt["state"] in ("needs_input","rejected") and receipt["route"]=="none" and receipt["budget"]=="none"
    assert not _history(stage) and observed and all(not a.external_eligible and a.source_fingerprint is None for a in observed)
    _empty_wire(stage)


def test_native_s16_compose_current_prefix_with_consent_preserved(monkeypatch,stage):
    from backend.tests.test_auto_compose import (
        _foreign_scope, _replace_source, QUESTIONS as COMPOSE_QUESTIONS,
        ROWS as COMPOSE_ROWS, FOREIGN_FIELDS,
    )
    from backend.tests.test_auto_natural import _cf_consent
    from backend.tests.test_d4_prereq_grade import _verify_history_citations
    _replace_source(stage,_foreign_scope("mixed_missing_deliverable"),one_chunk=True)
    observed=_configured(monkeypatch);_cf_consent(stage)
    for locale,question in COMPOSE_QUESTIONS.items():
        receipt=_send(stage,locale,question,local_only=False,include_recent_context=True)
        assert (receipt["state"],receipt["route"],receipt["budget"])==("completed","local","local_zero")
    assert len(observed)==3 and all(a.outcome=="partial" and not a.external_eligible and a.source_fingerprint is None for a in observed)
    items=_history(stage)
    assert len(items)==6
    for item in items[1::2]:
        assert COMPOSE_ROWS[1] in item["text"] and all(x not in item["text"] for x in FOREIGN_FIELDS)
        assert [c["quote"] for c in item["citations"]]==[COMPOSE_ROWS[1]]
    _verify_history_citations(stage,items);_empty_wire(stage)


@pytest.mark.parametrize("complete",(False,True))
def test_native_s16_existing_gemini_course_criteria_terminal_positive(monkeypatch,stage,complete):
    """Exact pre-existing native runner source; no provider calls."""
    from backend.tests.test_auto_compose import _replace_source
    from backend.tests.test_d4_prereq_grade import _verify_history_citations
    lines=("COURSE ASSESSMENT CRITERIA","Quizzes | 35%",
           "Final examination: Project | 65%" if complete else "Final examination: Project | 25%")
    if complete:lines+=("Total | 100%",)
    _replace_source(stage,lines,one_chunk=True)
    observed=_configured(monkeypatch)
    receipt=_send(stage,"en","What is the grading breakdown?",local_only=True)
    assert (receipt["state"],receipt["route"],receipt["budget"])==("completed","local","local_zero")
    assert observed[-1].outcome==("complete" if complete else "partial")
    assert not observed[-1].external_eligible and observed[-1].source_fingerprint is None
    items=_history(stage);assert len(items)==2
    _verify_history_citations(stage,items);_empty_wire(stage)


@pytest.mark.parametrize("extra",(
    "Fictional Zoology: quizzes | 35%",
    "Historical grading example",
    "This table covers lab assessment only.",
    "Total | 99%",
))
def test_native_s16_closed_course_criteria_does_not_reopen_scope(monkeypatch,stage,extra):
    from backend.tests.test_auto_compose import _replace_source
    from backend.tests.test_auto_natural import _cf_consent
    lines=("COURSE ASSESSMENT CRITERIA","Quizzes | 35%","Final examination: Project | 65%")
    if extra.startswith("Fictional"):
        lines=(lines[0],extra,lines[2],"Total | 100%")
    else:lines+=(extra,)
    _replace_source(stage,lines,one_chunk=True)
    observed=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,"en","What is the grading breakdown?",local_only=False,include_recent_context=True)
    assert receipt["state"] in ("needs_input","rejected") and receipt["route"]=="none"
    assert not _history(stage) and observed and not observed[-1].external_eligible
    _empty_wire(stage)


@pytest.mark.parametrize("chunks",(NATIVE,OCR),ids=("native","ocr"))
def test_native_legacy_unclassified_percentage_question_no_wire(monkeypatch,stage,chunks):
    from backend.tests.test_auto_natural import _cf_consent
    from backend.app.services.assistant.local_natural_intents import natural_intent
    question="What percentage does each component contribute?"
    assert not natural_intent(question,LEGACY_TITLE).fields
    body="Students compare the assessment weights awarded in 2019."
    _persist_layout(stage,tuple((loc,text.replace(BODY,body)) for loc,text in chunks))
    observed=_configured(monkeypatch);_cf_consent(stage)
    receipt=_send(stage,"en",question,local_only=False,include_recent_context=True)
    assert (receipt["state"],receipt["route"],receipt["budget"])==("needs_input","none","none")
    assert observed and all(not a.external_eligible and a.source_fingerprint is None for a in observed)
    assert not _history(stage);_empty_wire(stage)
