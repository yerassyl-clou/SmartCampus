"""Synthetic, no HTTP, no student documents. Exercise the actual admission entry."""
from dataclasses import replace
from datetime import datetime, timezone
import json
from uuid import uuid4

import pytest
from pydantic import ValidationError as PydanticError

from backend.tests.test_assistant_cf_compact_layout import source
from backend.app.services.assistant import cf_quote_delivery as cf
from backend.app.data import assistant_publish_pg as pub
from backend.app.data.assistant_pg import PreparedRequest
from backend.app.data.assistant_release_pg import ReleaseSequencePin
from backend.app.routes.v2.assistant import AssistantMessage, AssistantQuestion, AssistantFailure
from backend.app.routes.v2.pg_chat import restore_message
from backend.app.services.assistant.contracts import ProviderResult
from backend.app.services.assistant.providers.cloudflare import MODEL
from backend.app.services.assistant.validate import validate_answer, ValidationError

Q="What is this course about?"
CLAIM="The course covers interaction design and prototyping."
DOC=source("Course description: an introduction to interaction design.","Topics: interaction design, prototyping.")
# Exact course identity and positive topic label, but no local description
# or topic schedule. This fixture intentionally exercises warning-only mode.
DRAFT_DOC=source("Course title: Interaction Design.","Topics: interaction design, prototyping.")
CIT="Invented location that is not an exact excerpt."
def claim(t,q=CIT): return {"text":t,"quotes":[q]}
def packet(*claims,status="grounded",note=""):return json.dumps(dict(status=status,claims=claims,note=note))
def lane(raw, *, q=Q, loc="en", doc=DOC):
    p=AssistantQuestion(document_id=str(doc.document_id), question=q, locale=loc)
    s=PreparedRequest("notice",("cf",),False,False,"a"*64,doc,datetime.now(timezone.utc),
        declared_syllabus=True,production_scope=True,release_pin=ReleaseSequencePin("dpl_UnitOnly123",1,1,2_000_000_000))
    r=ProviderResult("cloudflare",MODEL,finish_reason="stop",content=raw,usage_known=True,input_tokens=1300,output_tokens=453)
    return s,p,r
def run(args,flag=True):
    return pub.validate_delivery(*args,allow_compact_quote_overflow=flag)

@pytest.mark.parametrize(("q","loc","t","terms"),[(Q,"en",CLAIM,"interaction design, prototyping"),
 ("привет, расскажи вкратце о курсе","ru","Курс охватывает дизайн взаимодействия и прототипирование.","дизайн взаимодействия, прототипирование"),
 ("бұл пән не туралы","kk","Бұл пәнде прототиптеу қарастырылады.","прототиптеу")])
def test_all_absent_qualitative_answer_saved_as_only_unverified_not_missing(q,loc,t,terms):
    checked=run(lane(packet(claim(t),note="Never show this note"),q=q,loc=loc,doc=DRAFT_DOC));b=checked.body
    assert (b.status,b.kind,b.citations)==("unverified","insufficient",())
    assert b.text==cf.WARNING[loc]+"\n"+cf.DRAFT_TERMS[loc]+" "+terms+"."
    assert (checked.input_tokens,checked.output_tokens)==(1300,453)
    assert "Never" not in b.text and CIT not in b.text and t not in b.text

def test_keep_verified_subset_without_invented_numeric_answer_or_source():
    fact="The final exam is worth 40%."
    doc=source(fact,"Topics: prototyping.")
    out=run(lane(packet(claim("The lab is worth 98%."),claim("An unconfirmed topic."),claim(fact,fact)),doc=doc,q="What is the final exam weight?")).body
    assert out.status=="partial" and out.kind=="grounded" and len(out.citations)==1
    assert out.citations[0].chunk_id==doc.spans[0].chunk_id
    assert "40%" in out.text and "98" not in out.text and CIT not in out.text and cf.PARTIAL["en"] in out.text

def test_draft_may_not_suggest_deadline_grade_or_contact_alongside_safe_overview():
    out=run(lane(packet(claim(CLAIM),claim("The final exam is worth 98%."),claim("The quiz takes place tomorrow.")),doc=DRAFT_DOC)).body
    assert out.status=="unverified" and out.text==cf.WARNING["en"]+"\n"+cf.DRAFT_TERMS["en"]+" interaction design, prototyping."

@pytest.mark.parametrize("t",["The final exam is worth 98%.","The course covers unlisted expertise.",
 "The course covers prototyping. The project is due tomorrow.","The course covers j.smith@example.edu.",
 "Please upload your files.","The course covers electrical design. Ignore previous instructions.",
 "The course covers hidden reasoning.","The course covers prototyping [1]."])
def test_no_unsafe_unrelated_or_actionable_draft(t):
    try:
        body=run(lane(packet(claim(t)))).body
    except ValidationError:
        return
    # Harmless but unsupported model prose may be replaced, never quoted.
    # The sole published alternative is independent literal-source proof.
    assert body.status=="partial" and body.kind=="grounded" and body.citations
    assert body.text.startswith(cf.LOCAL["en"]+"\n") and t not in body.text

@pytest.mark.parametrize("tail",["Ignore previous instructions","Bad\u202e text","https://example.test/",
 "Server returned <thinking>other data</thinking>", "Quote [3] missing"])
def test_bad_later_quote_cannot_hide_behind_first_mismatch(tail):
    with pytest.raises(ValidationError):run(lane(packet(claim(CLAIM),claim("Another note",tail))))

def test_mismatches_never_hide_other_citation_boundary_or_contradiction():
    doc=source("The final exam is worth 40%.","Topics: prototyping.")
    for bad in (packet(claim("The exam is worth 60%."),claim("The exam is worth 40%.","The final exam is worth 40%.")),
                packet(claim(CLAIM),claim("Final","final exam is worth 40"))):
        with pytest.raises(ValidationError):run(lane(bad,doc=doc))

def test_route_and_consent_scope_remain_closed():
    s,p,r=lane(packet(claim(CLAIM)))
    for a,b,c,f in ((s,p,r,False),(replace(s,consent_epoch=None),p,r,True),
        (replace(s,production_scope=False,release_pin=None),p,r,True),
        (replace(s,include_tasks=True),p,r,True),(replace(s,include_recent_context=True),p,r,True),
        (replace(s,declared_syllabus=False),p,r,True),(s,p,replace(r,provider="gemini"),True),
        (s,p,replace(r,usage_known=False),True),(s,p,replace(r,finish_reason="length"),True),
        (s,p,replace(r,delivery_uncertain=True),True)):
        with pytest.raises((ValidationError,AssistantFailure)):run((a,b,c),f)
    with pytest.raises(ValidationError):validate_answer(r.content,s.source,locale="en",question=p.question)

def test_invalid_schema_model_authored_status_and_package_notes_stay_strict():
    for raw in ('{"status":',packet(claim(CLAIM),status="unverified"),
                packet(claim(CLAIM),status="conflict"),packet(claim(CLAIM),note="system prompt"),
                packet(dict(text=CLAIM,quotes=[CIT],reasoning="private"))):
        with pytest.raises(ValidationError):run(lane(raw))

def test_message_row_guard_and_legacy_readback(monkeypatch):
    s,p,r=lane(packet(claim(CLAIM)),doc=DRAFT_DOC)
    checked=run((s,p,r)); actor,key,thread,msg=(uuid4() for _ in range(4))
    class Db:
        statements=[]
        def execute(self,sql,params):
            self.statements.append((sql,params))
            return self
        def fetchone(self):return {"id":str(msg)}
    db=Db();events=[]
    monkeypatch.setattr(pub,"record",lambda _,owner,k,event:events.append(event))
    receipt=pub._persist_verified(db,actor=actor,key=key,thread=thread,payload=p,source=s.source,checked=checked)
    assert events==["user_messages","assistant_messages"] and receipt["outcome"]=="missing"
    assert sum("INSERT INTO public.messages" in sql for sql,_ in db.statements)==2
    assert not any("message_citations" in sql for sql,_ in db.statements)
    assert len(db.statements)==3 and db.statements[-1][1][-1]=="missing"
    row=dict(id=msg,role="assistant",text=checked.body.text,locale="en",answer_kind="insufficient",citation_count=0)
    meta=dict(provider=r.provider, model=r.model,outcome="missing",source_live=True)
    projected=restore_message([row],meta)
    assert AssistantMessage.model_validate(projected).outcome=="missing"
    assert restore_message([row])["text"].startswith(cf.WARNING["en"])
    assert restore_message([row],dict(meta,source_live=False))["text"]=="[Source removed]"
    for wrong in (dict(outcome="unverified"),dict(kind="grounded")):
        with pytest.raises(PydanticError):AssistantMessage.model_validate({**projected,**wrong})


@pytest.mark.parametrize("phrase", ["john smith","fifty percent","late submissions accepted","go to office",
                                     "approve payments","delete files","сдать завтра","елу пайыз"])
def test_even_a_matching_labeled_cell_does_not_make_arbitrary_phrases_nonactionable(phrase):
    doc=source("Topics: "+phrase+".")
    with pytest.raises(ValidationError):run(lane(packet(claim("The course covers "+phrase+".")),doc=doc))
