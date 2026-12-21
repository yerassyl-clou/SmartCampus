from backend.app.services.deadline_candidates import extract_candidates


def test_dates_require_an_explicit_calendar_day():
    rows=extract_candidates("Brief — November 30, 2026.\nDiscuss in Week 8.\nSkip 2026-02-30.")
    assert [(r["literal"],r["date"]) for r in rows]==[("November 30, 2026","2026-11-30"),("Week 8",None)]


from uuid import uuid4
from backend.tests.test_v2_workspace import workspace, consent, key
from backend.tests.test_v2_workspace import api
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


def test_legacy_deadlines_upgrade_preserves_manual_and_deduplicates_document_confirm(tmp_path):
    import sqlite3
    from fastapi.testclient import TestClient
    from backend.app.auth_v2 import require_actor
    from backend.app.routes.v2.application import make_fixture_api
    from backend.app.routes.v2.workspace import FixtureStore

    db_path = tmp_path / "legacy_f08.sqlite"
    owner = str(uuid4())
    course_id = str(uuid4())
    manual_id = str(uuid4())
    # Create a disposable prior-version (#56) SQLite snapshot without deadlines.origin, courses.created_at, or versioned consents.
    conn = sqlite3.connect(db_path)
    with conn:
        conn.executescript("""
            CREATE TABLE consents(owner TEXT PRIMARY KEY);
            CREATE TABLE courses(id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL);
            CREATE TABLE deadlines(id TEXT PRIMARY KEY, course_id TEXT REFERENCES courses(id) ON DELETE CASCADE,
                title TEXT NOT NULL, date TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE requests(owner TEXT, key TEXT, digest TEXT, result TEXT, PRIMARY KEY(owner, key));
        """)
        conn.execute("INSERT INTO consents(owner) VALUES (?)", (owner,))
        conn.execute("INSERT INTO courses(id, owner, name) VALUES (?,?,?)", (course_id, owner, "Legacy Course"))
        conn.execute("INSERT INTO deadlines(id, course_id, title, date, completed) VALUES (?,?,?,?,?)",
                     (manual_id, course_id, "Old Manual Task", "2026-12-01", 0))
    conn.close()

    FixtureStore(db_path)
    # Verify running FixtureStore twice is idempotent and preserves existing manual deadline with origin='manual'.
    upgraded = FixtureStore(db_path)
    fixture_api = make_fixture_api()
    fixture_api.dependency_overrides.update({require_actor: lambda: owner, store: lambda: upgraded})
    with TestClient(fixture_api) as c:
        initial = c.get("deadlines").json()["data"]["items"]
        assert len(initial) == 1
        assert initial[0]["id"] == manual_id and initial[0]["origin"] == "manual" and initial[0]["title"] == "Old Manual Task"

        doc_id = str(uuid4())
        with upgraded.connection() as db:
            db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)", (str(uuid4()), doc_id, course_id, "section 1", "Overview only."))
            db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)", (str(uuid4()), doc_id, course_id, "section 2", "Final report: 2026-12-22."))

        cand = c.get(f"courses/{course_id}/candidates").json()["data"]["items"][0]
        h = key()
        first = c.post(f"candidates/{cand['id']}/confirm", headers=h)
        retry = c.post(f"candidates/{cand['id']}/confirm", headers=h)
        assert first.status_code == 201 and retry.status_code == 201
        assert first.json()["data"] == retry.json()["data"]
        assert first.json()["data"]["origin"] == "document"

        items = c.get("deadlines").json()["data"]["items"]
        assert len(items) == 2
        rows = {row["origin"]: row for row in items}
        assert rows["manual"]["id"] == manual_id
        assert rows["document"]["date"] == "2026-12-22"
