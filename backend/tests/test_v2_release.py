"""Default-mode and candidate release checks against the public ASGI entrypoint."""
import os
from uuid import uuid4
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.routes.v2.application import api
from backend.app.routes.v2.workspace import store
from backend.tests.test_v2_workspace import workspace, consent, key


def test_release_denies_personal_access_and_serves_authored_demo():
    c=TestClient(app)
    # #74 session_router owns GET/DELETE /api/v2/session (404 when SMARTCAMPUS_WORKSPACE_AUTH is unset).
    s=c.get("/api/v2/session")
    assert s.status_code==404 and "no-store" in s.headers["Cache-Control"]
    for path in ("courses","deadlines","admin/metrics"):
        r=c.get("/api/v2/"+path)
        assert r.status_code==401 and r.headers["Cache-Control"]=="no-store"
    for locale in ("en","ru","kk"):
        r=c.post("/api/v2/demo/chat",json={"slug":"research-brief-due","locale":locale},
                 headers={"Idempotency-Key":str(uuid4())})
        assert r.status_code==200
        data=r.json()["data"]
        assert data["mode"]=="demo_example" and data["locale"]==locale
        assert "November 30" in data["citations"][0]["quote"]
    assert c.get("/api/health").json()["status"]=="ok"


def test_release_candidate_enforces_consent_rollover_and_chunk_grounding(workspace):
    # Use workspace_api directly in isolated fixture mode so #74 session_router stays intact on app.
    c = TestClient(api, base_url="http://testserver/")
    prev = os.environ.get("SMARTCAMPUS_NOTICE_VERSION")
    try:
        os.environ["SMARTCAMPUS_NOTICE_VERSION"] = "v2.0.0"
        initial = c.get("session").json()["data"]
        assert initial["consent_state"] == "missing"
        assert initial["current_notice_version"] == "v2.0.0"

        declined = c.post(
            "session/consent",
            json={"accepted": False, "notice_version": "v2.0.0"},
            headers=key(),
        )
        assert declined.status_code == 200
        assert declined.json()["data"] == {"accepted": False}
        assert c.get("session").json()["data"]["consent_state"] == "declined"
        assert c.get("courses").status_code == 403

        consent(c, "v2.0.0")
        course = c.post("courses", json={"name": "Release Check"}, headers=key()).json()["data"]
        assert course["document_count"] == 0 and course["created_at"]
        listing = c.get("courses").json()["data"]
        assert listing["course_limit"] == 10 and listing["owned_count"] == 1

        doc_id = str(uuid4())
        chunk_1 = "00000000-0000-4000-8000-000000000101"
        chunk_2 = "00000000-0000-4000-8000-000000000102"
        with api.dependency_overrides[store]().connection() as db:
            db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)", (chunk_1, doc_id, course["id"], "p1", "Overview."))
            db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)", (chunk_2, doc_id, course["id"], "p2", "Due 2026-12-20."))
        exact = c.get(f"documents/{doc_id}/source", params={"chunk_id": chunk_2})
        assert exact.status_code == 200 and exact.json()["data"]["page_or_section"] == "p2"

        os.environ["SMARTCAMPUS_NOTICE_VERSION"] = "v2.0.1"
        stale = c.get("session").json()["data"]
        assert stale["consent_state"] == "stale"
        assert stale["current_notice_version"] == "v2.0.1"
        assert c.get(f"documents/{doc_id}/source", params={"chunk_id": chunk_2}).status_code == 403
    finally:
        if prev is None:
            os.environ.pop("SMARTCAMPUS_NOTICE_VERSION", None)
        else:
            os.environ["SMARTCAMPUS_NOTICE_VERSION"] = prev
