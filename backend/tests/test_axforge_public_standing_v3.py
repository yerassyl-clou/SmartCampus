from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import copy,json,time
from uuid import UUID
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from backend.app.services.assistant import axforge_public_standing_v3 as v, axforge_public_policy as p
from backend.app.services.assistant.release_capsule import PinnedPublicKey
from backend.tests.test_assistant_axforge_production_synthetic import target
from backend.tests.test_assistant_production_binding import fixtures

def sh(x):
    return sha256(x.encode()).hexdigest()
def segment(x):
    return urlsafe_b64encode(x).decode().rstrip("=")
def signed(row,claims,key):
    h=segment(p._canonical({"alg":"EdDSA","typ":v.TYP[row["purpose"]],"kid":row["kid"]}).encode())
    b=segment(p._canonical(claims).encode())
    return h+"."+b+"."+segment(key.sign((h+"."+b).encode()))

def make():
    env,*_=fixtures()
    env.update({"VERCEL_TARGET_ENV":"production",p.GATE:p.MODE,p.BOUNDED_GATE:p.BOUNDED_GATE_VALUE,v.GATE:v.VALUE})
    expected=target(env); now=int(time.time()); initial=now-7200
    refill=(datetime.now(timezone.utc)+timedelta(days=3)).date()
    cutoff=int(datetime.combine(refill-timedelta(days=1),datetime.min.time(),timezone.utc).timestamp())
    fields=dict(schema=v.SCHEMA,model=p.MODEL,operator=p.OPERATOR,region=p.REGION,notice=p.NOTICE,
        recipient=p.RECIPIENT,controller_approval_ref_sha="a"*64,vendor_terms_snapshot_sha="b"*64,
        terms_profile=p.TERMS_PROFILE,terms_reviewed_at=initial-1,region_evidence_sha="7"*64,region_reviewed_at=initial-1,
        account_evidence_sha="c"*64,account_tag="d"*64,key_sha256="e"*64,period_start=None,period_end=None,
        outside_used_upper=55_328,outside_holds_upper=0,grant_tokens=3_000_000,safe_cap=p.MAX_ACCOUNT,
        reviewed_at=initial,expires_at=now+3600,max_input=5000,token_bound_sha="5"*64,
        edition=str(UUID(int=9)),edition_sha="8"*64,edition_authority_sha="9"*64,
        delivery_mode=p.DIRECT,notice_sha=p.NOTICE_SHA,wire_model=p.REGION_WIRE_MODEL,wire_binding_sha="1"*64,
        catalog_sha="2"*64,actual_vendor_used=53_415,funding_mode=p.BOUNDED,cycle_reset_date_only=refill.isoformat(),
        nonrenewing_cutoff=cutoff,no_rollover=True,long_budget=False,same_account_catalog_and_billing=True,
        exclusive_current_writer=True,no_outstanding_unknown_meter=True,recurring_authorized=True,
        aggregate_policy_sha="6"*64,contract_sha="3"*64,wallet_basis=v.BASIS)
    fields.update(dict.fromkeys(p._POSITIVE,True)); fields["region_binding_sha"]=p.region_binding_digest(fields)
    raw=p._canonical(fields); digest=sh(raw); keys={}; caps={}; reg={}
    for purpose,seq in (("issue",2),("revoke",1)):
        k=Ed25519PrivateKey.generate(); kid=f"axforge-public-v1-{purpose}-test"
        row=dict(purpose=purpose,sequence=seq,kid=kid,accepted_at=initial+1,not_after=fields["expires_at"])
        claims=dict(schema=3,iss=v.ISSUER,aud=v.AUD[purpose],sub=expected.subject,purpose=purpose,sequence=seq,
            iat=initial-10,nbf=initial-5,accept_by=initial+200,not_after=fields["expires_at"],jti=str(UUID(int=seq)),
            target=expected.target_claim(),review_ref="offline-fixture")
        if purpose=="issue": claims["attestation_sha256"]=digest
        cap=signed(row,claims,k); row["capsule_sha"]=sh(cap); keys[kid]=PinnedPublicKey(purpose,k.public_key(),initial-100,cutoff)
        caps[purpose]=cap; reg[purpose]=row
    lease=dict(schema="axforge-public-native-ledger-v3",dpl=expected.vercel_deployment_id,issue=2,revoke=1,
        approval_sha=digest,aggregate_policy_sha=fields["aggregate_policy_sha"],account_tag=fields["account_tag"],
        key_sha256=fields["key_sha256"],contract_sha=fields["contract_sha"],checked_at=now-1,expires_at=now+800,
        contract_checked_at=now-60,contract_expires_at=now+3600,wallet_basis=v.BASIS,wallet_reviewed_at=initial,
        initial_wallet_evidence_sha=fields["account_evidence_sha"],carried_native_gross=2575,native_gross=5575,
        outside_used_upper=fields["outside_used_upper"],outside_holds_upper=0,initial_free_remaining_lower=2_946_585,
        gross_limit=p.MAX_ACCOUNT,remaining_lower=p.MAX_ACCOUNT-5575-fields["outside_used_upper"],cutoff=cutoff)
    reg["lease"]=lease
    return env,dict(expected=expected,capsule=caps["issue"],sequence=2,revoke_capsule=caps["revoke"],revoke_sequence=1,
        public_policy_keys=keys,manifest=raw,native=reg,now=lambda:now),initial,now

def test_historical_wallet_and_current_ledger_are_separate_verified_proofs():
    env,a,initial,now=make(); cap=v.verify_standing_policy(env,**a)
    assert cap and cap.reviewed_at==initial and cap.standing_ledger_at==now-1
    assert p.region_proof_current(cap,now) and not p.region_proof_current(cap,now+801)
    assert not p.verify_public_policy(env,**{k:x for k,x in a.items() if k!="native"})
    assert not v.verify_standing_policy(env|{v.GATE:"off"},**a)
    assert not v.verify_standing_policy(env|{p.BOUNDED_GATE:"off"},**a)
    assert not v.verify_standing_policy(env|{"VERCEL_TARGET_ENV":"preview"},**a)

@pytest.mark.parametrize("changes",[
    {"wallet_basis":"current_vendor_wallet"}, {"native_gross":0}, {"remaining_lower":2_700_000},
    {"outside_used_upper":0}, {"gross_limit":3_000_000}, {"contract_sha":"a"*64},
    {"initial_wallet_evidence_sha":"d"*64}, {"expires_at":4102444800}, {"contract_expires_at":1},
    {"checked_at":1}, {"contract_checked_at":1}, {"cutoff":4102444800}, {"issue":3}, {"revoke":2},
    {"key_sha256":"a"*64}, {"dpl":"dpl_WrongDeploy123456"}, {"wallet_reviewed_at":4102444800},
])
def test_invalid_native_proof_never_admits(changes):
    e,a,_,_=make()
    a["native"]["lease"].update(changes)
    assert v.verify_standing_policy(e,**a) is None

def test_registration_confinement_and_edited_manifest():
    e,a,_,_=make()
    for patch in ({"sequence":3},{"revoke_sequence":2},{"manifest":a["manifest"]+" "},
                  {"revoke_capsule":a["capsule"]}):
        assert v.verify_standing_policy(e,**(a|patch)) is None
    bad=copy.deepcopy(a["native"]); bad["issue"]["accepted_at"]+=1000
    assert v.verify_standing_policy(e,**(a|{"native":bad})) is None
    bad=copy.deepcopy(a["native"]); bad["revoke"]["kid"]=bad["issue"]["kid"]
    assert v.verify_standing_policy(e,**(a|{"native":bad})) is None


def test_contract_digest_covers_exact_fixed_sources_and_changes_fail_closed(monkeypatch,capsys):
    from tools.full_syllabus import axforge_public_contract_v3_observe as o
    seen=[]
    def read(url):
        seen.append(url)
        return url.encode()
    first,rows=o.collect(read)
    assert seen==sorted(o.URLS) and len(rows)==7
    assert o.collect(read)[0]==first
    assert o.collect(lambda url: url.encode()+(b"changed" if url==o.URLS[0] else b""))[0]!=first
    with pytest.raises(ValueError):
        o.collect(lambda url:b"")
    with pytest.raises(ValueError):
        o.fetch_public("https://not-axforge.example/")
    monkeypatch.delenv(o.GATE,raising=False)
    assert o.main()==2 and json.loads(capsys.readouterr().out)["state"]=="disabled"


@pytest.mark.parametrize("raw",['{','[]','null','"wrong"','{"schema":"signed-public-edition-standing-v3","schema":"other"}',
                               '{"schema":"signed-public-edition-v1","x":NaN}'])
def test_malformed_or_nonobject_manifest_denial_keeps_withdrawal_bound(raw,monkeypatch):
    from types import SimpleNamespace
    from backend.app.services.assistant import axforge_public_bootstrap as b
    from backend.tests.test_axforge_public_delivery import case
    env,src,grant=case()
    svc=b.ProductionPublicService(env,{"not-a-valid-key":object()},platform=lambda _:True)
    rev=dict(dpl=grant.deployment,sha=grant.build_sha,ref=grant.tenant,base_revoke=2)
    resolver=SimpleNamespace(personal_marker_pin=lambda _:SimpleNamespace(revoke_sequence=2,issue_sequence=1,expires_at=grant.expires_at))
    monkeypatch.setattr(svc,"revoke_authority",lambda _:(resolver,object(),rev,False,None))
    row={"manifest":raw,"withdrawable":True,"consent_revision":3}
    monkeypatch.setattr(svc,"one",lambda *a,**k:row)
    bound=svc.current(str(src.actor),src.thread)
    assert bound is not None and bound.revoke_guard==rev and bound.row is row
    assert bound.guard is None and bound.grant is None


def _standing_delivery_case():
    from dataclasses import replace
    from backend.tests.test_axforge_public_delivery import case
    env,src,grant=case()
    now=int(time.time())
    env.update({p.BOUNDED_GATE:p.BOUNDED_GATE_VALUE,v.GATE:v.VALUE})
    grant=replace(grant,funding_mode=p.BOUNDED,aggregate_policy_sha="a"*64,max_input=7012,
          standing_ledger_at=now,standing_contract_until=now+600,standing_owner_until=now+600)
    return env,src,grant


def test_v3_gate_disabled_after_resolution_before_mark_never_marks_or_wires():
    from backend.tests.test_axforge_public_delivery import Native,deploy
    from backend.app.services.assistant import axforge_public_delivery as d
    env,src,grant=_standing_delivery_case()
    class TurningOff(Native):
        async def prior_admission(self,source):
            state=await super().prior_admission(source)
            env[v.GATE]="disabled"
            return state
    writer=TurningOff()
    assert deploy(env,src,grant,writer).result=="disabled"
    assert writer.calls==["prior","cancel"]
    env[v.GATE]=v.VALUE
    class OffAfterMark(Native):
        async def mark_public(self,*args):
            m=await super().mark_public(*args)
            env[v.GATE]="disabled"
            return m
    writer=OffAfterMark()
    assert deploy(env,src,grant,writer).result=="uncertain"
    assert writer.calls==["prior","mark:vendor+personal-ordinal1-no-fallback",d.VendorResult("uncertain")]


def test_v3_native_writer_gate_blocks_pending_new_marks_and_reads(monkeypatch):
    import asyncio
    from backend.app.services.assistant import axforge_public_bootstrap as b,axforge_public_delivery as d
    from backend.tests.test_axforge_public_bootstrap import make_bound
    env,src,grant=_standing_delivery_case(); bound=make_bound(src,grant,env)
    svc=b.ProductionPublicService(env,{},platform=lambda _:True)
    wire=d.compile_public_wire(grant,src,intent="assessment",language="en")
    writer=b.PGPublicWriter(svc,str(src.actor),src.operation,src,bound,wire,"assessment","en",time.monotonic()+24)
    def forbidden(*args,**kwargs): raise AssertionError("no SQL after v3 gate disabled")
    monkeypatch.setattr(svc,"one",forbidden)
    env[v.GATE]="off"
    assert asyncio.run(writer.prior_admission(src)).state=="unavailable"
    assert asyncio.run(writer.mark_public(src,grant,wire))=="route_unverified"
    assert not asyncio.run(writer.live_public(src,grant,None))
    assert writer._publish(src,None,None,200) is None


@pytest.mark.parametrize("mode",["active","changed_target","network_failure","no_target"])
def test_operator_native_current_target_and_network_outside_transaction(mode):
    from contextlib import contextmanager
    from tools.full_syllabus import axforge_public_contract_v3_observe as o
    target={"dpl":"dpl_Valid123456","sequence":7}
    calls=[]
    class Result:
        def __init__(self,row): self.row=row
        def fetchone(self): return self.row
    class DB:
        active=False
        @contextmanager
        def transaction(self):
            assert not self.active; self.active=True
            try: yield
            finally: self.active=False
        def execute(self,sql,args=()):
            assert self.active
            calls.append((sql,args))
            if "current_target" in sql:return Result({"target":None if mode=="no_target" else target})
            if "observe_contract" in sql:
                assert args[:2]==(target["dpl"],7)
                return Result({"ok":mode!="changed_target"})
            if "invalidate_contract" in sql:
                assert args==(target["dpl"],7); return Result({"ok":True})
            return Result(None)
    db=DB()
    def read(url):
        assert not db.active
        assert url in o.URLS
        if mode=="network_failure":raise TimeoutError()
        if mode=="no_target":raise AssertionError("no public reads when no current registration")
        return url.encode()
    result=o.observe_cycle(db,read)
    assert result["wallet_observed"] is False
    state={"active":"public_contract_observed","changed_target":"public_contract_not_current",
           "network_failure":"public_contract_unavailable","no_target":"no_current_registration"}[mode]
    assert result["state"]==state
    sqls=[x[0] for x in calls]
    assert any("observe_contract(" in q for q in sqls)==(mode in ("active","changed_target"))
    assert any("invalidate_contract(" in q for q in sqls)==(mode=="network_failure")


def test_workflow_is_public_main_only_default_off_and_only_ax_observer_database_secret():
    from pathlib import Path
    workflow=(Path(__file__).resolve().parents[2]/".github/workflows/standing-ax-public-contract-v3.yml").read_text()
    assert "github.ref == 'refs/heads/main'" in workflow
    assert "github.event.repository.visibility == 'public'" in workflow
    assert "toJSON(github.event.repository.private) == 'false'" in workflow
    assert "vars.SMARTCAMPUS_STANDING_AX_CONTRACT_V3_ENABLED == 'true'" in workflow
    assert "runs-on: ubuntu-24.04" in workflow and "contents: read" in workflow
    import re
    assert re.findall(r"\$\{\{\s*secrets\.([A-Z0-9_]+)\s*\}\}",workflow)==["SC_AX_PUBLIC_CONTRACT_PROD_DSN"]
    assert "TOKEN" not in workflow and "wallet" not in workflow.split("steps:",1)[-1].casefold()

@pytest.mark.parametrize("event",["schedule","workflow_dispatch"])
def test_contract_operator_cli_only_exact_main_actions(monkeypatch,capsys,event):
    from contextlib import contextmanager
    from tools.full_syllabus import axforge_public_contract_v3_observe as o
    from tools.full_syllabus import standing_cf_operator_v2 as cf
    expected={"GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"yerassyl-clou/SmartCampus",
              "GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":event,
              o.GATE:"reviewed-byte-contract-observer-v3"}
    for key,value in expected.items():
        monkeypatch.setenv(key,value)
    monkeypatch.setenv("SC_AX_PUBLIC_CONTRACT_PROD_DSN","synthetic-test-only")
    calls=[]
    @contextmanager
    def connection(secret,ref,login,group):
        assert (secret,ref,login,group)==("synthetic-test-only","xfixvobhhzdvxajjwjlj",o.LOGIN,o.ROLE)
        calls.append("connection")
        yield object()
    monkeypatch.setattr(cf,"_connection",connection)
    monkeypatch.setattr(o,"observe_cycle",lambda db:{"state":"no_current_registration"})
    for key in expected:
        with monkeypatch.context() as m:
            m.delenv(key,raising=False)
            assert o.main()==2 and json.loads(capsys.readouterr().out)["state"]=="disabled"
            m.setenv(key,"wrong")
            assert o.main()==2 and json.loads(capsys.readouterr().out)["state"]=="disabled"
    assert calls==[]
    assert o.main()==0 and json.loads(capsys.readouterr().out)["state"]=="no_current_registration"
    assert calls==["connection"]
