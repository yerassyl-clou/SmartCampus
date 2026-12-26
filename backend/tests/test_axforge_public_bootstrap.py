from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from uuid import UUID
import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.app.auth_v2 import require_actor
from backend.app.routes.v2.assistant import AssistantMessage
from backend.app.services.assistant import axforge_public_bootstrap as b
from backend.app.services.assistant import axforge_public_delivery as d
from backend.app.services.assistant.axforge_public_notice import DIGEST
from backend.tests.test_axforge_public_delivery import case,resp


def run(value):
    return asyncio.run(value)


def make_bound(source,grant,env):
    guard=dict(dpl=grant.deployment,sha=grant.build_sha,ref=grant.tenant,base_issue=1,base_revoke=2,
               base_expires=grant.expires_at,ax_issue=1,ax_revoke=2,ax_expires=grant.expires_at,
               approval_sha=grant.approval_sha,notice_sha=DIGEST)
    revoke={k:guard[k] for k in ("dpl","sha","ref","base_revoke")}
    row={k:getattr(source,k) for k in ("source_fingerprint","canonical_sections")}
    row.update(document_id=source.document,edition_id=source.edition,consent_epoch=source.accept_epoch,
               consent_notice_sha=DIGEST,withdrawable=True,consent_revision=3)
    return b.Bound(revoke,guard,row,grant,object())


def test_shipped_public_pins_are_distinct_and_do_not_enable_default_mount():
    pins=b.public_pins()
    assert len(pins)==2 and {p.purpose for p in pins.values()}=={"issue","revoke"}
    assert len({p.public_key.public_bytes_raw() for p in pins.values()})==2
    env,source,_=case()
    env.pop(d.GATE)
    app=FastAPI()
    assert b.bind_public_axforge(app,env) is True
    app.dependency_overrides[require_actor]=lambda:str(source.actor)
    assert TestClient(app).get(f"/threads/{source.thread}/assistant/public-material").status_code==404


def test_shipped_production_mount_default_off_and_empty_keyring_revocation_isolated(tmp_path,monkeypatch):
    empty=tmp_path/"empty.json"
    empty.write_text('{"schema":"axforge-public-production-review-v1","keys":[]}')
    assert b.public_pins(empty)=={}
    read_pins=b.public_pins
    monkeypatch.setattr(b,"public_pins",lambda:read_pins(empty))
    env,source,grant=case()
    env.pop(d.GATE)
    app=FastAPI()
    assert b.bind_public_axforge(app,env) is True
    app.dependency_overrides[require_actor]=lambda:str(source.actor)
    c=TestClient(app)
    path=f"/threads/{source.thread}/assistant/public-material"
    assert c.get(path).status_code==404
    privacy=c.get(path+"/privacy")
    assert privacy.status_code==404 and privacy.json()["error"]["code"]=="disabled"
    assert b.bind_public_axforge(app,env) is False
    assert not b.bind_public_axforge(FastAPI(),env|{"SMARTCAMPUS_PRODUCTION_SUPABASE_REF":"tuzspnktaesibhpecrzo"})
    env[d.GATE]=d.MODE
    app=FastAPI()
    assert b.bind_public_axforge(app,env) is True
    app.dependency_overrides[require_actor]=lambda:str(source.actor)
    c=TestClient(app)
    assert c.get(path).status_code==404
    assert b.bind_public_axforge(app,env) is False
    assert c.get(path+"?url=bad").status_code==422


def test_native_write_uses_exact_accept_and_revocation_guard_and_literals(monkeypatch):
    env,source,grant=case()
    assembled=make_bound(source,grant,env)
    svc=b.ProductionPublicService(env,{},platform=lambda _:True)
    seen=[]
    def query(actor,sql,params,*,consent):
        assert actor==str(source.actor)
        if "axforge_public_admission_available" in sql:
            assert consent is True and params[0]==source.thread and params[1].obj==assembled.guard
            return {"available":True}
        assert "write_axforge_public_consent" in sql
        thread,_,accepted,seal,revision=params
        assert revision==(3 if accepted else 0)
        assert thread==source.thread and seal.obj==(assembled.guard if accepted else assembled.revoke_guard)
        assert consent is accepted
        seen.append((accepted,consent))
        return {"result":"accepted" if accepted else "revoked"}
    monkeypatch.setattr(svc,"current",lambda *_:assembled)
    monkeypatch.setattr(svc,"one",query)
    key=UUID(int=55)
    assert run(svc.save_consent(str(source.actor),source.thread,key,True,source.document,3))
    disabled=replace(assembled,guard=None,grant=None)
    monkeypatch.setattr(svc,"current",lambda *_:disabled)
    assert not run(svc.save_consent(str(source.actor),source.thread,key,True,source.document,3))
    assert run(svc.scope_status(str(source.actor),source.thread))==(False,False,True,"closed",None,3)
    assert run(svc.save_consent(str(source.actor),source.thread,key,False))
    assert seen==[(True,True),(False,False)]


def test_saved_native_operation_replay_and_prior_other_physical_mark_do_not_launch(monkeypatch):
    env,source,grant=case()
    sealed=make_bound(source,grant,env)
    svc=b.ProductionPublicService(env,{},platform=lambda _:True)
    seen=[]
    def query(actor,sql,params,**kw):
        seen.append(sql)
        if "claim_axforge_public_operation" in sql:
            return sealed.row|{"result":"newly_claimed","operation_id":source.operation}
        if "prior_axforge_public_admission" in sql:
            return {"state":"already_or_unknown_mark"}
        if "cancel_axforge_public_unmarked" in sql:
            return {"state":"send_pending"}
        raise AssertionError("No SQL mark or wire should occur")
    monkeypatch.setattr(svc,"one",query)
    monkeypatch.setattr(svc,"current",lambda *_:sealed)
    out=run(svc.public_message(str(source.actor),source.thread,UUID(int=7),"summary","en",source.document))
    assert out.result=="send_pending" and len(seen)==3
    monkeypatch.setattr(svc,"one",lambda *_:{"result":"saved","operation_id":source.operation,"document_id":source.document})
    monkeypatch.setattr(svc,"replay",lambda a,t,k,operation,g:d.PublicOutcome("partial") if operation==source.operation else None)
    assert run(svc.public_message(str(source.actor),source.thread,UUID(int=7),"summary","en",source.document)).result=="partial"


@pytest.mark.parametrize(("ack","expected"),[("grounded","committed"),("conflict","rolled_back")])
def test_native_publication_transaction_contains_all_history_and_settlement_or_rolls_back(monkeypatch,ack,expected):
    from backend.app.services.assistant.context import FullSyllabusContext,SourceSpan
    from backend.tests.test_axforge_public_delivery import QUOTE
    env,source,grant=case()
    x=make_bound(source,grant,env)
    wire=d.compile_public_wire(grant,source,intent="assessment",language="en")
    result=d.certify_response(resp(),wire)
    span=SourceSpan(UUID(int=44),0,"page:2",QUOTE,0,len(QUOTE))
    live=FullSyllabusContext(source.document,QUOTE,(span,),source.source_fingerprint,len(QUOTE),"manifest_verified")
    seen=[]
    msg=AssistantMessage(id=UUID(int=45),role="assistant",text=QUOTE,locale="en",kind="grounded",citations=[
        dict(document_id=source.document,chunk_id=span.chunk_id,page_or_section="page:2",quote=QUOTE)
    ],outcome="grounded",provider="axforge",model=d.MODEL)

    class DB:
        def execute(self,sql,args=()):
            if "set_config" in sql:
                return self
            if "public_axforge_publication_scope" in sql:
                assert args[0]==source.operation and args[2].obj==x.guard and args[3]==wire.digest
                seen.append("native-witness")
                self.result={"ok":True}
            elif "complete_axforge_public" in sql:
                assert args[0]==source.operation and args[2]==msg.id and args[-3:]==(170,32,20)
                seen.append("native-complete")
                self.result={"result":ack}
            else:
                raise AssertionError("no raw publication metadata")
            return self
        def fetchone(self):
            return self.result
    db=DB()
    @contextmanager
    def tx(actor,consent=True):
        assert actor==str(source.actor)
        try:
            yield db
        except Exception:
            seen.append("rolled_back")
            raise
        else:
            seen.append("committed")
    def persist(dbase,**kw):
        assert dbase is db and kw["witnessed_metadata"] is True
        assert kw["source"] is live and kw["checked"].body.citations[0].locator=="page:2"
        seen.append("verified-message-and-citations")
        return {"id":str(msg.id)}
    def readback(dbase,*args):
        assert dbase is db
        seen.append("canonical-readback")
        return msg
    monkeypatch.setattr(b,"_persist_verified",persist)
    monkeypatch.setattr(b,"_fresh_source",lambda *_:live)
    monkeypatch.setattr(b,"_load_saved",readback)
    svc=b.ProductionPublicService(env,{},tx=tx)
    writer=b.PGPublicWriter(svc,str(source.actor),UUID(int=7),source,x,wire,"assessment","en",svc.mono()+24)
    mark=d.Marked(source.operation,UUID(int=78),source.source_fingerprint,source.accept_epoch,wire.digest,
                  grant.approval_sha,datetime.now(timezone.utc)+timedelta(seconds=4))
    if ack=="grounded":
        assert writer._publish(source,mark,result,20).message is msg
        assert seen==["native-witness","verified-message-and-citations","native-complete","canonical-readback",expected]
    else:
        with pytest.raises(b._ProvenPublicationRollback):
            writer._publish(source,mark,result,20)
        assert seen==["native-witness","verified-message-and-citations","native-complete",expected]


def test_definite_publish_rollback_accounts_once_but_uncertain_commit_never_writes_again(monkeypatch):
    env,source,grant=case()
    x=make_bound(source,grant,env)
    wire=d.compile_public_wire(grant,source,intent="assessment",language="en")
    result=d.certify_response(resp(),wire)
    svc=b.ProductionPublicService(env,{})
    writer=b.PGPublicWriter(svc,str(source.actor),UUID(int=7),source,x,wire,"assessment","en",svc.mono()+24)
    mark=d.Marked(source.operation,UUID(int=17),source.source_fingerprint,source.accept_epoch,wire.digest,
                  grant.approval_sha,datetime.now(timezone.utc)+timedelta(seconds=4))
    accounted=[]
    def known(*_):
        raise b._ProvenPublicationRollback()
    def ack_lost(*_):
        raise OSError("DB commit acknowledgement lost")
    def charge(src, native, outcome, i, o, ms):
        accounted.append((outcome,i,o))
        return d.PublicOutcome(outcome)
    monkeypatch.setattr(writer,"_publish",known)
    monkeypatch.setattr(writer,"_account",charge)
    assert run(writer.finish_public(source,grant,mark,result,200)).result=="discarded"
    assert accounted==[("discarded",170,32)]
    monkeypatch.setattr(writer,"_publish",ack_lost)
    with pytest.raises(OSError):
        run(writer.finish_public(source,grant,mark,result,200))
    assert len(accounted)==1


def test_preflight_source_budget_failure_never_claims_shared_slot(monkeypatch):
    env,source,grant=case()
    too_small=replace(grant,max_input=30)
    assembled=make_bound(source,too_small,env)
    service=b.ProductionPublicService(env,{},platform=lambda _:True)
    monkeypatch.setattr(service,"current",lambda *_:assembled)
    def no_query(*_a,**_kw):
        pytest.fail("Oversize material must never reach shared claim")
    monkeypatch.setattr(service,"one",no_query)
    assert run(service.public_message(str(source.actor),source.thread,UUID(int=7),"summary","en",source.document)).result=="unavailable_before_mark"


def test_revalidated_claim_difference_only_closes_exact_owned_true_claim(monkeypatch):
    env,source,grant=case()
    assembled=make_bound(source,grant,env)
    service=b.ProductionPublicService(env,{},platform=lambda _:True)
    monkeypatch.setattr(service,"current",lambda *_:assembled)
    calls=[]
    def query(a,sql,params,**kw):
        calls.append(sql)
        if "claim_axforge_public_operation" in sql:
            return assembled.row|{"result":"newly_claimed","operation_id":source.operation,"source_fingerprint":"a"*64}
        assert ("cancel_axforge_public_unmarked" in sql and params[0]==source.operation
                and params[1].obj==assembled.guard and kw=={"consent":False})
        return {"state":"cancelled"}
    monkeypatch.setattr(service,"one",query)
    assert run(service.public_message(str(source.actor),source.thread,UUID(int=7),"assessment","en",source.document)).result=="unavailable_before_mark"
    assert len(calls)==2
    calls.clear()
    def commit_lost(*a,**kw):
        calls.append(a[1])
        raise OSError("claim commit lost")
    monkeypatch.setattr(service,"one",commit_lost)
    with pytest.raises(OSError):
        run(service.public_message(str(source.actor),source.thread,UUID(int=7),"assessment","en",source.document))
    assert len(calls)==1 and "claim" in calls[0]


def test_consumed_account_hides_new_offer_without_revoke_or_same_key_replay_loss(monkeypatch):
    env,source,grant=case()
    signed=make_bound(source,grant,env)
    service=b.ProductionPublicService(env,{},platform=lambda _:True)
    monkeypatch.setattr(service,"current",lambda *_:signed)
    sql_calls=[]
    def query(_actor,sql,p,**opts):
        sql_calls.append(sql)
        if "admission_available" in sql:
            return {"available":False}
        if "claim_axforge_public_operation" in sql:
            return {"result":"saved","operation_id":source.operation,"document_id":source.document}
        if "write_axforge_public_consent" in sql:
            assert p[2] is False and p[3].obj==signed.revoke_guard
            return {"result":"revoked"}
        pytest.fail(sql)
    monkeypatch.setattr(service,"one",query)
    monkeypatch.setattr(service,"replay",lambda *_:d.PublicOutcome("grounded"))
    assert run(service.scope_status(str(source.actor),source.thread))==(False,True,True,"single_use_no_rollover",source.document,3)
    assert not run(service.save_consent(str(source.actor),source.thread,UUID(int=23),True,source.document,3))
    assert run(service.public_message(str(source.actor),source.thread,UUID(int=25),"assessment","en",source.document)).result=="grounded"
    assert run(service.save_consent(str(source.actor),source.thread,UUID(int=26),False))


def test_bounded_read_only_ui_projection_exposes_mode_not_account_or_budget(monkeypatch):
    env,source,grant=case()
    recurring=replace(grant,funding_mode=b.BOUNDED,aggregate_policy_sha="9"*64)
    bound=make_bound(source,recurring,env)
    svc=b.ProductionPublicService(env,{},platform=lambda _:True)
    monkeypatch.setattr(svc,"current",lambda *_:bound)
    called=[]
    def query(a,sql,params,**_):
        called.append(sql)
        assert params[0]==source.thread
        return {"available":True}
    monkeypatch.setattr(svc,"one",query)
    api=FastAPI()
    api.dependency_overrides[require_actor]=lambda:str(source.actor)
    from backend.app.routes.v2.assistant_public_axforge import install_public_axforge_router
    assert install_public_axforge_router(api,env,svc)
    data=TestClient(api).get(f"/threads/{source.thread}/assistant/public-material").json()["data"]
    assert data["available"] and data["accepted"] and data["withdrawable"]
    assert data["capacity_mode"]=="bounded_nonrenewing"
    assert set(data)=={"available","accepted","withdrawable","capacity_mode","notice","document_id","consent_revision"}
    assert data["document_id"]==str(source.document)
    assert "admission_available" in called[0] and len(called)==1


def test_real_user_explicit_selection_required_before_consent_claim_or_wire(monkeypatch):
    from backend.app.routes.v2.assistant_public_axforge import install_public_axforge_router
    env,source,grant=case()
    bound=make_bound(source,grant,env)
    wrong=UUID(int=999)
    svc=b.ProductionPublicService(env,{},platform=lambda _:True)
    monkeypatch.setattr(svc,"current",lambda *_:bound)
    def denied(*_a,**_kw):
        pytest.fail("Wrong selected source must never reach a native claim or send")
    monkeypatch.setattr(svc,"one",denied)
    assert not run(svc.save_consent(str(source.actor),source.thread,UUID(int=19),True,wrong,3))
    assert not run(svc.save_consent(str(source.actor),source.thread,UUID(int=19),True,None,3))
    assert run(svc.public_message(str(source.actor),source.thread,UUID(int=19),"assessment","en",wrong)).result=="disabled"
    assert run(svc.public_message(str(source.actor),source.thread,UUID(int=19),"assessment","en",None)).result=="disabled"
    app=FastAPI()
    app.dependency_overrides[require_actor]=lambda:str(source.actor)
    assert install_public_axforge_router(app,env,svc)
    http=TestClient(app)
    path=f"/threads/{source.thread}/assistant/public-material"
    hdr={"idempotency-key":str(UUID(int=19))}
    body={"document_id":str(wrong),"intent":"assessment","language":"en"}
    assert http.post(path,json=body,headers=hdr).status_code==404
    vote={"notice":d.NOTICE,"notice_sha":DIGEST,"accepted":True,"expected_revision":3}
    assert http.post(path+"/consent",json=vote|{"document_id":str(wrong)},headers=hdr).status_code==404
    assert http.post(path+"/consent",json=vote,headers=hdr).status_code==422
    assert http.post(path,json={"intent":"assessment","language":"en"},headers=hdr).status_code==422
    assert http.post(path,json=body|{"question":"Grade my private homework"},headers=hdr).status_code==422
    assert http.post(path,json=body|{"intent":"assess_student"},headers=hdr).status_code==422
    assert http.post(path,json=body|{"document_id":str(UUID(int=0))},headers=hdr).status_code==422


def test_saved_receipt_cannot_be_retargeted_to_another_document(monkeypatch):
    env,source,grant=case()
    signed=make_bound(source,grant,env)
    service=b.ProductionPublicService(env,{},platform=lambda _:True)
    monkeypatch.setattr(service,"current",lambda *_:signed)
    monkeypatch.setattr(service,"one",lambda *_:{"result":"saved","operation_id":source.operation,"document_id":UUID(int=999)})
    monkeypatch.setattr(service,"replay",lambda *_:pytest.fail("Wrong-source replay must not expose content"))
    out=run(service.public_message(str(source.actor),source.thread,UUID(int=25),"assessment","en",source.document))
    assert out.result=="send_pending"


@pytest.mark.parametrize("digest",[None,"465d22c360fe0c85e4d99d5684c28a53cbe5a431f927ba1d48fca0f868e21b1e"])
def test_stale_or_unknown_consent_digest_never_claims_or_looks_accepted(monkeypatch,digest):
    env,source,grant=case()
    prior=make_bound(source,grant,env)
    prior.row["consent_notice_sha"]=digest
    svc=b.ProductionPublicService(env,{},platform=lambda _:True)
    monkeypatch.setattr(svc,"current",lambda *_:prior)
    async def available(*_):
        return True
    monkeypatch.setattr(svc,"positive_available",available)
    seen=[]
    def query(actor,sql,args,*,consent):
        assert "write_axforge_public_consent" in sql and args[2] is False and consent is False
        seen.append(sql)
        return {"result":"revoked"}
    monkeypatch.setattr(svc,"one",query)
    assert run(svc.scope_status(str(source.actor),source.thread))==(True,False,True,grant.funding_mode,source.document,3)
    result=run(svc.public_message(str(source.actor),source.thread,UUID(int=7),"summary","en",source.document))
    assert result.result=="disabled" and not seen
    assert run(svc.save_consent(str(source.actor),source.thread,UUID(int=8),False))
    assert len(seen)==1


def test_public_consent_revision_required_and_native_conflict_no_retry(monkeypatch):
    from backend.app.routes.v2.assistant_public_axforge import install_public_axforge_router
    env,src,grant=case()
    bound=make_bound(src,grant,env)
    svc=b.ProductionPublicService(env,{})
    monkeypatch.setattr(svc,"current",lambda *_:bound)
    writes=[]
    def native(actor,sql,args,*,consent):
        if "admission_available" in sql: return {"available":True}
        assert "write_axforge_public_consent_revision" in sql and consent
        writes.append(args[-1])
        return {"result":"operation_conflict"}
    monkeypatch.setattr(svc,"one",native)
    app=FastAPI()
    app.dependency_overrides[require_actor]=lambda:str(src.actor)
    assert install_public_axforge_router(app,env,svc)
    client=TestClient(app)
    path=f"/threads/{src.thread}/assistant/public-material/consent"
    headers={"idempotency-key":str(src.operation)}
    vote={"accepted":True,"notice":d.NOTICE,"notice_sha":DIGEST,"document_id":str(src.document)}
    assert client.post(path,json=vote,headers=headers).status_code==422
    for revision in (True,-1,"3",9007199254740992):
        assert client.post(path,json=vote|{"expected_revision":revision},headers=headers).status_code==422
    assert writes==[]
    res=client.post(path,json=vote|{"expected_revision":2},headers=headers)
    assert res.status_code==409 and res.json()["error"]["code"]=="operation_conflict"
    assert writes==[2]


def test_emergency_gate_off_privacy_only_does_not_offer_claim_or_mark(monkeypatch):
    from backend.app.routes.v2.assistant_public_axforge import install_public_axforge_router
    env,src,grant=case()
    bound=make_bound(src,grant,env)
    svc=b.ProductionPublicService(env,{})
    calls=[]
    monkeypatch.setattr(svc,"revoke_authority",lambda actor:(object(),bound.identity,bound.revoke_guard,False,None))
    def native(actor,sql,args,*,consent):
        assert actor==str(src.actor) and not consent
        calls.append((sql,args))
        if "axforge_public_privacy_status" in sql:
            return {"withdrawable":True,"consent_revision":3}
        assert "write_axforge_public_consent_revision" in sql and ",false," in sql
        return {"result":"revoked"}
    monkeypatch.setattr(svc,"one",native)
    app=FastAPI()
    app.dependency_overrides[require_actor]=lambda:str(src.actor)
    assert install_public_axforge_router(app,env,svc)  # mounted while wire on
    env.pop(d.GATE)
    client=TestClient(app)
    path=f"/threads/{src.thread}/assistant/public-material"
    hdr={"idempotency-key":str(src.operation)}
    vote={"accepted":True,"notice":d.NOTICE,"notice_sha":DIGEST,"expected_revision":3,"document_id":str(src.document)}
    assert client.get(path).status_code==404
    assert client.post(path+"/consent",json=vote,headers=hdr).status_code==404
    assert client.post(path,json={"intent":"assessment","language":"en","document_id":str(src.document)},headers=hdr).status_code==404
    assert client.post(path+"/privacy",json={"expected_revision":3,"accepted":True},headers=hdr).status_code==422
    assert client.post(path+"/privacy",json={"expected_revision":"3"},headers=hdr).status_code==422
    assert calls==[]
    q=client.get(path+"/privacy")
    assert q.headers["Cache-Control"]=="no-store" and q.json()["data"]=={"withdrawable":True,"consent_revision":3}
    assert client.post(path+"/privacy",json={"expected_revision":3},headers=hdr).json()["data"]=={"withdrawn":True}
    assert len(calls)==2
    assert calls[0][1][1].obj==bound.revoke_guard
    assert calls[1][1][-1]==3 and calls[1][1][2].obj==bound.revoke_guard
    assert run(svc.save_consent(str(src.actor),src.thread,src.operation,True,src.document,3)) is False
    assert run(svc.public_message(str(src.actor),src.thread,src.operation,"assessment","en",src.document)).result=="disabled"
    # Direct stale writer object cannot obtain a positive mark after OFF.
    wire=d.compile_public_wire(grant,src,intent="assessment",language="en")
    writer=b.PGPublicWriter(svc,str(src.actor),src.operation,src,bound,wire,"assessment","en",svc.mono()+24)
    assert run(writer.mark_public(src,grant,wire))=="route_unverified"
    assert run(writer.live_public(src,grant,object())) is False
    assert len(calls)==2
