"""Text-only ingestion. Only unlogged PostgreSQL parts hold in-flight bytes."""
import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, StrictBool
from starlette.concurrency import run_in_threadpool
from ...data import workspace_pg as pg
from ...data.activity import record
from ...data.repository import RepositoryError
from ...data.upload_repository import validate_upload_request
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


class Version(Payload):
    version: Literal[1]


def intent(db, actor, ident, column="id"):
    assert column in ("id", "document_id")
    db.execute("SELECT smartcampus_private.purge_expired_upload_parts()")
    row = db.execute(f"""
        SELECT i.*,d.is_syllabus,i.expires_at <= clock_timestamp() AS expired FROM public.upload_intents i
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


@router.get("/courses/{ident}/documents")
def documents(ident: UUID, request: Request, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        db.execute("SELECT smartcampus_private.purge_expired_upload_parts()")
        pg.owned_course(db, actor, ident)
        items = db.execute("""
            SELECT id, title, 1 AS version,
              CASE WHEN ingestion_status='pending' THEN 'reserved' ELSE ingestion_status END AS status
            FROM public.documents WHERE owner_key=%s AND course_id=%s AND deleted_at IS NULL
            ORDER BY created_at,id""", (actor, ident)).fetchall()
        return response(request, {"items": items, "next_cursor": None})


@router.post("/courses/{ident}/uploads", status_code=201)
def reserve(ident: UUID, body: Reservation, request: Request, key: Key, actor=Depends(require_actor)):
    try:
        mime = validate_upload_request(body.name, body.mime, body.bytes)
    except RepositoryError as error:
        raise HTTPException(422, str(error)) from None
    with pg.transaction(actor) as db:
        db.execute("SELECT smartcampus_private.purge_expired_upload_parts()")

        def save():
            if pg.owned_course(db, actor, ident)["document_count"] >= 5:
                raise HTTPException(429, "document_limit")
            doc = db.execute("SELECT public.create_owned_document(%s,%s) AS id",
                             (ident, body.name)).fetchone()["id"]
            db.execute("UPDATE public.documents SET is_syllabus=%s WHERE id=%s AND owner_key=%s",
                       (body.syllabus, doc, actor))
            row = db.execute("SELECT * FROM public.create_document_upload_intent(%s,%s,%s,%s,%s,%s)",
                             (ident, doc, key, body.name, mime, body.bytes)).fetchone()
            db.execute("INSERT INTO smartcampus_private.text_uploads(intent_id) VALUES (%s)", (row["intent_id"],))
            return dict(document_id=str(doc), intent_id=str(row["intent_id"]), version=1, status="reserved")
        return response(request, pg.mutate(db, request, actor, key, body.model_dump(), save))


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


@router.post("/documents/{ident}/finalize")
def finalize(ident: UUID, body: Version, request: Request, key: Key, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        row = intent(db, actor, ident, "document_id")
        if row["status"] not in ("ready", "failed") and (row["expired"] or row["status"] == "expired"):
            return expired()

        def save():
            if row["status"] in ("ready", "failed"):
                return {"id": str(ident), "status": row["status"]}
            if received(db, row["id"]) != row["reserved_bytes"]:
                raise HTTPException(409, "upload_incomplete")
            lease = uuid4()
            db.execute("SELECT public.claim_document_upload(%s,%s,%s,120)", (row["id"], actor, lease))
            # Sequential index scan in bounded batches, including for tiny PATCHes.
            data = bytearray()
            with db.cursor(name="upload_parts") as parts:
                parts.execute("""
                    SELECT payload FROM smartcampus_private.upload_parts WHERE intent_id=%s
                    ORDER BY start_byte
                """, (row["id"],))
                for part in parts:
                    data.extend(part["payload"])
            try:
                if len(data) != row["reserved_bytes"]:
                    raise IngestionError("upload_size_reservation_mismatch")
                result = ingest_document(bytes(data), row["original_filename"], row["media_type"])
            except Exception as error:
                # A parser failure must commit the failed state and purge bytes.
                code = error.code if isinstance(error, IngestionError) else "document_processing_failed"
                db.execute("SELECT public.fail_document_upload(%s,%s,%s)", (row["id"], lease, code))
                return {"id": str(ident), "status": "failed", "error_code": code}
            chunks = [{"locator": loc, "excerpt": text} for loc, text in result.chunks]
            db.execute("SELECT public.complete_document_upload(%s,%s,%s,%s,%s,%s,%s::jsonb)",
                       (row["id"], lease, result.actual_bytes, result.sha256, result.file_format,
                        result.page_count, json.dumps(chunks)))
            record(db, actor, ident, "document_ready", row["is_syllabus"])
            return {"id": str(ident), "status": "ready"}
        return response(request, pg.mutate(db, request, actor, key, body.model_dump(), save))


@transfer.delete("/uploads/{ident}")
def abort(ident: UUID, request: Request, key: Key, actor=Depends(require_actor)):
    pg.cleanup(request, actor, key, "upload", ident)
    return Response(status_code=204, headers=TUS)


@router.delete("/documents/{ident}")
def delete(ident: UUID, request: Request, key: Key, actor=Depends(require_actor)):
    return response(request, pg.cleanup(request, actor, key, "document", ident))
