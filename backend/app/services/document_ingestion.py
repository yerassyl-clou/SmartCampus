"""Bounded PDF/DOCX validation, extraction, and idempotent upload finalization."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from typing import Iterable, Optional, Tuple
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from lxml.etree import XMLSyntaxError
from docx.table import Table
from docx.text.paragraph import Paragraph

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

MAX_PDF_PAGES = 500
MAX_DOCUMENT_CHARACTERS = 1_000_000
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


def _chunks_for_unit(locator: str, text: str) -> Iterable[tuple[str, str]]:
    # Keep line boundaries so a heading cannot become part of the cited sentence.
    normalized = "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())
    if not normalized:
        return
    start = 0
    while start < len(normalized):
        end = min(start + MAX_CHUNK_CHARACTERS, len(normalized))
        if end < len(normalized):
            boundary = max(normalized.rfind(" ", start, end), normalized.rfind("\n", start, end))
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


def _extract_pdf(data: bytes) -> Tuple[int, list[tuple[str, str]]]:
    if not data.startswith(b"%PDF-"):
        raise IngestionError("malformed_document")
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise IngestionError("encrypted_document")
        page_count = len(reader.pages)
        if page_count > MAX_PDF_PAGES:
            raise IngestionError("document_too_complex")
        chunks: list[tuple[str, str]] = []
        total_characters = 0
        for page_number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            total_characters += len(text)
            if total_characters > MAX_DOCUMENT_CHARACTERS:
                raise IngestionError("document_too_complex")
            chunks.extend(_chunks_for_unit(f"page:{page_number}", text))
            if len(chunks) > MAX_INGESTION_CHUNKS:
                raise IngestionError("document_too_complex")
    except IngestionError:
        raise
    except (PdfReadError, ValueError, TypeError, KeyError, IndexError) as error:
        raise IngestionError("malformed_document") from error
    return page_count, chunks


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
                body_units += sum(len(row.cells) for row in table.rows)
                for row_number, row in enumerate(table.rows, start=1):
                    for cell_number, cell in enumerate(row.cells, start=1):
                        text = cell.text
                        locator = f"table:{table_number},row:{row_number},cell:{cell_number}"
                        total_characters += len(text)
                        if total_characters > MAX_DOCUMENT_CHARACTERS:
                            raise IngestionError("document_too_complex")
                        chunks.extend(_chunks_for_unit(locator, text))
            if body_units > MAX_DOCX_PARAGRAPHS or len(chunks) > MAX_INGESTION_CHUNKS:
                raise IngestionError("document_too_complex")
        if body_units > MAX_DOCX_PARAGRAPHS:
            raise IngestionError("document_too_complex")
    except IngestionError:
        raise
    except (BadZipFile, PackageNotFoundError, XMLSyntaxError, ValueError, KeyError, TypeError) as error:
        raise IngestionError("malformed_document") from error
    return chunks


def ingest_document(data: bytes, filename: str, media_type: str) -> IngestedDocument:
    try:
        normalized_type = validate_upload_request(filename, media_type, len(data))
    except RepositoryError as error:
        raise IngestionError(str(error)) from error
    file_format = SUPPORTED_MEDIA_TYPES[normalized_type][0]
    if file_format == "pdf":
        page_count, chunks = _extract_pdf(data)
    else:
        page_count = None
        chunks = _extract_docx(data)
    if not chunks:
        raise IngestionError("document_has_no_extractable_text")
    return IngestedDocument(
        file_format=file_format,
        actual_bytes=len(data),
        sha256=sha256(data).hexdigest(),
        page_count=page_count,
        chunks=tuple(chunks),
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
