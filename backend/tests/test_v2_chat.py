from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.routes.v2.application import api
from backend.app.routes.v2.chat import selector
from backend.app.routes.v2.workspace import store
from backend.tests.test_v2_workspace import workspace, consent, key
from backend.app.services.chat_v2 import answer


@pytest.mark.parametrize("locale",["en","ru","kk"])
def test_guest_replay(locale):
    c=TestClient(app)
    r=c.post("/api/v2/demo/chat",json={"slug":"research-brief-due","locale":locale},headers=key())
    assert r.json()["data"]["mode"]=="demo_example"
    assert r.json()["data"]["locale"]==locale


def test_history_and_retry(workspace):
    c,actor=workspace
    consent(c)
    course=c.post("courses",json={"name":"Methods"},headers=key()).json()["data"]["id"]
    tid=c.post(f"courses/{course}/threads",headers=key()).json()["data"]["id"]
    chunk=str(uuid4())
    with api.dependency_overrides[store]().connection() as db:
        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)",(chunk,str(uuid4()),course,"section 3","Submit November 30."))
    calls=[]
    def select(question,locale,sources):
        calls.append(question)
        return sources[0]["chunk_id"]
    api.dependency_overrides[selector]=lambda:select
    path=f"threads/{tid}/messages"; h=key(); body={"question":"When?","locale":"en"}
    result=c.post(path,json=body,headers=h).json()["data"]
    assert result["citations"][0]["quote"]=="Submit November 30."
    assert c.post(path,json=body,headers=h).json()["data"]==result and len(calls)==1
    restored=c.get(path).json()["data"]["items"]
    assert [m["role"] for m in restored]==["user","assistant"]
    actor[0]=str(uuid4());consent(c)
    assert c.get(path).status_code==404


def test_unmatched_source_yields_localized_fallback():
    assert answer("When?", "kk", [{"chunk_id":"a","quote":"Source text"}], lambda *args:"unknown")["kind"]=="insufficient"
