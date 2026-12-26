"""Synthetic OCR outcome and partial-only write/read paths."""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pypdf import PdfReader, PdfWriter

from backend.app.routes.v2 import files
from backend.app.services import document_ingestion as ingestion
from backend.tests.test_ocr_percent_quality import assessment_scan
from backend.tests.test_v2_ingestion import make_pdf


PDF = "application/pdf"


def mixed():
    doc = PdfWriter()
    for data in [assessment_scan(216), assessment_scan(72, faint=True), make_pdf("Closing topic.")]:
        doc.add_page(PdfReader(BytesIO(data)).pages[0])
    out = BytesIO()
    doc.write(out)
    return out.getvalue()


def test_partial_recovers_only_good_pages_and_never_claims_complete_source():
    data = mixed()
    with pytest.raises(ingestion.IngestionError, match="document_ocr_uncertain"):
        ingestion.ingest_document(data, "scan.pdf", PDF)
    result = ingestion.ingest_document(data, "scan.pdf", PDF, partial_ocr=True, include_source_proof=True)
    assert result.page_count == 3 and result.missing_pages == (2,)
    assert result.source_proof is None and result.sha256 == sha256(data).hexdigest()
    assert {loc.split(",")[0] for loc, _ in result.chunks} == {"page:1", "page:3"}
    assert any("64%" in excerpt for loc, excerpt in result.chunks if loc == "page:1")
    assert ("page:3", "Closing topic.") in result.chunks


def test_all_unreadable_stays_failed():
    with pytest.raises(ingestion.IngestionError, match="document_ocr_uncertain"):
        ingestion.ingest_document(assessment_scan(72, faint=True), "scan.pdf", PDF, partial_ocr=True)


def test_clear_native_pdf_unchanged():
    data = make_pdf("Course learning outcomes")
    assert ingestion.ingest_document(data, "native.pdf", PDF, include_source_proof=True, partial_ocr=True) == (
        ingestion.ingest_document(data, "native.pdf", PDF, include_source_proof=True)
    )


@pytest.mark.parametrize("worker_response", [
    [2, [["page:2", "bad"]], [2]],
    [2, [["page:1", "a"]], [False]],
    [2, [["page:1", "a"]], [2, 2]],
    [2, [["page:3", "other"]], [2]],
    [2, [{"page:1": "invalid"}], [2]],
])
def test_bad_worker_partial_evidence_rejected(monkeypatch,worker_response):
    monkeypatch.setattr(ingestion.subprocess,"run",lambda *a,**kw: SimpleNamespace(
        stdout=json.dumps(worker_response).encode()))
    with pytest.raises(ingestion.IngestionError, match="document_processing_failed"):
        ingestion.ingest_document(make_pdf(), "scan.pdf", PDF, partial_ocr=True)


class Rows:
    def __init__(self, rows): self.rows=rows
    def fetchone(self): return next(iter(self.rows),None)
    def fetchall(self): return self.rows


@pytest.mark.parametrize("support", [True, False])
def test_partial_never_runs_ready_writer_or_activity(monkeypatch,support):
    actor,doc,upload,lease = [uuid4() for _ in range(4)]
    body = b"%PDF-123"
    result = ingestion.IngestedDocument("pdf",len(body),sha256(body).hexdigest(),2,
        (("page:1","Readable first page"),),missing_pages=(2,))
    calls=[]
    monkeypatch.setattr(files,"ingest_document",lambda *a,**kw: result)
    monkeypatch.setattr(files,"intent",lambda *a,**kw: dict(id=upload,status="processing",lease_token=lease))
    def execute(query,args=()):
        calls.append((query,args))
        assert "complete_document_upload" not in query and "activity_receipts" not in query
        return Rows([{"ready":support}]) if "has_function_privilege" in query else Rows([])
    @contextmanager
    def db(who, *, consent):
        assert who==actor and consent
        yield SimpleNamespace(execute=execute)
    monkeypatch.setattr(files.pg,"transaction",db)
    files.process_upload(actor,doc,upload,lease,"scan.pdf",PDF,body,None)
    assert len(calls)==3
    assert "settle_processing_cpu" in calls[0][0]
    if support:
        query,args = calls[-1]
        assert "finish_partial_pdf_ocr" in query
        assert args[:6]==(upload,lease,len(body),result.sha256,2,[2])
        assert json.loads(args[6])==[{"locator":"page:1","excerpt":"Readable first page"}]
    else:
        assert "fail_document_upload" in calls[-1][0]
        assert calls[-1][1]==(upload,lease,"document_ocr_uncertain")


@pytest.mark.parametrize("support,owned",[(False,False),(True,False),(True,True)])
def test_partial_source_has_no_old_source_fallback(monkeypatch,support,owned):
    actor,doc=uuid4(),uuid4()
    def execute(q,p=()):
        if "has_table_privilege" in q:
            return Rows([{"ready":support}])
        assert support and p[-2:]==(actor,doc)
        assert "partial_pdf_ocr" in q and "document_chunks" not in q
        return Rows([dict(page_count=2,missing_pages=[2],chunk_count=1,
                          items=[{"locator":"page:1","excerpt":"literal"}])] if owned else [])
    @contextmanager
    def db(who, *, consent):
        assert who==actor and consent
        yield SimpleNamespace(execute=execute)
    monkeypatch.setattr(files.pg,"transaction",db)
    monkeypatch.setattr(files,"response",lambda req,data:data)
    if not owned:
        with pytest.raises(HTTPException) as exc:
            files.partial_source(doc,None,0,actor)
        assert exc.value.status_code==404
    else:
        assert files.partial_source(doc,None,0,actor)==dict(
            id=str(doc),page_count=2,missing_pages=[2],next_offset=None,
            items=[{"locator":"page:1","excerpt":"literal"}])
