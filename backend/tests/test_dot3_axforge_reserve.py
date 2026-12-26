"""Isolated Auto/public AxForge checks; all transport is in-process.

No real key, provider or DB. Native concurrency and RLS are independently
exercised by tools/full_syllabus/check_auto_public_bridge_postgres.py.
"""
import asyncio
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
import json
import socket
import time

import httpx
import pytest

from backend.app.data.assistant_auto_pin import AutoSourcePin
from backend.app.data.auto_chat_turns_pg import _child_fp, _child_payload, _fp
from backend.app.routes.v2.auto_turns import AutoQuestion
from backend.app.services.assistant import auto_public_axforge as lane
from backend.app.services.assistant import axforge_public_delivery as delivery
from backend.tests.test_axforge_public_bootstrap import make_bound
from backend.tests.test_axforge_public_delivery import case


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*_a, **_k):
        pytest.fail("Unexpected external socket")
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket.socket, "connect_ex", denied)


class Fixture:
    def __init__(self, question="What topics are covered in this course?", locale="en",
                 sections=None):
        self.env,self.source,self.grant=case(sections=sections)
        self.env.update({lane.GATE:lane.MODE,lane.AUTO_GATE:lane.AUTO_MODE})
        self.x=make_bound(self.source,self.grant,self.env)
        self.body=AutoQuestion(question=question,locale=locale,document_id=str(self.source.document))
        self.payload=_child_payload(self.body,self.source.document)
        self.pin=AutoSourcePin(self.source.actor,uuid4(),self.source.thread,uuid4(),
                              self.source.document,self.source.source_fingerprint,
                              _child_fp(self.source.thread,self.payload),broad_cf_only=True)
        self.key=uuid4()
        self.calls=[]
        self.receipt=uuid4()
        self.readiness={"ok":True}
        self.claim="newly_claimed"
        self.claim_error=False
        self.status_error=False
        self.status_rows=1
        self.settle_error=False
        self.actor=self.source.actor
        self.mono=time.monotonic
        self.now=time.time

    def positive_enabled(self):
        return self.env.get(delivery.GATE)==delivery.MODE

    def current(self,actor,thread):
        assert (actor,thread)==(str(self.actor),self.pin.thread)
        self.calls.append("current")
        return self.x

    def one(self,actor,sql,params,*,consent=True):
        assert actor==str(self.actor)
        if sql==lane._BRIDGE_READY_SQL:
            self.calls.append("preflight")
            if isinstance(self.readiness,Exception):
                raise self.readiness
            return self.readiness
        if "claim_auto_axforge_public" in sql:
            self.calls.append("claim")
            assert consent and params[:4]==(self.pin.turn,self.pin.thread,self.pin.child,self.pin.document)
            assert params[6:8]==(self.key,_fp(self.pin.thread,self.body))
            if self.claim_error:
                raise OSError("lost claim ACK")
            if self.claim!="newly_claimed":
                return {"result":self.claim,"operation_id":None,"operation_key":None,
                        "document_id":None,"source_fingerprint":None,"edition_id":None,
                        "canonical_sections":None,"consent_epoch":None}
            return self.x.row|{"result":"newly_claimed","operation_id":self.source.operation,
                               "operation_key":self.pin.child}
        if "auto_axforge_prior_admission" in sql:
            self.calls.append("prior")
            return {"state":"explicit_public_route_before_any_mark"}
        if "auto_axforge_mark_public" in sql:
            self.calls.append("mark")
            return {"result":"newly_marked","receipt":self.receipt,
                    "launch_not_after":datetime.now(timezone.utc)+timedelta(seconds=4)}
        if "live_axforge_public" in sql:
            self.calls.append("live")
            return {"ok":True}
        if "settle_axforge_public" in sql:
            self.calls.append(("settle",params[2],params[3],params[4]))
            assert params[:2]==(self.source.operation,self.receipt)
            assert not consent
            if self.settle_error:
                raise OSError("unknown settlement ACK")
            return {"state":params[2]}
        pytest.fail("Unexpected native call: "+sql)

    def platform(self,identity):
        return identity is self.x.identity

    @contextmanager
    def tx(self,actor,*,consent=True):
        assert actor==str(self.actor) and not consent
        yield self
        if self.status_error:
            raise OSError("lost status ACK")

    def execute(self,sql,params=()):
        if "SET LOCAL" in sql:
            return None
        assert "UPDATE smartcampus_private.auto_chat_turns" in sql
        assert "state='uncertain'" in sql and "budget='unknown'" in sql
        assert "question IS NOT NULL" in sql and "assistant_message_id IS NULL" in sql
        assert params==(self.pin.owner,self.pin.turn,self.pin.thread,self.pin.child,self.pin.document,
                        self.pin.source_fingerprint,self.pin.child_fingerprint,self.key,
                        _fp(self.pin.thread,self.body))
        self.calls.append("status")
        return SimpleNamespace(rowcount=self.status_rows)

    def run(self,error="assistant_provider_daily_limit",actor=None):
        return asyncio.run(lane.attempt(self,str(self.actor if actor is None else actor),
                                       self.pin,self.payload,self.body,self.key,error))


@pytest.mark.parametrize("name,value",[
    (lane.AUTO_GATE,None),(lane.AUTO_GATE,"1"),(lane.GATE,None),
    (delivery.GATE,None),("VERCEL_ENV","preview"),("VERCEL_TARGET_ENV","preview"),
])
def test_default_off_and_independent_gates(name,value):
    f=Fixture()
    if value is None:
        f.env.pop(name,None)
    else:
        f.env[name]=value
    assert f.run() is lane.Decision.LOCAL_ALLOWED
    assert f.calls==[]


@pytest.mark.parametrize("readiness",[None,{"ok":False},{"ok":1},OSError("catalog unavailable")])
def test_missing_or_unproved_held_bridge_skips_before_claim(readiness):
    f=Fixture()
    f.readiness=readiness
    assert f.run() is lane.Decision.LOCAL_ALLOWED
    assert f.calls==["current","preflight"]


@pytest.mark.parametrize("claim,ambiguous,expected",[
    ("bridge_unavailable",False,lane.Decision.LOCAL_ALLOWED),
    ("bridge_held",False,lane.Decision.HELD),
    ("newly_claimed",True,lane.Decision.HELD),
])
def test_only_definite_native_denial_can_allow_existing_local_lane(claim,ambiguous,expected):
    f=Fixture()
    f.claim=claim
    f.claim_error=ambiguous
    assert f.run() is expected
    assert f.calls==["current","preflight","claim"]


@pytest.mark.parametrize("question,locale",[
    ("What topics are covered in this course?","en"),
    ("Дай краткое саммари курса","ru"),
    ("Осы пәннің негізгі тақырыптары қандай?","kk"),
])
@pytest.mark.parametrize("fault",[429,500,503,"timeout"])
def test_actual_httpx_adapter_fault_retains_reserve_and_never_retries(monkeypatch,question,locale,fault):
    f=Fixture(question,locale)
    real_post=delivery._post
    wires=[]
    async def handler(request):
        assert str(request.url)=="https://api.axforge.ai/v1/chat/completions"
        raw=await request.aread()
        wires.append(raw)
        body=json.loads(raw)
        assert body["model"]=="qwen3.8-27b" and body["stream"] is False
        assert question not in raw.decode("ascii")
        assert str(f.source.actor).encode() not in raw
        assert str(f.source.document).encode() not in raw
        assert "Review tidal theory" in body["messages"][1]["content"]
        if fault=="timeout":
            raise httpx.ReadTimeout("simulated after possible send",request=request)
        return httpx.Response(fault,json={"fixture":"not a usage receipt"})
    async def post(sealed,body,seconds,transport,valid):
        assert transport is None
        return await real_post(sealed,body,seconds,httpx.MockTransport(handler),valid)
    monkeypatch.setattr(delivery,"_post",post)
    assert f.run() is lane.Decision.HELD
    assert f.calls.count("mark")==1 and f.calls.count("claim")==1 and len(wires)==1
    assert f.calls[-2:]==[("settle","uncertain",None,None),"status"]


@pytest.mark.parametrize("status_error,settle_error,rows,expected_status",[
    (True,False,1,1),(False,False,0,1),(False,True,1,0),
])
def test_commit_uncertainty_or_race_never_retries_or_creates_local_pair(
        monkeypatch,status_error,settle_error,rows,expected_status):
    f=Fixture()
    f.status_error,f.settle_error,f.status_rows=status_error,settle_error,rows
    async def post(*_):
        return delivery.WireReply(503,delivery_uncertain=True)
    monkeypatch.setattr(delivery,"_post",post)
    assert f.run() is lane.Decision.HELD
    assert f.calls.count("mark")==1 and f.calls.count(("settle","uncertain",None,None))==1
    assert f.calls.count("status")==expected_status


@pytest.mark.parametrize("error",["assistant_timeout","assistant_delivery_uncertain","assistant_invalid_output"])
def test_prior_provider_uncertain_or_invalid_is_not_new_axforge_authority(error):
    f=Fixture()
    assert f.run(error) is lane.Decision.HELD
    assert not f.calls


def test_wrong_actor_or_private_input_never_claims():
    f=Fixture()
    assert f.run(actor=uuid4()) is lane.Decision.HELD
    assert not f.calls
    f=Fixture("Give me a brief overview of this course and my student ID","en")
    assert f.run() is lane.Decision.LOCAL_ALLOWED
    assert not f.calls
    f=Fixture()
    f.x.row["consent_notice_sha"]="changed"
    assert f.run() is lane.Decision.LOCAL_ALLOWED
    assert f.calls==["current"]


@pytest.mark.parametrize("locale,question",[
    ("en","What topics are covered in this course?"),
    ("ru","Дай краткое саммари курса"),
    ("kk","Осы пәннің негізгі тақырыптары қандай?"),
])
def test_real_synthetic_native_pdf_exact_literal_citations(locale,question):
    from hashlib import sha256
    from backend.app.services.document_ingestion import ingest_document
    from backend.app.services.assistant.context import assemble_context
    from test_full_syllabus_ingestion_fixtures import native_pdf,PDF
    sections=dict(objective="Study the coastal ecosystem using observation.",
                  assessment="The final examination contributes forty percent.",
                  submission="Submit the fictional report before May.",
                  deliverable="Deliver a documented field experiment.")
    fixture=Fixture(question,locale,sections=sections)
    data=native_pdf(tuple((value,) for value in sections.values()))
    ingested=ingest_document(data,"synthetic.pdf",PDF,include_source_proof=True)
    assert [text for _,text in ingested.chunks]==list(sections.values())
    digest=sha256(data).hexdigest()
    assert ingested.source_proof=={"version":1,"format":"pdf","source_sha256":digest,
                                  "pages":["native_text"]*4}
    rows=tuple(dict(chunk_id=uuid4(),chunk_index=i,locator=loc,excerpt=text)
               for i,(loc,text) in enumerate(ingested.chunks))
    live=assemble_context(fixture.source.document,rows,source_sha256=digest,
          expected_chunk_count=4,expected_text_sha256=sha256("\n".join(sections.values()).encode()).hexdigest(),
          source_format="pdf",source_page_count=4,source_proof=ingested.source_proof,require_extraction_proof=True)
    source=replace(fixture.source,source_fingerprint=live.fingerprint)
    assert lane.public_intent(fixture.payload)=="summary"
    wire=delivery.compile_public_wire(fixture.grant,source,intent="summary",language=locale)
    assert wire and question not in wire.content.decode("ascii")
    body={"model":"qwen3.8-27b","usage":{"prompt_tokens":170,"completion_tokens":16,"total_tokens":186},
          "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":'{"slots":["S1","S2","S3","S4"]}'}}]}
    checked=delivery.certify_response(delivery.WireReply(200,body),wire)
    answer=delivery.prepare_public_history(checked,source,wire,live,locale)
    assert answer and answer.status=="grounded" and len(answer.citations)==4
    by_id={span.chunk_id:span for span in live.spans}
    assert {by_id[c.chunk_id].excerpt[c.quote_start:c.quote_end] for c in answer.citations}==set(sections.values())
    assert delivery.prepare_public_history(checked,source,wire,replace(live,document_id=uuid4()),locale) is None


def test_real_synthetic_docx_not_native_public_pdf_even_if_readable():
    from hashlib import sha256
    from backend.app.services.document_ingestion import ingest_document
    from backend.app.services.assistant.context import assemble_context,ContextError
    from test_full_syllabus_ingestion_fixtures import mixed_word_table,DOCX
    data=mixed_word_table()
    ingested=ingest_document(data,"synthetic.docx",DOCX,include_source_proof=True)
    # DOCX may work with local/other authorized modes, but not this public
    # AxForge edition contract. Its absence isn't OCR or parser failure.
    assert ingested.chunks and ingested.source_proof is None and ingested.file_format=="docx"
    rows=[dict(chunk_id=uuid4(),chunk_index=i,locator=loc,excerpt=text)
          for i,(loc,text) in enumerate(ingested.chunks)]
    with pytest.raises(ContextError):
        assemble_context(uuid4(),rows,source_sha256=sha256(data).hexdigest(),
            expected_chunk_count=len(rows),
            expected_text_sha256=sha256("\n".join(row["excerpt"] for row in rows).encode()).hexdigest(),
            source_format="docx",source_page_count=None,source_proof=None,require_extraction_proof=True)


def test_gate_revoked_at_preflight_never_claims():
    f=Fixture()
    original=f.one
    def one(actor,sql,args,**kwargs):
        result=original(actor,sql,args,**kwargs)
        if sql==lane._BRIDGE_READY_SQL:
            f.env.pop(lane.AUTO_GATE)
        return result
    f.one=one
    assert f.run() is lane.Decision.LOCAL_ALLOWED
    assert f.calls==["current","preflight"]


def test_gate_revoked_between_claim_and_mark_only_native_cancel(monkeypatch):
    f=Fixture()
    original=f.one
    def one(actor,sql,args,**kwargs):
        result=original(actor,sql,args,**kwargs)
        if "claim_auto_axforge_public" in sql and sql!=lane._BRIDGE_READY_SQL:
            f.env.pop(lane.AUTO_GATE)
        return result
    f.one=one
    async def cancel(actor,op,guard):
        assert actor==str(f.actor) and op==f.source.operation
        assert guard==f.x.guard
        f.calls.append("native_cancel")
        return "cancelled"
    f.cancel_before_mark=cancel
    def local(writer):
        assert writer.local_terminal==lane.KNOWN_CANCELLED
        f.calls.append("local_native_proof")
        return True
    monkeypatch.setattr(lane.AutoPublicWriter,"close_local",local)
    assert f.run() is lane.Decision.COMMITTED
    assert f.calls==["current","preflight","claim","native_cancel","local_native_proof"]


def test_gate_revoked_after_mark_retains_hold_and_never_posts(monkeypatch):
    f=Fixture()
    original=f.one
    def one(actor,sql,args,**kwargs):
        result=original(actor,sql,args,**kwargs)
        if "auto_axforge_mark_public" in sql and sql!=lane._BRIDGE_READY_SQL:
            f.env.pop(lane.AUTO_GATE)
        return result
    f.one=one
    async def forbidden(*_):
        pytest.fail("Gate revoked after physical mark; no network permitted")
    monkeypatch.setattr(delivery,"_post",forbidden)
    assert f.run() is lane.Decision.HELD
    assert f.calls.count("mark")==1
    assert f.calls[-2:]==[("settle","uncertain",None,None),"status"]
