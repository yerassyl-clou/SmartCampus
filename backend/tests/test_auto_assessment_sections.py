"""HTTP admission, persistence and replay with an approved synthetic sender."""
import psycopg
import pytest

from backend.tests.test_assessment_sections import TITLE, SCALE, EXTRA, QUESTION, ASSIGNMENT, DEADLINE
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_auto_compact_followup import _load
from backend.tests.test_auto_compose import _empty_wire, _send, _history
from backend.tests.test_auto_natural import _cf_consent
from backend.tests.test_d4_prereq_grade import _verify_history_citations
from backend.tests.test_p0_prototype_followups import _configure
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


@pytest.mark.parametrize("lang,question,sections,expected", [
    ("en", QUESTION, (*SCALE, *EXTRA), ("31%", "48%")),
    ("ru", "Какой вес у проекта и итогового экзамена?", (*EXTRA, *SCALE), ("31%", "48%")),
    ("kk", "Жоба мен қорытынды емтиханның үлесін салыстыр.", (*SCALE, *EXTRA), ("31%", "48%")),
    ("en", DEADLINE, ASSIGNMENT, ("2032-03-16", "PDF, 3 maps.")),
    ("ru", "Какой срок сдачи «Marsh Atlas» и требования?", (
        "Assignment: Marsh Atlas", "Deadline: 16 March 2032.", "Requirements: PDF, 3 maps."),
     ("2032-03-16", "PDF, 3 maps.")),
    ("kk", "«Marsh Atlas» тапсырмасының мерзімі мен талаптары қандай?", (
        "Submission | Requirements | Deadline", "Marsh Atlas | PDF, 3 maps. | 2032-03-16"),
     ("2032-03-16", "PDF, 3 maps.")),
    ("en", QUESTION, (*SCALE, *EXTRA, "The amended weight of the project is 22%."), ()),
    ("en", QUESTION, (*SCALE, "Fall 2030", *SCALE), ()),
    ("en", QUESTION, ("Grading", "Project | 23%", "Lab | 77%"), ()),
    ("en", "Compare the project and final exam formats.", SCALE, ()),
    ("en", DEADLINE, (*ASSIGNMENT, "Updated Marsh Atlas deadline: 4 May 2032."), ()),
    ("en", DEADLINE, (*ASSIGNMENT, "Marsh Atlas has been cancelled."), ()),
    ("en", DEADLINE, ASSIGNMENT[:1], ()),
])
def test_verified_or_abstain(stage, monkeypatch, lang, question, sections, expected):
    _configure(monkeypatch)
    _load(stage, [TITLE, *sections])
    _cf_consent(stage)
    receipt = _send(stage, "en" if lang != "en" else "ru", question)
    items = _history(stage)
    _empty_wire(stage)
    with psycopg.connect(stage[0]) as db:
        assert db.execute("SELECT child_fingerprint FROM smartcampus_private.auto_chat_turns "
                          "WHERE thread_id=%s", (stage[5],)).fetchall() == [(None,)]
    if not expected:
        assert receipt["route"] == "none" and not items
    else:
        assert receipt["route"] == "local" and receipt["budget"] == "local_zero"
        assert len(items) == 2 and items[0]["text"] == question
        assert lang == receipt["locale"] == items[1]["locale"]
        assert all(value in items[1]["text"] for value in expected)
        assert "87%" not in items[1]["text"]
        _verify_history_citations(stage, items)
    stage[4][0] = stage[3]
    assert stage[1].get(f"/threads/{stage[5]}/messages").status_code in (403, 404)


@pytest.mark.parametrize("kind", ("docx", "pdf"))
@pytest.mark.parametrize("amended", (False, True))
def test_native_relocation_and_correction(kind, amended, stage, monkeypatch):
    from contextlib import closing
    from io import BytesIO
    from backend.app.services.document_ingestion import ingest_document
    from backend.tests.test_d4_prereq_grade import _native_pdf, _persist_fixture

    wire = BytesIO()
    end = ["Correction", "The project now contributes 27%."] if amended else []
    if kind == "docx":
        from docx import Document
        doc = Document()
        doc.add_paragraph(TITLE)
        doc.add_paragraph(EXTRA[0])
        for section in ((EXTRA[1],), SCALE[1:]):
            table = doc.add_table(rows=0, cols=2)
            for line in section:
                for cell, value in zip(table.add_row().cells, line.split(" | "), strict=True):
                    cell.text = value
        for row in end:
            doc.add_paragraph(row)
        doc.save(wire)
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        import pypdfium2 as pdfium
        with closing(pdfium.PdfDocument.new()) as doc:
            for page in ((TITLE, *SCALE[:3]), (*SCALE[3:], *EXTRA, *end)):
                with closing(pdfium.PdfDocument(_native_pdf(page))) as source:
                    doc.import_pages(source)
            doc.save(wire)
        mime = "application/pdf"
    data = ingest_document(wire.getvalue(), "sample."+kind, mime, include_source_proof=True)
    _persist_fixture(stage, data)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE courses SET title=%s WHERE owner_key=%s", (TITLE, stage[2]))
    _configure(monkeypatch)
    _cf_consent(stage)
    receipt = _send(stage, "ru", QUESTION)
    _empty_wire(stage)
    history = _history(stage)
    if amended:
        assert not history and receipt["route"] == "none"
    else:
        assert receipt["route"] == "local" and receipt["locale"] == "en"
        _verify_history_citations(stage, history)
        cites = history[1]["citations"]
        assert [c["quote"] for c in cites] == list(SCALE[2:4])
        assert len({c["page_or_section"] for c in cites}) == 2


def test_calendar_cell_does_not_complete_course_code(stage, monkeypatch):
    _load(stage, [TITLE, "Тапсырма | Талаптар | Мерзімі", "Жер бедері | PDF | 2032 жылғы 16 наурыз"])
    _configure(monkeypatch)
    _cf_consent(stage)
    receipt = _send(stage, "en", "«Жер бедері» тапсырмасының мерзімі мен талаптары қандай?")
    assert receipt["route"] == "local" and receipt["locale"] == "kk"
    _empty_wire(stage)
    items = _history(stage)
    _verify_history_citations(stage, items)
    assert "PDF" in items[1]["text"] and "2032-03-16" in items[1]["text"]


@pytest.mark.parametrize("sections,ask,values", [
    (("Assessment weights", "Final exam: 52%", "Project: 33%"), QUESTION, ("52%", "33%")),
    (("Survey", "Preferred assessment", "Final exam: 52%", "Project: 33%"), QUESTION, ()),
    (("Grade weights", "Final exam: 52%", "Project: 53%"), QUESTION, ()),
    ((*SCALE, "New bulletin", "The project contributes 17 percent."), QUESTION, ()),
    (("Assignment: Canal plan", "Deadline: 12 February 2033", "Requirements: 3 diagrams.",
      "Revised deadline: 19 February 2033"), "When is Canal plan due and what do I submit?", ()),
    (("Canal plan is due on 12 February 2033.",),
     "What should I hand in for Canal plan and when?", ()),
    (("Canal plan is due on 12 February 2033.", "Canal plan shall include 3 maps and a key."),
     "What should I hand in for Canal plan and when?", ("2033-02-12", "3 maps and a key")),
])
def test_obligations_through_history(stage, monkeypatch, sections, ask, values):
    _configure(monkeypatch)
    _load(stage, [TITLE, *sections])
    _cf_consent(stage)
    receipt = _send(stage, "kk", ask)
    _empty_wire(stage)
    items = _history(stage)
    if values:
        assert receipt["route"] == "local" and receipt["locale"] == "en"
        assert len(items) == 2 and all(value in items[-1]["text"] for value in values)
        assert len(items[-1]["citations"]) == 2
        _verify_history_citations(stage, items)
    else:
        assert receipt["route"] == "none" and not items
    with psycopg.connect(stage[0]) as db:
        assert db.execute("SELECT child_fingerprint FROM smartcampus_private.auto_chat_turns "
                          "WHERE thread_id=%s", (stage[5],)).fetchall() == [(None,)]
