from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "app": "SmartCampus"}


def test_vercel_excludes_local_database_routes(monkeypatch):
    from runpy import run_path
    from app import main

    monkeypatch.setenv("VERCEL", "1")
    hosted = TestClient(run_path(main.__file__, run_name="app.hosted_test")["app"])
    assert hosted.get("/api/health").json() == {"status": "ok", "app": "SmartCampus"}
    assert hosted.get("/api/deadlines").status_code == 404
    for route in ("/api/chat", "/api/feedback"):
        assert hosted.post(route, json={}).status_code == 404
