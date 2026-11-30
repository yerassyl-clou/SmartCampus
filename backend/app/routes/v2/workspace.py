"""Owned workspace operations. The SQLite adapter is injected in isolated QA only."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import date as CalendarDate, datetime
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from typing import Annotated

from ...auth_v2 import require_actor

router = APIRouter()
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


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


class FixtureStore:
    def __init__(self, path: Path):
        self.path = path
        with self.connection() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS consents(owner TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS courses(id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL);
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
    with source.connection() as db:
        accepted = db.execute("SELECT 1 FROM consents WHERE owner=?", (actor,)).fetchone()
    return {"role":"student","verified":True,"allowed_mode":"workspace",
            "notice_version":"v2.0.0" if accepted else None}


def consented(actor=Depends(require_actor), state=Depends(session)):
    if state["notice_version"] is None:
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
    if body.notice_version != "v2.0.0" or not body.accepted:
        raise HTTPException(422,"consent_invalid")
    with source.connection() as db:
        def save():
            db.execute("INSERT OR IGNORE INTO consents VALUES (?)",(actor,))
            return {"accepted": True}
        return response(request,mutate(db,request,actor,key,body.model_dump(),save))


def owned_course(db, actor, ident):
    row = db.execute("SELECT id,name FROM courses WHERE owner=? AND id=?",(actor,str(ident))).fetchone()
    if not row:
        raise HTTPException(404,"resource_missing")
    return dict(row)


def page(rows,limit):
    return {"items":rows[:limit],"next_cursor":rows[limit-1]["id"] if len(rows)>limit else None}


@router.get("/courses")
def courses(request: Request, cursor: UUID | None=None, limit: int=Query(20,ge=1,le=50),
            actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        rows = db.execute("SELECT id,name FROM courses WHERE owner=? AND id>? ORDER BY id LIMIT ?",
                          (actor,str(cursor or ""),limit+1))
        return response(request,page([dict(r) for r in rows],limit))


@router.post("/courses",status_code=201)
def create_course(body: Course,request: Request,key: Key,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        def save():
            if db.execute("SELECT count(*) FROM courses WHERE owner=?",(actor,)).fetchone()[0]>=10:
                raise HTTPException(429,"course_limit")
            ident = str(uuid4())
            db.execute("INSERT INTO courses VALUES (?,?,?)",(ident,actor,body.name))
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
