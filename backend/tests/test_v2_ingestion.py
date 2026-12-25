from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

from docx import Document
from pypdf import PdfWriter
import pytest

from backend.app.data.repository import RepositoryError
from backend.app.data.upload_repository import (
    MAX_CHUNK_CHARACTERS,
    MAX_UPLOAD_BYTES,
    PRIVATE_DOCUMENTS_BUCKET,
    UploadIntent,
    UploadStatus,
    validate_upload_request,
)
from backend.app.services.document_ingestion import (
    DocumentIngestionService,
    IngestionError,
    ingest_document,
)


PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_pdf(text="source text"):
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n"
        + content
        + b"\nendstream",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(output)


def make_docx():
    document = Document()
    document.add_paragraph("course source paragraph")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "source text in table"
    output = BytesIO()
    document.save(output)
    return output.getvalue()


class FakeRepository:
    def __init__(self, intent):
        self.intent = intent
        self.completed = None
        self.failure = None
        self.claim_count = 0
        self.complete_count = 0

    def reserve(self, **kwargs):
        return self.intent

    def claim(self, *, intent_id, owner_key, lease_token):
        self.claim_count += 1
        if owner_key != self.intent.owner_key:
            raise RepositoryError("upload_intent_not_found")
        if self.intent.status == UploadStatus.READY:
            return self.intent
        return self.intent

    def complete(self, **kwargs):
        self.completed = kwargs
        self.complete_count += 1
        self.intent = replace(
            self.intent,
            status=UploadStatus.READY,
            lease_token=None,
            lease_expires_at=None,
        )
        return self.intent

    def fail(self, **kwargs):
        self.failure = kwargs


class FakeObjectStore:
    def __init__(self, data):
        self.data = data
        self.reads = 0

    def read_object(self, *, owner_key, bucket_id, object_key):
        self.reads += 1
        assert bucket_id == PRIVATE_DOCUMENTS_BUCKET
        assert object_key == "reserved/object.pdf"
        return self.data


def make_intent(*, status=UploadStatus.PROCESSING, reserved_bytes=10_000):
    return UploadIntent(
        id=uuid4(),
        operation_id=uuid4(),
        owner_key=uuid4(),
        course_id=uuid4(),
        document_id=uuid4(),
        bucket_id=PRIVATE_DOCUMENTS_BUCKET,
        object_key="reserved/object.pdf",
        original_filename="source.pdf",
        media_type=PDF_TYPE,
        reserved_bytes=reserved_bytes,
        status=status,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )


def test_pdf_extraction_records_actual_page_locator_hash_and_bounded_chunk():
    pdf = make_pdf("An actual paragraph from this example source.")
    result = ingest_document(pdf, "source.pdf", PDF_TYPE)

    assert result.file_format == "pdf"
    assert result.actual_bytes == len(pdf)
    assert result.sha256 == sha256(pdf).hexdigest()
    assert result.page_count == 1
    assert result.chunks == (("page:1", "An actual paragraph from this example source."),)


def test_docx_extraction_includes_paragraph_and_table_locators():
    result = ingest_document(make_docx(), "source.docx", DOCX_TYPE)

    assert result.file_format == "docx"
    assert result.page_count is None
    assert result.chunks == (
        ("paragraph:1", "course source paragraph"),
        ("table:1,row:1,cell:1", "source text in table"),
    )


def test_extracted_chunks_respect_character_limit_and_keep_page_locator():
    result = ingest_document(make_pdf("word " * 300), "source.pdf", PDF_TYPE)

    assert len(result.chunks) == 2
    assert all(len(excerpt) <= MAX_CHUNK_CHARACTERS for _, excerpt in result.chunks)
    assert all(locator == "page:1" for locator, _ in result.chunks)


@pytest.mark.parametrize(
    ("data", "filename", "media_type", "error"),
    [
        (b"not a pdf", "source.pdf", PDF_TYPE, "malformed_document"),
        (make_pdf(""), "scan.pdf", PDF_TYPE, "document_has_no_extractable_text"),
        (b"x" * (MAX_UPLOAD_BYTES + 1), "large.pdf", PDF_TYPE, "upload_size_limit_exceeded"),
        (make_docx(), "source.pdf", PDF_TYPE, "malformed_document"),
        (make_pdf(), "source.docx", DOCX_TYPE, "malformed_document"),
        (make_pdf(), "source.pdf", DOCX_TYPE, "invalid_filename"),
    ],
)
def test_ingestion_rejects_bad_content_and_exactly_reports_error(data, filename, media_type, error):
    with pytest.raises(IngestionError, match=error):
        ingest_document(data, filename, media_type)


def test_encrypted_pdf_is_rejected():
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("fixture-password")
    output = BytesIO()
    writer.write(output)

    with pytest.raises(IngestionError, match="encrypted_document"):
        ingest_document(output.getvalue(), "encrypted.pdf", PDF_TYPE)


def test_upload_request_enforces_exact_10m_boundary_and_filename_rules():
    assert validate_upload_request("notes.PDF", PDF_TYPE, MAX_UPLOAD_BYTES) == PDF_TYPE
    with pytest.raises(RepositoryError, match="upload_size_limit_exceeded"):
        validate_upload_request("notes.pdf", PDF_TYPE, MAX_UPLOAD_BYTES + 1)
    with pytest.raises(RepositoryError, match="invalid_filename"):
        validate_upload_request("../notes.pdf", PDF_TYPE, 10)


def test_finalize_uses_reserved_object_bytes_and_persists_parser_proof():
    intent = make_intent()
    data = make_pdf("verified source")
    repository = FakeRepository(intent)
    service = DocumentIngestionService(repository, FakeObjectStore(data))

    result = service.finalize(intent_id=intent.id, owner_key=intent.owner_key)

    assert result.status == UploadStatus.READY
    assert result.lease_token is None
    assert result.lease_expires_at is None
    assert repository.completed["actual_bytes"] == len(data)
    assert repository.completed["sha256"] == sha256(data).hexdigest()
    assert repository.completed["chunks"] == [("page:1", "verified source")]
    assert repository.complete_count == 1
    assert service.finalize(intent_id=intent.id, owner_key=intent.owner_key) == result
    assert repository.complete_count == 1


def test_finalize_rejects_bytes_above_intent_reservation_and_marks_failure():
    data = make_pdf("verified source")
    intent = make_intent(reserved_bytes=len(data) - 1)
    repository = FakeRepository(intent)
    service = DocumentIngestionService(repository, FakeObjectStore(data))

    with pytest.raises(IngestionError, match="upload_size_reservation_mismatch"):
        service.finalize(intent_id=intent.id, owner_key=intent.owner_key)

    assert repository.failure["error_code"] == "upload_size_reservation_mismatch"


def test_ready_intent_finalize_is_idempotent_without_reopening_storage():
    intent = make_intent(status=UploadStatus.READY)
    repository = FakeRepository(intent)
    object_store = FakeObjectStore(b"not read")
    service = DocumentIngestionService(repository, object_store)

    assert service.finalize(intent_id=intent.id, owner_key=intent.owner_key) == intent
    assert repository.claim_count == 1
    assert object_store.reads == 0
    assert repository.completed is None


def test_upload_contract_is_owner_scoped_private_and_limited_in_migration():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sql = (root / "database/supabase/migrations/003_uploads.sql").read_text()

    assert "references public.auth_profiles(owner_key)" in sql
    assert "foreign key (owner_key, course_id)" in sql
    assert "foreign key (owner_key, document_id)" in sql
    assert "file_size_limit" in sql and "10000000" in sql
    assert "public.can_write_document_upload(bucket_id, name)" in sql
    assert "create policy smartcampus_document_upload_delete_guard" in sql
    assert "grant execute on function public.create_document_upload_intent" in sql
    assert "grant execute on function public.complete_document_upload" in sql


def test_ingestion_rpc_fixtures_match_migration_signatures_and_errors():
    import json
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    migration = (root / "database/supabase/migrations/003_uploads.sql").read_text()
    fixtures = json.loads((root / "contracts/INGEST_V2_FIXTURES.json").read_text())
    normalized_migration = re.sub(r"\s+", " ", migration.lower())

    for rpc_name, fixture in fixtures["rpcs"].items():
        function = re.search(
            rf"create(?: or replace)? function public\.{rpc_name}\((.*?)\)\s*returns\s+(.+?)\s+language",
            migration,
            re.IGNORECASE | re.DOTALL,
        )
        assert function is not None, rpc_name
        parameter_names = re.findall(
            r"^\s*(p_[a-z0-9_]+)\s", function.group(1), re.MULTILINE
        )
        assert parameter_names == list(fixture["arguments"]), rpc_name
        assert fixture["sql_return_type"].lower() in normalized_migration
        for error in fixture["errors"]:
            assert f"message = '{error['message']}'".lower() in normalized_migration


def test_recovers_only_flat_repeated_info_and_preserves_original_digest():
    from backend.app.services.pdf_worker import normalize_trailer

    pdf = make_pdf("Synthetic chapter")
    duplicate = pdf.replace(b"/Root 1 0 R", b"/Root 1 0 R\r/Info 4 0 R\r/Info 4 0 R")
    cleaned = normalize_trailer(duplicate)
    assert len(cleaned) == len(duplicate) and cleaned.count(b"/Info") == 1
    assert cleaned[:cleaned.index(b"trailer")] == duplicate[:duplicate.index(b"trailer")]
    result = ingest_document(duplicate, "synthetic.pdf", PDF_TYPE)
    assert result.sha256 == sha256(duplicate).hexdigest()
    assert result.chunks == (("page:1", "Synthetic chapter"),)

    for bad in (duplicate.replace(b"/Root", b"/Root 2 0 R /Root"),
                duplicate.replace(b"/Info 4", b"/Info 99", 1),
                duplicate.replace(b"/Info 4", b"/Encrypt 4", 1),
                duplicate.replace(b"/Info 4 0 R", b"/Info (bad)", 1)):
        assert normalize_trailer(bad) == bad
    with pytest.raises(IngestionError, match="malformed_document"):
        ingest_document(duplicate.replace(b"/Root", b"/Root 2 0 R /Root"), "bad.pdf", PDF_TYPE)


def _root_alias_pdf(refs=(b"4 0 R", b"1 0 R")):
    return make_pdf("Synthetic chapter").replace(
        b"/Root 1 0 R", b"/Root 1 0 R" + b"".join(b"\r/Info " + ref for ref in refs))


@pytest.mark.parametrize("refs", [(b"4 0 R", b"1 0 R"), (b"1 0 R", b"4 0 R"), (b"1 0 R", b"1 0 R")])
def test_scanner_alias_recovers_ordinary_text_preserving_original(refs):
    from backend.app.services.pdf_worker import normalize_trailer

    original = _root_alias_pdf(refs)
    view = normalize_trailer(original)
    assert len(view) == len(original)
    a = original.index(b"/Info")
    z = original.rindex(b"/Info") + len(b"/Info " + refs[-1])
    assert view == original[:a] + b" " * (z - a) + original[z:]
    result = ingest_document(original, "synthetic.pdf", PDF_TYPE, include_source_proof=True)
    assert result.sha256 == sha256(original).hexdigest()
    assert result.actual_bytes == len(original)
    assert result.page_count == 1
    assert result.chunks == (("page:1", "Synthetic chapter"),)
    assert result.source_proof is None


@pytest.mark.parametrize("alter", [
    lambda p: p.replace(b"/Root 1 0 R", b"/Root 1 0 R /Root 2 0 R"),
    lambda p: p.replace(b"/Root 1 0 R", b"/Root 1 0 R /Encrypt 4 0 R"),
    lambda p: p.replace(b"/Root 1 0 R", b"/Root 1 0 R /Prev 9"),
    lambda p: p.replace(b"/Info 1 0 R", b"/Info 1 1 R"),
    lambda p: p.replace(b"/Info 4 0 R", b"/Info 9 0 R"),
    lambda p: p.replace(b"/Info 4 0 R", b"/Info 4 65535 R"),
    lambda p: p.replace(b"/Info 4 0 R", b"/Info (not-a-reference)"),
    lambda p: p.replace(b"/Size 6", b"/Size 7"),
    lambda p: p.replace(b"xref\n0 6", b"xref\n1 6"),
    lambda p: p.replace(b"0000000009 00000 n", b"0000000010 00000 n"),
    lambda p: p.replace(b"0000000009 00000 n", b"0000000009 00000 f"),
])
def test_scanner_alias_does_not_repair_nonmatching_trailer_or_xref(alter):
    from backend.app.services.pdf_worker import normalize_trailer

    original = _root_alias_pdf()
    malformed = alter(original)
    assert malformed != original
    assert normalize_trailer(malformed) == malformed


@pytest.mark.parametrize("object_id", [2, 3, 4, 5])
@pytest.mark.parametrize("corruption", ["offset_plus_one", "duplicate_root_offset", "wrong_generation"])
def test_scanner_alias_does_not_accept_otherwise_repairable_nonroot_xref_entries(object_id, corruption):
    from backend.app.services.pdf_worker import normalize_trailer

    original = _root_alias_pdf()
    # Our synthetic fixture has one classic subsection, starting at object 0.
    offset = original.index(f"{object_id} 0 obj".encode())
    root_offset = original.index(b"1 0 obj")
    record = f"{offset:010d} 00000 n".encode()
    replacement = {
        "offset_plus_one": f"{offset + 1:010d} 00000 n".encode(),
        "duplicate_root_offset": f"{root_offset:010d} 00000 n".encode(),
        "wrong_generation": f"{offset:010d} 00001 n".encode(),
    }[corruption]
    assert original.count(record) == 1
    malformed = original.replace(record, replacement, 1)
    assert normalize_trailer(malformed) == malformed
    with pytest.raises(IngestionError, match="malformed_document"):
        ingest_document(malformed, "synthetic.pdf", PDF_TYPE)


@pytest.mark.parametrize("replacement", [b"0000000009 00000 n", b"0000000000 00000 f"])
def test_scanner_alias_rejects_invalid_reserved_object_zero(replacement):
    from backend.app.services.pdf_worker import normalize_trailer

    original = _root_alias_pdf()
    malformed = original.replace(b"0000000000 65535 f", replacement, 1)
    assert normalize_trailer(malformed) == malformed
    with pytest.raises(IngestionError, match="malformed_document"):
        ingest_document(malformed, "synthetic.pdf", PDF_TYPE)


@pytest.mark.parametrize(("object_id", "replacement"), [
    (0, b"9999999999 65535 f"),
    (0, b"0000000006 65535 f"),
    (4, b"9999999999 00000 f"),
    (4, b"0000000006 00000 f"),
    (4, b"0000000000 65536 f"),
])
def test_scanner_alias_rejects_out_of_range_free_xref_entries(object_id, replacement):
    from backend.app.services.pdf_worker import normalize_trailer

    original = _root_alias_pdf()
    record = (b"0000000000 65535 f" if object_id == 0 else
              f"{original.index(f'{object_id} 0 obj'.encode()):010d} 00000 n".encode())
    assert original.count(record) == 1
    malformed = original.replace(record, replacement, 1)
    assert normalize_trailer(malformed) == malformed
    with pytest.raises(IngestionError, match="malformed_document"):
        ingest_document(malformed, "synthetic.pdf", PDF_TYPE)


def test_scanner_alias_uses_original_bytes_in_independent_decoder(monkeypatch):
    from backend.app.services import pdf_worker
    import pypdfium2

    original = _root_alias_pdf()
    actual_document = pypdfium2.PdfDocument
    checked = []

    def open_pdf(data):
        checked.append(data)
        return actual_document(data)

    monkeypatch.setattr(pypdfium2, "PdfDocument", open_pdf)
    assert pdf_worker.decode(original) == (1, [("page:1", "Synthetic chapter")])
    assert checked == [original]


def test_scanner_alias_disagreement_between_decoders_stays_rejected(monkeypatch):
    from backend.app.services import pdf_worker
    import pypdfium2

    original = _root_alias_pdf()

    class DifferentPageCount:
        def __init__(self, data):
            assert data == original
        def __len__(self):
            return 2
        def close(self):
            pass

    monkeypatch.setattr(pypdfium2, "PdfDocument", DifferentPageCount)
    with pytest.raises(pdf_worker.Rejected, match="malformed_document"):
        pdf_worker.decode(original)


def scanned_table():
    from PIL import Image, ImageDraw, ImageFont

    sheet = Image.new("RGB", (1200, 1500), "white")
    pen = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=34)
    pen.text((130, 190), "Course assessment", font=font, fill="black")
    for y in (300, 396, 492, 588):
        pen.line((110, y, 1090, y), fill="black", width=3)
    for x in (110, 740, 1090):
        pen.line((x, 300, x, 588), fill="black", width=3)
    for i, (label, value) in enumerate([("Practice", "25%"), ("Final exam", "75%"), ("Total", "100%")]):
        pen.text((140, 324 + i * 96), label, font=font, fill="black")
        pen.text((830, 324 + i * 96), value, font=font, fill="black")
    output = BytesIO()
    sheet.save(output, "PDF", resolution=144)
    return output.getvalue()


def test_mixed_pdf_uses_ocr_only_on_scanned_pages_and_keeps_table_values():
    from pypdf import PdfReader

    writer = PdfWriter()
    for pdf in (make_pdf("First chapter"), scanned_table(), make_pdf("Closing chapter")):
        writer.add_page(PdfReader(BytesIO(pdf)).pages[0])
    output = BytesIO()
    writer.write(output)
    result = ingest_document(output.getvalue(), "mixed.pdf", PDF_TYPE)
    assert result.page_count == 3
    assert result.chunks[0] == ("page:1", "First chapter")
    assert result.chunks[-1] == ("page:3", "Closing chapter")
    rows = [text for loc, text in result.chunks if loc.startswith("page:2,row:")]
    assert any("Practice" in row and "25%" in row for row in rows)
    assert any("Final exam" in row and "75%" in row for row in rows)


def test_scan_with_searchable_header_still_reads_rows():
    from pypdf import PdfReader

    writer = PdfWriter()
    page = writer.add_page(PdfReader(BytesIO(scanned_table())).pages[0])
    page.merge_page(PdfReader(BytesIO(make_pdf("Page 1 of 3"))).pages[0])
    output = BytesIO()
    writer.write(output)
    result = ingest_document(output.getvalue(), "header.pdf", PDF_TYPE)
    assert any("Page 1 of 3" in text for _, text in result.chunks)
    assert any(loc.startswith("page:1,row:") and "75%" in text for loc, text in result.chunks)


def test_scan_budget_stops_without_partial_ready():
    from backend.app.services.pdf_worker import MAX_SCANS

    pdf = PdfWriter()
    for _ in range(MAX_SCANS + 1):
        pdf.add_blank_page(width=300, height=400)
    output = BytesIO()
    pdf.write(output)
    with pytest.raises(IngestionError, match="document_too_complex"):
        ingest_document(output.getvalue(), "blank.pdf", PDF_TYPE)


def test_docx_rows_stay_together_including_merged_cells():
    doc = Document()
    table = doc.add_table(rows=1, cols=3)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Lab work"
    table.cell(0, 2).text = "32 %"
    out = BytesIO()
    doc.save(out)
    result = ingest_document(out.getvalue(), "outline.docx", DOCX_TYPE)
    assert result.chunks == (("table:1,row:1", "Lab work | 32 %"),)


def test_decoder_timeout_is_safe_and_never_inherits_secrets(monkeypatch):
    import subprocess

    def timeout(args, **kwargs):
        assert "GROQ_API_KEY" not in kwargs["env"]
        assert "SMARTCAMPUS_DATABASE_URL" not in kwargs["env"]
        assert 0 < kwargs["timeout"] < 120
        raise subprocess.TimeoutExpired(args, 1)

    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(IngestionError, match="document_processing_timeout"):
        ingest_document(make_pdf(), "source.pdf", PDF_TYPE)
