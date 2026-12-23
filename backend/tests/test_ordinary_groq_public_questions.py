"""Read-only course Groq hints. No provider, mutable state, or fake public enrollment."""
from contextlib import contextmanager
import time
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.routes.v2 import pg_chat
from backend.app.services.ordinary_groq_authority import (
    NOTICE, NOTICE_SHA256, OrdinaryGroqGrant,
)
from backend.app.services.ordinary_groq_public_help import PUBLIC_HELP

ACTOR="10000000-0000-4000-8000-000000000001"
COURSE=UUID("10000000-0000-4000-8000-000000000002")
OTHER_COURSE=UUID("10000000-0000-4000-8000-000000000003")
FOREIGN=UUID("10000000-0000-4000-8000-000000000004")
DOC="10000000-0000-4000-8000-000000000005"
SCOPE=UUID("10000000-0000-4000-8000-000000000006")


class Reply:
    def __init__(self,value): self.value=value
    def fetchone(self): return self.value
    def fetchall(self): return self.value


class NativeReadFixture:
    def __init__(self):
        self.active=True
        self.approved={0,1}
        self.consent=True
        self.mixed=False
        self.looked_for=[]
        self.read=[]
        self.rows={}
        for i,(_,q,quote) in enumerate(PUBLIC_HELP):
            self.rows[pg_chat.search_query(q)] = {
                "document_id":DOC,"chunk_id":str(UUID(int=2000+i)),
                "page_or_section":f"paragraph:{i+1}","quote":quote,
            }

    @contextmanager
    def transaction(self): yield self

    def execute(self,sql,params=()):
        assert not any(x in sql.lower() for x in ("insert into","update ","delete from","reserve_ai",
                                                  "begin_ai_send","groq_bind_recipient","start_chat"))
        if "FROM courses WHERE owner_key" in sql:
            assert params[0]==ACTOR
            return Reply({"id":params[1]} if params[1] in (COURSE,OTHER_COURSE) else None)
        if "statement_timeout" in sql or "set_config" in sql:
            return Reply(None)
        if "to_regprocedure" in sql:
            return Reply({"ok":True})
        if "ordinary_groq_consent_available" in sql:
            return Reply({"ok":self.active})
        if "public.read_context" in sql:
            self.read.append(params[0])
            if params[0]!=COURSE:
                return Reply([])
            row=self.rows.get(params[1])
            if not row:
                return Reply([])
            # Real extractor will still find only the public first sentence.
            if self.mixed and params[1]==pg_chat.search_query(PUBLIC_HELP[0][1]):
                row={**row,"quote":row["quote"]+" Unapproved adjacent paragraph."}
            return Reply([row])
        if "NOT d.is_syllabus" in sql:
            actor,course_id,document,chunk,quote=params
            assert actor==ACTOR and course_id==COURSE and str(document)==DOC
            i=chunk.int-2000
            assert quote==PUBLIC_HELP[i][2]
            return Reply(None if self.mixed and i==0 else {"chunk_id":str(chunk)})
        if "ordinary_groq_find_consent" in sql:
            document,chunk,locale,qhash,xhash=params
            i=chunk.int-2000
            assert str(document)==DOC and locale=="en"
            _,question,quote=PUBLIC_HELP[i]
            exact=pg_chat._ordinary_payload_pin(question,locale,[self.rows[pg_chat.search_query(question)]])
            assert (qhash,xhash)==(exact.question_sha256,exact.quote_sha256)
            self.looked_for.append(i)
            return Reply({"epoch":SCOPE if self.consent and i in self.approved else None})
        raise AssertionError("unexpected query")


def setup(monkeypatch,proof_class="approved_public_nonpersonal"):
    from types import SimpleNamespace
    db=NativeReadFixture()
    now=int(time.time())
    writer=pg_chat._GroqWriter("qa-public-account","dpl_2000000000","b"*40,"a"*20,"c"*64,"gsk_test_mock")
    pin=pg_chat.ReleaseSequencePin(writer.deployment_id,1,1,now+60)
    grant=OrdinaryGroqGrant(writer.deployment_id,1,now+60,NOTICE,NOTICE_SHA256,proof_class,
      "1"*64,"2"*64,"3"*64,writer.tag,writer.key_digest)
    monkeypatch.setattr(pg_chat,"_ordinary_groq_writer",lambda:writer)
    monkeypatch.setattr(pg_chat,"_groq_consent_authority",lambda actor:(writer,pin,grant))
    @contextmanager
    def transaction(actor,consent=True):
        assert actor==ACTOR and consent is True
        yield db
    monkeypatch.setattr(pg_chat,"transaction",transaction)
    def never_send(*_args,**_kwargs): raise AssertionError("hint must never reserve or make a provider call")
    monkeypatch.setattr(pg_chat,"select_answer",never_send)
    monkeypatch.setattr(pg_chat,"admit",never_send)
    app=FastAPI()
    app.include_router(pg_chat.router)
    app.dependency_overrides[pg_chat.require_actor]=lambda:ACTOR
    @app.middleware("http")
    async def trace(request,call_next):
        request.state.request_id="test-safe"
        return await call_next(request)
    return TestClient(app),db


def uri(course=COURSE): return f"/courses/{course}/chat/groq-questions"


def test_exact_public_owned_course_returns_only_native_approved_questions(monkeypatch):
    client,db=setup(monkeypatch)
    response=client.get(uri())
    assert response.status_code==200
    assert response.json()["data"]=={"locale":"en","questions":[
        {"id":card[0],"question":card[1]} for card in PUBLIC_HELP[:2]
    ]}
    assert db.looked_for==[0,1,2]
    assert set(db.read)=={COURSE}
    assert DOC not in response.text and PUBLIC_HELP[0][2] not in response.text
    assert client.get(uri(OTHER_COURSE)).json()["data"]["questions"]==[]
    assert client.get(uri(FOREIGN)).status_code==404
    assert client.post(uri()).status_code==405
    assert client.get(uri()+"?question=arbitrary").status_code==422


def test_mixed_or_wrong_source_and_revoked_consent_do_not_advertise_hint(monkeypatch):
    client,db=setup(monkeypatch)
    db.mixed=True
    listed=client.get(uri()).json()["data"]["questions"]
    assert listed==[{"id":PUBLIC_HELP[1][0],"question":PUBLIC_HELP[1][1]}]
    assert 0 not in db.looked_for
    db.consent=False
    assert client.get(uri()).json()["data"]["questions"]==[]
    db.active=False
    db.read.clear()
    assert client.get(uri()).json()["data"]["questions"]==[]
    assert not db.read


def test_synthetic_grant_never_advertises_public_course_hints(monkeypatch):
    client,db=setup(monkeypatch,proof_class="synthetic_nonpersonal")
    assert client.get(uri()).json()["data"]["questions"]==[]
    assert not db.read and not db.looked_for
