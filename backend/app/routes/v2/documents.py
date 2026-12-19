"""Read verified excerpts and review explicit dates within an owned course fixture."""
from uuid import UUID, NAMESPACE_URL, uuid4, uuid5
from fastapi import APIRouter, Depends, HTTPException, Request
from ...services.deadline_candidates import extract_candidates
from .workspace import Key, consented, format_deadline, mutate, owned_course, response, store

router = APIRouter()


@router.get("/documents/{ident}/source")
def source_excerpt(
    ident: UUID,
    request: Request,
    chunk_id: UUID | None = None,
    actor=Depends(consented),
    source=Depends(store),
):
    target_chunk = chunk_id
    if target_chunk is None:
        raw_chunk = request.query_params.get("chunk_id")
        if raw_chunk is not None:
            try:
                target_chunk = UUID(raw_chunk)
            except ValueError:
                raise HTTPException(422, "invalid_request") from None
    where = "WHERE c.owner=? AND x.document_id=?"
    params = [actor, str(ident)]
    if target_chunk is not None:
        where += " AND x.chunk_id=?"
        params.append(str(target_chunk))
    with source.connection() as db:
        row = db.execute(
            f"SELECT document_id,chunk_id,page_or_section,quote FROM chunks x "
            f"JOIN courses c ON c.id=x.course_id {where} ORDER BY x.chunk_id LIMIT 1",
            tuple(params),
        ).fetchone()
        if not row:
            raise HTTPException(404, "resource_missing")
        return response(request, dict(row))


@router.get("/courses/{ident}/documents")
def documents(ident:UUID, request:Request, actor=Depends(consented), source=Depends(store)):
    with source.connection() as db:
        owned_course(db,actor,ident)
        rows=db.execute("SELECT DISTINCT document_id FROM chunks WHERE course_id=? ORDER BY document_id LIMIT 5",(str(ident),))
        return response(request,{"items":[{"id":r[0],"status":"ready"} for r in rows],"next_cursor":None})


def available(db,actor,course=None):
    rows=db.execute("""SELECT x.* FROM chunks x JOIN courses c ON c.id=x.course_id
        WHERE c.owner=? AND (? IS NULL OR x.course_id=?) ORDER BY x.chunk_id""",(actor,course,course))
    reviewed={r[0] for r in db.execute("SELECT id FROM decisions WHERE owner=?",(actor,))}
    for row in rows:
        for index,entry in enumerate(extract_candidates(row["quote"])):
            ident=str(uuid5(NAMESPACE_URL,f'{row["chunk_id"]}/{index}/{entry["literal"]}'))
            if ident not in reviewed:
                yield {"id":ident,"course_id":row["course_id"],"title":entry["quote"][:80],
                       "date":entry["date"],"literal":entry["literal"],"source":{
                           k:row[k] for k in ("document_id","chunk_id","page_or_section","quote")}}


@router.get("/courses/{ident}/candidates")
def candidates(ident:UUID,request:Request,actor=Depends(consented),source=Depends(store)):
    with source.connection() as db:
        owned_course(db,actor,ident)
        return response(request,{"items":list(available(db,actor,str(ident))),"next_cursor":None})


def decide(ident, request, actor, source, key, confirm):
    with source.connection() as db:
        def save():
            item=next((i for i in available(db,actor) if i["id"]==str(ident)),None)
            if item is None:
                raise HTTPException(404,"resource_missing")
            if confirm and item["date"] is None:
                raise HTTPException(422,"explicit_date_required")
            db.execute("INSERT INTO decisions VALUES (?,?,?)",(str(ident),actor,json_source(item)))
            if not confirm:
                return {"status":"rejected"}
            row=db.execute("INSERT INTO deadlines(id,course_id,title,date,origin) VALUES (?,?,?,?,'document') RETURNING *",
                           (str(uuid4()),item["course_id"],item["title"],item["date"])).fetchone()
            return format_deadline(row)
        return response(request,mutate(db,request,actor,key,{},save))


def json_source(item):
    import json
    return json.dumps(item["source"],ensure_ascii=False)


@router.post("/candidates/{ident}/confirm",status_code=201)
def confirm(ident:UUID,request:Request,key:Key,actor=Depends(consented),source=Depends(store)):
    return decide(ident,request,actor,source,key,True)


@router.post("/candidates/{ident}/reject")
def reject(ident:UUID,request:Request,key:Key,actor=Depends(consented),source=Depends(store)):
    return decide(ident,request,actor,source,key,False)
