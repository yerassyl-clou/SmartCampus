"""Offline proof producer/writer contract. Existing extraction is unchanged."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.app.data.document_source_proof_pg import complete_ingested_document
from backend.app.services.document_ingestion import IngestionError, _pdf_source_proof, ingest_document

from test_full_syllabus_ingestion_fixtures import (
    COURSE_A, DOCX, PDF, mixed_pdf, mixed_word_table, native_pdf, scan_pdf,
)


def test_opt_in_native_pdf_proof_binds_original_byte_digest_and_all_pages():
    data = native_pdf()
    prior = ingest_document(data, "native.pdf", PDF)
    proven = ingest_document(data, "native.pdf", PDF, include_source_proof=True)
    assert prior.source_proof is None
    assert proven.source_proof == {
        "version": 1, "format": "pdf", "source_sha256": sha256(data).hexdigest(),
        "pages": ["native_text"] * 3,
    }
    assert replace(proven, source_proof=None) == prior


@pytest.mark.parametrize("build,name,mime", [
    (mixed_pdf, "mixed.pdf", PDF), (scan_pdf, "scan.pdf", PDF),
    (lambda: native_pdf((COURSE_A[0], (), COURSE_A[2])), "blank.pdf", PDF),
    (mixed_word_table, "word.docx", DOCX),
])
def test_no_proof_for_scan_mixed_blank_or_partial_document_extraction(build, name, mime):
    data = build()
    prior = ingest_document(data, name, mime)
    candidate = ingest_document(data, name, mime, include_source_proof=True)
    assert candidate.page_count == prior.page_count and candidate.chunks == prior.chunks
    assert candidate.source_proof is None


@pytest.mark.parametrize("locators", [
    ("page:1", "page:3"),
    ("page:1", "page:3", "page:2"),
    ("page:1", "page:2", "page:2"),
    ("page:01", "page:2", "page:3"),
    ("page:1", "page:2", "page:4"),
    ("page:1", "page:2", "paragraph:3"),
    ("page:1", "page:2,row:7", "page:2,row:3", "page:3"),
    ("page:1", "page:2,row:1000000", "page:3"),
])
def test_partial_wrongly_ordered_noncanonical_and_other_document_locators_return_no_proof(locators):
    assert _pdf_source_proof(3, [(p, "Synthetic line") for p in locators],
                             ["native_text"] * 3, "a" * 64) is None


def test_worker_proof_never_accepts_confidence_labels_it_does_not_generate():
    assert _pdf_source_proof(2, [("page:1", "one"), ("page:2", "two")],
                             ["native_text", "ocr_verified"], "a" * 64) is None


def test_unbound_writer_does_not_mount_proof_implicitly():
    fixture = ingest_document(native_pdf(), "native.pdf", PDF, include_source_proof=True)
    db = Mock()
    complete_ingested_document(db, upload="fixture-id", lease="fixture-lease", result=fixture)
    db.execute.assert_called_once()
    assert "complete_document_upload(" in db.execute.call_args.args[0]
    assert "source_proof" not in db.execute.call_args.args[0]


@pytest.mark.parametrize("available", [True, False])
def test_explicit_writer_binds_legacy_or_proof_rpc_to_same_worker_result(available):
    fixture = ingest_document(native_pdf(), "native.pdf", PDF, include_source_proof=True)
    db = Mock()
    db.execute.return_value = SimpleNamespace(fetchone=lambda: {"ready": available})
    complete_ingested_document(db, upload="fixture-id", lease="fixture-lease", result=fixture,
                               allow_source_proof=True)
    assert db.execute.call_count == 2
    call = db.execute.call_args.args
    assert ("complete_document_upload_with_source_proof(" in call[0]) == available
    assert call[1][:6] == ("fixture-id", "fixture-lease", fixture.actual_bytes, fixture.sha256, "pdf", 3)


def test_a_proof_write_rejection_never_retries_the_weaker_rpc():
    fixture = ingest_document(native_pdf(), "native.pdf", PDF, include_source_proof=True)
    db = Mock()
    db.execute.side_effect = [SimpleNamespace(fetchone=lambda: {"ready": True}), ValueError("invalid_source_proof")]
    with pytest.raises(ValueError, match="invalid_source_proof"):
        complete_ingested_document(db, upload="fixture-id", lease="fixture-lease", result=fixture,
                                   allow_source_proof=True)
    assert db.execute.call_count == 2
