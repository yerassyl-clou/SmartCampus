"""Owner-scoped grade worksheets. Neither chat nor analytics observes grades."""
import json
from uuid import UUID

from fastapi import HTTPException

from . import workspace_pg as pg
from ..services.assistant.context import MAX_CHUNKS, ContextError, assemble_context
from ..services.course_grade_scheme import suggest_grade_scheme


def locked_source(db, actor, course, document, *, missing_is_error=True):
    """Verify one currently selected full-text document without calling an AI route."""
    row = db.execute("""
        SELECT d.ingestion_status,d.is_syllabus,d.source_sha256,d.source_format
        FROM public.documents d
        JOIN public.courses c ON (d.owner_key,d.course_id)=(c.owner_key,c.id)
        WHERE d.owner_key=%s AND d.course_id=%s AND d.id=%s
          AND d.deleted_at IS NULL AND c.deleted_at IS NULL
        FOR SHARE OF d
    """, (actor, course, document)).fetchone()
    if not row:
        if missing_is_error:
            raise HTTPException(404, "resource_missing")
        return None
    if (row["ingestion_status"] != "ready" or not row["is_syllabus"]
            or not row["source_sha256"] or row["source_format"] not in ("pdf", "docx")):
        return None
    manifest = db.execute("""
        SELECT chunk_count,text_sha256
        FROM smartcampus_private.document_text_manifests
        WHERE owner_key=%s AND document_id=%s
    """, (actor, document)).fetchone()
    if not manifest:
        return None
    records = db.execute("""
        SELECT id AS chunk_id,document_id,chunk_index,locator,excerpt
        FROM public.document_chunks
        WHERE owner_key=%s AND document_id=%s AND deleted_at IS NULL
        ORDER BY chunk_index LIMIT %s FOR SHARE
    """, (actor, document, MAX_CHUNKS + 1)).fetchall()
    try:
        context = assemble_context(document, records,
                                   source_sha256=row["source_sha256"],
                                   expected_chunk_count=manifest["chunk_count"],
                                   expected_text_sha256=manifest["text_sha256"])
    except ContextError:
        return None
    if context.coverage != "manifest_verified":
        return None
    # Context fingerprint includes source and exact assembled chunk identity.
    return context


def _scope(db, actor, course):
    return pg.owned_course(db, actor, course)


def _saved(db, actor, course):
    return db.execute("""
        SELECT revision,draft FROM smartcampus_private.course_grade_drafts
        WHERE owner_key=%s AND course_id=%s
    """, (actor, course)).fetchone()


def source_status(db, actor, course, draft):
    source = draft.get("schemaSource") if isinstance(draft, dict) else None
    if not source:
        return "none"
    try:
        context = locked_source(db, actor, course, UUID(source["documentId"]), missing_is_error=False)
        return "current" if context and context.fingerprint == source["revision"] else "stale"
    except (TypeError, ValueError, KeyError):
        return "stale"


def result(db, actor, course, row):
    draft = row["draft"] if row else None
    return {"revision": row["revision"] if row else 0, "draft": draft,
            "sourceStatus": source_status(db, actor, course, draft)}


def get(db, actor, course):
    _scope(db, actor, course)
    return result(db, actor, course, _saved(db, actor, course))


def put(db, actor, course, body):
    # All writers lock the same owned course before reading the current draft.
    # A stale save can never resurrect a soft-deleted course.
    _scope(db, actor, course)
    old = _saved(db, actor, course)
    revision = old["revision"] if old else 0
    prior = old["draft"] if old else None
    draft = body.draft.model_dump(mode="json") if body.draft else None
    if draft is not None and len(json.dumps(draft, ensure_ascii=False).encode("utf-8")) > 60000:
        raise HTTPException(422, "invalid_request")
    if body.expectedRevision != revision:
        # Lost response to an identical immediately preceding PUT is safe.
        if body.expectedRevision + 1 == revision and prior == draft:
            return result(db, actor, course, old)
        raise HTTPException(409, "operation_conflict")
    if draft == prior:
        return result(db, actor, course, old)
    if revision >= 2**53 - 2:
        raise HTTPException(409, "operation_conflict")
    source = draft.get("schemaSource") if draft else None
    prior_source = prior.get("schemaSource") if prior else None
    # A previously stored (now stale) source can be retained when manually
    # editing scores. New references must be current, owned, and verified.
    if source and source != prior_source and source_status(db, actor, course, draft) != "current":
        raise HTTPException(409, "grade_source_changed")
    changed = db.execute("""
        INSERT INTO smartcampus_private.course_grade_drafts(owner_key,course_id,revision,draft)
        VALUES (%s,%s,%s,%s::jsonb)
        ON CONFLICT (owner_key,course_id) DO UPDATE
        SET revision=excluded.revision,draft=excluded.draft,updated_at=clock_timestamp()
        RETURNING revision,draft
    """, (actor, course, revision + 1,
          json.dumps(draft, ensure_ascii=False) if draft is not None else None)).fetchone()
    return result(db, actor, course, changed)


def suggestions(db, actor, course, document):
    _scope(db, actor, course)
    context = locked_source(db, actor, course, document)
    if context is None:
        return {"status": "manual", "reason": "text_incomplete", "schemaSource": None,
                "groups": [], "finalGroupId": None, "sources": []}
    rows = [{"chunk_id": str(span.chunk_id), "document_id": str(context.document_id),
             "page_or_section": span.locator, "quote": span.excerpt} for span in context.spans]
    proposed = suggest_grade_scheme(rows)
    proposed["schemaSource"] = ({"documentId": str(document), "revision": context.fingerprint}
                                if proposed["status"] == "suggested" else None)
    return proposed
