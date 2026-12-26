"""Bounded PDF/DOCX validation, extraction, and idempotent upload finalization."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
import subprocess
import sys
from dataclasses import dataclass, field
from hashlib import sha256
from io import BytesIO
from typing import Iterable, Optional, Tuple
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from lxml.etree import XMLSyntaxError
from docx.table import Table
from docx.text.paragraph import Paragraph

from .pdf_worker import MAX_PAGES as MAX_PDF_PAGES, MAX_CHARACTERS as MAX_DOCUMENT_CHARACTERS
from ..data.repository import RepositoryError
from ..data.upload_repository import (
    MAX_CHUNK_CHARACTERS,
    MAX_INGESTION_CHUNKS,
    SUPPORTED_MEDIA_TYPES,
    PrivateObjectStore,
    UploadIntent,
    UploadRepository,
    UploadStatus,
    validate_upload_request,
)

PDF_TIMEOUT = 82
MAX_DOCX_ARCHIVE_ENTRIES = 2_000
MAX_DOCX_UNCOMPRESSED_BYTES = 40_000_000
MAX_DOCX_COMPRESSION_RATIO = 100
MAX_DOCX_PARAGRAPHS = 20_000


class IngestionError(ValueError):
    """Stable, user-safe upload or document-processing error."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class IngestedDocument:
    file_format: str
    actual_bytes: int
    sha256: str
    page_count: int | None
    chunks: Tuple[Tuple[str, str], ...]
    source_proof: dict | None = field(default=None, repr=False)
    missing_pages: tuple[int, ...] = ()


_PDF_PROOF_LOCATOR = re.compile(r"page:([1-9][0-9]{0,2})(?:,row:([1-9][0-9]{0,5}))?\Z", re.ASCII)
_PROOF_SHA256 = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)


def _pdf_source_proof(page_count, chunks, page_modes, source_sha):
    if (type(page_count) is not int or not 1 <= page_count <= MAX_PDF_PAGES
            or type(page_modes) is not list or page_modes != ["native_text"] * page_count
            or type(source_sha) is not str or not _PROOF_SHA256.fullmatch(source_sha)):
        return None
    pages = set()
    previous_page = previous_row = 0
    for locator, excerpt in chunks:
        if type(locator) is not str or type(excerpt) is not str or not excerpt.strip():
            return None
        match = _PDF_PROOF_LOCATOR.fullmatch(locator)
        if not match:
            return None
        page = int(match[1])
        row = int(match[2]) if match[2] else None
        if not previous_page <= page <= page_count:
            return None
        if page != previous_page:
            previous_page, previous_row = page, 0
        if row is not None:
            if row < previous_row:
                return None
            previous_row = row
        pages.add(page)
    if pages != set(range(1, page_count + 1)):
        return None
    return {"version": 1, "format": "pdf", "source_sha256": source_sha, "pages": page_modes}


def _chunks_for_unit(locator: str, text: str) -> Iterable[tuple[str, str]]:
    # Keep line boundaries so a heading cannot become part of the cited sentence.
    normalized = "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())
    if not normalized:
        return
    start = 0
    while start < len(normalized):
        end = min(start + MAX_CHUNK_CHARACTERS, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind("\n", start, end)
            if boundary <= start:
                boundary = normalized.rfind(" ", start, end)
            if boundary > start:
                end = boundary
        excerpt = normalized[start:end].strip()
        if excerpt:
            yield locator, excerpt
        start = end
        while start < len(normalized) and normalized[start].isspace():
            start += 1


def _validate_docx_archive(data: bytes) -> None:
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_DOCX_ARCHIVE_ENTRIES:
                raise IngestionError("document_too_complex")
            total_uncompressed = 0
            names = set()
            for entry in entries:
                if entry.flag_bits & 0x1:
                    raise IngestionError("encrypted_document")
                if entry.filename.startswith(("/", "\\")) or ".." in entry.filename.split("/"):
                    raise IngestionError("malformed_document")
                names.add(entry.filename)
                total_uncompressed += entry.file_size
                if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                    raise IngestionError("document_too_complex")
                if entry.file_size and entry.compress_size == 0:
                    raise IngestionError("document_too_complex")
                if (
                    entry.compress_size
                    and entry.file_size / entry.compress_size > MAX_DOCX_COMPRESSION_RATIO
                ):
                    raise IngestionError("document_too_complex")
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise IngestionError("malformed_document")
    except BadZipFile as error:
        raise IngestionError("malformed_document") from error


def _extract_pdf(data: bytes, *, include_source_proof=False, bounded_source_proof=False, partial_ocr=False) -> Tuple[int, list[tuple[str, str]], list | None, tuple[int, ...]]:
    if not data.startswith(b"%PDF-"):
        raise IngestionError("malformed_document")
    worker = Path(__file__).resolve().with_name("pdf_worker.py")
    # The decoder never needs credentials, a database connection or a copy
    # of the file on disk. Pass only the runtime's installed package paths.
    env = {
        "PYTHONPATH": os.pathsep.join(p for p in sys.path if os.path.isabs(p)),
        "OMP_THREAD_LIMIT": "1", "OPENBLAS_NUM_THREADS": "1",
    }
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    try:
        args = [sys.executable, "-B", str(worker)]
        if include_source_proof is True:
            args.append("--source-proof-v1-bounded" if bounded_source_proof is True else "--source-proof-v1")
        if partial_ocr is True:
            args.append("--partial-ocr-v1")
        child = subprocess.run(
            args, env=env, input=data,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=PDF_TIMEOUT,
            check=True,
        )
        result = json.loads(child.stdout)
    except subprocess.TimeoutExpired:
        raise IngestionError("document_processing_timeout") from None
    except (subprocess.CalledProcessError, OSError, ValueError):
        raise IngestionError("document_processing_failed") from None
    if isinstance(result, str):
        raise IngestionError(result)
    if (not isinstance(result, list)
            or len(result) != 2 + (include_source_proof is True) + (partial_ocr is True)):
        raise IngestionError("document_processing_failed")
    page_count, units = result[:2]
    page_modes = result[2] if include_source_proof is True else None
    missing = result[-1] if partial_ocr is True else []
    if (type(page_count) is not int or not 0 <= page_count <= MAX_PDF_PAGES or type(units) is not list
            or type(missing) is not list or len(missing) > page_count
            or any(type(page) is not int or not 1 <= page <= page_count for page in missing)
            or sorted(set(missing)) != missing or (missing and page_modes is not None)):
        raise IngestionError("document_processing_failed")
    chunks = []
    for row in units:
        if (type(row) is not list or len(row) != 2 or any(type(value) is not str for value in row)):
            raise IngestionError("document_processing_failed")
        chunks.extend(_chunks_for_unit(*row))
        if len(chunks) > MAX_INGESTION_CHUNKS:
            raise IngestionError("document_too_complex")
    if missing:
        available = set()
        last_page = 0
        for locator, _ in chunks:
            match = _PDF_PROOF_LOCATOR.fullmatch(locator)
            if not match or not last_page <= int(match[1]) <= page_count or int(match[1]) in missing:
                raise IngestionError("document_processing_failed")
            last_page = int(match[1])
            available.add(last_page)
        # A blank/unrepresented page is also unavailable in a partial copy.
        missing = sorted(set(range(1, page_count + 1)) - available)
    return page_count, chunks, page_modes, tuple(missing)


def _extract_docx(data: bytes) -> list[tuple[str, str]]:
    _validate_docx_archive(data)
    try:
        document = Document(BytesIO(data))
        body_units = 0
        total_characters = 0
        chunks: list[tuple[str, str]] = []
        paragraph_number = 0
        table_number = 0
        for element in document.element.body.iterchildren():
            if isinstance(element, CT_P):
                paragraph_number += 1
                body_units += 1
                text = Paragraph(element, document).text
                locator = f"paragraph:{paragraph_number}"
                total_characters += len(text)
                if total_characters > MAX_DOCUMENT_CHARACTERS:
                    raise IngestionError("document_too_complex")
                chunks.extend(_chunks_for_unit(locator, text))
            elif isinstance(element, CT_Tbl):
                table_number += 1
                table = Table(element, document)
                for row_number, row in enumerate(table.rows, start=1):
                    # Keep each value next to its label. Word exposes the same
                    # underlying cell repeatedly for a horizontal merge.
                    values = []
                    seen = set()
                    for cell in row.cells:
                        body_units += 1
                        if body_units > MAX_DOCX_PARAGRAPHS:
                            raise IngestionError("document_too_complex")
                        if cell._tc in seen:
                            continue
                        seen.add(cell._tc)
                        text = cell.text
                        total_characters += len(text)
                        if total_characters > MAX_DOCUMENT_CHARACTERS:
                            raise IngestionError("document_too_complex")
                        values.append(" ".join(text.split()))
                    if any(values):
                        locator = f"table:{table_number},row:{row_number}"
                        if len(values) == 1:
                            locator += ",cell:1"
                        chunks.extend(_chunks_for_unit(locator, " | ".join(values)))
            if body_units > MAX_DOCX_PARAGRAPHS or len(chunks) > MAX_INGESTION_CHUNKS:
                raise IngestionError("document_too_complex")
        if body_units > MAX_DOCX_PARAGRAPHS:
            raise IngestionError("document_too_complex")
    except IngestionError:
        raise
    except (BadZipFile, PackageNotFoundError, XMLSyntaxError, ValueError, KeyError, TypeError) as error:
        raise IngestionError("malformed_document") from error
    return chunks


def ingest_document(data: bytes, filename: str, media_type: str, *, include_source_proof=False, bounded_source_proof=False, partial_ocr=False) -> IngestedDocument:
    try:
        normalized_type = validate_upload_request(filename, media_type, len(data))
    except RepositoryError as error:
        raise IngestionError(str(error)) from error
    file_format = SUPPORTED_MEDIA_TYPES[normalized_type][0]
    page_modes = None
    missing_pages = ()
    if file_format == "pdf":
        page_count, chunks, page_modes, missing_pages = _extract_pdf(
            data, include_source_proof=include_source_proof, bounded_source_proof=bounded_source_proof,
            partial_ocr=partial_ocr)
    else:
        page_count = None
        chunks = _extract_docx(data)
    if not chunks:
        raise IngestionError("document_has_no_extractable_text")
    digest = sha256(data).hexdigest()
    return IngestedDocument(
        file_format=file_format,
        actual_bytes=len(data),
        sha256=digest,
        page_count=page_count,
        chunks=tuple(chunks),
        source_proof=None if missing_pages else _pdf_source_proof(page_count, chunks, page_modes, digest),
        missing_pages=missing_pages,
    )


class DocumentIngestionService:
    def __init__(self, repository: UploadRepository, object_store: PrivateObjectStore):
        self._repository = repository
        self._object_store = object_store

    def reserve(
        self,
        *,
        owner_key: UUID,
        course_id: UUID,
        document_id: UUID,
        operation_id: UUID,
        filename: str,
        media_type: str,
        reserved_bytes: int,
    ) -> UploadIntent:
        normalized_type = validate_upload_request(filename, media_type, reserved_bytes)
        return self._repository.reserve(
            owner_key=owner_key,
            course_id=course_id,
            document_id=document_id,
            operation_id=operation_id,
            filename=filename,
            media_type=normalized_type,
            reserved_bytes=reserved_bytes,
        )

    def finalize(
        self,
        *,
        intent_id: UUID,
        owner_key: UUID,
        lease_token: Optional[UUID] = None,
    ) -> UploadIntent:
        token = lease_token or uuid4()
        intent = self._repository.claim(
            intent_id=intent_id,
            owner_key=owner_key,
            lease_token=token,
        )
        if intent.status == UploadStatus.READY:
            return intent
        try:
            data = self._object_store.read_object(
                owner_key=owner_key,
                bucket_id=intent.bucket_id,
                object_key=intent.object_key,
            )
            result = ingest_document(data, intent.original_filename, intent.media_type)
            if result.actual_bytes > intent.reserved_bytes:
                raise IngestionError("upload_size_reservation_mismatch")
            return self._repository.complete(
                intent=intent,
                lease_token=token,
                actual_bytes=result.actual_bytes,
                sha256=result.sha256,
                file_format=result.file_format,
                page_count=result.page_count,
                chunks=list(result.chunks),
            )
        except IngestionError as error:
            self._repository.fail(intent=intent, lease_token=token, error_code=error.code)
            raise
