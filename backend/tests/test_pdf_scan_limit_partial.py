"""Synthetic scan-budget limit: real decoder/ingestion, no provider or DB."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4
import json

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter, Transformation
import pytest

from backend.app.services import document_ingestion as ingestion
from backend.app.services import partial_pdf_search as partial
from backend.app.services import pdf_worker
from backend.tests.test_v2_ingestion import make_pdf

PDF = "application/pdf"
CUTOFF = pdf_worker.MAX_SCANS
SUBMISSION = "Project deadline: 20 December 2026."
OVERLAY = "Unprocessed scan overlay must not survive."
TOKENS = ("ALPHA", "BRAVO", "CHARLIE", "DELTA", "ECHO", "FOXTROT", "GOLF", "HOTEL", "INDIA", "JULIET", "KILO", "LIMA", "MIKE", "NOVEMBER", "OSCAR", "PAPA", "QUEBEC", "ROMEO", "SIERRA", "TANGO")


def scan_page(index):
    """One clearly readable and distinct raster-only page at product render DPI."""
    dpi = 216
    sheet = Image.new("L", (int(5*dpi), int(1.5*dpi)), 255)
    pen = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=round(dpi*.21))
    pen.text((dpi//3, dpi//3), f"Course map {TOKENS[index]}", font=font, fill=0)
    data = BytesIO()
    sheet.convert("RGB").save(data, format="PDF", resolution=dpi)
    return PdfReader(BytesIO(data.getvalue())).pages[0]


@pytest.fixture(scope="module")
def all_scans():
    writer=PdfWriter()
    for n in range(20):writer.add_page(scan_page(n))
    out=BytesIO();writer.write(out);return out.getvalue()


@pytest.fixture(scope="module")
def mixed_scans():
    # Native pages do not use the OCR budget. After 16 distinct scans, the
    # searchable overlay on scan #17 is still untrusted and must be omitted.
    writer=PdfWriter()
    writer.add_page(PdfReader(BytesIO(make_pdf("Course objective: Learn map design."))).pages[0])
    for n in range(16):writer.add_page(scan_page(n))
    writer.add_page(PdfReader(BytesIO(make_pdf("Intermediate topic."))).pages[0])
    overlaid=writer.add_page(scan_page(16))
    overlaid.merge_transformed_page(PdfReader(BytesIO(make_pdf(OVERLAY))).pages[0], Transformation().translate(tx=0,ty=-650))
    assert OVERLAY in overlaid.extract_text()
    writer.add_page(PdfReader(BytesIO(make_pdf(SUBMISSION))).pages[0])
    writer.add_page(scan_page(17))
    writer.add_page(PdfReader(BytesIO(make_pdf("Closing topic."))).pages[0])
    out=BytesIO();writer.write(out);return out.getvalue()


def _page_chunks(result):
    out={}
    for locator,text in result.chunks:
        page=int(locator.split(",")[0].split(":")[1])
        out.setdefault(page,[]).append(text)
    return {page:"\n".join(texts) for page,texts in out.items()}


def test_twenty_scans_partial_recovers_only_first_sixteen(all_scans):
    assert CUTOFF==16
    result=ingestion.ingest_document(all_scans,"scan.pdf",PDF,partial_ocr=True,include_source_proof=True,bounded_source_proof=True)
    assert result.page_count==20 and result.missing_pages==(17,18,19,20)
    assert result.source_proof is None and result.sha256==sha256(all_scans).hexdigest()
    assert result.actual_bytes==len(all_scans)
    pages=_page_chunks(result)
    assert set(pages)==set(range(1,17))
    for n in range(16):assert f"Course map {TOKENS[n]}" in pages[n+1]


def test_mixed_pages_after_scan_budget_remain_exact_and_partial(mixed_scans):
    result=ingestion.ingest_document(mixed_scans,"scan.pdf",PDF,partial_ocr=True)
    assert result.page_count==22 and result.missing_pages==(19,21)
    assert result.source_proof is None and result.sha256==sha256(mixed_scans).hexdigest()
    assert result.actual_bytes==len(mixed_scans)
    pages=_page_chunks(result)
    assert set(pages)==set(range(1,23))-{19,21}
    for n in range(16):assert f"Course map {TOKENS[n]}" in pages[n+2]
    assert pages[1]=="Course objective: Learn map design."
    assert pages[18]=="Intermediate topic."
    assert pages[20]==SUBMISSION and pages[22]=="Closing topic."
    assert all(OVERLAY not in text for text in pages.values())
    # Actual pure partial receipt path, no Ready/ordinary source synthesis.
    chunks=[{"locator":loc,"excerpt":quote} for loc,quote in result.chunks]
    source=partial.checked_partial_source(uuid4(),dict(intent_id=uuid4(),source_sha256=result.sha256,page_count=result.page_count,
                         missing_pages=list(result.missing_pages),chunks=chunks,chunks_sha=sha256(json.dumps(chunks).encode()).hexdigest()))
    question="When is the project due?"
    answer=partial.search(source,question,"en","Map Design")
    assert answer["status"]=="partial_excerpt" and answer["missing_pages"]==[19,21]
    assert answer["complete"] is False and answer["saved"] is False and answer["mode"]=="local_only"
    cite,=answer["citations"]
    assert cite["page"]==20 and cite["locator"]=="page:20" and cite["quote"]==SUBMISSION
    reopened=partial.open_citation(source,cite["chunk_index"],cite["quote_start"],cite["quote_end"],cite["quote_sha256"],question=question,locale="en",course_title="Map Design")
    assert reopened["citation"]==cite and reopened["excerpt"]==SUBMISSION and reopened["complete"] is False


def test_nonpartial_scan_budget_still_rejects(all_scans):
    with pytest.raises(ingestion.IngestionError,match="document_too_complex"):
        ingestion.ingest_document(all_scans,"scan.pdf",PDF,include_source_proof=True)


def test_no_readable_page_still_rejects_without_work_beyond_budget(all_scans,monkeypatch):
    # Fast closed seam across the real PDF classifier and decoder iteration:
    # every attempted scan is uncertain. No rendering/OCR beyond scan #16;
    # no fabricated partial result if the retained source is empty.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"app/services"))
    import scan_ocr
    renders=[];reads=[]
    monkeypatch.setattr(pdf_worker,"render",lambda page:renders.append(1) or Image.new("L",(10,10),0))
    class Unreadable:
        def __init__(self,stack):pass
        def read(self,image,locator,*,low_resolution):
            reads.append(locator)
            raise scan_ocr.UncertainPercentage
    monkeypatch.setattr(scan_ocr,"Recognizer",Unreadable)
    with pytest.raises(pdf_worker.Rejected,match="document_ocr_uncertain"):
        pdf_worker.decode(all_scans,source_proof=True,bounded_source_proof=True,partial_ocr=True)
    assert renders==[1]*16 and reads==[f"page:{n}" for n in range(1,17)]
