import hashlib
import json
from uuid import UUID

import pytest

from app.services.assistant.context import ContextError, assemble_context

DOC = UUID(int=9001)
OTHER_DOC = UUID(int=9002)
CHUNKS = (
    ("page 2", "  Бағалау жүйесі\nLabs | 20 %  "),
    ("page 10", "Project | 40%\nLine spacing\tkept 📘"),
    ("page 10", "Repeated quote."),
    ("page 11", "Repeated quote."),
    ("page 12", "Final | 40% | 18 мая 2027"),
)
EXPECTED = (
    "  Бағалау жүйесі\nLabs | 20 %  \nProject | 40%\nLine spacing\tkept 📘\n"
    "Repeated quote.\nRepeated quote.\nFinal | 40% | 18 мая 2027"
)


def rows(chunks=CHUNKS):
    return [
        dict(
            document_id=DOC,
            chunk_id=UUID(int=i + 1),
            chunk_index=i,
            locator=locator,
            excerpt=text,
        )
        for i, (locator, text) in enumerate(chunks)
    ]


def test_text_and_codepoint_spans_preserve_order_whitespace_and_duplicates():
    snapshot = assemble_context(DOC, iter(rows()))
    assert snapshot.full_text == EXPECTED
    assert snapshot.utf8_bytes == len(EXPECTED.encode())
    assert snapshot.coverage == "legacy_contiguous_only"
    assert [span.locator for span in snapshot.spans][:2] == ["page 2", "page 10"]
    for i, span in enumerate(snapshot.spans):
        assert snapshot.full_text[span.start:span.end] == CHUNKS[i][1]
        if i:
            assert snapshot.full_text[snapshot.spans[i - 1].end: span.start] == "\n"
    assert snapshot.spans[-1].end == len(EXPECTED)
    assert "Бағалау" not in repr(snapshot)
    assert "Бағалау" not in repr(snapshot.spans[0])
    assert snapshot.fingerprint not in repr(snapshot)


def test_extract_manifest_rejects_missing_tail_and_in_place_edits():
    digest = hashlib.sha256(EXPECTED.encode()).hexdigest()
    assert assemble_context(
        str(DOC),
        rows(),
        expected_chunk_count=5,
        expected_text_sha256=digest,
    ).coverage == "manifest_verified"
    with pytest.raises(ContextError, match="^text_incomplete$"):
        assemble_context(DOC, rows()[:-1], expected_chunk_count=5)
    with pytest.raises(ContextError, match="^text_incomplete$"):
        assemble_context(
            DOC, rows(CHUNKS[:-1] + (("page 12", "Final | 45%"),)),
            expected_chunk_count=5, expected_text_sha256=digest,
        )


def test_version_fingerprint_covers_final_line_document_identity_and_locators():
    source = "1" * 64
    snap = assemble_context(DOC, rows(), source_sha256=source)
    assert snap == assemble_context(str(DOC), rows(), source_sha256=source)
    assert snap.fingerprint != assemble_context(DOC, rows(), source_sha256="2" * 64).fingerprint
    assert snap.fingerprint != assemble_context(
        DOC, rows(CHUNKS[:-1] + (("page 12", "Final | 41% | 18 мая 2027"),)),
        source_sha256=source,
    ).fingerprint
    same_text_different_pages = rows(CHUNKS[:-1] + (("page 13", CHUNKS[-1][1]),))
    assert snap.fingerprint != assemble_context(DOC, same_text_different_pages, source_sha256=source).fingerprint
    assert snap.fingerprint != assemble_context(
        OTHER_DOC, [dict(row, document_id=OTHER_DOC) for row in rows()], source_sha256=source,
    ).fingerprint


@pytest.mark.parametrize("alter", [
    lambda r: [],
    lambda r: r[1:],
    lambda r: r[:1] + r[2:],
    lambda r: r[:1] + r[:1] + r[1:],
    lambda r: list(reversed(r)),
    lambda r: r[:2] + [dict(r[2], chunk_id=r[1]["chunk_id"])] + r[3:],
    lambda r: [dict(r[0], document_id=OTHER_DOC)] + r[1:],
    lambda r: [dict(r[0], chunk_index=False)] + r[1:],
    lambda r: [dict(r[0], locator="")] + r[1:],
    lambda r: [dict(r[0], excerpt="   ")] + r[1:],
    lambda r: [dict(r[0], excerpt="a" * 1201)] + r[1:],
    lambda r: [dict(r[0], excerpt="example\ud800")] + r[1:],
])
def test_invalid_stored_records_never_allow_partial_payload(alter):
    with pytest.raises(ContextError, match="^text_incomplete$"):
        assemble_context(DOC, iter(alter(rows())))


def test_oversize_row_count_fails_without_consuming_unbounded_iterator():
    def unbounded():
        for index in range(501):
            yield {"chunk_id": UUID(int=index + 1), "chunk_index": index,
                   "locator": "page 1", "excerpt": "Proof"}
        pytest.fail("context consumed more than the maximum plus one record")

    with pytest.raises(ContextError, match="^text_incomplete$"):
        assemble_context(DOC, unbounded())


@pytest.mark.parametrize("chunk_count", [50, 100, 130])
def test_large_complete_payload_round_trips_with_its_independent_reference(chunk_count):
    middle = [
        ("page 2", f"Кесте {idx:03d}: weekly instructions include review and lecture notes.\n" +
         ("Оқу мақсаты | разбор | credit 2; " * 12))
        for idx in range(chunk_count - 2)
    ]
    corpus = [("page 1", "IT Project Management | Risk Management")] + middle + [
        ("page 18", "LAST FACT | Final | 40% | 18 May 2027")
    ]
    expected = "\n".join(excerpt for _, excerpt in corpus)
    context = assemble_context(DOC, iter(rows(corpus)))

    # Pure JSON round-trip only: no inference or external calls.
    encoded = json.dumps({"syllabus_text": context.full_text}, ensure_ascii=False)
    assert json.loads(encoded) == {"syllabus_text": expected}
    assert context.full_text.endswith("LAST FACT | Final | 40% | 18 May 2027")
