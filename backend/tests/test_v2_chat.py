from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.tests.test_v2_workspace import api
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
    index = f"courses/{course}/threads"
    assert c.get(index).json()["data"]["items"][0]["preview"] == "When?"
    assert c.get(path, headers=h).json()["data"]["acknowledged_id"] == result["id"]
    assert "acknowledged_id" not in c.get(path, headers=key()).json()["data"]
    restored=c.get(path).json()["data"]["items"]
    assert [m["role"] for m in restored]==["user","assistant"]
    actor[0]=str(uuid4());consent(c)
    assert c.get(path).status_code==404
    assert c.get(index).status_code == 404
    assert c.get(path, headers=h).status_code == 404


def test_unmatched_source_yields_localized_fallback():
    assert answer("When?", "kk", [{"chunk_id":"a","quote":"Source text"}], lambda *args:"unknown")["kind"]=="insufficient"


def test_groq_protocol_uses_one_bounded_request_and_validates_selection():
    import httpx
    import json
    from backend.app.services.chat_v2 import groq_selector
    calls=[]
    def transport(request):
        payload=json.loads(request.content)
        calls.append(payload)
        return httpx.Response(200,json={"id":"fixture","object":"chat.completion","created":0,
            "model":payload["model"],"usage":{"prompt_tokens":80,"completion_tokens":11,"total_tokens":91},
            "choices":[{"index":0,"finish_reason":"stop","message":{
            "role":"assistant","content":'{"chunk_id":"source_1"}'}}]})
    with httpx.Client(transport=httpx.MockTransport(transport),trust_env=False) as client:
        source={"chunk_id":"chunk-1","quote":"Submit on 2026-11-30."}
        select=groq_selector(client,before_send=lambda:None,secret='synthetic')
        assert answer("When?","ru",[source],select)["citations"]==[source]
        assert select("x"*1400,"en",[source]) is None
    assert len(calls)==1 and calls[0]["max_completion_tokens"]==300
    assert calls[0]["model"]=="openai/gpt-oss-20b"


def test_timeout_is_terminal_for_the_admitted_request(workspace):
    from fastapi import HTTPException
    c,_=workspace
    consent(c)
    course=c.post("courses",json={"name":"Methods"},headers=key()).json()["data"]["id"]
    tid=c.post(f"courses/{course}/threads",headers=key()).json()["data"]["id"]
    with api.dependency_overrides[store]().connection() as db:
        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)",(str(uuid4()),str(uuid4()),course,"p1","Due Monday."))
    calls=[]
    def timeout(*args):
        calls.append(1)
        raise HTTPException(503,"provider_timeout")
    api.dependency_overrides[selector]=lambda:timeout
    h=key()
    for _ in range(2):
        r=c.post(f"threads/{tid}/messages",json={"question":"When?"},headers=h)
        assert r.status_code==503 and r.json()["error"]["code"]=="provider_timeout"
    assert calls==[1]


def test_chat_citation_resolves_non_first_chunk_excerpt(workspace):
    c, _ = workspace
    consent(c)
    course = c.post("courses", json={"name": "Two-Section Seminar"}, headers=key()).json()["data"]["id"]
    tid = c.post(f"courses/{course}/threads", headers=key()).json()["data"]["id"]
    doc_id = str(uuid4())
    chunk_1 = "00000000-0000-4000-8000-000000000011"
    chunk_2 = "00000000-0000-4000-8000-000000000012"
    with api.dependency_overrides[store]().connection() as db:
        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)", (chunk_1, doc_id, course, "section 1", "General reading list."))
        db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)", (chunk_2, doc_id, course, "section 2", "Oral defense on December 21."))

    api.dependency_overrides[selector] = lambda: (lambda q, locale, sources: chunk_2)
    reply = c.post(f"threads/{tid}/messages", json={"question": "When is the defense?", "locale": "en"}, headers=key())
    assert reply.status_code == 200
    data = reply.json()["data"]
    assert data["role"] == "assistant"
    cited = data["citations"][0]
    assert cited["chunk_id"] == chunk_2

    exact = c.get(f"documents/{cited['document_id']}/source", params={"chunk_id": cited["chunk_id"]})
    assert exact.status_code == 200 and exact.json()["data"] == cited
    first_only = c.get(f"documents/{cited['document_id']}/source")
    assert first_only.status_code == 200 and first_only.json()["data"]["chunk_id"] == chunk_1
