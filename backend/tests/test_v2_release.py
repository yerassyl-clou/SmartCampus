"""Default-mode release checks against the public ASGI entrypoint."""
from uuid import uuid4
from fastapi.testclient import TestClient
from backend.app.main import app


def test_release_denies_personal_access_and_serves_authored_demo():
    c=TestClient(app)
    for path in ("session","courses","deadlines","admin/metrics"):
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
