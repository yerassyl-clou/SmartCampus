"""Synthetic real-byte ingestion and native Auto scope regression only."""
import os
from io import BytesIO

import pytest
from docx import Document

from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa:F401
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa:F401
from backend.tests.test_auto_compose import _send,_history,_empty_wire
from backend.tests.test_d4_prereq_grade import (
    FRONT,LABELS,WEIGHTS,POLICY,_native_pdf,_persist_fixture,_verify_history_citations,
)

QUESTIONS=(("ru","Как рассчитывается итоговая оценка?"),("en","How is the final grade calculated?"))


def _fixture(kind,*,contradiction=False):
    incomplete=kind=="partial_docx"
    values=tuple(zip(LABELS,WEIGHTS))[:2 if incomplete else 3]
    tail=(POLICY,"Course credits","3 ECTS credits") if kind!="complete_docx" else (
        POLICY,"Lab work","Students compare results.")
    if contradiction:
        # A distant direct role declaration still disqualifies the table;
        # it is not equivalent to the unrelated heading alone.
        tail=(*tail,"Weekly activities","Teaching notes","The preceding table is for project grading only.")
    if kind=="native_pdf":
        lines=(*FRONT,*(label+" "+value for label,value in values),"Итого 100%",*tail)
        return ingest_document(_native_pdf(lines),"synthetic-grade-scope.pdf","application/pdf",
                               include_source_proof=True,partial_ocr=True)
    doc=Document()
    for line in FRONT:doc.add_paragraph(line)
    rows=(("Компонент","Вес (%)"),*values)
    if not incomplete:rows=(*rows,("Итого","100%"))
    table=doc.add_table(rows=len(rows),cols=2)
    for row,cells in zip(table.rows,rows):
        for cell,value in zip(row.cells,cells):cell.text=value
    for line in tail:doc.add_paragraph(line)
    out=BytesIO();doc.save(out)
    return ingest_document(out.getvalue(),"synthetic-grade-scope.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def _configured(monkeypatch,stage):
    from backend.app.routes.v2 import auto_turns
    from backend.app.data import auto_chat_turns_pg as turns
    from backend.app.services.assistant import auto_broad_cf
    from backend.tests.test_auto_natural import _cf_consent
    _cf_consent(stage)
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF","1")
    monkeypatch.setattr(auto_turns,"get_assistant_service",lambda *_:pytest.fail("unexpected provider resolver"))
    monkeypatch.setattr(auto_broad_cf,"ask_auto_cf_only",lambda *_a,**_kw:pytest.fail("unexpected provider send"))
    observed=[];actual=turns.evaluate_local
    def observe(*args,**kwargs):
        result=actual(*args,**kwargs);observed.append(result);return result
    monkeypatch.setattr(turns,"evaluate_local",observe)
    return observed


@pytest.mark.parametrize("kind",("complete_docx","native_pdf","partial_docx"))
def test_native_p0_later_non_grade_sections_preserve_current_grade(monkeypatch,stage,kind):
    _persist_fixture(stage,_fixture(kind));observed=_configured(monkeypatch,stage)
    expected=os.getenv("SC_P0_GRADE_REGRESSION_EXPECT","useful")
    for locale,q in QUESTIONS:
        receipt=_send(stage,locale,q,local_only=False)
        print("GRADE-SCOPE",kind,locale,observed[-1].outcome,receipt["state"],receipt["route"],receipt["budget"],flush=True)
        if expected=="held":
            assert (receipt["state"],receipt["route"],receipt["budget"])==("needs_input","none","none")
        else:
            assert (receipt["state"],receipt["route"],receipt["budget"])==("completed","local","local_zero")
            assert observed[-1].outcome==("partial" if kind=="partial_docx" else "complete")
        assert not observed[-1].external_eligible and observed[-1].source_fingerprint is None
    items=_history(stage)
    if expected=="held":
        assert not items
    else:
        assert len(items)==4
        for item in items[1::2]:
            assert all(w in item["text"] for w in WEIGHTS[:2])
            assert ("40%" in item["text"])==(kind!="partial_docx")
            assert "70%" not in item["text"]
        _verify_history_citations(stage,items)
    _empty_wire(stage)


def test_native_p0_distant_direct_table_role_still_denies_grade(monkeypatch,stage):
    _persist_fixture(stage,_fixture("complete_docx",contradiction=True))
    observed=_configured(monkeypatch,stage)
    for locale,q in QUESTIONS:
        receipt=_send(stage,locale,q,local_only=False,include_recent_context=True)
        assert (receipt["state"],receipt["route"],receipt["budget"])==("needs_input","none","none")
        assert not observed[-1].external_eligible and observed[-1].source_fingerprint is None
    assert not _history(stage);_empty_wire(stage)
