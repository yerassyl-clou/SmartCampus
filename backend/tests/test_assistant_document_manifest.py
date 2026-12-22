"""Writer-to-reader integration for synthetic files on disposable socket PostgreSQL."""

import asyncio
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import BackgroundTasks
import pytest

from backend.app.data.workspace_pg import transaction
from backend.app.routes.session import verified_claims
from backend.app.routes.v2 import files
from backend.app.services.assistant.context import ContextError, assemble_context
from backend.tests.test_full_syllabus_ingestion_fixtures import (
    COURSE_A,
    DOCX,
    PDF,
    ORDERED_WORD_PARAGRAPHS,
    mixed_pdf,
    mixed_word_table,
)
from backend.tests.test_text_uploads import lab  # noqa: F401


MANIFEST = """
    SELECT chunk_count,text_sha256 FROM smartcampus_private.document_text_manifests
    WHERE owner_key=%s AND document_id=%s
"""
CHUNKS = """
    SELECT id,document_id,chunk_index,locator,excerpt FROM public.document_chunks
    WHERE owner_key=%s AND document_id=%s AND deleted_at IS NULL
    ORDER BY chunk_index
"""


@pytest.mark.parametrize(
    "name,mime,make_file,expected_count,expected_lines",
    [
        ("mixed.pdf", PDF, mixed_pdf, 4,
         (*COURSE_A[0], "Weekly assessment", "Final exam: 64%", *COURSE_A[2])),
        ("assessment.docx", DOCX, mixed_word_table, 6,
         (ORDERED_WORD_PARAGRAPHS[0], "Бағалау және тапсырмалар", "Зертхана | 20%",
          "Project | 40%", *ORDERED_WORD_PARAGRAPHS[1:])),
    ],
)
def test_writer_attests_exact_stored_text_only_after_ready(
    lab, name, mime, make_file, expected_count, expected_lines,
):
    db, actor, course = lab
    # The fixture provisions the workspace role after the migrations.
    db.execute("SELECT smartcampus_private.configure_document_text_manifest_grants()")
    db.execute("SELECT smartcampus_private.configure_document_text_manifest_grants()")
    assert db.execute("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema='smartcampus_private' AND table_name='document_text_manifests'
        ORDER BY ordinal_position
    """).fetchall() == [("owner_key",), ("document_id",), ("chunk_count",), ("text_sha256",), ("source_proof",)]
    for role in ("anon", "authenticated", "service_role", "smartcampus_workspace_api"):
        assert db.execute("""
            SELECT has_table_privilege(%s,'smartcampus_private.document_text_manifests','SELECT'),
                   has_table_privilege(%s,'smartcampus_private.document_text_manifests','INSERT'),
                   has_table_privilege(%s,'smartcampus_private.document_text_manifests','UPDATE'),
                   has_table_privilege(%s,'smartcampus_private.document_text_manifests','DELETE'),
                   has_function_privilege(%s,'smartcampus_private.capture_document_text_manifest()','EXECUTE')
        """, (role,) * 5).fetchone() == (role == "smartcampus_workspace_api", False, False, False, False)

    request = SimpleNamespace(method="POST", url=SimpleNamespace(path="/test"),
                              state=SimpleNamespace(request_id="test"))
    body = make_file()
    reserved = files.reserve(course, files.Reservation(name=name, mime=mime, bytes=len(body), syllabus=True),
                             request, uuid4(), actor)["data"]
    upload, document = UUID(reserved["intent_id"]), UUID(reserved["document_id"])
    files.tus(actor, upload, body, "0")
    queue = BackgroundTasks()
    operation = uuid4()

    def finalize(key):
        return files.finalize(document, files.Version(version=1), request, key, queue, actor)["data"]["status"]

    assert finalize(operation) == "processing"
    assert db.execute(MANIFEST, (actor, document)).fetchone() is None
    asyncio.run(queue())
    assert finalize(operation) == finalize(uuid4()) == "ready"
    assert len(queue.tasks) == 1

    exact = "\n".join(expected_lines)
    digest = sha256(exact.encode("utf-8")).hexdigest()
    assert digest != sha256(body).hexdigest()
    assert db.execute(MANIFEST, (actor, document)).fetchone() == (expected_count, digest)
    assert not db.execute("SELECT 1 FROM smartcampus_private.upload_parts").fetchall()

    def reader():
        with transaction(actor) as conn:
            manifest = conn.execute(MANIFEST, (actor, document)).fetchone()
            rows = conn.execute(CHUNKS, (actor, document)).fetchall()
            return assemble_context(document, rows, expected_chunk_count=manifest["chunk_count"],
                                    expected_text_sha256=manifest["text_sha256"])

    context = reader()
    assert context.coverage == "manifest_verified" and context.full_text == exact

    # A tail omission still looks contiguous to a legacy reader. The stored
    # certificate remains frozen and forces a mismatch instead of re-attesting.
    with db.transaction(force_rollback=True):
        db.execute("DELETE FROM public.document_chunks WHERE document_id=%s AND chunk_index=%s",
                   (document, expected_count - 1))
        assert db.execute(MANIFEST, (actor, document)).fetchone() == (expected_count, digest)
        # Read in the same transaction so the synthetic damage stays private.
        rows = db.execute(CHUNKS, (actor, document)).fetchall()
        keys = ("id", "document_id", "chunk_index", "locator", "excerpt")
        shortened = [dict(zip(keys, row)) for row in rows]
        assert assemble_context(document, shortened).coverage == "legacy_contiguous_only"
        with pytest.raises(ContextError, match="text_incomplete"):
            assemble_context(document, shortened, expected_chunk_count=expected_count, expected_text_sha256=digest)
    assert reader().full_text == exact

    files.delete(document, request, uuid4(), actor)
    assert db.execute(MANIFEST, (actor, document)).fetchone() is None


def test_manifest_legacy_and_private_scopes(lab):
    db, actor, course = lab
    db.execute("SELECT smartcampus_private.configure_document_text_manifest_grants()")
    legacy_doc, own_doc, foreign_doc, foreign_course, other = (uuid4() for _ in range(5))
    db.execute("INSERT INTO auth.users(id,email,email_confirmed_at) VALUES (%s,'b@example.test',now())", (other,))
    db.execute("INSERT INTO public.courses(id,owner_key,title) VALUES (%s,%s,'Neighbor')", (foreign_course, other))
    db.execute("""
        INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status)
        VALUES (%s,%s,%s,'Historical fixture','ready'),(%s,%s,%s,'Own fixture','ready'),
               (%s,%s,%s,'Foreign fixture','ready')
    """, (legacy_doc, actor, course, own_doc, actor, course, foreign_doc, other, foreign_course))
    assert db.execute(MANIFEST, (actor, legacy_doc)).fetchone() is None

    for owner, document in ((actor, own_doc), (other, foreign_doc)):
        db.execute("""
            INSERT INTO smartcampus_private.document_text_manifests VALUES (%s,%s,1,%s)
        """, (owner, document, sha256(b"synthetic").hexdigest()))

    with transaction(actor) as conn:
        visible = conn.execute("SELECT document_id FROM smartcampus_private.document_text_manifests").fetchall()
        assert visible == [{"document_id": own_doc}]
        assert conn.execute(MANIFEST, (other, foreign_doc)).fetchone() is None
        assert conn.execute(MANIFEST, (actor, legacy_doc)).fetchone() is None

    # With consent revoked the still-authenticated actor gets no metadata.
    db.execute("""UPDATE public.auth_profiles SET verified_consent=false,consent_version=null,
        consent_accepted_at=null WHERE owner_key=%s""", (actor,))
    with db.transaction():
        db.execute("SET LOCAL ROLE smartcampus_workspace_api")
        db.execute("SELECT set_config('request.jwt.claims',%s,true)", (json.dumps(verified_claims.get()),))
        assert not db.execute("SELECT document_id FROM smartcampus_private.document_text_manifests").fetchall()
