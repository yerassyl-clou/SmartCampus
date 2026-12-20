"""Owned workspace operations. The SQLite adapter is injected in isolated QA only."""
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date as CalendarDate, datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from typing import Annotated

from ...auth_v2 import require_actor

from ...data import workspace_pg as pg
from ...data.activity import record
from ...data.profile_names import clean_name, owner_name

router = APIRouter()
pg_router = APIRouter()
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
DEFAULT_NOTICE_VERSION = "v2.0.0"


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Course(Payload):
    name: Name


class Consent(Payload):
    notice_version: str
    accepted: StrictBool


class Deadline(Payload):
    title: Name
    date: CalendarDate


class DeadlinePatch(Payload):
    title: Name | None = None
    date: CalendarDate | None = None
    completed: StrictBool | None = None


def active_notice_version() -> str:
    raw = os.getenv("SMARTCAMPUS_NOTICE_VERSION")
    if raw is None:
        return DEFAULT_NOTICE_VERSION
    version = raw.strip()
    if not version:
        raise HTTPException(503, "notice_unavailable")
    return version


class FixtureStore:
    def __init__(self, path: Path):
        self.path = path
        with self.connection() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS consents(
                owner TEXT NOT NULL,
                notice_version TEXT NOT NULL,
                accepted INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(owner, notice_version)
            );
            CREATE TABLE IF NOT EXISTS courses(
                id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS deadlines(id TEXT PRIMARY KEY,course_id TEXT REFERENCES courses(id) ON DELETE CASCADE,
                title TEXT NOT NULL,date TEXT NOT NULL,completed INTEGER NOT NULL DEFAULT 0,origin TEXT NOT NULL DEFAULT 'manual');
            CREATE TABLE IF NOT EXISTS threads(id TEXT PRIMARY KEY,course_id TEXT REFERENCES courses(id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY,owner TEXT NOT NULL,source TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS chunks(chunk_id TEXT PRIMARY KEY,document_id TEXT,course_id TEXT REFERENCES courses(id) ON DELETE CASCADE,page_or_section TEXT,quote TEXT);
            CREATE TABLE IF NOT EXISTS sends(owner TEXT, key TEXT, thread_id TEXT REFERENCES threads(id) ON DELETE CASCADE,
                question TEXT, locale TEXT, started_at INTEGER, result TEXT, failure INTEGER, PRIMARY KEY(owner,key));
            CREATE TABLE IF NOT EXISTS messages(seq INTEGER PRIMARY KEY,thread_id TEXT REFERENCES threads(id) ON DELETE CASCADE,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS requests(owner TEXT, key TEXT, digest TEXT, result TEXT, PRIMARY KEY(owner,key));
            """)
            deadline_cols = {r[1] for r in db.execute("PRAGMA table_info(deadlines)")}
            if "origin" not in deadline_cols:
                db.execute("ALTER TABLE deadlines ADD COLUMN origin TEXT NOT NULL DEFAULT 'manual'")
            consent_cols = [r[1] for r in db.execute("PRAGMA table_info(consents)").fetchall()]
            if "notice_version" not in consent_cols:
                db.execute("ALTER TABLE consents RENAME TO consents_legacy")
                db.execute("""
                    CREATE TABLE consents(
                        owner TEXT NOT NULL,
                        notice_version TEXT NOT NULL,
                        accepted INTEGER NOT NULL DEFAULT 1,
                        updated_at TEXT NOT NULL,
                        PRIMARY KEY(owner, notice_version)
                    )
                """)
                db.execute(
                    "INSERT OR IGNORE INTO consents(owner, notice_version, accepted, updated_at) "
                    "SELECT owner, ?, 1, '' FROM consents_legacy",
                    (DEFAULT_NOTICE_VERSION,),
                )
                db.execute("DROP TABLE consents_legacy")
            course_cols = [r[1] for r in db.execute("PRAGMA table_info(courses)").fetchall()]
            if "created_at" not in course_cols:
                db.execute("ALTER TABLE courses ADD COLUMN created_at TEXT NOT NULL DEFAULT ''")

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()


def store() -> FixtureStore:
    # No serverless disk fallback. The hosted persistence adapter needs the accepted G03 schema.
    raise HTTPException(503, "storage_unavailable")


def response(request, data):
    return {"data": data, "request_id": request.state.request_id}


def session(actor=Depends(require_actor), source=Depends(store)):
    current = active_notice_version()
    with source.connection() as db:
        row = db.execute(
            "SELECT notice_version, accepted FROM consents WHERE owner=? AND notice_version=?",
            (actor, current),
        ).fetchone()
        if row and row["accepted"]:
            accepted_version, consent_state = current, "accepted"
        else:
            prior = db.execute(
                "SELECT notice_version FROM consents WHERE owner=? AND accepted=1 ORDER BY updated_at DESC, rowid DESC LIMIT 1",
                (actor,),
            ).fetchone()
            prior_version = prior["notice_version"] if prior else None
            if row and not row["accepted"]:
                accepted_version, consent_state = prior_version, "declined"
            elif prior_version is not None:
                accepted_version, consent_state = prior_version, "stale"
            else:
                accepted_version, consent_state = None, "missing"
    return {
        "role": "student",
        "verified": True,
        "allowed_mode": "workspace",
        "current_notice_version": current,
        "notice_version": accepted_version,
        "consent_state": consent_state,
        "prefs": {"locale": "en", "theme": "light"},
    }


def consented(actor=Depends(require_actor), state=Depends(session)):
    if state["notice_version"] != state["current_notice_version"]:
        raise HTTPException(403, "consent_required")
    return actor


def mutate(db, request, owner, key, payload, operation):
    digest = hashlib.sha256(json.dumps([request.method, request.url.path, payload],sort_keys=True).encode()).hexdigest()
    db.execute("BEGIN IMMEDIATE")
    old = db.execute("SELECT digest,result FROM requests WHERE owner=? AND key=?", (owner,str(key))).fetchone()
    if old:
        if old["digest"] != digest:
            raise HTTPException(409,"idempotency_conflict")
        return json.loads(old["result"])
    data = operation()
    db.execute("INSERT INTO requests VALUES (?,?,?,?)",(owner,str(key),digest,json.dumps(data)))
    return data


Key = Annotated[UUID,Header(alias="Idempotency-Key")]


@router.get("/session")
def get_session(request: Request, state=Depends(session)):
    return response(request,state)


@router.post("/session/consent")
def give_consent(body: Consent, request: Request, key: Key, actor=Depends(require_actor), source=Depends(store)):
    current = active_notice_version()
    if body.notice_version != current:
        raise HTTPException(422,"consent_invalid")
    with source.connection() as db:
        def save():
            now = datetime.now(timezone.utc).isoformat()
            db.execute(
                "INSERT INTO consents(owner, notice_version, accepted, updated_at) VALUES (?,?,?,?) "
                "ON CONFLICT(owner, notice_version) DO UPDATE SET accepted=excluded.accepted, updated_at=excluded.updated_at",
                (actor, current, int(body.accepted), now),
            )
            return {"accepted": body.accepted}
        return response(request,mutate(db,request,actor,key,body.model_dump(),save))


def _document_count(db, course_id: str) -> int:
    has_chunks = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chunks'"
    ).fetchone()
    if not has_chunks:
        return 0
    return db.execute(
        "SELECT count(DISTINCT document_id) FROM chunks WHERE course_id=?",
        (course_id,),
    ).fetchone()[0]


def owned_course(db, actor, ident):
    row = db.execute("SELECT id,name,created_at FROM courses WHERE owner=? AND id=?",(actor,str(ident))).fetchone()
    if not row:
        raise HTTPException(404,"resource_missing")
    return {
        "id": row["id"],
        "name": row["name"],
        "document_count": _document_count(db, row["id"]),
        "created_at": row["created_at"] or datetime.now(ZoneInfo("Asia/Almaty")).isoformat(),
    }


def page(rows,limit):
    return {"items":rows[:limit],"next_cursor":rows[limit-1]["id"] if len(rows)>limit else None}


@router.get("/courses")
def courses(request: Request, cursor: UUID | None=None, limit: int=Query(20,ge=1,le=50),
            actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        total = db.execute("SELECT count(*) FROM courses WHERE owner=?", (actor,)).fetchone()[0]
        rows = db.execute("SELECT id,name,created_at FROM courses WHERE owner=? AND id>? ORDER BY id LIMIT ?",
                          (actor,str(cursor or ""),limit+1))
        items = [{
            "id": r["id"],
            "name": r["name"],
            "document_count": _document_count(db, r["id"]),
            "created_at": r["created_at"] or datetime.now(ZoneInfo("Asia/Almaty")).isoformat(),
        } for r in rows]
        return response(request, {**page(items, limit), "owned_count": total, "course_limit": 10})


@router.post("/courses",status_code=201)
def create_course(body: Course,request: Request,key: Key,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        def save():
            if db.execute("SELECT count(*) FROM courses WHERE owner=?",(actor,)).fetchone()[0]>=10:
                raise HTTPException(429,"course_limit")
            ident = str(uuid4())
            created_at = datetime.now(ZoneInfo("Asia/Almaty")).isoformat()
            db.execute("INSERT INTO courses(id, owner, name, created_at) VALUES (?,?,?,?)",(ident,actor,body.name,created_at))
            return owned_course(db,actor,ident)
        return response(request,mutate(db,request,actor,key,body.model_dump(),save))


@router.get("/courses/{ident}")
def get_course(ident: UUID, request: Request,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        return response(request,owned_course(db,actor,ident))


@router.patch("/courses/{ident}")
def rename_course(ident: UUID,body: Course,request: Request,key: Key,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        def save():
            owned_course(db,actor,ident)
            db.execute("UPDATE courses SET name=? WHERE id=?",(body.name,str(ident)))
            return owned_course(db,actor,ident)
        return response(request,mutate(db,request,actor,key,body.model_dump(),save))


@router.delete("/courses/{ident}")
def delete_course(ident: UUID,request: Request,key: Key,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        def save():
            owned_course(db,actor,ident)
            db.execute("DELETE FROM courses WHERE id=?",(str(ident),))
            return {"status":"deleted"}
        return response(request,mutate(db,request,actor,key,{},save))


def format_deadline(row):
    data = dict(row)
    data["completed"] = bool(data["completed"])
    today = datetime.now(ZoneInfo("Asia/Almaty")).date().isoformat()
    data["state"] = ("completed" if data["completed"] else "overdue" if data["date"]<today
                     else "due_today" if data["date"]==today else "upcoming")
    data.setdefault("origin","manual")
    return data


@router.get("/deadlines")
def deadlines(request: Request,cursor: UUID | None=None,limit:int=Query(20,ge=1,le=50),
              actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        rows=db.execute("SELECT d.* FROM deadlines d JOIN courses c ON c.id=d.course_id WHERE c.owner=? AND d.id>? ORDER BY d.id LIMIT ?",
                        (actor,str(cursor or ""),limit+1))
        return response(request,page([format_deadline(r) for r in rows],limit))


@router.post("/courses/{ident}/deadlines",status_code=201)
def create_deadline(ident: UUID,body: Deadline,request: Request,key: Key,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        def save():
            owned_course(db,actor,ident)
            row=db.execute("INSERT INTO deadlines(id,course_id,title,date) VALUES (?,?,?,?) RETURNING *",
                           (str(uuid4()),str(ident),body.title,body.date.isoformat())).fetchone()
            return format_deadline(row)
        return response(request,mutate(db,request,actor,key,body.model_dump(mode="json"),save))


def owned_deadline(db,actor,ident):
    row=db.execute("SELECT d.* FROM deadlines d JOIN courses c ON c.id=d.course_id WHERE c.owner=? AND d.id=?",
                   (actor,str(ident))).fetchone()
    if not row:
        raise HTTPException(404,"resource_missing")
    return dict(row)


@router.patch("/deadlines/{ident}")
def edit_deadline(ident: UUID,body: DeadlinePatch,request: Request,key: Key,actor=Depends(consented),source=Depends(store)):
    patch=body.model_dump(mode="json",exclude_unset=True)
    if not patch or None in patch.values():
        raise HTTPException(422,"invalid_patch")
    with source.connection() as db:
        def save():
            data=owned_deadline(db,actor,ident) | patch
            db.execute("UPDATE deadlines SET title=?,date=?,completed=? WHERE id=?",
                       (data["title"],data["date"],data["completed"],str(ident)))
            return format_deadline(data)
        return response(request,mutate(db,request,actor,key,patch,save))


@router.delete("/deadlines/{ident}")
def delete_deadline(ident: UUID,request: Request,key: Key,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        def save():
            owned_deadline(db,actor,ident)
            db.execute("DELETE FROM deadlines WHERE id=?",(str(ident),))
            return {"status":"deleted"}
        return response(request,mutate(db,request,actor,key,{},save))


class ProfileUpdate(Payload):
    # Explicit null resets the override. Missing and empty values are invalid.
    display_name: str | None


@pg_router.patch("/profile")
def update_profile(body: ProfileUpdate, request: Request, key: Key, actor=Depends(require_actor)):
    if request.query_params:
        raise HTTPException(422, "invalid_request")
    value = body.display_name
    if value is not None:
        value = clean_name(value)
        if not value or len(value) > 80:
            raise HTTPException(422, "invalid_name")
    with pg.transaction(actor) as db:
        def save():
            changed = db.execute(
                "UPDATE public.auth_profiles SET name_override=%s WHERE owner_key=%s",
                (value, actor),
            )
            if changed.rowcount != 1:
                raise HTTPException(403, "workspace_denied")
            return {"updated": True}

        pg.mutate(db, request, actor, key, {"display_name": value}, save)
        return response(request, owner_name(db, actor))


@pg_router.post("/session/consent")
def pg_consent(body: Consent, request: Request, key: Key, actor=Depends(require_actor)):
    with pg.transaction(actor, consent=False) as db:
        current = pg.profile(db, actor)["current_version"]
        if body.notice_version != current:
            raise HTTPException(422, "consent_invalid")

        def save():
            db.execute("""
                UPDATE public.auth_profiles SET verified_consent=%s, consent_version=%s,
                    consent_accepted_at=CASE WHEN %s THEN now() END,
                    declined_version=%s, updated_at=now()
                WHERE owner_key=%s
            """, (body.accepted, current if body.accepted else None, body.accepted,
                  None if body.accepted else current, actor))
            if body.accepted and os.getenv("SMARTCAMPUS_METRICS_RELEASE_ID") and db.execute(
                "SELECT 1 FROM auth_profiles WHERE owner_key=%s AND account_class='registered' AND NOT is_admin",
                (actor,)).fetchone():
                db.execute("SELECT smartcampus_private.record_workspace_release_account(%s,%s,%s)",
                           (os.environ["SMARTCAMPUS_METRICS_WORKSPACE_ID"], actor, "Verified workspace consent"))
            return {"accepted": body.accepted}
        return response(request, pg.mutate(db, request, actor, key, body.model_dump(), save))


def course_count(db, actor):
    return db.execute("SELECT count(*) AS total FROM public.courses "
                      "WHERE owner_key=%s AND deleted_at IS NULL", (actor,)).fetchone()["total"]


@pg_router.get("/courses")
def pg_courses(request: Request, cursor: UUID | None = None, limit: int = Query(20, ge=1, le=50),
               actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        rows = db.execute(pg.COURSES + " AND c.id>%s ORDER BY c.id LIMIT %s",
                          (actor, cursor or UUID(int=0), limit + 1)).fetchall()
        return response(request, {**page(rows, limit), "owned_count": course_count(db, actor),
                                  "course_limit": 10})


@pg_router.post("/courses", status_code=201)
def pg_create_course(body: Course, request: Request, key: Key, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        def save():
            if course_count(db, actor) >= 10:
                raise HTTPException(429, "course_limit")
            return db.execute("INSERT INTO public.courses(owner_key,title) VALUES (%s,%s) "
                              "RETURNING id::text AS id", (actor, body.name)).fetchone()
        receipt = pg.mutate(db, request, actor, key, body.model_dump(), save)
        return response(request, pg.owned_course(db, actor, receipt["id"]))


@pg_router.get("/courses/{ident}")
def pg_get_course(ident: UUID, request: Request, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        return response(request, pg.owned_course(db, actor, ident))


@pg_router.patch("/courses/{ident}")
def pg_rename_course(ident: UUID, body: Course, request: Request, key: Key, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        def save():
            pg.owned_course(db, actor, ident)
            db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s AND id=%s",
                       (body.name, actor, ident))
            return {"id": str(ident)}
        pg.mutate(db, request, actor, key, body.model_dump(), save)
        return response(request, pg.owned_course(db, actor, ident))


@pg_router.delete("/courses/{ident}")
def pg_delete_course(ident: UUID, request: Request, key: Key, actor=Depends(require_actor)):
    return response(request, pg.cleanup(request, actor, key, "course", ident))


@pg_router.get("/deadlines")
def pg_deadlines(request: Request, cursor: UUID | None = None, limit: int = Query(20, ge=1, le=50),
                 actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        rows = db.execute(pg.DEADLINES + " AND d.id>%s ORDER BY d.id LIMIT %s",
                          (actor, cursor or UUID(int=0), limit + 1))
        return response(request, page([format_deadline(row) for row in rows], limit))


@pg_router.post("/courses/{ident}/deadlines", status_code=201)
def pg_create_deadline(ident: UUID, body: Deadline, request: Request, key: Key, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        def save():
            pg.owned_course(db, actor, ident)
            saved = db.execute("""
                INSERT INTO public.deadlines(owner_key,course_id,title,due_on)
                VALUES (%s,%s,%s,%s) RETURNING id::text AS id
            """, (actor, ident, body.title, body.date)).fetchone()
            record(db, actor, saved["id"], "deadline_saved")
            return saved
        receipt = pg.mutate(db, request, actor, key, body.model_dump(mode="json"), save)
        return response(request, pg.owned_deadline(db, actor, receipt["id"]))


@pg_router.patch("/deadlines/{ident}")
def pg_edit_deadline(ident: UUID, body: DeadlinePatch, request: Request, key: Key, actor=Depends(require_actor)):
    patch = body.model_dump(mode="json", exclude_unset=True)
    if not patch or None in patch.values():
        raise HTTPException(422, "invalid_patch")
    with pg.transaction(actor) as db:
        def save():
            data = pg.owned_deadline(db, actor, ident) | patch
            db.execute("""
                UPDATE public.deadlines SET title=%s,due_on=%s,status=%s,
                  completed_at=CASE WHEN %s THEN coalesce(completed_at,now()) END
                WHERE owner_key=%s AND id=%s
            """, (data["title"], data["date"], "completed" if data["completed"] else "open",
                  data["completed"], actor, ident))
            return {"id": str(ident)}
        pg.mutate(db, request, actor, key, patch, save)
        return response(request, pg.owned_deadline(db, actor, ident))


@pg_router.delete("/deadlines/{ident}")
def pg_delete_deadline(ident: UUID, request: Request, key: Key, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        def save():
            pg.owned_deadline(db, actor, ident)
            db.execute("UPDATE public.deadlines SET deleted_at=now() WHERE owner_key=%s AND id=%s",
                       (actor, ident))
            return {"status": "deleted"}
        return response(request, pg.mutate(db, request, actor, key, {}, save))


class AccountDeletion(Payload):
    confirm: StrictBool


@pg_router.delete("/account", status_code=202)
def pg_delete_account(body: AccountDeletion, request: Request, key: Key, actor=Depends(require_actor)):
    if not body.confirm or request.query_params:
        raise HTTPException(422, "invalid_request")
    if not pg.cleanup_enabled():
        raise HTTPException(503, "cleanup_unavailable")

    with pg.transaction(actor, consent=True) as db:
        # The profile lock serializes workspace mutations. All preflight reads
        # must precede request_cleanup, which revokes consent and visibility.
        if not pg.may_delete_account(db):
            raise HTTPException(403, "student_required")
        if db.execute("""
            SELECT 1 FROM public.upload_intents i
            WHERE i.owner_key=%s AND NOT EXISTS (
                SELECT FROM smartcampus_private.text_uploads t WHERE t.intent_id=i.id)
            UNION ALL
            SELECT 1 FROM public.documents d
            WHERE d.owner_key=%s AND d.source_key IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM public.upload_intents i
                JOIN smartcampus_private.text_uploads t ON t.intent_id=i.id
                WHERE i.owner_key=d.owner_key AND i.document_id=d.id
                  AND i.bucket_id=d.source_bucket AND i.object_key=d.source_key)
            LIMIT 1
        """, (actor, actor)).fetchone() is not None:
            raise HTTPException(503, "cleanup_unavailable")
        if db.execute("""
            SELECT 1 FROM smartcampus_private.workspace_requests
            WHERE owner_key=%s AND operation_id=%s
        """, (actor, key)).fetchone():
            raise HTTPException(409, "idempotency_conflict")
        row = db.execute("""
            SELECT job_id FROM public.request_cleanup('account',%s,%s)
        """, (actor, key)).fetchone()
        return response(request, {"status": "pending", "receipt_id": str(row["job_id"])})
