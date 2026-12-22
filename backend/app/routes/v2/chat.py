from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
import json
from .workspace import Payload, Key, consented, require_actor, store, response, mutate, owned_course, page
from ...services.chat_v2 import answer

router = APIRouter()
demo_router = APIRouter()
Locale = Literal["en","ru","kk"]
QUOTE = "Research brief — November 30, 2026. Include your research question and two interview prompts."
SAMPLE = {"en":"The research brief is due November 30, 2026.",
          "ru":"План исследования нужно сдать 30 ноября 2026 года.",
          "kk":"Зерттеу жоспарын 2026 жылғы 30 қарашада тапсыру керек."}


class Question(Payload):
    question: str = Field(min_length=1,max_length=600)
    locale: Locale = "en"


class DemoQuestion(Payload):
    slug: Literal["research-brief-due"]
    locale: Locale = "en"


def selector():
    # Bind only after accepted G09 quota reservation and provider approval.
    raise HTTPException(503,"provider_unavailable")


@demo_router.get("/demo")
def demo(request:Request):
    return response(request,{"mode":"demo_example","course_slug":"design-research"})


@demo_router.post("/demo/chat")
def demo_chat(request:Request, body:DemoQuestion,key:Key):
    return response(request,{"mode":"demo_example","kind":"grounded","locale":body.locale,
        "text":SAMPLE[body.locale],"citations":[{"document_id":"00000000-0000-0000-0000-000000000003",
        "chunk_id":"00000000-0000-0000-0000-000000000005","page_or_section":"section 3","quote":QUOTE}]})


def owned_thread(db,actor,ident):
    row=db.execute("SELECT t.id,t.course_id FROM threads t JOIN courses c ON c.id=t.course_id WHERE c.owner=? AND t.id=?",(actor,str(ident))).fetchone()
    if not row:
        raise HTTPException(404,"resource_missing")
    return dict(row)


@router.post("/courses/{ident}/threads",status_code=201)
def new_thread(request: Request,ident:UUID,key:Key,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        def save():
            owned_course(db,actor,ident)
            total=db.execute("SELECT count(*) FROM threads t JOIN courses c ON t.course_id=c.id WHERE c.owner=?",(actor,)).fetchone()[0]
            if total>=30:
                raise HTTPException(429,"thread_limit")
            thread_id=str(uuid4())
            db.execute("INSERT INTO threads VALUES (?,?)",(thread_id,str(ident)))
            return owned_thread(db,actor,thread_id)
        return response(request,mutate(db,request,actor,key,{},save))


@router.get("/courses/{ident}/threads")
def threads(request:Request,ident:UUID,cursor:UUID|None=None,limit:int=Query(20,ge=1,le=50),actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        owned_course(db,actor,ident)
        rows = db.execute("""
            WITH ranked AS (
                SELECT t.id, t.course_id,
                       (SELECT substr(json_extract(m.payload,'$.text'),1,100) FROM messages m
                        WHERE m.thread_id=t.id AND json_extract(m.payload,'$.role')='user'
                        ORDER BY m.seq LIMIT 1) AS preview,
                       dense_rank() OVER (ORDER BY max(turn.seq) DESC) AS activity_rank
                FROM threads t LEFT JOIN messages turn ON turn.thread_id=t.id
                WHERE t.course_id=? GROUP BY t.id,t.course_id
            )
            SELECT * FROM ranked WHERE id>? ORDER BY id LIMIT ?
        """, (str(ident), str(cursor or ""), limit+1))
        return response(request,page([dict(r) for r in rows],limit))


@router.get("/threads/{ident}/messages")
def history(request:Request,ident:UUID,cursor:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=50),actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        owned_thread(db,actor,ident)
        rows=db.execute("SELECT seq,payload FROM messages WHERE thread_id=? AND seq>? ORDER BY seq LIMIT ?",(str(ident),cursor,limit+1)).fetchall()
        data = {"items": [json.loads(r["payload"]) for r in rows[:limit]],
                "next_cursor": str(rows[limit-1]["seq"]) if len(rows)>limit else None}
        key = request.headers.get("Idempotency-Key")
        if key:
            receipt = db.execute("""
                SELECT result FROM sends WHERE owner=? AND thread_id=? AND key=? AND failure IS NULL
            """, (actor, str(ident), key)).fetchone()
            if receipt and receipt["result"]:
                saved = json.loads(receipt["result"])["id"]
                if any(m["role"] == "assistant" and m["id"] == saved for m in data["items"]):
                    data["acknowledged_id"] = saved
        return response(request, data)


@router.post("/threads/{ident}/messages")
def send(request:Request,ident:UUID,body:Question,key:Key,actor=Depends(consented),source=Depends(store),select=Depends(selector)):
    import time
    now = int(time.time())
    with source.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        thread = owned_thread(db, actor, ident)
        old = db.execute("SELECT * FROM sends WHERE owner=? AND key=?", (actor,str(key))).fetchone()
        if old:
            if (old["thread_id"],old["question"],old["locale"]) != (str(ident),body.question,body.locale):
                raise HTTPException(409,"idempotency_conflict")
            if old["failure"]:
                raise HTTPException(old["failure"],json.loads(old["result"]))
            if old["result"] is None:
                raise HTTPException(409,"send_pending")
            return response(request,json.loads(old["result"]))
        # These limits govern only the injected, shared-file synthetic fixture.
        # Distributed deployments require G09's independent transactional ledger.
        recent = db.execute("SELECT count(*) FROM sends WHERE owner=? AND started_at>?",
                            (actor,now-86400)).fetchone()[0]
        minute = db.execute("SELECT count(*) FROM sends WHERE started_at>?",(now-60,)).fetchone()[0]
        active = db.execute("SELECT count(*) FROM sends WHERE result IS NULL AND started_at>?",(now-60,)).fetchone()[0]
        if recent>=6 or minute>=4 or active>=2:
            raise HTTPException(429,"chat_limit")
        db.execute("INSERT INTO sends(owner,key,thread_id,question,locale,started_at) VALUES (?,?,?,?,?,?)",
                   (actor,str(key),str(ident),body.question,body.locale,now))
        chunks = [dict(r) for r in db.execute(
            "SELECT document_id,chunk_id,page_or_section,quote FROM chunks WHERE course_id=? ORDER BY chunk_id LIMIT 4",
            (thread["course_id"],))]
    try:
        result = answer(body.question,body.locale,chunks,select)
    except HTTPException as exc:
        code = exc.detail if exc.detail in ("provider_rate_limit","provider_timeout","provider_unavailable") else "provider_unavailable"
        status = 429 if code=="provider_rate_limit" else 503
        with source.connection() as db:
            db.execute("UPDATE sends SET result=?,failure=? WHERE owner=? AND key=?",
                       (json.dumps(code),status,actor,str(key)))
        raise HTTPException(status,code) from None
    result["id"] = str(uuid4())
    result["role"] = "assistant"
    with source.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        owned_thread(db,actor,ident)
        for msg in ({"id":str(uuid4()),"role":"user","text":body.question},dict(result)):
            db.execute("INSERT INTO messages(thread_id,payload) VALUES (?,?)",(str(ident),json.dumps(msg)))
        db.execute("UPDATE sends SET result=? WHERE owner=? AND key=?",(json.dumps(result),actor,str(key)))
    return response(request,result)
