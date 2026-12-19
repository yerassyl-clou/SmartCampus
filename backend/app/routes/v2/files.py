"""Private document API. Local TUS resources live outside the web root."""
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, StrictBool
from starlette.concurrency import run_in_threadpool
from ...data import workspace_pg as pg
from ...data.activity import record
from ...data.repository import RepositoryError
from ...data.upload_repository import PRIVATE_DOCUMENTS_BUCKET, validate_upload_request
from ...services.document_ingestion import IngestionError, ingest_document
from .workspace import Key, Payload, require_actor, response

router = APIRouter()
transfer = APIRouter(prefix="/api/v2")
TUS = {"Tus-Resumable": "1.0.0", "Cache-Control": "private, no-store", "Vary": "Authorization"}


class Reservation(Payload):
    name: str = Field(min_length=1, max_length=200)
    mime: str
    bytes: int = Field(strict=True, ge=1, le=10_000_000)
    syllabus: StrictBool = False


class Version(Payload):
    version: Literal[1]


def private_file(actor, bucket, key):
    # An ephemeral deployment filesystem must never be a Storage fallback.
    root = os.getenv("SMARTCAMPUS_PRIVATE_ROOT")
    if not root or os.getenv("VERCEL") or not Path(root).is_absolute():
        raise HTTPException(503, "storage_unavailable")
    if (bucket != PRIVATE_DOCUMENTS_BUCKET or not key.startswith(str(actor) + "/") or
            not re.fullmatch(r"(?:[a-f0-9-]{36}/){3}[a-f0-9-]{36}\.(pdf|docx)", key)):
        raise HTTPException(404, "resource_missing")
    base = Path(root)
    path = base / key
    if (not base.is_dir() or base.stat().st_mode & 0o077 or path.resolve() != path
            or base.stat().st_uid != os.getuid()):
        raise HTTPException(503, "storage_unavailable")
    return path


def intent(db, actor, ident, column="id"):
    assert column in ("id", "document_id")
    row = db.execute(f"""
        SELECT i.*,d.is_syllabus,d.title FROM public.upload_intents i
        JOIN public.documents d ON d.owner_key=i.owner_key AND d.id=i.document_id
        JOIN public.courses c ON c.owner_key=d.owner_key AND c.id=d.course_id
        WHERE i.owner_key=%s AND i.{column}=%s AND d.deleted_at IS NULL AND c.deleted_at IS NULL
        ORDER BY i.created_at DESC LIMIT 1 FOR UPDATE OF i
    """, (actor, ident)).fetchone()
    if not row:
        raise HTTPException(404, "resource_missing")
    return row, private_file(actor, row["bucket_id"], row["object_key"])


@router.get("/courses/{ident}/documents")
def documents(ident: UUID, request: Request, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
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
        def save():
            if pg.owned_course(db, actor, ident)["document_count"] >= 5:
                raise HTTPException(429, "document_limit")
            doc = db.execute("SELECT public.create_owned_document(%s,%s) AS id",
                             (ident, body.name)).fetchone()["id"]
            db.execute("UPDATE public.documents SET is_syllabus=%s WHERE id=%s AND owner_key=%s",
                       (body.syllabus, doc, actor))
            row = db.execute("SELECT * FROM public.create_document_upload_intent(%s,%s,%s,%s,%s,%s)",
                             (ident, doc, key, body.name, mime, body.bytes)).fetchone()
            private_file(actor, row["bucket_id"], row["object_key"])
            return dict(document_id=str(doc), intent_id=str(row["intent_id"]), version=1, status="reserved")
        return response(request, pg.mutate(db, request, actor, key, body.model_dump(), save))


def tus(actor, ident, patch, expected):
    with pg.transaction(actor) as db:
        row, path = intent(db, actor, ident)
        length = row["reserved_bytes"]
        if not db.execute("SELECT public.can_write_document_upload(%s,%s) AS ok",
                          (row["bucket_id"], row["object_key"])).fetchone()["ok"]:
            raise HTTPException(410, "upload_expired", TUS)
        offset = path.stat().st_size if path.exists() else 0
        if patch is not None:
            if expected != str(offset):
                raise HTTPException(409, "offset_mismatch", {**TUS, "Upload-Offset": str(offset)})
            if offset + len(patch) > length:
                raise HTTPException(413, "upload_size_limit_exceeded", TUS)
            path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            with path.open("ab") as output:
                output.write(patch)
                output.flush()
                os.fsync(output.fileno())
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
            if len(data) + len(chunk) > 6 * 1024 * 1024:
                raise HTTPException(413, "chunk_too_large", TUS)
            data.extend(chunk)
    return await run_in_threadpool(tus, actor, ident, data, request.headers.get("upload-offset"))


@router.post("/documents/{ident}/finalize")
def finalize(ident: UUID, body: Version, request: Request, key: Key, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        row, path = intent(db, actor, ident, "document_id")

        def save():
            if row["status"] in ("ready", "failed"):
                return {"id": str(ident), "status": row["status"]}
            if not path.is_file() or path.stat().st_size != row["reserved_bytes"]:
                raise HTTPException(409, "upload_incomplete")
            lease = uuid4()
            db.execute("SELECT public.claim_document_upload(%s,%s,%s,120)", (row["id"], actor, lease))
            try:
                result = ingest_document(path.read_bytes(), row["original_filename"], row["media_type"])
            except IngestionError as error:
                db.execute("SELECT public.fail_document_upload(%s,%s,%s)", (row["id"], lease, error.code))
                return {"id": str(ident), "status": "failed", "error_code": error.code}
            chunks = [{"locator": loc, "excerpt": text} for loc, text in result.chunks]
            db.execute("SELECT public.complete_document_upload(%s,%s,%s,%s,%s,%s,%s::jsonb)",
                       (row["id"], lease, result.actual_bytes, result.sha256, result.file_format,
                        result.page_count, json.dumps(chunks)))
            record(db, actor, ident, "document_ready", row["is_syllabus"])
            return {"id": str(ident), "status": "ready"}
        return response(request, pg.mutate(db, request, actor, key, body.model_dump(), save))


@router.get("/documents/{ident}/download")
def download(ident: UUID, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        row, path = intent(db, actor, ident, "document_id")
        if row["status"] != "ready" or not db.execute(
                "SELECT public.can_read_document_upload(%s,%s) AS ok",
                (row["bucket_id"], row["object_key"])).fetchone()["ok"]:
            raise HTTPException(404, "resource_missing")
        if not path.is_file() or path.stat().st_size != row["actual_bytes"]:
            raise HTTPException(503, "storage_unavailable")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise HTTPException(503, "storage_unavailable")
        return Response(data, media_type=row["media_type"], headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["title"], safe=""),
            "X-Content-Type-Options": "nosniff", "Vary": "Authorization", "Cache-Control": "private, no-store"})


@router.delete("/documents/{ident}")
def delete(ident: UUID, request: Request, key: Key, actor=Depends(require_actor)):
    return response(request, pg.cleanup(request, actor, key, "document", ident))
