"""Real compact adapter/validator under a local single-dispatch routing harness."""
from datetime import datetime, timezone
from hashlib import sha256
import time

import pytest
from backend.app.data.assistant_pg import PreparedRequest
from backend.app.data.assistant_publish_pg import validate_delivery
from backend.app.data.assistant_release_pg import ReleaseSequencePin
from backend.app.routes.v2.assistant import AssistantQuestion
from backend.app.services.assistant import prompt
from backend.app.services.assistant.contracts import PromptEnvelope, RoutePolicy, WireReply
from backend.app.services.assistant.orchestrator import (
    ProviderRoute, RoutingHooks, RoutingInvalidOutput, run_assistant,
)
from backend.app.services.assistant.providers import cloudflare as cf
from backend.app.services.assistant.validate import ValidationError
from backend.tests.test_assistant_cf_compact_claim_overflow import (
    LINES, QUESTION, claim, reply, snapshot,
)


@pytest.mark.parametrize("case",["partial","fatal_tail","proven_local"])
def test_one_dispatch_one_settlement_and_source_local_proof(case):
    if case=="proven_local":
        from backend.tests.test_assistant_local_focus_incident import source, WEB
        doc=source((*WEB,*[(f"paragraph:{90+i}",line) for i,line in enumerate(LINES)]))
        question="What does this course cover?"
        items=[dict(text=f"The course has {i+40} credits.",quotes=[line])
               for i,line in enumerate(LINES[:13])]
    else:
        doc=snapshot(LINES)
        question=QUESTION
        items=list(map(claim,LINES[:13]))
        if case=="fatal_tail":
            items[-1]=dict(text=LINES[12],quotes=["other user's nonexistent source"])
    raw=reply(items)

    payload=AssistantQuestion(document_id=str(doc.document_id),question=question,locale="en")
    prepared=PreparedRequest("synthetic",("cf",),False,False,"a"*64,doc,datetime.now(timezone.utc),
        declared_syllabus=True,production_scope=True,
        release_pin=ReleaseSequencePin("dpl_UnitOnly123",1,1,int(time.time())+600))
    p=RoutePolicy("cloudflare",cf.MODEL,"Cloudflare",True,True,True,
                  100_000,131_072,2000,int(time.time())+600)
    system,user=prompt.render(full_text=doc.full_text,question=question,locale="en",
                              now=datetime.now(timezone.utc),compact_cloudflare=True)
    envelope=PromptEnvelope(system,user,cf.utf8_token_bound(system,user),2000)
    route=ProviderRoute(p,envelope,
        lambda:cf.build_request(envelope,p,secret="fake-local-only",account_id="0123456789abcdef"*2),
        cf.parse_response)

    events=[]
    def send(*args,**kwargs):
        events.append("send")
        return WireReply(200,{"success":True,"result":{"model":cf.MODEL,
            "usage":{"prompt_tokens":13000,"completion_tokens":900,
                     "completion_tokens_details":{"reasoning_tokens":0}},
            "choices":[{"finish_reason":"stop","message":{"role":"assistant","content":raw}}]},
            "errors":[]})
    def commit(attempt,result):
        try:
            got=validate_delivery(prepared,payload,result,allow_compact_quote_overflow=True)
        except ValidationError:
            raise RoutingInvalidOutput() from None
        # Existing successful publication would atomically settle exactly
        # these usage numbers and write the source-bound pair.
        events.append(("commit",attempt,got.input_tokens,got.output_tokens))
        return got
    def settle(attempt,result,definite):
        assert result.content is None and not definite
        events.append(("settle",attempt,result.error_class,result.input_tokens,result.output_tokens))
    hooks=RoutingHooks(lambda p:None,lambda req:"fixture",lambda *_:None,lambda *_:None,
        lambda *_:None,lambda *_:None,lambda *_:None,commit,
        mark=lambda *_:events.append("mark"),settle_classified=settle)
    got=run_assistant({"cloudflare":route},hooks,send=send,monotonic=lambda:0,
                      production=True,canonical_cf_long_read=True)
    assert got.attempted==("cloudflare",) and events.count("send")==1, (got,events)
    if case=="fatal_tail":
        assert got.code=="invalid_output"
        assert events==["mark","send",("settle","fixture","invalid_output",13000,900)]
    else:
        assert got.code=="completed" and got.value.body.status=="partial"
        assert got.value.body.citations
        assert events==["mark","send",("commit","fixture",13000,900)]
        if case=="proven_local":
            assert "Local exact excerpts" in got.value.body.text
            assert "client-side programming" in got.value.body.text
            assert "credits" not in got.value.body.text
        for cite in got.value.body.citations:
            span=next(s for s in doc.spans if s.chunk_id==cite.chunk_id)
            assert cite.digest==sha256((span.locator+"\0"+span.excerpt[cite.quote_start:cite.quote_end]).encode()).hexdigest()
