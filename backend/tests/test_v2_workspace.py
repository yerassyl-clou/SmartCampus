from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.auth_v2 import require_actor
from backend.app.routes.v2.application import api
from backend.app.routes.v2.workspace import FixtureStore, store


@pytest.fixture
def workspace(tmp_path):
    source = FixtureStore(tmp_path / "workspace.sqlite")
    actor = [str(uuid4())]
    api.dependency_overrides.update({require_actor:lambda:actor[0],store:lambda:source})
    try:
        yield TestClient(app, base_url="http://testserver/api/v2/"),actor
    finally:
        api.dependency_overrides.clear()


def key():
    return {"Idempotency-Key":str(uuid4())}


def consent(client, version="v2.0.0"):
    assert client.post("session/consent",json={"accepted":True,"notice_version":version},headers=key()).status_code==200


def test_owned_lifecycle(workspace):
    c,actor=workspace
    assert c.get("courses").status_code==403
    consent(c)
    h=key()
    r=c.post("courses",json={"name":"Physics"},headers=h)
    assert r.status_code==201,r.text
    course=r.json()["data"]
    assert c.post("courses",json={"name":"Physics"},headers=h).json()["data"]==course
    assert c.post("courses",json={"name":"Chemistry"},headers=h).status_code==409
    assert c.get("courses").json()["data"]["owned_count"]==1
    path="courses/"+course["id"]
    assert c.patch(path,json={"name":"Methods"},headers=key()).json()["data"]["name"]=="Methods"
    r=c.post(path+"/deadlines",json={"title":"Brief","date":"2026-11-30"},headers=key())
    assert r.status_code==201
    item="deadlines/"+r.json()["data"]["id"]
    assert c.patch(item,json={"completed":True},headers=key()).json()["data"]["state"]=="completed"
    owner=actor[0];actor[0]=str(uuid4());consent(c)
    assert c.get(path).status_code==404
    assert c.get("deadlines").json()["data"]["items"]==[]
    assert c.delete(item,headers=key()).status_code==404
    actor[0]=owner
    assert c.delete(path,headers=key()).status_code==200
    assert c.get("deadlines").json()["data"]["items"]==[]


def test_versioned_consent_persistence_decline_restart_and_rollover(tmp_path, monkeypatch):
    db_path = tmp_path / "consent.sqlite"
    actor_accept = str(uuid4())
    actor_decline = str(uuid4())
    current_actor = [actor_accept]

    def open_client(notice_version):
        monkeypatch.setenv("SMARTCAMPUS_NOTICE_VERSION", notice_version)
        reopened = FixtureStore(db_path)
        api.dependency_overrides.update({require_actor: lambda: current_actor[0], store: lambda: reopened})
        # Call workspace_api directly in isolated fixture mode; main.app keeps #74 session_router on GET/DELETE /api/v2/session.
        return TestClient(api, base_url="http://testserver/")

    try:
        # Phase 1: fresh actors before any consent decision.
        c = open_client("v2.0.0")
        s = c.get("session").json()["data"]
        assert s["current_notice_version"] == "v2.0.0"
        assert s["notice_version"] is None
        assert s["consent_state"] == "missing"
        assert s["prefs"] == {"locale": "en", "theme": "light"}
        assert c.get("courses").status_code == 403
        assert c.post("courses", json={"name": "Blocked"}, headers=key()).status_code == 403

        # Explicit decline persists as declined and leaves workspace locked.
        current_actor[0] = actor_decline
        decline_res = c.post("session/consent", json={"accepted": False, "notice_version": "v2.0.0"}, headers=key())
        assert decline_res.status_code == 200 and decline_res.json()["data"] == {"accepted": False}
        s_dec = c.get("session").json()["data"]
        assert s_dec["notice_version"] is None and s_dec["consent_state"] == "declined"
        assert c.get("courses").status_code == 403

        # Explicit acceptance unlocks workspace.
        current_actor[0] = actor_accept
        consent(c, "v2.0.0")
        assert c.get("session").json()["data"]["consent_state"] == "accepted"
        assert c.post("courses", json={"name": "Persisted Course"}, headers=key()).status_code == 201

        # Phase 2: simulated process restart under same notice version.
        c_restart = open_client("v2.0.0")
        s_restart = c_restart.get("session").json()["data"]
        assert s_restart["notice_version"] == "v2.0.0" and s_restart["consent_state"] == "accepted"
        assert c_restart.get("courses").json()["data"]["owned_count"] == 1
        current_actor[0] = actor_decline
        s_dec_restart = c_restart.get("session").json()["data"]
        assert s_dec_restart["notice_version"] is None and s_dec_restart["consent_state"] == "declined"
        assert c_restart.get("courses").status_code == 403

        # Phase 3: notice rollover to v2.0.1 invalidates prior v2.0.0 consent until renewed.
        c_rollover = open_client("v2.0.1")
        current_actor[0] = actor_accept
        s_stale = c_rollover.get("session").json()["data"]
        assert s_stale["current_notice_version"] == "v2.0.1"
        assert s_stale["notice_version"] == "v2.0.0"
        assert s_stale["consent_state"] == "stale"
        assert c_rollover.get("courses").status_code == 403
        assert c_rollover.post("courses", json={"name": "Stale Blocked"}, headers=key()).status_code == 403

        stale_post = c_rollover.post("session/consent", json={"accepted": True, "notice_version": "v2.0.0"}, headers=key())
        assert stale_post.status_code == 422 and stale_post.json()["error"]["code"] == "consent_invalid"

        consent(c_rollover, "v2.0.1")
        s_renewed = c_rollover.get("session").json()["data"]
        assert s_renewed["notice_version"] == "v2.0.1" and s_renewed["consent_state"] == "accepted"
        assert c_rollover.get("courses").status_code == 200

        # Empty notice version config fails closed.
        c_empty = open_client("   ")
        r_empty = c_empty.get("session")
        assert r_empty.status_code == 503 and r_empty.json()["error"]["code"] == "notice_unavailable"
    finally:
        api.dependency_overrides.clear()


def test_default_boundary():
    c=TestClient(app)
    assert c.get("/api/health").status_code==200
    # #74 session_router owns GET/DELETE /api/v2/session (404 when SMARTCAMPUS_WORKSPACE_AUTH is unset).
    s=c.get("/api/v2/session")
    assert s.status_code==404 and "no-store" in s.headers["cache-control"]
    r=c.get("/api/v2/courses")
    assert r.status_code==401 and r.headers["cache-control"]=="no-store"
    assert set(r.json())=={"error","request_id"}
    assert c.post("/api/v2/courses",content=b"x"*65537).status_code==413
    assert c.get("/api/v2/ready").json()["data"]["status"]=="demo_only"
