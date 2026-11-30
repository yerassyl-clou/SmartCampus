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


def consent(client):
    assert client.post("session/consent",json={"accepted":True,"notice_version":"v2.0.0"},headers=key()).status_code==200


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


def test_default_boundary():
    c=TestClient(app)
    assert c.get("/api/health").status_code==200
    r=c.get("/api/v2/session")
    assert r.status_code==401 and r.headers["cache-control"]=="no-store"
    assert set(r.json())=={"error","request_id"}
    assert c.post("/api/v2/courses",content=b"x"*65537).status_code==413
    assert c.get("/api/v2/ready").json()["data"]["status"]=="demo_only"
