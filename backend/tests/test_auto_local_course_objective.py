"""Isolated course objective regressions. All sources and accounts are synthetic."""
from io import BytesIO

from docx import Document
import pytest

from backend.app.routes.v2 import auto_turns
from backend.app.services.assistant import auto_broad_cf
from backend.app.services.assistant.auto_common_intents import common_intent, local_common_proof
from backend.app.services.assistant.local_course_objective import local_course_objective
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_auto_common_intents import OBJECTIVES
from backend.tests.test_auto_compose import _empty_wire, _history, _send
from backend.tests.test_auto_natural import _cf_consent
from backend.tests.test_auto_realistic_docx_routing import insert_docx, source_for
from backend.tests.test_d4_prereq_grade import _verify_history_citations
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


TITLE = "Synthetic Objective Atlas"
ROOT = ("Syllabus", f"Course title: {TITLE}")
EN = "Course objective: Learn to compare fictional contour maps."
BODY = "Learn to compare fictional contour maps."
SECOND = "Course objective: Design a fictional valley atlas."
RU = "Цель курса: Научиться сравнивать вымышленные топографические карты."
KK = "Пәннің мақсаты: Ойдан шығарылған карталарды салыстыруды үйрену."
POSITIVES = {
    "canonical": (ROOT + (EN,), (EN,)),
    "metadata_before_title": ((ROOT[0], "Department: Geospatial Studio", ROOT[1], EN), (EN,)),
    "metadata_after_title": (ROOT + ("Semester: Spring 2027", EN), (EN,)),
    "split": (ROOT + ("Course objective", BODY), ("Course objective", BODY)),
    "unlabelled": ((ROOT[0], EN), (EN,)),
    "multiple": (ROOT + (EN, SECOND), (EN, SECOND)),
    "ru_source": (ROOT + (RU,), (RU,)),
    "kk_source": (ROOT + (KK,), (KK,)),
    "before_reference": (ROOT + ("Credits: 3", EN, "For reference:", SECOND), (EN,)),
    "numbered_bullet_list": (ROOT + ("Course objectives:", "1. " + BODY,
                                     "2. Design a fictional valley atlas."),
                              ("Course objectives:", "1. " + BODY, "2. Design a fictional valley atlas.")),
}
NEGATIVES = {
    "absent": ROOT + ("Course description: The synthetic atlas is an interdisciplinary elective.",),
    "foreign": ROOT + ("Another course syllabus", EN),
    "foreign_code": ROOT + ("MATH 201 Quantum Mechanics", EN),
    "foreign_name_unlabelled": (ROOT[0], "Quantum Mechanics", EN),
    "no_actual_root": (EN,),
    "module": ROOT + ("Module 2: Cartography", "Teaching notes", EN),
    "reference": ROOT + ("For reference:", "Teaching notes", "Weekly activities", EN),
    "previous_en": ROOT + ("Materials from the previous semester:", "Teaching notes", EN),
    "previous_ru": ROOT + ("Выдержка из силлабуса прошлого семестра:", "Учебные материалы", RU),
    "previous_kk": ROOT + ("Өткен семестр силлабусынан үзінді:", "Оқу материалы", KK),
    "past_metadata": (ROOT[0], "Semester: previous semester", ROOT[1], EN),
    "contradicted": ROOT + (EN, "Course objective: Not a course objective for this syllabus."),
    "bare_heading": ROOT + ("Course objective", "Attendance is mandatory under this policy."),
    "split_after_blank_break": ROOT + ("Course objective", "", BODY),
    "duplicate_literal_in_chunk": ROOT + (EN + "\n" + EN,),
    "obsolete_suffix_en": ROOT + ("Semester: Spring 2027", EN, "This text is obsolete."),
    "obsolete_suffix_ru": ROOT + ("Semester: Spring 2027", EN, "Этот текст устарел."),
    "obsolete_suffix_kk": ROOT + ("Semester: Spring 2027", EN, "Бұл мәтін ескірген."),
    "obsolete_objective_suffix": ROOT + ("Semester: Spring 2027", EN, "This objective is obsolete."),
    "foreign_objective_suffix": ROOT + ("Semester: Spring 2027", EN, "This course objective is for another course."),

    "reference_then_obsolete_text": ROOT + ("Semester: Spring 2027", EN, "For reference:", "This text is obsolete."),
    "reference_then_obsolete_objective": ROOT + ("Semester: Spring 2027", EN, "For reference:", "This objective is obsolete."),
    "reference_then_foreign_objective": ROOT + ("Semester: Spring 2027", EN, "For reference:", "This course objective is for another course."),

}
# Direct backward-looking status declarations remain relevant anywhere in
# the same verified transcript, even after harmless reference headings.
REFERENCE_SUFFIX = ("For reference:", "Reading notes", "Class readings", "Supplementary tools")
for key, statement in {
    "obsolete": "This objective is obsolete.",
    "foreign_owner": "This course objective is for another course.",
    "illustrative": "This objective is illustrative only, not the current course objective.",
    "replacement": "This objective was replaced.",
    "ru_replacement": "Эта цель курса заменена.",
    "kk_foreign": "Бұл мақсат басқа пән үшін.",
    "split_replacement": "This course objective\nwas replaced.",
    "unknown_authority": "The objective above should be treated only as an exercise.",
}.items():
    NEGATIVES["distant_" + key] = ROOT + ("Semester: Spring 2027", EN, *REFERENCE_SUFFIX, statement)
POSITIVES["harmless_reference_suffix"] = (
    ROOT + ("Semester: Spring 2027", EN, *REFERENCE_SUFFIX,
            "Reading historical maps and comparing archived chart examples."), (EN,))
POSITIVES["explicit_current_status"] = (
    ROOT + ("Semester: Spring 2027", EN, *REFERENCE_SUFFIX,
            "The objective above remains current."), (EN,))



def _docx(lines):
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    data = BytesIO()
    doc.save(data)
    return ingest_document(data.getvalue(), "synthetic-objective.docx",
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@pytest.mark.parametrize("key", POSITIVES)
@pytest.mark.parametrize("active", [TITLE, "Inferred Contour Studio", "Selected syllabus"])
def test_ingested_objectives_retained_in_original_bytes(key, active):
    rows, quotes = POSITIVES[key]
    source = source_for(_docx(rows))
    for locale, question in OBJECTIVES.items():
        proof = local_common_proof(source, common_intent(question))
        if key == "canonical":
            assert proof.complete and proof.facts[0].line == EN
        else:
            assert not proof.complete and not proof.external_scope
        local = local_course_objective(source, locale, active)
        assert local is not None
        assert local.result["locale"] == locale
        assert [c["quote"] for c in local.result["citations"]] == list(quotes)
        chunks = {str(s.chunk_id): s for s in source.spans}
        for cite in local.result["citations"]:
            span = chunks[cite["chunk_id"]]
            assert cite["document_id"] == str(source.document_id)
            assert cite["page_or_section"] == span.locator
            assert span.excerpt.count(cite["quote"]) == 1
            assert span.start + span.excerpt.index(cite["quote"]) + len(cite["quote"]) <= local.scope_end


@pytest.mark.parametrize("rows", NEGATIVES.values(), ids=NEGATIVES)
def test_unknown_wrong_or_qualified_source_never_proves_objective(rows):
    source = source_for(_docx(rows))
    for locale in OBJECTIVES:
        assert local_course_objective(source, locale, TITLE) is None


@pytest.mark.parametrize("key", ["canonical", "metadata_before_title", "metadata_after_title", "split",
                                  "unlabelled", "multiple", "ru_source", "kk_source", "before_reference",
                                  "absent", "foreign", "foreign_code", "module", "reference", "previous_en",
                                  "previous_ru", "previous_kk", "past_metadata", "contradicted",
                                  "obsolete_suffix_en", "obsolete_suffix_ru", "obsolete_suffix_kk",
                                  "obsolete_objective_suffix", "foreign_objective_suffix", "reference_then_obsolete_text",
                                   "reference_then_obsolete_objective", "reference_then_foreign_objective",
                                  "distant_obsolete", "distant_foreign_owner", "distant_illustrative",
                                  "distant_replacement", "distant_ru_replacement", "distant_kk_foreign",
                                  "distant_split_replacement", "distant_unknown_authority",
                                  "harmless_reference_suffix", "explicit_current_status"])
def test_native_auto_objective_terminal_local_receipt_and_zero_egress(key, monkeypatch, stage):
    import psycopg

    positive = key in POSITIVES
    rows, quotes = POSITIVES[key] if positive else (NEGATIVES[key], ())
    insert_docx(stage, _docx(rows))
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s", (TITLE, stage[2]))
    _cf_consent(stage)
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF", "1")
    def no_egress(*_a, **_kw):
        pytest.fail("objective-only route resolved external sender")
    monkeypatch.setattr(auto_turns, "get_assistant_service", no_egress)
    monkeypatch.setattr(auto_broad_cf, "ask_auto_cf_only", no_egress)
    for locale, q in OBJECTIVES.items():
        receipt = _send(stage, "en", q, include_recent_context=True)
        assert (receipt["state"], receipt["route"], receipt["budget"]) == (
            ("completed", "local", "local_zero") if positive else ("needs_input", "none", "none")
        ), receipt
        if not positive:
            assert receipt["assistant_message_id"] is None
    items = _history(stage)
    assert len(items) == (6 if positive else 0)
    for locale, item in zip(OBJECTIVES, items[1::2]):
        assert item["locale"] == locale and [c["quote"] for c in item["citations"]] == list(quotes)
        assert all(q in item["text"] for q in quotes)
        assert "For reference" not in item["text"]
    _verify_history_citations(stage, items)
    _empty_wire(stage)

@pytest.mark.parametrize("statement", [
    "This objective is obsolete.",
    "This objective was replaced.",
])
def test_native_closed_outline_objective_cannot_bypass_status(monkeypatch, stage, statement):
    ingested = _docx(ROOT + (EN, statement))
    assert local_common_proof(source_for(ingested), common_intent(OBJECTIVES["en"])).complete
    insert_docx(stage, ingested)
    _cf_consent(stage)
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF", "1")
    def no_egress(*_a, **_kw):
        pytest.fail("objective resolved external sender")
    monkeypatch.setattr(auto_turns, "get_assistant_service", no_egress)
    monkeypatch.setattr(auto_broad_cf, "ask_auto_cf_only", no_egress)
    for _, q in OBJECTIVES.items():
        result = _send(stage,"en",q,include_recent_context=True)
        assert (result["state"],result["route"],result["budget"]) == ("needs_input","none","none")
    assert not _history(stage)
    _empty_wire(stage)


@pytest.mark.parametrize("case,rows,expected",[
    ("affirmative_restatement",ROOT+(EN,"The objective of the course is to learn to compare fictional contour maps."),"complete"),
    ("reference_exercise",ROOT+("Semester: Spring 2027",EN,*REFERENCE_SUFFIX,
                                 "The objective of the reference exercise is to compare historical maps."),"partial"),
],ids=("affirmative-restatement","reference-exercise"))
def test_native_objective_definite_descriptive_role_preserved(monkeypatch,stage,case,rows,expected):
    import psycopg
    from backend.app.data import auto_chat_turns_pg as turns
    insert_docx(stage,_docx(rows))
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s",(TITLE,stage[2]))
    _cf_consent(stage)
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF","1")
    def no_egress(*_a,**_kw):pytest.fail("objective resolved external sender")
    monkeypatch.setattr(auto_turns,"get_assistant_service",no_egress)
    monkeypatch.setattr(auto_broad_cf,"ask_auto_cf_only",no_egress)
    observed=[];actual=turns.evaluate_local
    def observe(*args,**kw):
        result=actual(*args,**kw);observed.append(result);return result
    monkeypatch.setattr(turns,"evaluate_local",observe)
    for locale,q in OBJECTIVES.items():
        result=_send(stage,"en",q,include_recent_context=True)
        assert (result["state"],result["route"],result["budget"])==("completed","local","local_zero")
    assert len(observed)==3 and all(a.outcome==expected and not a.external_eligible for a in observed)
    items=_history(stage)
    assert len(items)==6
    for item in items[1::2]:
        assert EN in item["text"] and [c["quote"] for c in item["citations"]]==[EN]
    _verify_history_citations(stage,items);_empty_wire(stage)


@pytest.mark.parametrize("status",("The objective of the course was replaced.",
    "The objective above should be treated only as an exercise."))
def test_objective_definite_status_still_vetoes(status):
    from backend.app.services.assistant.local_course_objective import objective_status_conflict
    source=source_for(_docx(ROOT+(EN,*REFERENCE_SUFFIX,status)))
    assert objective_status_conflict(source)
