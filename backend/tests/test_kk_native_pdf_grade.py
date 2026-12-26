"""Real embedded-text synthetic PDF → ordinary upload → native Auto, no provider.

The PDF oracle is the authored literal text plus physical row locators, not a
mocked manifest. The normal uploader stores and verifies the actual binary.
"""
from hashlib import sha256
from io import BytesIO
import re
from uuid import uuid4

import pytest
from pypdf import PdfReader, PdfWriter

from backend.app.routes.v2 import auto_turns, files, workspace
from backend.app.services.assistant import auto_broad_cf
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_d4_prereq_grade import FONT, _native_pdf
from backend.tests.test_kk_current_page_grade import FRONT, GRADE, QUESTIONS, TITLE
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401

PDF = "application/pdf"
EN_TITLE = "Synthetic Map Studio"
EN_FRONT = ("Course title: " + EN_TITLE, "Course objective: Learn to compare paper maps.")
EN_GRADE = ("Course grading", "Laboratory work 25%", "Project 35%", "Final exam 40%",
            "Total 100%", "Attendance requirement 70%")
CASES = {
    "kk-current": (TITLE, (FRONT, GRADE), ("en", "ru", "kk"), "partial"),
    "kk-stale": (TITLE, (FRONT + ("Алдыңғы семестрдің силлабусы",), GRADE), ("kk",), "denied"),
    "en-laboratory": (EN_TITLE, (EN_FRONT, EN_GRADE), ("en",), "complete"),
}
LEAD = {
    "partial": {
        "en": "Partial local answer. The remaining parts could not be verified.",
        "ru": "Частичный локальный ответ. Остальное не удалось подтвердить.",
        "kk": "Ішінара жергілікті жауап. Қалғанын растау мүмкін болмады.",
    },
    "complete": {"en": "From the course materials (local search, no external AI)."},
}


@pytest.fixture(scope="module", params=tuple(CASES))
def grade_pdf(request):
    title, pages, locales, outcome = CASES[request.param]
    # Reuse the existing CI Unicode TrueType fixture writer. On platforms
    # without the reviewed font its skip is rejected by the mandatory CI gate.
    writer = PdfWriter()
    for page in pages:
        writer.add_page(PdfReader(BytesIO(_native_pdf(page))).pages[0])
    out = BytesIO(); writer.write(out); raw = out.getvalue()
    chunks = (("page:1", "\n".join(pages[0])), ("page:2", pages[1][0]),
              *((f"page:2,row:{i}", line) for i, line in enumerate(pages[1][1:], 2)))
    return title, locales, outcome, raw, chunks


def test_grade_pdf_exact_binary_ingestion(grade_pdf):
    """The real normal decoder must emit the expected exact rows/glyphs."""
    _, _, _, raw, chunks = grade_pdf
    reader = PdfReader(BytesIO(raw))
    assert len(reader.pages) == 2
    font_hash = sha256(FONT.read_bytes()).hexdigest()
    for page in reader.pages:
        fonts = page["/Resources"]["/Font"]
        assert fonts
        for ref in fonts.values():
            font = ref.get_object()
            desc = font["/DescendantFonts"][0].get_object()["/FontDescriptor"].get_object()
            assert "/ToUnicode" in font
            assert sha256(desc["/FontFile2"].get_object().get_data()).hexdigest() == font_hash
    data = ingest_document(raw, "synthetic-grade.pdf", PDF, partial_ocr=True)
    assert (data.sha256, data.actual_bytes, data.file_format) == (sha256(raw).hexdigest(), len(raw), "pdf")
    assert data.page_count == 2 and data.missing_pages == () and data.source_proof is None
    assert data.chunks == chunks


def _no_external_snapshot(db):
    tables = ("public.ai_usage_ledger", "smartcampus_private.assistant_operations",
              "smartcampus_private.assistant_attempts", "smartcampus_private.assistant_usage_daily",
              "smartcampus_private.assistant_provider_backoff", "smartcampus_private.assistant_message_metadata")
    return [db.execute(f"SELECT to_jsonb(t)::text FROM {table} t ORDER BY 1").fetchall() for table in tables]


def _checked(response, status=200):
    assert response.status_code == status, response.text
    return response.json()["data"]


def _key():
    return {"Idempotency-Key": str(uuid4())}


def test_native_grade_pdf_upload_auto_history_and_no_wire(monkeypatch, stage, grade_pdf):
    """Real upload and native PG/HTTP; only actor resolution is fixture-bound."""
    import psycopg

    dsn, client, owner, other, actor, *_ = stage
    title, locales, expected, raw, chunks = grade_pdf
    # Existing stage mounts the real Auto/history routers. Add the ordinary
    # course, upload and TUS routes; all run under its disposable native RLS.
    client.app.include_router(workspace.pg_router)
    client.app.include_router(files.router)
    client.app.include_router(files.transfer)
    monkeypatch.setenv("SMARTCAMPUS_AI_MODE", "extractive")
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF", "1")
    native_open = auto_turns.open_turn

    def opening(*args, **kwargs):
        receipt, child = native_open(*args, **kwargs)
        assert child is None, "local grade unexpectedly allocated an external child"
        return receipt, child

    def denied(*args, **kwargs):
        pytest.fail("provider resolution or egress must not occur")

    monkeypatch.setattr(auto_turns, "open_turn", opening)
    monkeypatch.setattr(auto_turns, "get_assistant_service", denied)
    monkeypatch.setattr(auto_broad_cf, "ask_auto_cf_only", denied)
    monkeypatch.setattr(auto_broad_cf, "ask_auto_primary_cf", denied)

    with psycopg.connect(dsn) as db:
        baseline = _no_external_snapshot(db)
        assert not any(baseline[:3])  # no inherited ledger/operations/attempts
    course = _checked(client.post("/courses", json={"name": title}, headers=_key()), 201)["id"]
    digest = sha256(raw).hexdigest()
    reservation = _checked(client.post(f"/courses/{course}/uploads", json={
        "name": "synthetic-grade.pdf", "mime": PDF, "bytes": len(raw),
        "syllabus": True, "sha256": digest}, headers=_key()), 201)
    doc, upload = reservation["document_id"], reservation["intent_id"]
    assert reservation["status"] == "reserved"
    # The generated PDF is below the product PATCH limit; actual original
    # bytes pass through ordinary TUS, rather than manually inserting chunks.
    assert len(raw) < files.PATCH_LIMIT
    sent = client.patch(f"/api/v2/uploads/{upload}", content=raw, headers={
        "Tus-Resumable": "1.0.0", "Upload-Offset": "0", "Content-Type": "application/offset+octet-stream"})
    assert sent.status_code == 204 and sent.headers["upload-offset"] == str(len(raw))
    final_key = _key()
    final_path = f"/documents/{doc}/finalize"
    assert _checked(client.post(final_path, json={"version": 1}, headers=final_key))["status"] == "processing"
    assert _checked(client.post(final_path, json={"version": 1}, headers=final_key))["status"] == "ready"
    listing = _checked(client.get(f"/courses/{course}/documents"))["items"]
    assert [(item["id"], item["status"], item["is_syllabus"]) for item in listing] == [(doc, "ready", True)]

    with psycopg.connect(dsn) as db:
        assert db.execute("""SELECT ingestion_status,source_sha256,source_format,source_bytes,page_count,is_syllabus
            FROM public.documents WHERE owner_key=%s AND course_id=%s AND id=%s AND deleted_at IS NULL""",
            (owner, course, doc)).fetchone() == ("ready", digest, "pdf", len(raw), 2, True)
        stored = db.execute("""SELECT id::text,chunk_index,locator,excerpt FROM public.document_chunks
            WHERE owner_key=%s AND document_id=%s AND deleted_at IS NULL ORDER BY chunk_index""",
            (owner, doc)).fetchall()
        assert [r[1] for r in stored] == list(range(len(chunks)))
        assert tuple((r[2], r[3]) for r in stored) == chunks
        assert db.execute("""SELECT chunk_count,text_sha256,source_proof FROM smartcampus_private.document_text_manifests
            WHERE owner_key=%s AND document_id=%s""", (owner, doc)).fetchone() == (
            len(chunks), sha256("\n".join(text for _, text in chunks).encode()).hexdigest(), None)
        assert db.execute("SELECT status,error_code FROM public.upload_intents WHERE owner_key=%s AND id=%s",
                          (owner, upload)).fetchone() == ("ready", None)
        assert db.execute("SELECT count(*) FROM smartcampus_private.upload_parts WHERE intent_id=%s", (upload,)).fetchone() == (0,)
    thread = _checked(client.post(f"/courses/{course}/threads", headers=_key()), 201)["id"]
    endpoint, history_path = f"/threads/{thread}/turns", f"/threads/{thread}/messages"
    expected_ids = []
    for locale in locales:
        body = dict(question=QUESTIONS[locale], locale=locale, document_id=doc,
                    local_only=True, include_recent_context=False)
        idem = _key()
        receipt = _checked(client.post(endpoint, json=body, headers=idem))
        assert receipt["document_id"] == doc and receipt["locale"] == locale
        for replay in (client.get(endpoint, headers=idem), client.get(endpoint + "/" + receipt["turn_id"]),
                       client.post(endpoint, json=body, headers=idem)):
            assert _checked(replay) == receipt
            assert "no-store" in replay.headers.get("cache-control", "")
        history = _checked(client.get(history_path))["items"]
        with psycopg.connect(dsn) as db:
            assert db.execute("""SELECT child_fingerprint,source_fingerprint FROM smartcampus_private.auto_chat_turns
                WHERE owner_key=%s AND thread_id=%s AND id=%s""", (owner, thread, receipt["turn_id"])).fetchone() == (None, None)
            if expected == "denied":
                assert (receipt["state"], receipt["route"], receipt["budget"], receipt["error_code"]) == (
                    "needs_input", "none", "none", "auto_no_evidence")
                assert receipt["question"] == body["question"] and receipt["user_message_id"] is None
                assert receipt["assistant_message_id"] is None and not history
                assert db.execute("SELECT count(*) FROM public.messages WHERE owner_key=%s AND thread_id=%s",
                                  (owner, thread)).fetchone() == (0,)
                continue
            assert (receipt["state"], receipt["route"], receipt["budget"], receipt["question"]) == (
                "completed", "local", "local_zero", None)
            expected_ids.extend([receipt["user_message_id"], receipt["assistant_message_id"]])
            assert [item["id"] for item in history] == expected_ids
            assert (history[-2]["role"], history[-2]["text"]) == ("user", body["question"])
            answer = history[-1]
            assert (answer["role"], answer["kind"], answer["locale"]) == ("assistant", "grounded", locale)
            assert answer["text"].startswith(LEAD[expected][locale])
            assert not any(k in answer for k in ("provider", "model", "outcome"))
            assert "70%" not in answer["text"]
            component_lines = [line for line in answer["text"].splitlines() if re.search(r"\[\d+\]$", line)]
            assert re.findall(r"\d+%", "\n".join(component_lines)) == ["25%", "35%", "40%"]
            expected_cites = [(row[0], row[2], row[3]) for row in stored[2:5]]
            assert [(c["chunk_id"], c["page_or_section"], c["quote"]) for c in answer["citations"]] == expected_cites
            assert all(c["document_id"] == doc for c in answer["citations"])
            rows = db.execute("""SELECT ordinal,document_id::text,chunk_id::text,quote_start,quote_end,quote_hash
                FROM public.message_citations WHERE owner_key=%s AND message_id=%s ORDER BY ordinal""",
                (owner, answer["id"])).fetchall()
            assert rows == [(n, doc, chunk, 0, len(quote), sha256((loc + "\0" + quote).encode()).hexdigest())
                            for n, (chunk, loc, quote) in enumerate(expected_cites, 1)]
            for cite in answer["citations"]:
                opened = _checked(client.get(f"/documents/{doc}/source", params={"chunk_id": cite["chunk_id"]}))
                assert opened == cite
    with psycopg.connect(dsn) as db:
        assert _no_external_snapshot(db) == baseline
    # Real owned-source and thread routes may never reopen another account's
    # citation/history. The existing stage has an independent verified actor.
    actor[0] = other
    try:
        for path in (f"/courses/{course}/documents", f"/documents/{doc}/source", endpoint, history_path):
            assert client.get(path).status_code == 404
    finally:
        actor[0] = owner
