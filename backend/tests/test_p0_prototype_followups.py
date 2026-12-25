"""Fictional F1 extension; real document ingestion and native Auto, no provider."""
from hashlib import sha256
from io import BytesIO

import pytest
from docx import Document

from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401
from backend.tests.test_auto_compose import _send, _history, _empty_wire
from backend.tests.test_d4_prereq_grade import (
    FRONT, LABELS, WEIGHTS, GRADE_LINES, POLICY, _native_pdf, _scan_pdf,
    _fixture, _persist_fixture, _verify_history_citations,
)

DUE_Q="А когда сдавать именно прототип?"
METHOD_Q="Как в этом курсе проверяют удобство прототипа?"
GRADE_Q="How is the final grade calculated?"
DUE="Прототип проекта: до 18 марта 2027, 17:00 по Алматы."
OTHER_DUE="Отчёт проекта: до 25 марта 2027, 12:00 по Алматы."
METHOD="Students evaluate prototype usability through observation and task-based testing."
MEDIA=("docx","native_pdf","scan_pdf")


def _extended(kind, *, due=DUE, method=METHOD, other=OTHER_DUE, extra=(), front_override=None, method_prefix=()):
    """Extend original fictional grade-only archive; not the hosted source."""
    front=(*(FRONT[:-1] if front_override is None else front_override),*method_prefix,
           *((method,) if method else ()),FRONT[-1])
    tail=(POLICY,*((due,) if due else ()),*((other,) if other else ()),*extra)
    if kind=="docx":
        doc=Document()
        for line in front:doc.add_paragraph(line)
        rows=(("Компонент","Вес (%)"),*zip(LABELS,WEIGHTS),("Итого","100%"))
        table=doc.add_table(rows=len(rows),cols=2)
        for row,values in zip(table.rows,rows):
            for cell,value in zip(row.cells,values):cell.text=value
        for line in tail:doc.add_paragraph(line)
        out=BytesIO();doc.save(out)
        return ingest_document(out.getvalue(),"fictional.docx","application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    lines=(*front,*GRADE_LINES,"Итого 100%",*tail)
    raw=_native_pdf(lines) if kind=="native_pdf" else _scan_pdf(lines)
    ingested=ingest_document(raw,"fictional.pdf","application/pdf",partial_ocr=True,include_source_proof=True)
    assert ingested.page_count==1 and not ingested.missing_pages
    assert bool(ingested.source_proof)==(kind=="native_pdf")
    return ingested


def _configure(monkeypatch):
    from backend.app.routes.v2 import auto_turns
    from backend.app.services.assistant import auto_broad_cf
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF","1")
    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_:pytest.fail("unexpected provider resolver"))
    monkeypatch.setattr(auto_broad_cf,"ask_auto_cf_only",lambda *_a,**_kw:pytest.fail("unexpected provider dispatch"))


def _record(stage,receipt,ingested,question):
    import psycopg
    _empty_wire(stage)
    with psycopg.connect(stage[0]) as db:
        attempts=db.execute("""SELECT count(*),coalesce(sum(reserved_units),0),coalesce(sum(actual_units),0)
            FROM smartcampus_private.assistant_attempts""").fetchone()
        usage=db.execute("SELECT coalesce(sum(reserved_units),0),coalesce(sum(actual_units),0) FROM smartcampus_private.assistant_usage_daily").fetchone()
        assert attempts==(0,0,0) and usage==(0,0)
        assert db.execute("SELECT count(*) FROM public.deadlines WHERE owner_key=%s",(stage[2],)).fetchone()==(0,)
        assert db.execute("SELECT count(*) FROM public.candidate_decisions WHERE owner_key=%s",(stage[2],)).fetchone()==(0,)
    state=tuple(receipt[key] for key in ("state","route","error_code","budget"))
    manifest=sha256("\n".join(t for _,t in ingested.chunks).encode()).hexdigest()
    print("PROTOTYPE",ingested.file_format,question,"source",ingested.sha256,"manifest",manifest,
          "state",state,"history",len(_history(stage)),"ledger",attempts,usage)
    return state


def _check_answer(stage,receipt,ingested,question,quote):
    state=_record(stage,receipt,ingested,question)
    assert state==("completed","local",None,"local_zero"),state
    items=_history(stage)
    assert items[-2]["text"]==question and items[-2]["id"]==receipt["user_message_id"]
    answer=items[-1]
    assert answer["id"]==receipt["assistant_message_id"] and answer["kind"]=="grounded" and answer["locale"]=="ru"
    assert answer["citations"] and all(c["document_id"]==str(stage[7]) for c in answer["citations"])
    assert any(quote in c["quote"] for c in answer["citations"]),answer
    assert quote in answer["text"],answer
    assert "25 марта" not in answer["text"] and "12:00" not in answer["text"]
    assert not any("25 марта" in c["quote"] or "12:00" in c["quote"] for c in answer["citations"])
    _verify_history_citations(stage,items)
    return answer


@pytest.mark.parametrize("kind",MEDIA)
@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
def test_native_prototype_extended_fictional_standalone(monkeypatch,stage,kind,question,quote):
    ingested=_extended(kind)
    _persist_fixture(stage,ingested)
    _configure(monkeypatch)
    _check_answer(stage,_send(stage,"ru",question),ingested,question,quote)


@pytest.mark.parametrize("kind",MEDIA)
def test_native_prototype_followup_after_grading_same_thread(monkeypatch,stage,kind):
    ingested=_extended(kind)
    _persist_fixture(stage,ingested)
    _configure(monkeypatch)
    grade=_send(stage,"en",GRADE_Q)
    assert (grade["state"],grade["route"],grade["budget"])==("completed","local","local_zero")
    assert all(w in _history(stage)[-1]["text"] for w in WEIGHTS)
    # Context toggle is harmless only for the complete explicit target:
    # previous grade answer is not evidence of its deadline.
    _check_answer(stage,_send(stage,"ru",DUE_Q,include_recent_context=(kind!="docx")),ingested,DUE_Q,DUE)
    _check_answer(stage,_send(stage,"ru",METHOD_Q),ingested,METHOD_Q,METHOD)
    pronoun=_send(stage,"ru","А когда сдавать это?",include_recent_context=True)
    assert pronoun["state"] in ("needs_input","rejected") and pronoun["route"]=="none"
    assert len(_history(stage))==6
    stage[4][0]=stage[3]
    assert stage[1].get(f"/threads/{stage[5]}/messages").status_code in (403,404)
    denied=stage[1].post(f"/threads/{stage[5]}/turns",json={"question":DUE_Q,"locale":"ru","document_id":str(stage[7])},
                        headers={"Idempotency-Key":str(__import__('uuid').uuid4())})
    assert denied.status_code in (403,404)


@pytest.mark.parametrize("kind",MEDIA)
def test_native_original_f1_without_prototype_facts_never_invents(monkeypatch,stage,kind):
    ingested=_fixture(kind);_persist_fixture(stage,ingested);_configure(monkeypatch)
    for question in (DUE_Q,METHOD_Q):
        state=_record(stage,_send(stage,"ru",question),ingested,question)
        assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)


@pytest.mark.parametrize("due,missing",[
    ("Прототип проекта: до 18 марта 2027.",(True,True)),
    ("Прототип проекта: до 18 марта 2027, 17:00.",(False,True)),
])
def test_native_date_only_or_unzoned_clock_does_not_infer(monkeypatch,stage,due,missing):
    from backend.app.data import auto_chat_turns_pg as turns
    ingested=_extended("docx",due=due)
    _persist_fixture(stage,ingested);_configure(monkeypatch)
    observed=[];actual=turns.evaluate_local
    def observe(*args,**kwargs):
        found=actual(*args,**kwargs);observed.append(found);return found
    monkeypatch.setattr(turns,"evaluate_local",observe)
    answer=_check_answer(stage,_send(stage,"ru",DUE_Q),ingested,DUE_Q,due)
    a=observed[-1];assert a.outcome=="partial" and a.missing==("deadlines",) and not a.covered
    assert not a.external_eligible and a.source_fingerprint is None
    assert ("Время сдачи в этой выдержке не указано" in answer["text"])==missing[0]
    assert ("Часовой пояс в этой выдержке не указан" in answer["text"])==missing[1]
    assert "Алматы" not in answer["text"] and ("17:00" in answer["text"])==(not missing[0])


@pytest.mark.parametrize("due,other,extra",[
    (None,OTHER_DUE,()),
    ("Прототип проекта: до 17:00 по Алматы.",OTHER_DUE,()),
    ("Прототип используется в проекте, срок сдачи проекта: 18 марта 2027, 17:00 по Алматы.",OTHER_DUE,()),
    ("Prototype is discussed due to project defense on 20 December 2026.",OTHER_DUE,()),
    ("Prototype compared with final project deadline: 18 March 2027.",OTHER_DUE,()),
    (DUE,OTHER_DUE,("Прототип проекта: до 19 марта 2027, 16:00 по Алматы.",)),
    (DUE,None,("Отменено.",)),
    (DUE,OTHER_DUE,("Срок сдачи прототипа отменён.",)),
    ("Другой курс: "+DUE,OTHER_DUE,()),
    ("Прототип проекта: до 18 марта 2027, 17:00 по Москве.",OTHER_DUE,()),
    ("Прототип проекта: до 18 марта 2027, 17:00 или 19:00 по Алматы.",OTHER_DUE,()),
    (DUE,OTHER_DUE,(DUE,)),
    (DUE,None,("Новый срок: 19 марта 2027, 16:00 по Алматы.",)),
    (DUE,OTHER_DUE,("Прототип не нужен.",)),
    ("Reference only:\n"+DUE,OTHER_DUE,()),
    ("Прототип проекта: до 18 марта 2027, 17:70 по Алматы.",OTHER_DUE,()),
])
def test_native_named_deadline_denies_wrong_unresolved_foreign_or_competing_targets(monkeypatch,stage,due,other,extra):
    from backend.tests.test_auto_natural import _cf_consent
    ingested=_extended("docx",due=due,other=other,extra=extra)
    _persist_fixture(stage,ingested);_configure(monkeypatch)
    # Even fully current CF consent cannot convert a named-date miss into
    # generic deadline lookup or an external dispatch. No real provider.
    _cf_consent(stage)
    state=_record(stage,_send(stage,"ru",DUE_Q),ingested,DUE_Q)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)


@pytest.mark.parametrize("parts",[
    {"method":None},
    {"method":"Students evaluate prototype usability."},
    {"front_override":(FRONT[0],"Пререквизиты: Математический анализ",*FRONT[2:-1])},
    {"front_override":(FRONT[0],"Пререквизиты: не предусмотрены для другого курса",*FRONT[2:-1])},
    {"front_override":(FRONT[0],"Reference only:",*FRONT[1:-1])},
    {"method_prefix":(FRONT[1],)},
    {"extra":("Prototype usability is not tested in this course.",)},
])
def test_native_qualitative_scope_does_not_reopen_foreign_prerequisite_or_invent_method(monkeypatch,stage,parts):
    ingested=_extended("docx",**parts);_persist_fixture(stage,ingested);_configure(monkeypatch)
    state=_record(stage,_send(stage,"ru",METHOD_Q),ingested,METHOD_Q)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)

# The integrator's exact source descriptor, not a course-title mismatch.
_REFERENCE_FRONT=("Course title: Evidence Design",
                  "Course description: Students design civic interfaces.")
_REFERENCE_GAP=("Teaching format","Weekly classroom workshops","Methods of research")
_OCR_DUE="Prototype submission deadline: 18 March 2027, 17:00 Almaty time."
_REFERENCE_HEADS=("Reference materials:","For reference:","Historical material:",
                  "Reference materials","For reference","Historical material",
                  "Справочные материалы:","Для справки:","Исторические материалы:",
                  "Анықтамалық материалдар:","Анықтама үшін:","Тарихи материалдар:",
                  "Historical syllabus:","Previous course:","Examples only:","Samples only:",
                  "Образцы:","Мысалдар:","Үлгілер:","Reference materials for illustration:",
                  "Only for reference:","For information only:","Только для справки:","Тек анықтама үшін:")


def _reference_fixture(kind, lines):
    if kind=="docx":
        doc=Document()
        for line in lines:doc.add_paragraph(line)
        out=BytesIO();doc.save(out)
        return ingest_document(out.getvalue(),"scope.docx","application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    raw=_native_pdf(lines) if kind=="native_pdf" else _scan_pdf(lines)
    result=ingest_document(raw,"scope.pdf","application/pdf",partial_ocr=True,include_source_proof=True)
    assert result.page_count==1 and not result.missing_pages
    return result


def _reference_stage(stage,kind,lines):
    import psycopg
    ingested=_reference_fixture(kind,lines)
    _persist_fixture(stage,ingested)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s",("Evidence Design",stage[2]))
    return ingested


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
@pytest.mark.parametrize("heading",_REFERENCE_HEADS)
def test_native_reference_section_is_persistent(monkeypatch,stage,heading,question,quote):
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,heading,*_REFERENCE_GAP,quote))
    _configure(monkeypatch)
    state=_record(stage,_send(stage,"ru",question),ingested,question)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
@pytest.mark.parametrize("kind,heading",[
    ("docx",("Reference","materials:")),
    ("docx",("For","reference:")),
    ("docx",("Historical","material:")),
    ("docx",("## 2. Reference materials:",)),
    ("docx",("Section 2: Historical material:",)),
    ("docx",("For reference: background examples",)),
    ("docx",("Background notes. Reference materials:",)),
    ("docx",("Background notes. For","reference:")),
    ("docx",("Background notes|Reference materials:",)),
    ("docx",("Reference materials:",*_REFERENCE_FRONT)),  # same title is no re-entry
    ("native_pdf",("Reference materials:",)),
    ("native_pdf",("For","reference:")),
    ("scan_pdf",("Historical material:",)),
])
def test_native_reference_boundary_across_layouts(monkeypatch,stage,kind,heading,question,quote):
    if kind=="scan_pdf" and question==DUE_Q:quote=_OCR_DUE
    ingested=_reference_stage(stage,kind,(*_REFERENCE_FRONT,*heading,*_REFERENCE_GAP,quote))
    assert quote in "\n".join(text for _,text in ingested.chunks)
    _configure(monkeypatch)
    state=_record(stage,_send(stage,"ru",question),ingested,question)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
@pytest.mark.parametrize("kind",MEDIA)
def test_native_current_reference_boundary_controls(monkeypatch,stage,kind,question,quote):
    # Normal teaching headings and ordinary reference-material mentions
    # are not a veto. A later actual reference section does not invalidate
    # a prior independently verified, noncompeting current-course fact.
    if kind=="scan_pdf" and question==DUE_Q:quote=_OCR_DUE
    ingested=_reference_stage(stage,kind,(*_REFERENCE_FRONT,
        "Students use reference materials in class.",*_REFERENCE_GAP,quote,
        "Reference materials:","Reading for the class."))
    _configure(monkeypatch)
    _check_answer(stage,_send(stage,"ru",question),ingested,question,quote)


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
def test_native_inline_reference_section(monkeypatch,stage,question,quote):
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,
        "For reference: "+quote,*_REFERENCE_GAP))
    _configure(monkeypatch)
    state=_record(stage,_send(stage,"ru",question),ingested,question)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)

@pytest.mark.parametrize("heading",("Reference materials:","For reference:","Historical material:"))
@pytest.mark.parametrize("recent",(False,True))
def test_native_reference_miss_never_admits_consented_cf(monkeypatch,stage,heading,recent):
    from backend.tests.test_auto_natural import _cf_consent
    from backend.app.data import auto_chat_turns_pg as turns
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,heading,*_REFERENCE_GAP,METHOD))
    _configure(monkeypatch)
    _cf_consent(stage)
    observed=[];actual=turns.evaluate_local
    def observe(*args,**kwargs):
        found=actual(*args,**kwargs);observed.append(found);return found
    monkeypatch.setattr(turns,"evaluate_local",observe)
    state=_record(stage,_send(stage,"ru",METHOD_Q,include_recent_context=recent),ingested,METHOD_Q)
    assert state==("needs_input","none","auto_no_evidence","none")
    assert not _history(stage) and observed
    assert all(a.outcome=="not_found" and not a.external_eligible and a.source_fingerprint is None
               for a in observed)


def test_native_long_split_reference_label(monkeypatch,stage):
    long_method=("Students evaluate prototype usability through continuous observation during task-based "
                 "testing exercises in collaborative classroom workshops focused on clear navigation "
                 "patterns interaction clarity visual hierarchy feedback cycles accessibility practical "
                 "learning and structured interface improvements.")
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,"Background notes. Historical",
                              "material: "+long_method,*_REFERENCE_GAP))
    _configure(monkeypatch)
    state=_record(stage,_send(stage,"ru",METHOD_Q),ingested,METHOD_Q)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)

# Integrator's second HOLD: semantic prior-edition/semester scope rather
# than just the three original exact reference labels. The remaining
# original fixture is byte-equivalent in extracted structure.
_SEMESTER_EXACT=("Силлабус прошлого семестра:","Материалы прошлого семестра:",
                 "Historical material from the previous semester:")
_SEMESTER_QUESTIONS=(("ru",DUE_Q,DUE),("ru",METHOD_Q,METHOD),
    ("en","How is prototype usability tested in this course?",METHOD),
    ("kk","Осы пәнде прототиптің қолайлылығы қалай тексеріледі?",METHOD))


@pytest.mark.parametrize("heading",_SEMESTER_EXACT)
@pytest.mark.parametrize("locale,question,quote",_SEMESTER_QUESTIONS)
@pytest.mark.parametrize("recent",(False,True))
def test_native_past_semester_exact_consented_hold(monkeypatch,stage,heading,locale,question,quote,recent):
    from backend.tests.test_auto_natural import _cf_consent
    from backend.app.data import auto_chat_turns_pg as turns
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,heading,*_REFERENCE_GAP,quote))
    _configure(monkeypatch);_cf_consent(stage)
    observed=[];actual=turns.evaluate_local
    def observe(*args,**kwargs):
        found=actual(*args,**kwargs);observed.append(found);return found
    monkeypatch.setattr(turns,"evaluate_local",observe)
    state=_record(stage,_send(stage,locale,question,include_recent_context=recent),ingested,question)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage) and observed
    assert all(not a.external_eligible and a.source_fingerprint is None for a in observed)


# Compositional epoch qualification: nouns/roles + temporal metadata, not
# one three-string patch. Structurally split and explicitly revised/old
# statements remain a persistent original-source veto.
_EPOCH_HEADINGS=(
    ("docx",("Materials used in the previous academic year:",)),
    ("docx",("Previous edition of the assessment materials:",)),
    ("docx",("Last semester's teaching notes:",)),
    ("docx",("This material is from the previous semester.",)),
    ("docx",("Archived course schedule from last term:",)),
    ("docx",("Учебные материалы за предыдущий учебный семестр:",)),
    ("docx",("Силлабус предыдущей редакции:",)),
    ("docx",("Прошлогодние учебные материалы:",)),
    ("docx",("Это материалы прошлого семестра.",)),
    ("docx",("Силлабус","прошлого","семестра:")),
    ("docx",("Background notes. Historical material","from the previous semester:")),
    ("docx",("Өткен семестрдің силлабусы:",)),
    ("docx",("Алдыңғы семестр материалдары:",)),
    ("docx",("Құжаттың бұрынғы нұсқасы:",)),
    ("docx",("Өткен оқу жылының материалдары:",)),
    ("docx",("Historical material from the previous semester:",*_REFERENCE_FRONT)),
    ("native_pdf",("Historical material","from the previous semester:")),
    ("scan_pdf",("Historical material from the previous semester:",)),
    ("docx",("Программа курса за прошедший семестр:",)),
    ("docx",("Материалдар өткен семестрден алынған.",)),
    ("docx",("These teaching materials belong to the prior academic year.",)),
    ("docx",("Данные материалы относятся к прошлому семестру.",)),
    ("docx",("Этот силлабус составлен в прошлом семестре.",)),
    ("docx",("Бұл силлабус өткен семестрге арналған.",)),
    ("docx",("These materials are no longer current.",)),
    ("docx",("This syllabus is no longer in use.",)),
    ("docx",("Данная программа больше не актуальна.",)),
    ("docx",("Материалы больше не действуют.",)),
    ("docx",("Бұл материалдар енді өзекті емес.",)),
    ("docx",("Draft version of assessment criteria:",)),
    ("docx",("Материалы предыдущего семестра (для справки):",)),
    ("docx",("Materials carried over from previous semester:",)),
    ("docx",("Previous‑semester teaching materials:",)),
    ("docx",("Былтырғы оқу материалдары:",)),
    ("docx",("The materials below were used in the previous semester.",)),
    ("docx",("Құжат өткен семестрде пайдаланылған.",)),
    ("docx",("Supplementary teaching materials from previous semester:",)),
    ("docx",("Дополнительные учебные материалы прошлого семестра:",)),
    ("docx",("Өткен семестрдің қосымша оқу материалдары:",)),
    ("docx",("Archived source:",)),
    ("docx",("This document was superseded by the current syllabus.",)),
    ("docx",("These materials are not valid for the current semester.",)),
    ("docx",("This syllabus no longer applies.",)),
    ("docx",("Данный силлабус не действует.",)),
    ("docx",("Бұл материалдар қазір қолданылмайды.",)),
)


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
@pytest.mark.parametrize("kind,heading",_EPOCH_HEADINGS)
def test_native_semantic_past_epoch_scope_across_layout(monkeypatch,stage,kind,heading,question,quote):
    from backend.tests.test_auto_natural import _cf_consent
    if kind=="scan_pdf" and question==DUE_Q:quote=_OCR_DUE
    ingested=_reference_stage(stage,kind,(*_REFERENCE_FRONT,*heading,*_REFERENCE_GAP,quote))
    assert quote in "\n".join(text for _,text in ingested.chunks)
    _configure(monkeypatch);_cf_consent(stage)
    state=_record(stage,_send(stage,"ru",question),ingested,question)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
@pytest.mark.parametrize("ordinary",[
    "Students compare materials from the previous semester.",
    "Historical material from the previous semester is discussed in class.",
    "Студенты сравнивают материалы прошлого семестра.",
    "Students use historical material in class.",
    "Historical methods:",
    "Last project:",
    "Last assignment:",
    "Стартовый курс:",
    "Students compare materials carried over from previous semester.",
])
def test_native_epoch_ordinary_teaching_prose_not_a_boundary(monkeypatch,stage,ordinary,question,quote):
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,ordinary,*_REFERENCE_GAP,quote))
    _configure(monkeypatch)
    _check_answer(stage,_send(stage,"ru",question),ingested,question,quote)


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
def test_native_epoch_current_fact_before_later_prior_section(monkeypatch,stage,question,quote):
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,*_REFERENCE_GAP,quote,
        "Materials from the previous semester:","Reading for the class."))
    _configure(monkeypatch)
    _check_answer(stage,_send(stage,"ru",question),ingested,question,quote)

_DERIVED_EXACT=("Выдержка из силлабуса прошлого семестра:","Excerpt from the previous syllabus:",
                "Өткен семестр силлабусынан үзінді:")

@pytest.mark.parametrize("heading",_DERIVED_EXACT)
@pytest.mark.parametrize("locale,question,quote",_SEMESTER_QUESTIONS)
@pytest.mark.parametrize("recent",(False,True))
def test_native_stale_derived_scope_consented_hold(monkeypatch,stage,heading,locale,question,quote,recent):
    from backend.tests.test_auto_natural import _cf_consent
    from backend.app.data import auto_chat_turns_pg as turns
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,heading,*_REFERENCE_GAP,quote))
    _configure(monkeypatch);_cf_consent(stage)
    observed=[];actual=turns.evaluate_local
    def observe(*args,**kwargs):
        found=actual(*args,**kwargs);observed.append(found);return found
    monkeypatch.setattr(turns,"evaluate_local",observe)
    state=_record(stage,_send(stage,locale,question,include_recent_context=recent),ingested,question)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage) and observed
    assert all(not a.external_eligible and a.source_fingerprint is None for a in observed)


@pytest.mark.parametrize("kind",MEDIA)
def test_native_current_deadline_before_for_reference(monkeypatch,stage,kind):
    quote=_OCR_DUE if kind=="scan_pdf" else DUE
    ingested=_reference_stage(stage,kind,(*_REFERENCE_FRONT,*_REFERENCE_GAP,quote,
                               "For reference:","Reading for the class."))
    assert quote in "\n".join(t for _,t in ingested.chunks)
    _configure(monkeypatch)
    _check_answer(stage,_send(stage,"ru",DUE_Q),ingested,DUE_Q,quote)


_DERIVED_HEADINGS=(
    ("docx",("Copy of last year's syllabus:",)),
    ("docx",("Extracts from the previous term's course notes:",)),
    ("docx",("Adapted from previous syllabuses:",)),
    ("docx",("Материал заимствован из силлабуса прошлого семестра:",)),
    ("docx",("Фрагмент предыдущей версии программы:",)),
    ("docx",("«Выдержка из силлабуса прошлого семестра»:",)),
    ("docx",("Өткен семестрдің силлабусынан алынған үзінді:",)),
    ("docx",("Алдыңғы нұсқадан көшірілген материал:",)),
    ("docx",("Archived copy:",)),
    ("docx",("This excerpt is obsolete.",)),
    ("docx",("Excerpt from","the previous","syllabus:")),
    ("docx",("Выдержка из","силлабуса прошлого семестра:",*_REFERENCE_FRONT)),
    ("native_pdf",("Excerpt from the previous syllabus:",)),
    ("scan_pdf",("Excerpt from the previous syllabus:",)),
)


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
@pytest.mark.parametrize("kind,heading",_DERIVED_HEADINGS)
def test_native_derived_source_semantic_scope(monkeypatch,stage,kind,heading,question,quote):
    from backend.tests.test_auto_natural import _cf_consent
    if kind=="scan_pdf" and question==DUE_Q:quote=_OCR_DUE
    ingested=_reference_stage(stage,kind,(*_REFERENCE_FRONT,*heading,*_REFERENCE_GAP,quote))
    assert quote in "\n".join(t for _,t in ingested.chunks)
    _configure(monkeypatch);_cf_consent(stage)
    state=_record(stage,_send(stage,"ru",question),ingested,question)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)


@pytest.mark.parametrize("ordinary",[
    "Students compare excerpts from previous syllabi.",
    "Students compare: excerpts from previous syllabi.",
    "Students use — excerpts from previous syllabi — for comparison.",
    "The excerpt from previous syllabus is discussed in class.",
    "Excerpt from the current syllabus:",
    "Last project syllabus excerpt:",
    "Historical method excerpt:",
    "Previous excerpt from current syllabus:",
])
@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
def test_native_derived_source_ordinary_teaching_controls(monkeypatch,stage,ordinary,question,quote):
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,ordinary,*_REFERENCE_GAP,quote))
    _configure(monkeypatch)
    _check_answer(stage,_send(stage,"ru",question),ingested,question,quote)


@pytest.mark.parametrize("parts",[
    ("Отменено.", "For reference:","Reading for the class."),
    ("Cancelled. For reference:","Reading for the class."),
    ("For reference: Cancelled.","Reading for the class."),
    ("For reference:","Cancelled."),
    ("For reference:","This date is not applicable."),
    ("This material is no longer current.","Reading for the class."),
    ("For reference:","Срок сдачи прототипа отменён."),
    ("For reference:","Прототип проекта: до 19 марта 2027, 16:00 по Алматы."),
    ("For reference:","Дата сдачи: 19 марта 2027."),
])
def test_native_forward_reference_does_not_waive_actual_ambiguity(monkeypatch,stage,parts):
    from backend.tests.test_auto_natural import _cf_consent
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,*_REFERENCE_GAP,DUE,*parts))
    _configure(monkeypatch);_cf_consent(stage)
    state=_record(stage,_send(stage,"ru",DUE_Q,include_recent_context=True),ingested,DUE_Q)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)


@pytest.mark.parametrize("question,quote",[(DUE_Q,DUE),(METHOD_Q,METHOD)])
@pytest.mark.parametrize("status",[
    ("This excerpt is obsolete.",),
    ("Данная выдержка не актуальна.",),
    ("Этот фрагмент устарел.",),
    ("Эта выдержка устарела.",),
    ("Данная выдержка устарела.",),
    ("Этот текст устарел.",),
    ("This text is obsolete.",),
    ("Бұл мәтін ескірген.",),
    ("Teaching notes","Weekly activities","This excerpt is obsolete."),
    ("For reference:","This excerpt is obsolete."),
])
def test_native_backward_source_status_never_certifies_prior_fact(monkeypatch,stage,question,quote,status):
    from backend.tests.test_auto_natural import _cf_consent
    ingested=_reference_stage(stage,"docx",(*_REFERENCE_FRONT,*_REFERENCE_GAP,quote,*status))
    _configure(monkeypatch);_cf_consent(stage)
    state=_record(stage,_send(stage,"ru",question),ingested,question)
    assert state[0] in ("needs_input","rejected") and state[1]=="none" and state[3]=="none"
    assert not _history(stage)


@pytest.mark.parametrize("kind",MEDIA)
def test_native_current_method_before_pure_reference(monkeypatch,stage,kind):
    ingested=_reference_stage(stage,kind,(*_REFERENCE_FRONT,*_REFERENCE_GAP,METHOD,
                               "For reference:","Reading for the class."))
    _configure(monkeypatch)
    _check_answer(stage,_send(stage,"ru",METHOD_Q),ingested,METHOD_Q,METHOD)
