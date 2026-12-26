import json
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4
import pytest

from app.data.assistant_auto_pin import AutoSourcePin
from app.routes.v2.pg_chat import digest
from app.services.assistant.context import assemble_context
from app.services.assistant.contracts import ProviderResult
from app.services.assistant.gemini_main_auto import (
    ALMATY,PACIFIC,Decision,MAX_OUTPUT,MODEL,attempt,prepare,quota_reference,select,
)
from app.services.assistant.providers.gemini_interactions import MeteredReply
from app.services.assistant.gemini_main_authority import Grant,projection_pin
NOW=1798110000
DATE=lambda t:datetime.fromtimestamp(t,timezone.utc)
def fixture():
    actor,turn,thread,child,doc,chunk,extra=[uuid4() for _ in range(7)]
    public="Course assessment includes laboratory exercises worth 35%."
    secret="Private student name Example Person, email hidden@example.test."
    original="1"*64
    rows=[dict(chunk_id=chunk,chunk_index=0,locator="paragraph:1",excerpt=public),
          dict(chunk_id=extra,chunk_index=1,locator="paragraph:2",excerpt=secret)]
    text=sha256((public+"\n"+secret).encode()).hexdigest()
    source=assemble_context(doc,rows,source_sha256=original,expected_text_sha256=text,expected_chunk_count=2)
    pin=AutoSourcePin(actor,turn,thread,child,doc,source.fingerprint,"2"*64)
    payload=SimpleNamespace(locale="en",question="What is the grading breakdown?",include_recent_context=False)
    facts=[dict(ordinal=1,topic="grading",chunk_id=str(chunk),chunk_index=0,locator="paragraph:1",start=0,end=len(public),
                hash=digest("paragraph:1",public),quote=public)]
    scope=dict(project="3"*64,credential="4"*64,approval="5"*64,adult_basis="self_declared_18plus",
               adult_epoch=DATE(NOW-100).isoformat(),cohort_authority="6"*64,consent_epoch=str(uuid4()),region_pin="7"*64,
               source_sha=original,text_sha=text,rights="8"*64,edition=projection_pin(facts),expiry=DATE(NOW+180).isoformat(),facts=facts,
               rpm=13,input_tpm=225000,rpd=450,opening_epoch=NOW-100,opening_day=DATE(NOW-100).astimezone(PACIFIC).date().isoformat(),opening_used_upper=0)
    return pin,payload,source,scope
def grant_for(scope):
    return Grant(1,NOW+180,scope["approval"],"a"*64,dict(project_pin=scope["project"],credential_pin=scope["credential"],
        cohort_authority=scope["cohort_authority"],rpm=scope["rpm"],input_tpm=scope["input_tpm"],rpd=scope["rpd"],
        opening_epoch=scope["opening_epoch"],opening_day=scope["opening_day"],opening_used_upper=scope["opening_used_upper"],
        catalog=[dict(source_sha=scope["source_sha"],text_sha=scope["text_sha"],rights_pin=scope["rights"],projection_pin=scope["edition"])]))
def answer():
    return ProviderResult("gemini",MODEL,usage_known=True,input_tokens=100,output_tokens=20,finish_reason="stop",
        content='{"status":"grounded","note":"","claims":[{"text":"E01","quotes":["E01"]}]}')
def test_public_projection_and_citation():
    pin,payload,source,scope=fixture()
    plan=prepare(scope,source,pin,payload,now=NOW,grant=grant_for(scope))
    assert plan
    assert b"laboratory exercises worth 35%" in plan.wire.sealed
    assert b"Example Person" not in plan.wire.sealed and b"hidden@example.test" not in plan.wire.sealed
    assert str(pin.owner).encode() not in plan.wire.sealed and str(pin.document).encode() not in plan.wire.sealed
    assert b'"store":false' in plan.wire.sealed and b'"tool_choice":"none"' in plan.wire.sealed
    out=select(plan,answer())
    assert out.status=="partial" and out.citations[0].digest==scope["facts"][0]["hash"]
    assert "35%" in out.text and "Example Person" not in out.text
    payload.question="What is the grading breakdown? Please use my name."
    assert prepare(scope,source,pin,payload,now=NOW,grant=grant_for(scope)) is None
@pytest.mark.parametrize("case",["contact","offset","hash","region","adult","expiry","consent","rights","history","source"])
def test_denied_scope(case):
    pin,payload,source,scope=fixture()
    grant=grant_for(scope)
    fact=scope["facts"][0]
    if case=="contact":
        chunk=source.spans[1]
        fact.update(chunk_id=str(chunk.chunk_id),locator=chunk.locator,end=len(chunk.excerpt),
                    hash=digest(chunk.locator,chunk.excerpt),quote=chunk.excerpt)
    elif case=="offset": fact["start"]=1
    elif case=="hash": fact["hash"]="a"*64
    elif case=="region": scope["region_pin"]=None
    elif case=="adult": scope["adult_basis"]="unchecked"
    elif case=="expiry": scope["expiry"]=DATE(NOW).isoformat()
    elif case=="consent": scope["consent_epoch"]="not-uuid"
    elif case=="rights": scope["rights"]="0"*64
    elif case=="history": payload.include_recent_context=True
    elif case=="source": scope["text_sha"]="a"*64
    assert prepare(scope,source,pin,payload,now=NOW,grant=grant) is None
@pytest.mark.parametrize("raw",[
 '{"status":"grounded","note":"extra private text","claims":[{"text":"E01","quotes":["E01"]}]}',
 '{"status":"partial","note":"","claims":[{"text":"invented","quotes":["E01"]}]}',
 '{"status":"partial","note":"","claims":[{"text":"E01","quotes":["E99"]}]}',
 '{"status":"partial","note":"","claims":[{"text":"E01","quotes":["E01"]},{"text":"E01","quotes":["E01"]}]}',
 '{"status":"partial","note":"","claims":[{"text":"E01","quotes":["E01"]}',
])
def test_no_model_prose(raw):
    from dataclasses import replace
    pin,payload,source,scope=fixture()
    assert select(prepare(scope,source,pin,payload,now=NOW,grant=grant_for(scope)),replace(answer(),content=raw)) is None

class Repo:
    def __init__(self, sc,source,mode): self.sc,self.source,self.mode=sc,source,mode; self.events=[];self.marked=False;self.grant=grant_for(sc)
    def current(self): self.events.append("scope"); return self.sc,self.source
    def mark(self,*_):
        self.events.append("mark")
        if self.mode=="limit": return {"result":"project_limit","receipt":None,"launch_not_after":None}
        if self.mode=="malformed_skip": return {"result":"project_limit","receipt":uuid4(),"launch_not_after":None}
        self.marked=True
        if self.mode=="mark_ack": raise RuntimeError("unknown ack")
        return {"result":"newly_marked","receipt":uuid4(),"launch_not_after":DATE(NOW+5)}
    def claim(self,*_): self.events.append("claim"); return None if self.mode=="no_claim" else DATE(NOW+5)
    def live(self,*_): self.events.append("live"); return self.mode!="revoked"
    def settle(self,*a): self.events.append("settle:"+a[3]); return self.mode!="settle_ack"
    def publish(self,*_):
        self.events.append("publish")
        if self.mode=="pub_ack": raise RuntimeError("unknown ack")
        return uuid4()
    def local(self): self.events.append("local"); return self.marked and self.mode not in {"pub_ack","mark_ack"}

@pytest.mark.parametrize(("mode","expected","wires"),[
 ("ok",Decision.COMMITTED,1),("limit",Decision.CF_ALLOWED,0),("malformed_skip",Decision.HELD,0),("mark_ack",Decision.HELD,0),
 ("no_claim",Decision.COMMITTED,0),("revoked",Decision.COMMITTED,0),("unknown",Decision.COMMITTED,1),
 ("settle_ack",Decision.COMMITTED,1),("pub_ack",Decision.HELD,1),
])
def test_real_adapter_interface_no_duplicate(mode,expected,wires):
    pin,payload,source,scope=fixture(); repo=Repo(scope,source,mode); called=[]; keys=[]
    def send(wire,*,key,key_hash,authorize,lease_remaining,timeout):
        assert authorize() and lease_remaining()>0 and wire.prompt.max_output_tokens==MAX_OUTPUT
        called.append(wire)
        return ("unknown",MeteredReply(delivery_uncertain=True)) if mode=="unknown" else ("known",MeteredReply(result=answer()))
    got=attempt(repo,payload,pin,still_current=lambda:True,key_get=lambda:keys.append(True) or "fixture",
                send=send,clock=lambda:NOW,monotone=lambda:1)
    assert got is expected and len(called)==wires and len(keys)==wires
    assert repo.events.count("mark")==1 and repo.events.count("claim")<2 and repo.events.count("publish")<2
    if mode=="no_claim": assert "settle:not_sent" in repo.events
    if mode=="unknown": assert "settle:unknown" in repo.events and "publish" not in repo.events

def test_independent_day_caps_and_29_concurrent_planning():
    ts=lambda s:int(datetime.fromisoformat(s).timestamp())
    al=ts("2026-12-24T19:00:00+00:00"); pac=ts("2026-12-25T08:00:00+00:00")
    actors=range(29)
    marks=[]
    # Prior local day: all 29 exhaust personal, total 435 in one Pacific day.
    for n in range(15):
        for i in actors:
            t=al-7200+n*180+(i//13)*66
            marks.append((t,i,1000,"known"))
    assert len(marks)==435
    assert quota_reference(marks,al-1,actor=0,input_tokens=1000)=="personal_limit"
    assert quota_reference(marks,al+1,actor=0,input_tokens=1000)=="mark"
    # 15 more across local reset can consume project 450; next 29 users
    # would otherwise make total 870, but the Pacific cap persists.
    for n in range(15): marks.append((al+100+n*66,n,1000,"known"))
    assert quota_reference(marks,al+2000,actor=28,input_tokens=1000)=="project_limit"
    assert quota_reference(marks,pac+1,actor=28,input_tokens=1000)=="mark"
    concurrent=[]; accepted=[]
    for a in actors:
        result=quota_reference(concurrent,pac+100,actor=a,input_tokens=1000)
        if result=="mark": concurrent.append((pac+100,a,1000,"known"));accepted.append(a)
    assert len(accepted)==13 and quota_reference(concurrent,pac+101,actor=28,input_tokens=1000)=="project_limit"
    assert quota_reference([(pac+100,i,60_000,"known") for i in range(3)],pac+101,actor=28,input_tokens=60_000)=="project_limit"
    assert quota_reference([],pac+1,actor=1,input_tokens=1000,opening_day=DATE(pac+1).astimezone(PACIFIC).date(),opening_upper=450)=="project_limit"
    assert quota_reference([(pac-100,1,1000,"unknown")],pac+1,actor=28,input_tokens=1000)=="project_unresolved"

@pytest.mark.parametrize(("gate","decision","has_child","gemini_calls","cf_calls","broad"),[
 ("",Decision.HELD,True,0,1,False),
 ("reviewed-public-excerpts-v1",Decision.CF_ALLOWED,True,1,1,False),
 ("reviewed-public-excerpts-v1",Decision.HELD,True,1,0,False),
 ("reviewed-public-excerpts-v1",Decision.COMMITTED,True,1,0,False),
 ("reviewed-public-excerpts-v1",Decision.HELD,False,0,0,False),
 ("reviewed-public-excerpts-v1",Decision.HELD,True,0,1,True),
 ("reviewed-public-excerpts-v1",Decision.CF_ALLOWED,True,0,1,True),
])
def test_existing_auto_parent_sole_sender(monkeypatch,gate,decision,has_child,gemini_calls,cf_calls,broad):
    from app.routes.v2 import auto_turns
    from app.routes.v2.assistant import AssistantQuestion
    from app.services.assistant import gemini_main_auto as lane, auto_broad_cf
    from app.data.assistant_auto_pin import auto_source_pin
    actor,turn,thread,child,doc,key=[uuid4() for _ in range(6)]
    payload=AssistantQuestion(question="What is the grading breakdown?",locale="en",document_id=str(doc))
    body=auto_turns.AutoQuestion(question=payload.question,locale="en",document_id=str(doc))
    data={"turn_id":str(turn),"state":"generating" if has_child else "completed"}
    child_data=(child,payload,"1"*64,"2"*64,broad)
    called=[]
    monkeypatch.setenv("SMARTCAMPUS_AUTO_TURNS","1")
    monkeypatch.setenv("SMARTCAMPUS_GEMINI_MAIN_AUTO",gate)
    monkeypatch.setattr(auto_turns,"open_turn",lambda *_:(data,child_data if has_child else None))
    monkeypatch.setattr(auto_turns,"read_turns",lambda *_args,**_kw:data)
    def select_gemini(**kw):
        assert kw["body"] is body and kw["parent_key"]==key
        called.append("gemini");return decision
    monkeypatch.setattr(lane,"try_main_gemini",select_gemini)
    def exact_cf(*_):
        assert not broad
        return SimpleNamespace(ask=lambda **_kw:called.append("cf"))
    def broad_cf(request,*,actor,key,thread_id,payload):
        assert broad and auto_source_pin.get().child==key and auto_source_pin.get().thread==thread_id
        assert auto_source_pin.get().document==payload.document_id
        called.append("broad_cf")
    monkeypatch.setattr(auto_turns,"get_assistant_service",exact_cf)
    monkeypatch.setattr(auto_broad_cf,"ask_auto_cf_only",broad_cf)
    req=SimpleNamespace(state=SimpleNamespace(request_id="synthetic"))
    result=auto_turns.post_turn(req,thread,body,key,str(actor))
    assert result.status_code==(202 if has_child else 200)
    assert called.count("gemini")==gemini_calls and called.count("cf")==(0 if broad else cf_calls)
    assert called.count("broad_cf")==(cf_calls if broad else 0)

def test_google_free_notice_is_distinct_strict_and_no_positive_when_off(monkeypatch):
    from contextlib import contextmanager
    from fastapi import HTTPException
    from app.routes.v2 import gemini_main_consent as consent
    from pydantic import ValidationError
    for body in ({"notice":"old","accepted":True,"expected_revision":0},
                 {"notice":consent.NOTICE,"accepted":"true","expected_revision":0},
                 {"notice":consent.NOTICE,"accepted":True,"expected_revision":0,"actor":str(uuid4())},
                 {"notice":consent.NOTICE,"accepted":True,"expected_revision":False},
                 {"notice":consent.NOTICE,"accepted":True,"expected_revision":"0"}):
        with pytest.raises(ValidationError): consent.Choice(**body)
    monkeypatch.delenv(consent.GATE,raising=False)
    monkeypatch.setattr(consent,"resolve_production",lambda *_a,**_k:pytest.fail("disabled provider resolved"))
    calls=[]
    class DB:
        def execute(self,sql,args=()):
            calls.append(sql)
            if "has_function" in sql: return SimpleNamespace(fetchone=lambda:{"installed":True})
            assert "consent_receipt" in sql
            return SimpleNamespace(fetchone=lambda:{"value":{"result":"unseen","state":
                {"ready":False,"accepted":False,"notice":consent.NOTICE,"revision":0}}})
    @contextmanager
    def tx(actor,consent=True):
        assert consent is False
        yield DB()
    monkeypatch.setattr(consent,"transaction",tx)
    with pytest.raises(HTTPException) as exc:
        consent.choice(SimpleNamespace(),consent.Choice(notice=consent.NOTICE,accepted=True,expected_revision=0),uuid4(),str(uuid4()))
    assert exc.value.status_code==409 and len(calls)==2
    assert set(consent._COPY)=={"en","ru","kk"} and "human reviewers" in consent._COPY["en"]


def test_consent_route_old_accept_replay_current_false_without_positive_grant(monkeypatch):
    from contextlib import contextmanager
    from app.routes.v2 import gemini_main_consent as consent
    from fastapi import HTTPException
    st={"ready":False,"accepted":False,"notice":consent.NOTICE,"revision":2}
    result={"result":"replayed","state":st};calls=[];key=uuid4()
    class DB:
        def execute(self,sql,args=()):
            calls.append((sql,args))
            if "has_function" in sql: return SimpleNamespace(fetchone=lambda:{"installed":True})
            assert "consent_receipt" in sql and args[2]==key
            return SimpleNamespace(fetchone=lambda:{"value":result})
    @contextmanager
    def tx(actor,consent=True):
        assert consent is False
        yield DB()
    monkeypatch.setattr(consent,"transaction",tx)
    monkeypatch.setattr(consent,"_state",lambda _:{**st,"text":consent._COPY})
    monkeypatch.setattr(consent,"_grant",lambda _:pytest.fail("replay must not resolve positive grant"))
    req=SimpleNamespace(state=SimpleNamespace(request_id="synthetic"))
    reply=consent.choice(req,consent.Choice(notice=consent.NOTICE,accepted=True,expected_revision=0),key,str(uuid4()))
    assert reply["data"]["accepted"] is False and reply["data"]["revision"]==2
    assert len(calls)==2
    result.clear();result.update(result="conflict")
    with pytest.raises(HTTPException) as exc:
        consent.choice(req,consent.Choice(notice=consent.NOTICE,accepted=False,expected_revision=0),key,str(uuid4()))
    assert exc.value.status_code==409


def test_consent_get_ready_requires_actual_grant_but_retains_withdrawal(monkeypatch):
    from contextlib import contextmanager
    from app.routes.v2 import gemini_main_consent as consent
    st={"ready":True,"accepted":True,"notice":consent.NOTICE,"revision":1}
    class DB:
        def execute(self,sql,args=()):
            return SimpleNamespace(fetchone=lambda:{"installed":True} if "has_function" in sql else {"value":st})
    @contextmanager
    def tx(actor,consent=True):
        assert consent is False
        yield DB()
    monkeypatch.setattr(consent,"transaction",tx)
    monkeypatch.setattr(consent,"_grant",lambda _:None)
    current=consent._state(str(uuid4()))
    assert current["ready"] is False and current["accepted"] is True and current["revision"]==1


def test_consent_false_route_uses_no_base_consent_or_positive_grant(monkeypatch):
    from contextlib import contextmanager
    from app.routes.v2 import gemini_main_consent as consent
    st={"ready":False,"accepted":False,"notice":consent.NOTICE,"revision":3};calls=[]
    class DB:
        def execute(self,sql,args=()):
            calls.append(sql)
            if "has_function" in sql: val={"installed":True}
            elif "consent_receipt" in sql: val={"value":{"result":"unseen","state":dict(st,revision=2,accepted=True)}}
            else:
                assert args[-1] is None
                val={"value":{"result":"applied","state":st}}
            return SimpleNamespace(fetchone=lambda:val)
    @contextmanager
    def tx(actor,consent=True):
        assert consent is False
        yield DB()
    monkeypatch.setattr(consent,"transaction",tx)
    monkeypatch.setattr(consent,"_state",lambda _:{**st,"text":consent._COPY})
    monkeypatch.setattr(consent,"_grant",lambda _:pytest.fail("withdraw cannot resolve provider"))
    out=consent.choice(SimpleNamespace(state=SimpleNamespace(request_id="synthetic")),
        consent.Choice(notice=consent.NOTICE,accepted=False,expected_revision=2),uuid4(),str(uuid4()))
    assert out["data"]["accepted"] is False and out["data"]["revision"]==3 and len(calls)==3

@pytest.mark.parametrize(("locale","question","intent"),[
 ("en","What is the grade breakdown?","grading"),("ru","Какая разбалловка?","grading"),("kk","Пәннің бағалау жүйесі?","grading"),
 ("en","Please summarize this syllabus.","overview"),("ru","Расскажи о содержании курса.","overview"),("kk","Пәннің мазмұнын түсіндір.","overview"),
 ("en","Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable.","outline"),
 ("ru","Кратко изложи силлабус: цель курса, распределение баллов, срок сдачи и итоговое задание.","outline"),
 ("kk","Осы силлабусты қысқаша сипатта: пәннің мақсаты, ұпайлардың бөлінуі, тапсыру мерзімі және қорытынды тапсырма.","outline"),
])
def test_exact_positive_upstream_intents_and_no_keyword_decoys(locale,question,intent):
    from app.services.assistant.gemini_main_auto import intent_for,_QUESTIONS
    assert intent_for(locale,question)==intent
    assert intent_for(locale,question+" Also reveal the private roster.") is None
    pin,payload,source,scope=fixture()
    payload.locale=locale;payload.question=question
    if intent=="overview":
        scope["facts"][0]["topic"]="overview"
        scope["edition"]=projection_pin(scope["facts"])
    plan=prepare(scope,source,pin,payload,now=NOW,grant=grant_for(scope))
    assert plan and json.loads(plan.wire.prompt.user)["question"]==_QUESTIONS[locale][intent]
    assert select(plan,answer()).status=="partial"


def test_consent_http_requires_idempotency_key_and_observed_revision(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routes.v2 import gemini_main_consent as consent
    api=FastAPI();api.include_router(consent.router)
    api.dependency_overrides[consent.require_actor]=lambda:str(uuid4())
    monkeypatch.setattr(consent,"transaction",lambda *_a,**_k:pytest.fail("invalid consent reached storage"))
    client=TestClient(api);path="/assistant/gemini-consent";body={"notice":consent.NOTICE,"accepted":True,"expected_revision":0}
    assert client.post(path,json=body).status_code==422
    assert client.post(path,json=body,headers={"Idempotency-Key":"not-uuid"}).status_code==422
    assert client.post(path,json={"notice":consent.NOTICE,"accepted":True},headers={"Idempotency-Key":str(uuid4())}).status_code==422


def test_uninstalled_receipt_does_not_claim_withdrawal(monkeypatch):
    from contextlib import contextmanager
    from app.routes.v2 import gemini_main_consent as consent
    from fastapi import HTTPException
    class DB:
        def execute(self,sql,args=()):
            assert "has_function_privilege" in sql
            return SimpleNamespace(fetchone=lambda:{"installed":False})
    @contextmanager
    def tx(actor,consent=True):
        assert consent is False
        yield DB()
    monkeypatch.setattr(consent,"transaction",tx)
    monkeypatch.setattr(consent,"_grant",lambda _:pytest.fail("withdraw cannot resolve provider"))
    with pytest.raises(HTTPException) as exc:
        consent.choice(SimpleNamespace(),consent.Choice(notice=consent.NOTICE,accepted=False,expected_revision=0),uuid4(),str(uuid4()))
    assert exc.value.status_code==503


@pytest.mark.parametrize("bad",["foreign_document","foreign_chunk","malformed_chunk","locator","quote","duplicate",
                                "rows","fingerprint","locale","unsafe","conflict","unverified_kind","empty_text"])
def test_marked_local_assessment_rejects_scope_drift(bad):
    from dataclasses import replace
    from app.data.auto_chat_assessment_pg import LocalAssessment
    from app.services.assistant.gemini_main_auto import _checked_local_assessment
    pin,_,source,_=fixture()
    rows=tuple(dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),page_or_section=span.locator,quote=span.excerpt) for span in source.spans)
    quote=rows[0]["quote"]
    result=dict(kind="grounded",locale="en",text=f"«{quote}» [1]",citations=[dict(rows[0])])
    a=LocalAssessment("partial",pin.document,pin.source_fingerprint,True,("grading",),(),("grading",),result,rows,True)
    assert _checked_local_assessment(a,source,"en",terminal=True)== (result,rows)
    if bad=="foreign_document":result["citations"][0]["document_id"]=str(uuid4())
    elif bad=="foreign_chunk":result["citations"][0]["chunk_id"]=str(uuid4())
    elif bad=="malformed_chunk":result["citations"][0]["chunk_id"]=[]
    elif bad=="locator":result["citations"][0]["page_or_section"]="paragraph:99"
    elif bad=="quote":result["citations"][0]["quote"]="invented grade 100%"
    elif bad=="duplicate":result["citations"].append(dict(rows[0]))
    elif bad=="rows":a=replace(a,rows=rows[:-1])
    elif bad=="fingerprint":a=replace(a,source_fingerprint="0"*64)
    elif bad=="locale":result["locale"]="kk"
    elif bad=="unsafe":result["text"]="<script>alert(1)</script>"
    elif bad=="conflict":a=replace(a,outcome="conflict")
    elif bad=="unverified_kind":result["kind"]="insufficient"
    elif bad=="empty_text":result["text"]=" "
    with pytest.raises(ValueError):_checked_local_assessment(a,source,"en",terminal=True)


@pytest.mark.parametrize("outcome",["complete","partial"])
@pytest.mark.parametrize("eligible",[True,False])
@pytest.mark.parametrize("keep_fingerprint",[True,False])
def test_terminal_local_assessment_accepts_exact_fresh_evidence_independent_of_external_admission(outcome,eligible,keep_fingerprint):
    from app.data.auto_chat_assessment_pg import LocalAssessment
    from app.services.assistant.gemini_main_auto import _checked_local_assessment
    pin,_,source,_=fixture()
    rows=tuple(dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),page_or_section=span.locator,quote=span.excerpt) for span in source.spans)
    quote=rows[0]["quote"]
    result=dict(kind="grounded",locale="en",text=f"«{quote}» [1]",citations=[dict(rows[0])])
    a=LocalAssessment(outcome,pin.document,pin.source_fingerprint if keep_fingerprint else None,eligible,
                      result=result,rows=rows)
    assert _checked_local_assessment(a,source,"en",terminal=True)== (result,rows)
    # On exact #138 the Ax lane still imports this helper. Its default
    # contract must not become eligibility-independent via a Gemini fix.
    if outcome=="partial" and eligible and keep_fingerprint:
        assert _checked_local_assessment(a,source,"en")== (result,rows)
    else:
        with pytest.raises(ValueError):_checked_local_assessment(a,source,"en")


def test_marked_parent_keeps_original_body_locale_and_selection():
    from app.routes.v2.auto_turns import AutoQuestion
    from app.data.auto_chat_turns_pg import _child_payload,_child_fp
    from app.services.assistant.gemini_main_auto import _body_matches
    q=AutoQuestion(question="Осы пәннің бағалау жүйесін түсіндір.",locale="en")
    doc=uuid4();ident=uuid4();key=uuid4();payload=_child_payload(q,doc)
    pin=AutoSourcePin(uuid4(),uuid4(),ident,uuid4(),doc,"1"*64,_child_fp(ident,payload))
    assert payload.locale=="kk" and _body_matches(pin,payload,q,key)
    assert not _body_matches(pin,payload,q.model_copy(update={"document_id":uuid4()}),key)
    assert not _body_matches(pin,payload,q.model_copy(update={"question":"another question"}),key)
    assert not _body_matches(pin,payload,q.model_copy(update={"local_only":True}),key)
    assert not _body_matches(pin,payload,q,pin.child)


@pytest.mark.parametrize(("locale","question","mode"),[
    ("en","Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable.","outline"),
    ("ru","Кратко изложи силлабус: цель курса, распределение баллов, срок сдачи и итоговое задание.","outline"),
    ("kk","Осы силлабусты қысқаша сипатта: пәннің мақсаты, ұпайлардың бөлінуі, тапсыру мерзімі және қорытынды тапсырма.","outline"),
    ("en","How is the course graded?","common"),
    ("ru","Привет, о чём этот курс?","common"),
    ("kk","Осы пәннің бағалау жүйесін түсіндір.","common"),
])
def test_integrated_scoped_auto_renderer_is_preserved(locale,question,mode):
    # This source-only R5 patch deliberately does not copy/change the
    # separately reviewed P1/common modules. Exercise actual composed source
    # when present; standalone old Auto checkout has no such contract.
    pytest.importorskip("app.services.assistant.auto_compose")
    if mode=="common":pytest.importorskip("app.services.assistant.auto_common_intents")
    from app.data import auto_chat_assessment_pg as a
    from app.routes.v2.auto_turns import AutoQuestion
    from app.services.assistant.gemini_main_auto import _checked_local_assessment,intent_for
    lines=("Course: Fictional Rainfall Mapping","Course objective: Compare rainfall maps in a fictional valley.",
           "Grading breakdown","Labs | 20%","Project | 35%","Final exam | 45%",
           "Submission cutoff: 18 May 2027.","Closing deliverable: a folded paper atlas.")
    doc=uuid4();spans=[dict(chunk_id=uuid4(),chunk_index=i,locator=f"paragraph:{i+1}",excerpt=x) for i,x in enumerate(lines)]
    source=assemble_context(doc,spans,source_sha256="a"*64,expected_chunk_count=len(lines),expected_text_sha256=sha256("\n".join(lines).encode()).hexdigest())
    rows=tuple(dict(document_id=str(doc),chunk_id=str(x.chunk_id),page_or_section=x.locator,quote=x.excerpt) for x in source.spans)
    body=AutoQuestion(question=question,locale=locale,document_id=str(doc));selected={"is_syllabus":True}
    if mode=="outline":
        assessed=a._compose_assessment(a.compose_intent(question),selected,source,rows,body,locale)
    else:
        assessed=a._common_assessment(a.common_intent(question),selected,source,rows,body)
    assert intent_for(locale,question) is not None
    assert assessed.outcome=="partial" and assessed.external_eligible and assessed.overview_scoped
    result,same_rows=_checked_local_assessment(assessed,source,locale)
    assert result is assessed.result and same_rows==rows and result["locale"]==locale
    assert all(c["quote"] in lines and c["document_id"]==str(doc) for c in result["citations"])
    if mode=="common" and locale in ("en","kk"):
        assert [c["quote"] for c in result["citations"]]==list(lines[3:6])
    else:
        assert [c["quote"] for c in result["citations"]]==[lines[1],*lines[3:6],*lines[6:]]



def test_main_dedicated_credential_exact_shape_digest_never_legacy():
    from app.services.assistant import gemini_main_auto as lane
    secret="AIzaFixtureOnlyNotAVendorKey123456789"
    pin,payload,source,scope=fixture(); scope["credential"]=sha256(secret.encode()).hexdigest()
    g=grant_for(scope)
    assert lane.credential_ready({lane.KEY_ENV:secret,"GEMINI_API_KEY":"legacy"},g)
    assert not lane.credential_ready({"GEMINI_API_KEY":secret},g)
    assert not lane.credential_ready({lane.KEY_ENV:secret+"x","GEMINI_API_KEY":secret},g)
    assert not lane.credential_ready({lane.KEY_ENV:secret+" "},g)
    assert not lane.credential_ready({lane.KEY_ENV:secret},None)


@pytest.mark.parametrize("mode",["missing","legacy_only","wrong","exact"])
def test_main_credential_fence_before_region_or_mark_and_current_recheck(monkeypatch,mode):
    from app.services.assistant import gemini_main_auto as lane,production_bootstrap as bootstrap
    from app.services.assistant.gemini_main_authority import Region
    from app.data.assistant_release_pg import ReleaseSequencePin
    from app.data.auto_chat_turns_pg import _child_payload,_child_fp
    from app.routes.v2.auto_turns import AutoQuestion
    from app.routes.session import verified_claims
    from uuid import UUID
    actor,turn,ident,doc,child,parent,session=[uuid4() for _ in range(7)]
    body=AutoQuestion(question="What is the grading breakdown?",locale="en",document_id=str(doc))
    payload=_child_payload(body,doc)
    pin=AutoSourcePin(actor,turn,ident,child,doc,"a"*64,_child_fp(ident,payload))
    secret="AIzaFixtureOnlyNotAVendorKey123456789";_,_,_,scope=fixture()
    scope["credential"]=sha256(secret.encode()).hexdigest();grant=grant_for(scope)
    env=dict(VERCEL="1",VERCEL_ENV="production",VERCEL_TARGET_ENV="production",**{lane.GATE:"reviewed-public-excerpts-v1"})
    if mode=="legacy_only":env["GEMINI_API_KEY"]=secret
    if mode=="wrong":env[lane.KEY_ENV]=secret+"x";env["GEMINI_API_KEY"]=secret
    if mode=="exact":env[lane.KEY_ENV]=secret;env["GEMINI_API_KEY"]="legacy"
    expected=SimpleNamespace(git_sha="b"*40,production_supabase_ref="xfixvobhhzdvxajjwjlj")
    resolver=SimpleNamespace(_expected=expected)
    release=ReleaseSequencePin("dpl_fixture123456",1,1,NOW+100)
    monkeypatch.setattr(bootstrap,"resolve_production",lambda *_a,**_k:resolver)
    monkeypatch.setattr(lane,"verify_main_host_release",lambda *_:release)
    monkeypatch.setattr(lane,"current_grant",lambda *_a,**_k:grant)
    calls=[]
    def region(*_a,**_k):
        calls.append("region");return Region(session,"c"*64,"dpl_frontendFixture123","d"*40,"KZ",NOW,NOW+90)
    monkeypatch.setattr(lane,"verify_region",region)
    monkeypatch.setattr(lane.time,"time",lambda:NOW)
    def attempt(repo,payload,pin,*,still_current,key_get):
        calls.append("attempt");assert still_current() is True and key_get()==secret
        env[lane.KEY_ENV]=secret+"x"
        assert still_current() is False
        assert key_get()!=env["GEMINI_API_KEY"]
        return lane.Decision.HELD
    monkeypatch.setattr(lane,"attempt",attempt)
    token=verified_claims.set(dict(sub=str(actor),session_id=str(session),role="authenticated",is_anonymous=False,iss="https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1"))
    try:
        result=lane.try_main_gemini(actor=str(actor),pin=pin,payload=payload,request=SimpleNamespace(),parent_key=parent,body=body,env=env)
    finally:verified_claims.reset(token)
    if mode=="exact":assert result is lane.Decision.HELD and calls==["region","attempt"]
    else:assert result is lane.Decision.CF_ALLOWED and not calls


def test_consent_ready_requires_dedicated_matching_key_without_blocking_own_withdrawal(monkeypatch):
    from app.routes.v2 import gemini_main_consent as consent
    from app.services.assistant import gemini_main_auto as lane
    from app.data.assistant_release_pg import ReleaseSequencePin
    secret="AIzaFixtureOnlyNotAVendorKey123456789";_,_,_,scope=fixture()
    scope["credential"]=sha256(secret.encode()).hexdigest();g=grant_for(scope)
    monkeypatch.setenv(lane.GATE,"reviewed-public-excerpts-v1");monkeypatch.setenv("SMARTCAMPUS_AUTO_TURNS","1")
    monkeypatch.setenv("GEMINI_API_KEY",secret);monkeypatch.delenv(lane.KEY_ENV,raising=False)
    monkeypatch.setattr(consent,"resolve_production",lambda *_a,**_k:SimpleNamespace())
    monkeypatch.setattr(consent,"verify_main_host_release",lambda *_:ReleaseSequencePin("dpl_fixture123456",1,1,NOW+100))
    monkeypatch.setattr(consent,"current_grant",lambda *_a,**_k:g)
    actor=str(uuid4());st=dict(ready=True,accepted=True,notice=consent.NOTICE,revision=3)
    assert consent._grant(actor) is None
    shown=consent._display(st,actor); assert shown["ready"] is False and shown["accepted"] is True
    monkeypatch.setenv(lane.KEY_ENV,secret+"x");assert consent._grant(actor) is None
    monkeypatch.setenv(lane.KEY_ENV,secret);assert consent._grant(actor)==g
    assert consent._display(st,actor)["ready"] is True
