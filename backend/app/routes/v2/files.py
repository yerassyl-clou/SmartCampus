"""Text-only ingestion. Only unlogged PostgreSQL parts hold in-flight bytes."""
from hashlib import sha256
import json
import math
import os
import re
import time
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, StrictBool
from starlette.concurrency import run_in_threadpool
from ...data import workspace_pg as pg
from ...data.activity import record
from ...data.document_source_proof_pg import SourceProofUnavailable, complete_ingested_document
from ...data.repository import RepositoryError
from ...data.upload_repository import validate_upload_request
from ...services.assistant.preview_source_proof_runtime import PreviewSourceProofRuntime
from ...services.document_ingestion import IngestionError, ingest_document
from .workspace import Key, Payload, require_actor, response

router = APIRouter()
transfer = APIRouter(prefix="/api/v2")
PATCH_LIMIT = 3 * 1024 * 1024
TUS = {"Tus-Resumable": "1.0.0", "Cache-Control": "private, no-store", "Vary": "Authorization"}


class Reservation(Payload):
    name: str = Field(min_length=1, max_length=200)
    mime: str
    bytes: int = Field(strict=True, ge=1, le=10_000_000)
    syllabus: StrictBool = False
    sha256: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")


class Version(Payload):
    version: Literal[1]


def intent(db, actor, ident, column="id"):
    assert column in ("id", "document_id")
    db.execute("SELECT smartcampus_private.api_sweep()")
    row = db.execute(f"""
        SELECT i.*,d.is_syllabus,t.expected_sha256,i.expires_at <= clock_timestamp() AS expired FROM public.upload_intents i
        JOIN smartcampus_private.text_uploads t ON t.intent_id=i.id
        JOIN public.documents d ON d.owner_key=i.owner_key AND d.id=i.document_id
        JOIN public.courses c ON c.owner_key=d.owner_key AND c.id=d.course_id
        WHERE i.owner_key=%s AND i.{column}=%s AND d.deleted_at IS NULL AND c.deleted_at IS NULL
        ORDER BY i.created_at DESC LIMIT 1 FOR UPDATE OF i
    """, (actor, ident)).fetchone()
    if not row:
        raise HTTPException(404, "resource_missing")
    if not db.execute("SELECT public.current_user_has_active_consent() AS ok").fetchone()["ok"]:
        raise HTTPException(403, "consent_required")
    return row


def expired():
    # Return normally so the expiry sweep commits.
    return JSONResponse({"error": {"code": "upload_expired"}}, status_code=410, headers=TUS)


def received(db, ident):
    row = db.execute("""
        SELECT start_byte + octet_length(payload) AS size
        FROM smartcampus_private.upload_parts WHERE intent_id=%s
        ORDER BY start_byte DESC LIMIT 1
    """, (ident,)).fetchone()
    return row["size"] if row else 0


def partial_ocr_readable(db):
    row = db.execute("""
        SELECT coalesce(pg_catalog.has_table_privilege(
            pg_catalog.to_regclass('smartcampus_private.partial_pdf_ocr'), 'SELECT'), false) AS ready
    """).fetchone()
    return bool(row and row["ready"] is True)


def partial_chat_readable(db):
    # A partial viewer may predate the manifest reader grant. Preserve the
    # older read-only listing/viewer; never imply new search is available.
    row = db.execute("""
        SELECT coalesce(pg_catalog.has_table_privilege(
            pg_catalog.to_regclass('smartcampus_private.document_text_manifests'), 'SELECT'), false) AS proof_ready
    """).fetchone()
    return bool(row and row["proof_ready"] is True)


# Identical proof conditions for the new list capability and read endpoint.
# All aliases refer to the selected owned native rows. Existing partial-source
# viewer stays read-only and unchanged when this stronger proof is absent.
_PARTIAL_CHAT_PROOF = """
    t.intent_id IS NOT NULL AND i.media_type='application/pdf'
    AND (i.sha256 IS NULL OR i.sha256=p.source_sha256)
    AND (t.expected_sha256 IS NULL OR t.expected_sha256=p.source_sha256)
    AND d.ingestion_status='failed' AND d.deleted_at IS NULL AND c.deleted_at IS NULL
    AND d.source_bytes IS NULL AND d.source_sha256 IS NULL AND d.source_format IS NULL AND d.page_count IS NULL
    AND i.error_code='document_ocr_partial'
    AND (i.status='failed' OR (i.status='expired' AND i.object_absent_at IS NOT NULL))
    AND NOT EXISTS (SELECT 1 FROM smartcampus_private.document_text_manifests m
                    WHERE (m.owner_key,m.document_id)=(p.owner_key,p.document_id))
    AND NOT EXISTS (SELECT 1 FROM public.document_chunks x
                    WHERE (x.owner_key,x.document_id)=(p.owner_key,p.document_id) AND x.deleted_at IS NULL)
"""


@router.get("/courses/{ident}/documents")
def documents(ident: UUID, request: Request, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        db.execute("SELECT smartcampus_private.api_sweep()")
        pg.owned_course(db, actor, ident)
        items = db.execute("""
            SELECT id, title, is_syllabus, 1 AS version,
              CASE WHEN ingestion_status='pending' THEN 'reserved' ELSE ingestion_status END AS status
            FROM public.documents WHERE owner_key=%s AND course_id=%s AND deleted_at IS NULL
            ORDER BY created_at,id""", (actor, ident)).fetchall()
        failed = [row["id"] for row in items if row["status"] == "failed"]
        if failed and partial_ocr_readable(db):
            from ...services.partial_pdf_search import receipt_version
            coverage = {}
            if not partial_chat_readable(db):
                # Exact original reader contract if this deployment lacks the
                # separate full-source proof reader; no search receipt.
                coverage={r["document_id"]:{"page_count":r["page_count"],"missing_pages":r["missing_pages"]}
                          for r in db.execute("""
                    SELECT document_id,page_count,missing_pages FROM smartcampus_private.partial_pdf_ocr
                    WHERE owner_key=%s AND document_id=ANY(%s::uuid[])
                """,(actor,failed)).fetchall()}
                items=[dict(row,partial_ocr=coverage[row["id"]]) if row["id"] in coverage else row for row in items]
                return response(request,{"items":items,"next_cursor":None})
            for r in db.execute(f"""
                SELECT p.document_id,p.intent_id,p.source_sha256,p.page_count,p.missing_pages,
                       CASE WHEN {_PARTIAL_CHAT_PROOF}
                            THEN encode(sha256(convert_to(p.chunks::text,'UTF8')),'hex') END AS chunks_sha
                FROM smartcampus_private.partial_pdf_ocr p
                JOIN public.documents d ON (d.owner_key,d.id)=(p.owner_key,p.document_id)
                JOIN public.courses c ON (c.owner_key,c.id)=(d.owner_key,d.course_id)
                JOIN public.upload_intents i ON (i.id,i.owner_key,i.document_id,i.course_id)=(p.intent_id,d.owner_key,d.id,d.course_id)
                LEFT JOIN smartcampus_private.text_uploads t ON t.intent_id=i.id
                WHERE p.owner_key=%s AND d.course_id=%s AND p.document_id=ANY(%s::uuid[])
            """, (actor, ident, failed)).fetchall():
                proof={"page_count": r["page_count"], "missing_pages": r["missing_pages"]}
                try:
                    proof["receipt"]=receipt_version(r["document_id"],r["intent_id"],r["source_sha256"],
                                                     r["page_count"],r["missing_pages"],r["chunks_sha"])
                except ValueError:
                    pass  # Legacy read-only viewer; never enable new search.
                coverage[r["document_id"]]=proof
            items = [dict(row, partial_ocr=coverage[row["id"]]) if row["id"] in coverage else row for row in items]
        return response(request, {"items": items, "next_cursor": None})


@router.get("/documents/{ident}/partial-source")
def partial_source(ident: UUID, request: Request, offset: int = Query(0, ge=0, le=499), actor=Depends(require_actor)):
    """Literal, owner-only OCR excerpts. Not a full source/citation endpoint."""
    with pg.transaction(actor, consent=True) as db:
        if not partial_ocr_readable(db):
            raise HTTPException(404, "resource_missing")
        row = db.execute("""
            SELECT p.page_count, p.missing_pages, jsonb_array_length(p.chunks) AS chunk_count,
              jsonb_path_query_array(p.chunks, 'lax $[$start to $end]',
                  jsonb_build_object('start', %s::integer, 'end', %s::integer)) AS items
            FROM smartcampus_private.partial_pdf_ocr p
            JOIN public.documents d ON (d.owner_key,d.id)=(p.owner_key,p.document_id)
            JOIN public.courses c ON (c.owner_key,c.id)=(d.owner_key,d.course_id)
            WHERE p.owner_key=%s AND p.document_id=%s AND d.ingestion_status='failed'
              AND d.deleted_at IS NULL AND c.deleted_at IS NULL
        """, (offset, offset+11, actor, ident)).fetchone()
        if not row or offset >= row["chunk_count"]:
            raise HTTPException(404, "resource_missing")
        return response(request, {"id": str(ident), "items": row["items"], "page_count": row["page_count"],
            "missing_pages": row["missing_pages"],
            "next_offset": offset+12 if offset+12 < row["chunk_count"] else None})


# Separate read-only partial OCR lane. It must never create a thread, writer
# receipt, ordinary source chunk, provider operation, or AI budget event.
class PartialSearchQuestion(Payload):
    receipt: str = Field(pattern=r"^[a-f0-9]{64}$",strict=True)
    question: str = Field(strict=True,min_length=1,max_length=180)
    locale: Literal["en","ru","kk"]


class PartialCitationRequest(PartialSearchQuestion):
    chunk_index: int = Field(strict=True,ge=0,le=499)
    quote_start: int = Field(strict=True,ge=0,le=1199)
    quote_end: int = Field(strict=True,ge=1,le=1200)
    quote_sha256: str = Field(pattern=r"^[a-f0-9]{64}$",strict=True)


def _load_partial_chat_source(db,actor,course,document,receipt):
    from ...services.partial_pdf_search import checked_partial_source
    if not partial_ocr_readable(db) or not partial_chat_readable(db):
        raise HTTPException(404,"resource_missing")
    db.execute("SET LOCAL statement_timeout='2500ms'")
    row=db.execute(f"""
        SELECT p.intent_id,p.source_sha256,p.page_count,p.missing_pages,p.chunks,c.title AS course_title,
               encode(sha256(convert_to(p.chunks::text,'UTF8')),'hex') AS chunks_sha
        FROM smartcampus_private.partial_pdf_ocr p
        JOIN public.documents d ON (d.owner_key,d.id)=(p.owner_key,p.document_id)
        JOIN public.courses c ON (c.owner_key,c.id)=(d.owner_key,d.course_id)
        JOIN public.upload_intents i ON (i.id,i.owner_key,i.document_id,i.course_id)=(p.intent_id,d.owner_key,d.id,d.course_id)
        JOIN smartcampus_private.text_uploads t ON t.intent_id=i.id
        WHERE p.owner_key=%s AND d.course_id=%s AND p.document_id=%s AND {_PARTIAL_CHAT_PROOF}
        FOR SHARE OF d,c,i
    """,(actor,course,document)).fetchone()
    if not row:
        raise HTTPException(404,"resource_missing")
    try:
        source=checked_partial_source(document,row)
    except (ValueError,KeyError,TypeError,UnicodeError):
        raise HTTPException(409,"text_incomplete") from None
    if source.receipt!=receipt:
        raise HTTPException(409,"partial_source_changed")
    return source,row["course_title"]


@router.post("/courses/{course}/documents/{document}/partial-search")
def partial_search(course: UUID,document: UUID,body: PartialSearchQuestion,request: Request,actor=Depends(require_actor)):
    from ...services.partial_pdf_search import search
    from .pg_chat import search_slot
    with pg.transaction(actor,consent=True) as db:
        source,title=_load_partial_chat_source(db,actor,course,document,body.receipt)
        # Prove source/owner first: a foreign/arbitrary UUID may not occupy
        # the shared local-only concurrency stripes. This is not an AI quota.
        db.execute("SET LOCAL lock_timeout='1500ms'")
        if not search_slot(db,document,local=True):
            raise HTTPException(429,"chat_rate_limit")
        data=search(source,body.question,body.locale,title)
    return JSONResponse(response(request,data),headers={"Cache-Control":"private, no-store","Vary":"Authorization"})


@router.post("/courses/{course}/documents/{document}/partial-citation")
def partial_citation(course: UUID,document: UUID,body: PartialCitationRequest,request: Request,actor=Depends(require_actor)):
    from ...services.partial_pdf_search import open_citation
    from .pg_chat import search_slot
    with pg.transaction(actor,consent=True) as db:
        source,title=_load_partial_chat_source(db,actor,course,document,body.receipt)
        db.execute("SET LOCAL lock_timeout='1500ms'")
        if not search_slot(db,document,local=True):
            raise HTTPException(429,"chat_rate_limit")
        try:
            data=open_citation(source,body.chunk_index,body.quote_start,body.quote_end,body.quote_sha256,
                               question=body.question,locale=body.locale,course_title=title)
        except ValueError:
            raise HTTPException(409,"partial_citation_unavailable") from None
    return JSONResponse(response(request,data),headers={"Cache-Control":"private, no-store","Vary":"Authorization"})


class SyllabusDeclaration(Payload):
    syllabus: StrictBool


@router.patch("/documents/{ident}/syllabus")
def declare_syllabus(ident: UUID, body: SyllabusDeclaration, request: Request, key: Key,
                     actor=Depends(require_actor)):
    """Explicit owner reclassification only; never re-ingest or authorize AI."""
    from ...data.assistant_pg import _assemble_locked_source
    from ...services.assistant.context import ContextError, MAX_CHUNKS

    if body.syllabus is not True:
        raise HTTPException(422, "invalid_syllabus_declaration")
    with pg.transaction(actor) as db:
        # Existing role/session/current-consent and owner RLS remain in force.
        # The locked profile is acquired before the same per-owner Auto and
        # shared assistant dispatch advisory locks as the existing writers.
        db.execute("SELECT pg_advisory_xact_lock(pg_catalog.hashtextextended(%s, 616874))",
                   (f"smartcampus-auto-turn-v1/{actor}",))
        db.execute("SELECT pg_advisory_xact_lock(11706031,1)")
        # Read and lock current Ready data before any idempotent replay.
        document = db.execute("""
            SELECT d.id,d.ingestion_status,d.is_syllabus,d.source_sha256,d.source_format
            FROM public.documents d JOIN public.courses c
              ON (c.owner_key,c.id)=(d.owner_key,d.course_id)
            WHERE d.owner_key=%s AND d.id=%s AND d.deleted_at IS NULL AND c.deleted_at IS NULL
            FOR UPDATE OF d FOR SHARE OF c
        """, (actor, ident)).fetchone()
        if not document:
            raise HTTPException(404, "resource_missing")
        if (document["ingestion_status"] != "ready" or not document["source_sha256"]
                or document["source_format"] not in ("pdf", "docx")):
            raise HTTPException(409, "text_incomplete")
        records = db.execute("""
            SELECT id AS chunk_id,document_id,chunk_index,locator,excerpt
            FROM public.document_chunks WHERE owner_key=%s AND document_id=%s
              AND deleted_at IS NULL ORDER BY chunk_index LIMIT %s FOR SHARE
        """, (actor,ident,MAX_CHUNKS+1)).fetchall()
        try:
            source=_assemble_locked_source(db,actor,ident,records,document["source_sha256"])
            if source.coverage!="manifest_verified":
                raise ContextError()
        except ContextError:
            # Do not promote legacy or broken extraction by asserting a new
            # manifest. Existing original/receipt/history remain untouched.
            raise HTTPException(409,"text_incomplete") from None

        def save():
            if document["is_syllabus"] is not True:
                busy=db.execute("""
                    SELECT EXISTS(SELECT 1 FROM smartcampus_private.auto_chat_turns
                        WHERE owner_key=%s AND document_id=%s AND state='generating')
                    OR EXISTS(SELECT 1 FROM smartcampus_private.assistant_operations
                        WHERE owner_key=%s AND document_id=%s AND state IN ('pending','sending')) AS busy
                """,(actor,ident,actor,ident)).fetchone()
                if not busy or busy["busy"] is not False:
                    raise HTTPException(409,"operation_conflict")
                changed=db.execute("""
                    UPDATE public.documents SET is_syllabus=true
                    WHERE owner_key=%s AND id=%s AND deleted_at IS NULL
                      AND ingestion_status='ready' AND is_syllabus IS NOT TRUE
                """,(actor,ident)).rowcount
                if changed!=1:
                    raise HTTPException(409,"operation_conflict")
            # Classification is not a new upload or Ready/activity event.
            # No external consent, source proof, quotas or history are changed.
            return {"id":str(ident),"version":1,"status":"ready","is_syllabus":True}
        return response(request,pg.mutate(db,request,actor,key,body.model_dump(),save))


@router.post("/courses/{ident}/uploads", status_code=201)
def reserve(ident: UUID, body: Reservation, request: Request, key: Key, actor=Depends(require_actor)):
    try:
        mime = validate_upload_request(body.name, body.mime, body.bytes)
    except RepositoryError as error:
        raise HTTPException(422, str(error)) from None
    with pg.transaction(actor) as db:
        db.execute("SELECT smartcampus_private.api_sweep()")

        def save():
            course = pg.owned_course(db, actor, ident)
            if body.sha256:
                # The profile lock serializes admission. Never use a digest
                # outside its owner and course, even for a duplicate check.
                prior = db.execute("""
                    SELECT i.document_id::text,i.id::text AS intent_id,1 AS version,d.is_syllabus,
                           CASE WHEN i.status='uploading' THEN 'reserved' ELSE i.status END AS status
                    FROM public.upload_intents i
                    JOIN smartcampus_private.text_uploads t ON t.intent_id=i.id
                    JOIN public.documents d ON d.id=i.document_id AND d.owner_key=i.owner_key
                    WHERE i.owner_key=%s AND i.course_id=%s AND d.deleted_at IS NULL
                      AND i.media_type=%s AND i.reserved_bytes=%s AND i.original_filename=%s
                      AND coalesce(i.sha256,t.expected_sha256)=%s
                      AND (i.status IN ('ready','processing','failed') OR
                           (i.status IN ('reserved','uploading') AND i.expires_at>clock_timestamp()))
                    ORDER BY i.created_at DESC LIMIT 1
                """, (actor, ident, mime, body.bytes, body.name, body.sha256)).fetchone()
                if prior:
                    if prior.pop("is_syllabus") != body.syllabus:
                        raise HTTPException(409, "duplicate_document")
                    return prior
            if course["document_count"] >= 5:
                raise HTTPException(429, "document_limit")
            doc = db.execute("SELECT public.create_owned_document(%s,%s) AS id",
                             (ident, body.name)).fetchone()["id"]
            db.execute("UPDATE public.documents SET is_syllabus=%s WHERE id=%s AND owner_key=%s",
                       (body.syllabus, doc, actor))
            row = db.execute("SELECT * FROM public.create_document_upload_intent(%s,%s,%s,%s,%s,%s)",
                             (ident, doc, key, body.name, mime, body.bytes)).fetchone()
            db.execute("INSERT INTO smartcampus_private.text_uploads(intent_id,expected_sha256) VALUES (%s,%s)",
                       (row["intent_id"], body.sha256))
            return dict(document_id=str(doc), intent_id=str(row["intent_id"]), version=1, status="reserved")
        return response(request, pg.mutate(db, request, actor, key, body.model_dump(exclude_none=True), save))


def tus(actor, ident, patch, expected):
    with pg.transaction(actor) as db:
        row = intent(db, actor, ident)
        length = row["reserved_bytes"]
        if row["expired"] or row["status"] not in ("reserved", "uploading"):
            return expired()
        offset = received(db, ident)
        if patch is not None:
            if expected != str(offset):
                raise HTTPException(409, "offset_mismatch", {**TUS, "Upload-Offset": str(offset)})
            if len(patch) > PATCH_LIMIT or offset + len(patch) > length:
                raise HTTPException(413, "upload_size_limit_exceeded", TUS)
            if patch:
                db.execute("""
                    INSERT INTO smartcampus_private.upload_parts(intent_id,start_byte,payload)
                    VALUES (%s,%s,%s)
                """, (ident, offset, patch))
            offset += len(patch)
        if offset == length:
            record(db, actor, ident, "document_uploaded", row["is_syllabus"])
        return Response(status_code=204 if patch is not None else 200, headers={
            **TUS, "Upload-Offset": str(offset), "Upload-Length": str(length)})


@transfer.api_route("/uploads/{ident}", methods=["PATCH", "HEAD"])
async def upload(ident: UUID, request: Request, actor=Depends(require_actor)):
    if request.headers.get("tus-resumable") != "1.0.0":
        raise HTTPException(412, "tus_version", TUS)
    data = None
    if request.method == "PATCH":
        if request.headers.get("content-type") != "application/offset+octet-stream":
            raise HTTPException(415, "invalid_media", TUS)
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > PATCH_LIMIT:
                raise HTTPException(413, "chunk_too_large", TUS)
            data.extend(chunk)
    return await run_in_threadpool(tus, actor, ident, data, request.headers.get("upload-offset"))


def cpu_sample():
    # Process-wide usage deliberately overcounts overlapping work. Include
    # the isolated PDF subprocess after subprocess.run has waited for it.
    try:
        import resource
        child = resource.getrusage(resource.RUSAGE_CHILDREN)
        return time.process_time(), child.ru_utime + child.ru_stime, time.monotonic()
    except (ImportError, AttributeError, OSError, ValueError):
        return None


def processing_ms(start, pdf):
    end = cpu_sample()
    if start is None or end is None:
        return None  # Keep the full hold on missing telemetry.
    parent, children, elapsed = (b-a for a, b in zip(start, end))
    if min(parent, children, elapsed) < 0:
        return None
    # Some serverless runtimes do not expose child CPU. Wall time then
    # covers the single-threaded PDF decoder, including its OCR pass.
    if pdf and children == 0:
        children = elapsed
    return math.ceil(1000 * (parent + children))


def _phase2_proof_intent(runtime):
    # A configured phase2 intent must not silently downgrade the exact
    # fixture if its binder failed (missing keyring, target or conflicting
    # adapter). Default, other Preview branches and production stay legacy.
    wants_phase2 = (os.getenv("SMARTCAMPUS_PHASE2_PREVIEW_NATIVE_PDF_GATE")=="phase2-preview-native-pdf-upload-v1"
        and os.getenv("VERCEL")=="1" and os.getenv("VERCEL_ENV")=="preview" and os.getenv("VERCEL_TARGET_ENV")=="preview"
        and os.getenv("VERCEL_GIT_COMMIT_REF")=="integration/smartcampus-assistant-phase2")
    if not wants_phase2 and (runtime is None or type(runtime) is PreviewSourceProofRuntime):
        return False
    from ...services.assistant.phase2_native_source_proof import Phase2NativeSourceProofRuntime
    return wants_phase2 or type(runtime) is Phase2NativeSourceProofRuntime


def _phase2_exact_fixture(runtime, digest, mime):
    if mime!="application/pdf" or not _phase2_proof_intent(runtime):
        return False
    from ...services.assistant.phase2_native_source_proof import ORIGINAL
    return digest==ORIGINAL


def _phase2_exact_bytes(runtime, data, mime):
    if mime!="application/pdf" or not _phase2_proof_intent(runtime):
        return False
    from ...services.assistant.phase2_native_source_proof import ORIGINAL, SOURCE_BYTES
    return len(data)==SOURCE_BYTES and sha256(data).hexdigest()==ORIGINAL


def _proof_allowed(runtime, *, actor, course, digest, mime, document=None, db=None):
    if _phase2_exact_fixture(runtime,digest,mime):
        from ...services.assistant.phase2_native_source_proof import Phase2NativeSourceProofRuntime
        return type(runtime) is Phase2NativeSourceProofRuntime and runtime.allows(
            actor=actor,course=course,document=document,original_sha256=digest,mime=mime,env=os.environ,db=db)
    return type(runtime) is PreviewSourceProofRuntime and runtime.allows(
        actor=actor,course=course,original_sha256=digest,mime=mime,env=os.environ)


def _production_pdf_source_scope(env):
    """Local extraction evidence only; no provider or release egress authority.

    Match the existing authenticated workspace deployment/tenant covenant.
    The subsequent owner transaction independently pins the real DSN, verifies
    the session and locks the upload; no credential is inspected here.
    """
    branch = env.get("SMARTCAMPUS_PRODUCTION_REF", "")
    live = env.get("SMARTCAMPUS_PRODUCTION_SUPABASE_REF", "")
    preview = env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "")
    deployment = env.get("VERCEL_DEPLOYMENT_ID", "")
    commit = env.get("VERCEL_GIT_COMMIT_SHA", "")
    if (env.get("VERCEL") != "1" or env.get("VERCEL_ENV") != "production"
            or env.get("VERCEL_TARGET_ENV") != "production"
            or env.get("SMARTCAMPUS_RELEASE_MODE") != "workspace"
            or env.get("SMARTCAMPUS_WORKSPACE_SERVICE") != "1"
            or env.get("SMARTCAMPUS_WORKSPACE_AUTH") != "1"
            or env.get("SMARTCAMPUS_PRODUCTION_WORKSPACE") != "1"
            or env.get("SMARTCAMPUS_CAPTURE_FROM_INSTALL") != "1"
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", branch)
            or env.get("VERCEL_GIT_COMMIT_REF") != branch
            or not re.fullmatch(r"dpl_[A-Za-z0-9]{8,64}", deployment)
            or not re.fullmatch(r"[a-f0-9]{40}", commit)
            or not re.fullmatch(r"[a-z0-9]{20}", live)
            or not re.fullmatch(r"[a-z0-9]{20}", preview) or live == preview
            or env.get("SMARTCAMPUS_SUPABASE_URL") != f"https://{live}.supabase.co"):
        return None
    return deployment, commit, branch, live, preview


def process_upload(actor, ident, upload, lease, filename, mime, data, expected, *,
                   proof_runtime=None, proof_course=None, production_proof_scope=None):
    # FastAPI runs this in a worker thread after the response. ContextVars
    # carry the verified actor. No DB connection is held while parsing.
    start = cpu_sample()
    # The scope was captured by finalize, never supplied in the upload DTO.
    # A stale/mixed deployment must not complete a proof in a different
    # tenant. Leave the abandoned lease for the existing sweep.
    production_proof = production_proof_scope is not None
    if production_proof and (mime != "application/pdf" or proof_runtime is not None
            or proof_course is None or production_proof_scope != _production_pdf_source_scope(os.environ)):
        return
    strict_proof = (_phase2_exact_fixture(proof_runtime,expected,mime)
                    or _phase2_exact_bytes(proof_runtime,data,mime))
    proof_eligible = _proof_allowed(proof_runtime,actor=actor,course=proof_course,digest=expected,mime=mime,document=ident)
    try:
        if strict_proof and not proof_eligible:
            raise IngestionError("document_source_proof_unavailable")
        actual_digest = sha256(data).hexdigest() if expected or production_proof else None
        if expected and actual_digest != expected:
            raise IngestionError("upload_hash_mismatch")
        if production_proof:
            result = ingest_document(data, filename, mime, include_source_proof=True,
                                     bounded_source_proof=True, partial_ocr=True)
        elif proof_eligible:
            result = ingest_document(data, filename, mime, include_source_proof=True)
        elif mime == "application/pdf" and proof_runtime is None:
            result = ingest_document(data, filename, mime, partial_ocr=True)
        else:
            result = ingest_document(data, filename, mime)
        if production_proof and (result.file_format != "pdf" or result.actual_bytes != len(data)
                or result.sha256 != actual_digest):
            raise IngestionError("document_processing_failed")
    except IngestionError as error:
        code = error.code
        result = None
    except Exception:
        code = "document_processing_failed"
        result = None
    try:
        if production_proof and production_proof_scope != _production_pdf_source_scope(os.environ):
            return
        with pg.transaction(actor, consent=True) as db:
            current = intent(db, actor, ident, "document_id")
            if (current["id"] != upload or current["status"] != "processing"
                    or current["lease_token"] != lease):
                return
            if production_proof and (production_proof_scope != _production_pdf_source_scope(os.environ)
                    or current["course_id"] != proof_course or current["media_type"] != mime
                    or current["reserved_bytes"] != len(data) or current["expected_sha256"] != expected):
                return
            db.execute("SELECT smartcampus_private.settle_processing_cpu(%s,%s,%s)",
                       (upload, lease, processing_ms(start, mime == "application/pdf")))
            if result is None:
                db.execute("SELECT smartcampus_private.fail_document_upload(%s,%s,%s)",
                           (upload, lease, code))
                return
            if result.missing_pages:
                # Exact proof fixtures must still fail closed. An older
                # database without the isolated writer also stays failed.
                if not strict_proof and result.file_format == "pdf" and result.source_proof is None:
                    support = db.execute("""
                        SELECT coalesce(pg_catalog.has_function_privilege(pg_catalog.to_regprocedure(
                          'smartcampus_private.finish_partial_pdf_ocr(uuid,uuid,bigint,text,integer,integer[],jsonb)'),
                          'EXECUTE'), false) AS ready
                    """).fetchone()
                    if support and support["ready"] is True:
                        db.execute("""
                            SELECT smartcampus_private.finish_partial_pdf_ocr(%s,%s,%s,%s,%s,%s::integer[],%s::jsonb)
                        """, (upload, lease, result.actual_bytes, result.sha256, result.page_count,
                              list(result.missing_pages), json.dumps([{"locator": loc, "excerpt": text}
                                                                    for loc, text in result.chunks])))
                        return
                db.execute("SELECT smartcampus_private.fail_document_upload(%s,%s,%s)",
                           (upload, lease, "document_source_proof_unavailable" if strict_proof else "document_ocr_uncertain"))
                return
            if strict_proof:
                # Keep the remaining signed and native 5-second floor larger
                # than bounded lookup, support check and current proof write.
                db.execute("SET LOCAL statement_timeout='1500ms'")
            rechecked = (proof_eligible and proof_course==current["course_id"] and expected==result.sha256
                and _proof_allowed(proof_runtime,actor=actor,course=current["course_id"],
                                   digest=result.sha256,mime=mime,document=ident,db=db))
            if strict_proof:
                from ...services.assistant.phase2_native_source_proof import TEXT, SOURCE_BYTES
                # The approved fixture must reproduce the locked source exactly
                # even if hosted parser versions differ. Refuse, never backfill.
                if (not rechecked or not current["is_syllabus"] or result.page_count!=1 or result.actual_bytes!=SOURCE_BYTES
                    or len(result.chunks)!=1 or result.chunks[0][0]!="page:1"
                    or sha256(result.chunks[0][1].encode("utf-8")).hexdigest()!=TEXT
                    or result.source_proof!={"version":1,"format":"pdf","source_sha256":expected,"pages":["native_text"]}):
                    db.execute("SELECT smartcampus_private.fail_document_upload(%s,%s,%s)",
                               (upload,lease,"document_source_proof_unavailable"))
                    return
                try:
                    complete_ingested_document(db,upload=upload,lease=lease,result=result,
                                               allow_source_proof=True,require_source_proof=True)
                except SourceProofUnavailable:
                    db.execute("SELECT smartcampus_private.fail_document_upload(%s,%s,%s)",
                               (upload,lease,"document_source_proof_unavailable"))
                    return
            elif rechecked or production_proof:
                # Native proof is optional local metadata. OCR, mixed/opaque,
                # blank pages, and an absent typed writer preserve ordinary
                # ingestion. The helper never retries a rejected typed write.
                complete_ingested_document(db, upload=upload, lease=lease, result=result, allow_source_proof=True)
            else:
                chunks = [{"locator": loc, "excerpt": text} for loc, text in result.chunks]
                db.execute("SELECT smartcampus_private.complete_document_upload(%s,%s,%s,%s,%s,%s,%s::jsonb)",
                           (upload, lease, result.actual_bytes, result.sha256, result.file_format,
                            result.page_count, json.dumps(chunks)))
            record(db, actor, ident, "document_ready", current["is_syllabus"])
    except HTTPException:
        # A delete, revoked consent, expired session or lost lease must win.
        # The sweep also closes abandoned leases after a database outage.
        return


@router.post("/documents/{ident}/finalize")
def finalize(ident: UUID, body: Version, request: Request, key: Key,
             background: BackgroundTasks, actor=Depends(require_actor)):
    work = None
    scope = getattr(request, "scope", {})
    app = scope.get("app") if isinstance(scope, dict) else None
    runtime = getattr(getattr(app, "state", None), "preview_source_proof_runtime", None)
    with pg.transaction(actor) as db:
        row = intent(db, actor, ident, "document_id")
        if row["status"] not in ("ready", "failed", "processing") and (
                row["expired"] or row["status"] == "expired"):
            return expired()

        def save():
            nonlocal work
            if row["status"] in ("ready", "failed", "processing"):
                return {"id": str(ident)}
            if received(db, row["id"]) != row["reserved_bytes"]:
                raise HTTPException(409, "upload_incomplete")
            if _phase2_exact_fixture(runtime,row["expected_sha256"],row["media_type"]) and (
                not row["is_syllabus"] or not _proof_allowed(runtime,actor=actor,course=row["course_id"],
                    digest=row["expected_sha256"],mime=row["media_type"],document=ident,db=db)):
                raise HTTPException(409, "document_source_proof_unavailable")
            lease = uuid4()
            db.execute("SELECT smartcampus_private.claim_document_upload(%s,%s,%s,120)",
                       (row["id"], actor, lease))
            data = db.execute("""
                SELECT smartcampus_private.consume_upload_parts(%s,%s) AS payload
                """, (row["id"], lease), binary=True).fetchone()["payload"]
            if not data or len(data) != row["reserved_bytes"]:
                raise HTTPException(409, "upload_size_reservation_mismatch")
            if (_phase2_exact_bytes(runtime,data,row["media_type"])
                and not _phase2_exact_fixture(runtime,row["expected_sha256"],row["media_type"])):
                # The client-supplied reservation digest is optional on the
                # ordinary path. For these exact bytes it must have been
                # declared before upload; abort the lease/consume transaction.
                raise HTTPException(409, "document_source_proof_unavailable")
            work = (actor, ident, row["id"], lease, row["original_filename"], row["media_type"],
                    data, row["expected_sha256"])
            return {"id": str(ident)}

        pg.mutate(db, request, actor, key, body.model_dump(), save)
        # A replay always reads live state, even with a different request key.
        receipt = {"id": str(ident), "status": "processing" if work else row["status"]}
        if receipt["status"] == "failed":
            receipt["error_code"] = row["error_code"]
    if work:
        if (_phase2_exact_fixture(runtime,row["expected_sha256"],row["media_type"])
            or _proof_allowed(runtime,actor=actor,course=row["course_id"],
                              digest=row["expected_sha256"],mime=row["media_type"])):
            background.add_task(process_upload, *work, proof_runtime=runtime, proof_course=row["course_id"])
        else:
            production_scope = (_production_pdf_source_scope(os.environ)
                                if runtime is None and row["media_type"] == "application/pdf" else None)
            if production_scope is not None:
                background.add_task(process_upload, *work, proof_course=row["course_id"],
                                    production_proof_scope=production_scope)
            else:
                background.add_task(process_upload, *work)
    return response(request, receipt)


@transfer.delete("/uploads/{ident}")
def abort(ident: UUID, request: Request, key: Key, actor=Depends(require_actor)):
    pg.cleanup(request, actor, key, "upload", ident)
    return Response(status_code=204, headers=TUS)


@router.delete("/documents/{ident}")
def delete(ident: UUID, request: Request, key: Key, actor=Depends(require_actor)):
    return response(request, pg.cleanup(request, actor, key, "document", ident))
