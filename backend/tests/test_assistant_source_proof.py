"""Offline source-coverage fixtures: no student content, DB or provider."""
from hashlib import sha256
from uuid import UUID

import pytest

from backend.app.services.assistant.context import ContextError, assemble_context


DOC = UUID(int=10)
ORIGINAL = sha256(b"synthetic original").hexdigest()
PAGES = ("native_text", "blank_certified", "ocr_verified")
LABELS = ("page:1", "page:3")


def record(pages=PAGES, **changes):
    return {
        "version": 1, "format": "pdf", "source_sha256": ORIGINAL,
        "pages": list(pages), **changes,
    }


def run(locators=LABELS, *, raw=None, require=True, source_format="pdf", page_count=3,
        with_text_manifest=True):
    rows = [
        dict(document_id=DOC, chunk_id=UUID(int=i + 20), chunk_index=i, locator=loc,
             excerpt=f"Synthetic course phrase number {i + 1}.")
        for i, loc in enumerate(locators)
    ]
    digest = sha256("\n".join(row["excerpt"] for row in rows).encode()).hexdigest()
    stored = (dict(expected_chunk_count=len(rows), expected_text_sha256=digest)
              if with_text_manifest else {})
    return assemble_context(DOC, rows, source_sha256=ORIGINAL, **stored,
                            source_format=source_format, source_page_count=page_count,
                            source_proof=raw, require_extraction_proof=require)


def test_certified_blank_and_legacy_fingerprint():
    labels = ["page:1", "page:1", "page:3,row:1", "page:3,row:2"]
    checked = run(labels, raw=record())
    permissive = run(labels, require=False)
    assert checked.extraction_proof.pages == PAGES
    assert checked.coverage == permissive.coverage == "manifest_verified"
    assert checked.fingerprint == permissive.fingerprint
    assert checked.full_text == permissive.full_text


@pytest.mark.parametrize("labels,raw", [
    (LABELS, None),
    (LABELS, record(("native_text", "ocr_empty", "ocr_verified"))),
    (LABELS, record(("native_text", "ocr_unverified", "ocr_verified"))),
    (LABELS, record(("native_text", "mixed", "ocr_verified"))),
    (("page:1", "page:2", "page:3"), record()),
    (LABELS, record(("native_text", "ocr_verified", "ocr_verified"))),
    (("page:1", "page:3", "page:2"), record(("native_text", "ocr_verified", "ocr_verified"))),
    (("page:1", "page:3,row:2", "page:3,row:1"), record()),
    (("page:1", "page:4"), record()),
    (LABELS, record(version=True)),
    (LABELS, record(format="docx")),
    (LABELS, record(source_sha256="a"*64)),
    (LABELS, record(extra="not allowed")),
])
def test_non_proven_or_changed_source_does_not_pass(labels, raw):
    assert run(labels, raw=raw, require=False).extraction_proof is None
    with pytest.raises(ContextError, match="text_incomplete"):
        run(labels, raw=raw)


def test_live_format_page_count_and_existing_text_manifest_are_independent_requirements():
    for kwargs in (dict(source_format="docx"), dict(page_count=2),
                   dict(page_count=True), dict(with_text_manifest=False)):
        assert run(raw=record(), require=False, **kwargs).extraction_proof is None
        with pytest.raises(ContextError, match="text_incomplete"):
            run(raw=record(), **kwargs)
