from backend.app.services.deadline_candidates import extract_candidates


def test_dates_require_an_explicit_calendar_day():
    rows=extract_candidates("Brief — November 30, 2026.\nDiscuss in Week 8.\nSkip 2026-02-30.")
    assert [(r["literal"],r["date"]) for r in rows]==[("November 30, 2026","2026-11-30"),("Week 8",None)]


from uuid import uuid4
from backend.tests.test_v2_workspace import workspace, consent, key
from backend.app.routes.v2.application import api
from backend.app.routes.v2.workspace import store


def test_confirmation_creates_one_active_deadline(workspace):
    c,_=workspace
    consent(c)
    course=c.post("courses",json={"name":"Example"},headers=key()).json()["data"]["id"]
    with api.dependency_overrides[store]().connection() as db:
        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)",(str(uuid4()),str(uuid4()),course,"section 1","Brief: 2026-11-30.\nDiscuss Week 8."))
    first,second=c.get(f"courses/{course}/candidates").json()["data"]["items"]
    assert c.get("deadlines").json()["data"]["items"]==[]
    h=key(); path="candidates/"+first["id"]+"/confirm"
    assert c.post(path,headers=h).json()["data"]["origin"]=="document"
    assert c.post(path,headers=h).status_code==201
    assert len(c.get("deadlines").json()["data"]["items"])==1
    assert c.post("candidates/"+second["id"]+"/confirm",headers=key()).status_code==422


def test_source_excerpt_resolves_specific_chunk_and_checks_ownership(workspace):
    from urllib.parse import urlencode
    from uuid import UUID
    from fastapi import HTTPException
    from starlette.requests import Request
    from backend.app.routes.v2.documents import source_excerpt

    c, actor = workspace
    consent(c)
    course = c.post("courses", json={"name": "Two-Section Seminar"}, headers=key()).json()["data"]["id"]
    doc_id = str(uuid4())
    chunk_a = "00000000-0000-4000-8000-000000000001"
    chunk_b = "00000000-0000-4000-8000-000000000002"
    db_store = api.dependency_overrides[store]()
    with db_store.connection() as db:
        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)", (chunk_a, doc_id, course, "section 1", "Syllabus overview."))
        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)", (chunk_b, doc_id, course, "section 2", "Final brief: 2026-12-18."))

    fallback = c.get(f"documents/{doc_id}/source").json()["data"]
    assert fallback["chunk_id"] == chunk_a and fallback["page_or_section"] == "section 1"

    cand = c.get(f"courses/{course}/candidates").json()["data"]["items"][0]
    assert cand["source"]["chunk_id"] == chunk_b
    specific = c.get(f"documents/{doc_id}/source", params={"chunk_id": chunk_b})
    assert specific.status_code == 200
    assert specific.json()["data"] == cand["source"]

    direct_req = Request({
        "type": "http",
        "state": {"request_id": str(uuid4())},
        "query_string": urlencode({"chunk_id": chunk_b}).encode(),
    })
    assert source_excerpt(UUID(doc_id), direct_req, actor=actor[0], source=db_store)["data"] == cand["source"]

    assert c.get(f"documents/{doc_id}/source", params={"chunk_id": str(uuid4())}).status_code == 404
    assert c.get(f"documents/{doc_id}/source", params={"chunk_id": "not-a-uuid"}).status_code == 422

    owner_one = actor[0]
    actor[0] = str(uuid4())
    assert c.get(f"documents/{doc_id}/source", params={"chunk_id": chunk_b}).status_code == 403
    consent(c)
    assert c.get(f"documents/{doc_id}/source", params={"chunk_id": chunk_b}).status_code == 404
    try:
        source_excerpt(UUID(doc_id), direct_req, actor=owner_one, source=db_store)
    except HTTPException as exc:
        raise AssertionError(f"Expected original owner access to keep working, got {exc}")
