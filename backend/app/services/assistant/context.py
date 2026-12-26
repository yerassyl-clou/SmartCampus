"""Assemble complete **stored** extracted text for one already-authorized document.

This module does not query the database, re-run OCR, or send content anywhere.
Callers must select all active rows in chunk_index order inside a transaction
that checks the current actor, thread, course, document, consent and rollout.
A compact integrity fingerprint is for same-document rechecks only, never logs.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
from typing import Literal
from uuid import UUID

from .source_proof import VerifiedPdfSource, verify_pdf_source

# Mirrored from the write contract in 003_uploads.sql. Never silently trim.
ASSEMBLY_VERSION = "stored-excerpt-lf-v1"
MAX_CHUNKS = 500
MAX_CHUNK_CHARACTERS = 1_200
MAX_LOCATOR_CHARACTERS = 200
DIGEST = re.compile(r"[0-9a-f]{64}")
Coverage = Literal["manifest_verified", "legacy_contiguous_only"]


class ContextError(ValueError):
    """Safe outward error; never put excerpts or identifiers in the message."""

    code = "text_incomplete"

    def __init__(self) -> None:
        super().__init__(self.code)


@dataclass(frozen=True, slots=True)
class SourceSpan:
    chunk_id: UUID
    chunk_index: int
    locator: str = field(repr=False)
    excerpt: str = field(repr=False)
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class FullSyllabusContext:
    document_id: UUID = field(repr=False)
    full_text: str = field(repr=False)
    spans: tuple[SourceSpan, ...] = field(repr=False)
    fingerprint: str = field(repr=False)
    utf8_bytes: int
    coverage: Coverage
    extraction_proof: VerifiedPdfSource | None = field(default=None, repr=False)


def _uuid(value: object) -> UUID:
    if isinstance(value, UUID):
        return value
    if isinstance(value, str):
        try:
            parsed = UUID(value)
        except ValueError:
            raise ContextError() from None
        if str(parsed) == value:
            return parsed
    raise ContextError()


def _checked_digest(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or DIGEST.fullmatch(value) is None:
        raise ContextError()
    return value


def _utf8(text: str) -> bytes:
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        raise ContextError() from None


def _update_fingerprint(digest, values: tuple[object, ...]) -> None:
    # Canonical encoding with a byte-length prefix prevents ambiguous framing
    # even if a locator/excerpt contains a separator or a newline.
    encoded = _utf8(json.dumps(values, ensure_ascii=False, separators=(",", ":")))
    digest.update(len(encoded).to_bytes(8, "big"))
    digest.update(encoded)


def assemble_context(
    document_id: UUID | str,
    rows: Iterable[Mapping[str, object]],
    *,
    source_sha256: str | None = None,
    expected_chunk_count: int | None = None,
    expected_text_sha256: str | None = None,
    source_format: str | None = None,
    source_page_count: int | None = None,
    source_proof: object = None,
    require_extraction_proof: bool = False,
) -> FullSyllabusContext:
    """Return the LF-joined stored excerpts and their exact character ranges.

    All stored excerpts are preserved verbatim, including whitespace and
    duplicates. Separators belong to no source span. The original binary
    SHA-256, when supplied, binds the source but does not attest to OCR
    completeness. Without the count and extracted-text manifest, a missing
    trailing chunk cannot be distinguished from a legitimate shorter legacy
    document; callers must not present that weaker check as full OCR proof.
    """
    document = _uuid(document_id)
    source_digest = _checked_digest(source_sha256)
    text_digest = _checked_digest(expected_text_sha256)
    if type(require_extraction_proof) is not bool:
        raise ContextError()
    if expected_chunk_count is not None and (
        type(expected_chunk_count) is not int
        or not 1 <= expected_chunk_count <= MAX_CHUNKS
    ):
        raise ContextError()

    fingerprint = sha256()
    _update_fingerprint(fingerprint, (ASSEMBLY_VERSION, str(document), source_digest))
    text_hash = sha256()
    spans: list[SourceSpan] = []
    chunks: list[str] = []
    seen: set[UUID] = set()
    cursor = size = 0

    for index, row in enumerate(rows):
        if index >= MAX_CHUNKS or not isinstance(row, Mapping):
            raise ContextError()
        row_index = row.get("chunk_index")
        if type(row_index) is not int or row_index != index:
            raise ContextError()
        if "document_id" in row and _uuid(row["document_id"]) != document:
            raise ContextError()

        chunk_id = _uuid(row.get("chunk_id", row.get("id")))
        if chunk_id in seen:
            raise ContextError()
        seen.add(chunk_id)
        locator, excerpt = row.get("locator"), row.get("excerpt")
        if (
            not isinstance(locator, str)
            or not 1 <= len(locator) <= MAX_LOCATOR_CHARACTERS
            or not locator.strip()
            or "\x00" in locator
            or not isinstance(excerpt, str)
            or not 1 <= len(excerpt) <= MAX_CHUNK_CHARACTERS
            or not excerpt.strip()
            or "\x00" in excerpt
        ):
            raise ContextError()

        encoded = _utf8(excerpt)
        if index:
            cursor += 1
            size += 1
            text_hash.update(b"\n")
        end = cursor + len(excerpt)
        spans.append(SourceSpan(chunk_id, index, locator, excerpt, cursor, end))
        chunks.append(excerpt)
        cursor = end
        size += len(encoded)
        text_hash.update(encoded)
        _update_fingerprint(fingerprint, (str(chunk_id), index, locator, excerpt))

    if (
        not spans
        or expected_chunk_count is not None and len(spans) != expected_chunk_count
        or text_digest is not None and text_hash.hexdigest() != text_digest
    ):
        raise ContextError()
    # Optional proof never changes the legacy fingerprint or coverage label.
    # Strict consumers must re-check this same typed value before sending.
    proof = None
    if source_proof is not None and expected_chunk_count is not None and text_digest is not None:
        proof = verify_pdf_source(source_proof, source_format=source_format, source_sha256=source_digest,
                                  page_count=source_page_count, locators=tuple(span.locator for span in spans))
    if require_extraction_proof and proof is None:
        raise ContextError()
    return FullSyllabusContext(
        document_id=document,
        full_text="\n".join(chunks),
        spans=tuple(spans),
        fingerprint=fingerprint.hexdigest(),
        utf8_bytes=size,
        coverage=(
            "manifest_verified"
            if expected_chunk_count is not None and text_digest is not None
            else "legacy_contiguous_only"
        ),
        extraction_proof=proof,
    )
