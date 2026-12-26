"""Verify the SQL-stored PDF parser evidence, not physical OCR accuracy.

Only the trusted ingestion worker can classify or certify a page. Ordered
stored chunks are independently digested by assemble_context.
"""
from collections.abc import Sequence
from dataclasses import dataclass, field
import re

PROOF_VERSION = 1
PDF_NATIVE_TEXT = "native_text"
PDF_OCR_VERIFIED = "ocr_verified"
PDF_BLANK_CERTIFIED = "blank_certified"
_PDF_STATES = frozenset((PDF_NATIVE_TEXT, PDF_OCR_VERIFIED, PDF_BLANK_CERTIFIED))
_FIELDS = frozenset(("version", "format", "source_sha256", "pages"))
_SHA = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_PAGE = re.compile(r"page:([1-9][0-9]{0,2})(?:,row:([1-9][0-9]{0,5}))?\Z", re.ASCII)


@dataclass(frozen=True, slots=True)
class VerifiedPdfSource:
    source_sha256: str = field(repr=False)
    pages: tuple[str, ...] = field(repr=False)
    version: int = PROOF_VERSION


def verify_pdf_source(raw: object, *, source_format: str | None, source_sha256: str | None,
                      page_count: int | None, locators: Sequence[str]) -> VerifiedPdfSource | None:
    """Require a supported exact proof, including every text-bearing page."""
    if (source_format != "pdf" or type(page_count) is not int or not 1 <= page_count <= 500
            or type(source_sha256) is not str or not _SHA.fullmatch(source_sha256)
            or type(raw) is not dict or set(raw) != _FIELDS or raw["format"] != "pdf"
            or type(raw["source_sha256"]) is not str or raw["source_sha256"] != source_sha256
            or type(raw["version"]) is not int or raw["version"] != PROOF_VERSION):
        return None
    pages = raw["pages"]
    if (type(pages) is not list or len(pages) != page_count
            or any(type(state) is not str or state not in _PDF_STATES for state in pages)
            or not isinstance(locators, Sequence) or isinstance(locators, (str, bytes))
            or not 1 <= len(locators) <= 500):
        return None

    seen = set()
    previous_page = previous_row = 0
    for locator in locators:
        item = _PAGE.fullmatch(locator) if type(locator) is str and 1 <= len(locator) <= 200 else None
        if not item:
            return None
        page = int(item[1])
        row = int(item[2]) if item[2] else None
        if not previous_page <= page <= page_count or pages[page - 1] == PDF_BLANK_CERTIFIED:
            return None
        if page != previous_page:
            previous_page, previous_row = page, 0
        if row is not None:
            if row < previous_row:
                return None
            previous_row = row
        seen.add(page)
    if seen != {i for i, state in enumerate(pages, 1) if state != PDF_BLANK_CERTIFIED}:
        return None
    return VerifiedPdfSource(source_sha256, tuple(pages))
