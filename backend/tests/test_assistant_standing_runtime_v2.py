"""Standing mount: real detached fixture signatures + platform proof, no HTTP."""
from contextlib import contextmanager
from datetime import datetime,timezone
from hashlib import sha256
import base64,time
from types import SimpleNamespace
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.services.assistant import production_bootstrap as boot, production_binding as binding
from backend.app.services.assistant import release_scope_v2 as sig, standing_runtime_v2 as rt
from backend.app.services.assistant.release_capsule import DeploymentIdentity,PinnedPublicKey
from backend.tests.test_assistant_production_runtime import ACTOR,platform_signer

def iso(t):return datetime.fromtimestamp(t,timezone.utc).isoformat()
def b64(x):return base64.urlsafe_b64encode(x).decode().rstrip("=")
def digest(x):return sha256(x.encode()).hexdigest()

@pytest.fixture
def lab(monkeypatch):
    return _build_lab(monkeypatch,int(time.time()))


def _build_lab(monkeypatch,now):
    ident=DeploymentIdentity("team_fixture123","prj_fixture123","dpl_fixture123",
        "smartcampus-backend-abcde1234-yerassyl-clous-projects.vercel.app","123456","main",
        "a"*40,"xfixvobhhzdvxajjwjlj","tuzspnktaesibhpecrzo",str(UUID(int=1)),"metrics-fixture")
    token_keys={p:Ed25519PrivateKey.generate() for p in ("issue","revoke")}
    public={p+"-fixture":PinnedPublicKey(p,k.public_key(),now-600,now-10) for p,k in token_keys.items()}
    account,credential="b"*32,digest("fixture-only-inference-credential")
    route={**sig._STATIC,**{f:True for f in sig._FLAGS},
        "privacy_summary":"Fixture public-material notice","evidence_id":"fixture-proof",
        "provider_policy_id":"policy-fixture","terms_review_id":"terms-fixture","token_bound_id":"cloudflare.utf8.v1",
        "writer_fence_id":"fence-fixture","account_id":account,"credential_fingerprint":credential,
        "profile_totals_verified":[12000,23000]}
    raw=sig._canon({"schema":"ordinary-v2-standing-cf","route":route}).decode()
    def mint(p,seq):
        head={"alg":"EdDSA","typ":sig._TYP[p],"kid":p+"-fixture"}
        body={"schema":2,"purpose":p,"iss":sig.ISSUER,"aud":sig._AUD[p],"sub":ident.subject,
              "sequence":seq,"iat":now-200,"nbf":now-199,"accept_by":now-50,
              "jti":str(UUID(int=2)),"target":ident.target_claim(),"review_ref":"review-fixture"}
        if p=="issue":body["attestation_sha256"]=digest(raw)
        text=b64(sig._canon(head))+"."+b64(sig._canon(body))
        return text+"."+b64(token_keys[p].sign(text.encode()))
    tokens={"issue":mint("issue",2),"revoke":mint("revoke",1)}
    s=dict(format="standing-v2",deployment_id=ident.vercel_deployment_id,source_sha=ident.git_sha,
        prod_ref=ident.production_supabase_ref,preview_ref=ident.preview_supabase_ref,issue_sequence=2,revoke_sequence=1,
        issue_kid="issue-fixture",revoke_kid="revoke-fixture",issue_key_state="retired",revoke_key_state="active",
        issue_capsule_sha256=digest(tokens["issue"]),revoke_capsule_sha256=digest(tokens["revoke"]),
        accepted_at=iso(now-100),exclusive_until=iso(now+3600),static_proof_sha256=digest(raw),
        dashboard_checked_at=iso(now-300),free_dashboard_sha256="c"*64,writer_fence_id="fence-fixture",
        account_id=account,credential_fingerprint=credential,prior_prod_carry_floor=927,prior_preview_carry_floor=0,
        witness_generation=1)
    day=dict(account_id=account,invalidated=False,generation=4,expires_at=iso(now+600),
             deployment_id=ident.vercel_deployment_id,issue_sequence=2,revoke_sequence=1)
    env={"VERCEL":"1","VERCEL_ENV":"production","VERCEL_TARGET_ENV":"production","VERCEL_URL":ident.backend_hostname,
        "VERCEL_GIT_COMMIT_REF":"main","VERCEL_GIT_COMMIT_SHA":ident.git_sha,"VERCEL_DEPLOYMENT_ID":ident.vercel_deployment_id,
        "VERCEL_PROJECT_ID":ident.vercel_project_id,"VERCEL_GIT_PROVIDER":"github","VERCEL_GIT_REPO_ID":ident.git_repo_id,
        "VERCEL_GIT_REPO_OWNER":"yerassyl-clou","VERCEL_GIT_REPO_SLUG":"SmartCampus",
        "SMARTCAMPUS_PRODUCTION_REF":"main","SMARTCAMPUS_PRODUCTION_WORKSPACE":"1","SMARTCAMPUS_WORKSPACE_SERVICE":"1",
        "SMARTCAMPUS_WORKSPACE_AUTH":"1","SMARTCAMPUS_RELEASE_MODE":"workspace","SMARTCAMPUS_CAPTURE_FROM_INSTALL":"1",
        "SMARTCAMPUS_PRODUCTION_SUPABASE_REF":ident.production_supabase_ref,"SMARTCAMPUS_PREVIEW_SUPABASE_REF":ident.preview_supabase_ref,
        "SMARTCAMPUS_SUPABASE_URL":f"https://{ident.production_supabase_ref}.supabase.co",
        "SMARTCAMPUS_METRICS_WORKSPACE_ID":ident.metrics_workspace_id,"SMARTCAMPUS_METRICS_RELEASE_ID":ident.metrics_release_id,
        "SMARTCAMPUS_ASSISTANT_PRODUCTION_ORIGIN":"https://smartcampus.live",
        "SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE":rt.MODE,"SMARTCAMPUS_ASSISTANT_PRODUCTION_REVOCATION_GATE":"host-pinned-revocation-v1",
        "SMARTCAMPUS_ASSISTANT_PERSONAL_METER_GATE":"personal-canonical-v1"}
    controls={"static_native":True,"native":True,"issue":True,"revoke":True,"raw":raw}
    seen=[]
    class DB:
        def execute(self,query,params=None):
            if "read_standing_cf_v2" in query:
                _,purpose,_,_=params
                value=None if not controls[purpose] else {"scope":dict(s),"sequence":s[purpose+"_sequence"],
                    "disabled":False,"capsule":tokens[purpose]}
            elif "assistant_read_attestation" in query:value={"proof":controls["raw"]}
            elif "read_standing_cf_day_v2" in query:value={"day":dict(day)}
            elif "axp_static_pair_current" in query:
                [guard]=params
                value={"admitted":controls["static_native"] and guard.obj["base_issue_sha"]==s["issue_capsule_sha256"] and guard.obj["base_revoke_sha"]==s["revoke_capsule_sha256"]}
            elif "standing_cf_day_v2_current" in query:
                seen.append(tuple(params));value={"admitted":controls["native"] and params[-1]==day["generation"]}
            else:value=None
            return SimpleNamespace(fetchone=lambda:value)
    @contextmanager
    def tx(actor,**kw):
        assert actor==ACTOR
        yield DB()
    monkeypatch.setattr(rt,"transaction",tx)
    monkeypatch.setattr(binding,"send_once",lambda *a,**kw:pytest.fail("egress during mount test"))
    platform,mint_platform=platform_signer(ident)
    monkeypatch.setattr(boot,"_public_keys",lambda *_:(platform,public))
    def resolver(token=None,ordinary_only=False):
        reset=boot._TOKENS.set((mint_platform() if token is None else token,))
        try:return boot.resolve_production(env,ACTOR,ordinary_only=ordinary_only)
        finally:boot._TOKENS.reset(reset)
    return SimpleNamespace(s=s,day=day,env=env,controls=controls,seen=seen,resolve=resolver,
        ident=ident,tokens=tokens,raw=raw,keys=public,now=now)

def test_mount_exact_dual_proof_daily_generation_and_no_alternate(lab):
    r=lab.resolve()
    assert type(r) is rt.StandingProductionResolver and r._verified_host()
    service=r._issue(ACTOR)
    assert type(service) is binding._ProductionService
    assert list(service._approved_notices)==["cloudflare.glm47.flash.production-v1"]
    assert service._release_pin.standing_generation==4 and service._live_proofs() is True and lab.seen
    # Same compact canonical full-source template on the exact standing pin,
    # never a different or stale generation. Existing wire validator still
    # verifies the complete immutable source envelope.
    from dataclasses import replace
    from backend.app.services.assistant.prompt import CLOUDFLARE_COMPACT_SYSTEM,SYSTEM
    runtime=object.__new__(service._hooks_factory)
    runtime.prepared=SimpleNamespace(production_scope=True,release_pin=service._release_pin)
    request=SimpleNamespace(provider="cloudflare",model="@cf/zai-org/glm-4.7-flash")
    assert service._canonical_cf_long_read and runtime._expected_system(request)==CLOUDFLARE_COMPACT_SYSTEM
    runtime.prepared.release_pin=replace(service._release_pin,standing_generation=5)
    assert runtime._expected_system(request)==SYSTEM
    assert r.personal_marker_pin(ACTOR) is None and r.ordinary_recipient_pin(ACTOR,"x","y") is None
    assert lab.resolve(ordinary_only=True).personal_marker_pin(ACTOR) is None
    assert lab.resolve(token="not-a-platform-token") is None
    lab.day["generation"]=5
    assert not service._live_proofs()
    assert r._issue(ACTOR)._release_pin.standing_generation==5

@pytest.mark.parametrize("fault",["native","invalidated","badproof","issue_disabled","issue_revoked","scope_expired","wrong_target"])
def test_hold_will_not_fall_back_and_withdrawal_independent(lab,fault):
    r=lab.resolve()
    assert r._issue(ACTOR) is not None
    if fault=="native":lab.controls["native"]=False
    if fault=="invalidated":lab.day["invalidated"]=True
    if fault=="badproof":lab.controls["raw"]+=" "
    if fault=="issue_disabled":lab.controls["issue"]=False
    if fault=="issue_revoked":lab.s["issue_key_state"]="revoked"
    if fault=="scope_expired":lab.s["exclusive_until"]=iso(lab.now-1)
    if fault=="wrong_target":lab.day["deployment_id"]="dpl_otherfixture"
    assert r._issue(ACTOR) is None
    assert isinstance(r._revoke(ACTOR),binding.ProductionRevocationAssistant)
    assert r.personal_marker_pin(ACTOR) is None

def test_latest_withdrawal_key_revoked_blocks_boot(lab):
    r=lab.resolve()
    lab.s["revoke_key_state"]="revoked"
    assert r._issue(ACTOR) is None and r._revoke(ACTOR) is None
    assert lab.resolve() is None


@pytest.fixture
def operator_lab(monkeypatch,request):
    from tools.full_syllabus import standing_cf_operator_v2 as op
    # The positive ACK test needs enough same-day lease headroom. Pin only
    # this operator's synthetic clock, not the process/OS wall clock; build
    # the signed scope, ledger cut and observation from that same instant.
    now=getattr(request,"param",1798200000)  # 2026-12-25 12:00:00 UTC
    monkeypatch.setattr(op,"time",SimpleNamespace(time=lambda:now,
                        strftime=time.strftime,gmtime=time.gmtime))
    return _build_lab(monkeypatch,now)


@pytest.fixture
def operator_cycle(operator_lab,monkeypatch):
    from tools.full_syllabus import standing_cf_operator_v2 as op
    from backend.app.services.assistant.release_daily_guard_v2 import SubscriptionObservation
    lab=operator_lab
    class Conn:
        autocommit=True
        def __init__(self):self.sql=[]
        def execute(self,sql):
            self.sql.append(sql)
            return SimpleNamespace(fetchone=lambda:{"value":True})
    prod,preview=Conn(),Conn()
    p=dict(scope=lab.s,issue_capsule=lab.tokens["issue"],revoke_capsule=lab.tokens["revoke"],proof=lab.raw,
      heads_current=True,activation_exact=True,window_start=lab.now//86400*86400,observed_at=lab.now-1,
      prod_gross=585,prod_carry=927,prod_pending=0,same_day_prod_ceiling=7000,generation=4)
    q=dict(preview_ref=lab.ident.preview_supabase_ref,window_start=p["window_start"],observed_at=lab.now-1,
           preview_gross=0,preview_carry=0,preview_pending=0,preview_off=True,preview_expired=True,
           preview_receipt_sha256="d"*64)
    calls=[]; observations=[]; invalid=[]
    ack_fault={}
    monkeypatch.setattr(op,"_prod",lambda db:p)
    monkeypatch.setattr(op,"_preview",lambda db:q)
    monkeypatch.setattr(op,"_invalidate",lambda db,record,reason:invalid.append(reason))
    fingerprint=digest("fixture-only-billing-key")
    def observe(route,witness,key):
        assert route.account_id==lab.s["account_id"] and witness.billing_token_fingerprint==fingerprint
        observations.append(1)
        return SubscriptionObservation(route.account_id,fingerprint,lab.now,200,
            {"success":True,"result":[],"result_info":{"page":1,"per_page":25,"next_page":False}},True)
    monkeypatch.setattr(op,"read_subscriptions_observation",observe)
    def apply(db,fields):
        calls.append(fields)
        p["generation"]=fields["generation"]
        p["current_proof_sha256"]=fields["proof_sha256"]
        p.update(current_guard_active=True,current_effective_expiry=fields["expires_at"],
                 current_guard_day_start=p["window_start"])
        p.update(ack_fault)
        raise ConnectionError("fixture ACK lost")
    monkeypatch.setattr(op,"_apply",apply)
    def run():return op.run_cycle(prod,preview,billing_key="fixture-only-billing-key",
                              billing_key_fingerprint=fingerprint,public_keys=lab.keys)
    return SimpleNamespace(lab=lab,op=op,prod=prod,preview=preview,p=p,q=q,calls=calls,
                           observations=observations,invalid=invalid,ack_fault=ack_fault,
                           fingerprint=fingerprint,run=run)


def test_private_operator_cycle_one_read_and_unknown_ack_readback(operator_cycle):
    c=operator_cycle
    lab,op,prod,p,q=c.lab,c.op,c.prod,c.p,c.q
    calls,observations,invalid,ack_fault,run=c.calls,c.observations,c.invalid,c.ack_fault,c.run
    r=run()
    assert r.state=="confirmed" and r.generation==5
    assert len(calls)==len(observations)==1 and not invalid
    assert prod.sql==[op._LOCK_SQL,op._UNLOCK_SQL]
    # Lost ACK and immutable matching digest alone are not confirmation.
    faults=({"heads_current":False,"activation_exact":False},{"current_guard_active":False},
            {"current_effective_expiry":lab.now-1},{"current_guard_day_start":p["window_start"]-86400},
            {"current_effective_expiry":True})
    for fault in faults:
        ack_fault.clear();ack_fault.update(fault)
        p.update(heads_current=True,activation_exact=True)
        prior=len(calls)
        assert run().state=="unconfirmed"
        assert len(calls)==len(observations)==prior+1  # one apply, no resend
    ack_fault.clear();p.update(heads_current=True,activation_exact=True)
    prior=len(calls)
    p["prod_pending"]=1
    assert run().state=="busy" and not invalid and len(calls)==prior
    q["preview_pending"]=1
    assert run().state=="hold" and invalid==["evidence_unavailable"] and len(calls)==prior
    q["preview_pending"]=0;p["prod_pending"]=0;q["preview_off"]=False
    assert run().state=="hold" and invalid[-1]=="fence_lost" and len(observations)==prior
    q["preview_off"]=True;lab.s["issue_key_state"]="revoked"
    assert run().state=="hold" and invalid[-1]=="evidence_unavailable" and len(observations)==prior
    assert op.run_cycle(prod,prod,billing_key="x",billing_key_fingerprint=c.fingerprint,public_keys=lab.keys).state=="unavailable"


@pytest.mark.parametrize("operator_lab,expected",[
    pytest.param(1798242719,"confirmed",id="301-seconds-before-expiry"),
    pytest.param(1798242720,"hold",id="300-seconds-before-expiry"),
    pytest.param(1798242986,"hold",id="ci-incident-34-seconds-before-expiry"),
],indirect=["operator_lab"])
def test_private_operator_cycle_daily_expiry_boundary(operator_cycle,expected):
    c=operator_cycle
    r=c.run()
    assert r.state==expected
    # The operator currently observes once before deriving the expiry. The
    # near-boundary HOLD may invalidate, but must never attempt an apply.
    assert c.observations==[1]
    assert c.prod.sql==[c.op._LOCK_SQL,c.op._UNLOCK_SQL] and not c.preview.sql
    if expected=="confirmed":
        assert r.generation==5 and c.p["generation"]==5
        assert len(c.calls)==1 and not c.invalid
        assert c.calls[0]["expires_at"]==c.lab.now+301
    else:
        assert r.generation is None and c.p["generation"]==4
        assert not c.calls and c.invalid==["evidence_unavailable"]


def test_private_operator_session_guard_busy_has_no_reads(lab,monkeypatch):
    from tools.full_syllabus import standing_cf_operator_v2 as op
    class Conn:
        autocommit=True
        def execute(self,sql):
            assert sql==op._LOCK_SQL
            return SimpleNamespace(fetchone=lambda:{"value":False})
    monkeypatch.setattr(op,"_prod",lambda *_:pytest.fail("busy operator must not read"))
    assert op.run_cycle(Conn(),Conn(),billing_key="x",billing_key_fingerprint="x",
                        public_keys=lab.keys).state=="busy"


@pytest.mark.parametrize("guard_current",[False,True])
def test_standing_fair_share_status_rechecks_current_snapshot(lab,monkeypatch,guard_current):
    from backend.app.data import workspace_pg
    from backend.app.data.assistant_release_pg import ReleaseSequencePin
    from backend.app.routes.v2.assistant import AssistantStatus,AssistantFailure
    service=object.__new__(binding._ProductionService)
    service._live_host=lambda:True
    service._live_proofs=lambda:True
    service._shared_meter=True
    service._shared_offer=lambda actor:True
    service._release_pin=ReleaseSequencePin(lab.ident.vercel_deployment_id,2,1,lab.now+600,4,
        lab.ident.git_sha,lab.ident.production_supabase_ref)
    now=datetime.fromtimestamp(lab.now,timezone.utc)
    state=AssistantStatus(available=True,server_time=now,resets_at=now,used=1)
    monkeypatch.setattr(binding.SynchronousAssistant,"status",lambda *_a,**_kw:state)
    seen=[]
    class DB:
        def execute(self,query):
            assert "personal_usage" in query
            seen.append("meter")
            return SimpleNamespace(fetchone=lambda:{"daily_used":2,"resets_at":now,"budget_installed":False})
    @contextmanager
    def tx(actor,**kw):yield DB()
    def bind(db,pin):
        assert pin is service._release_pin
        seen.append("standing")
        if not guard_current:raise AssistantFailure("assistant_disabled")
    monkeypatch.setattr(workspace_pg,"transaction",tx)
    monkeypatch.setattr(binding,"bind_standing_pin",bind)
    result=service.status(actor=ACTOR)
    assert result.available is guard_current
    assert result.used==(2 if guard_current else None)
    assert seen==(["standing","meter"] if guard_current else ["standing"])

def test_owner_static_free_requires_exact_mode_and_native_guard(lab):
    # No fake daily proof: explicit immutable owner mode selected by native
    # reader, with same signed host, source, keys, actor and generation.
    lab.day.update(admission_mode="owner_static_free_v3",expires_at=iso(lab.now+3300))
    r=lab.resolve()
    assert r._issue(ACTOR) is None
    assert r._revoke(ACTOR) is not None
    lab.env[rt.STATIC_FREE_GATE]=rt.STATIC_FREE_MODE
    r=lab.resolve()
    issue=r._issue(ACTOR)
    assert issue is not None and issue._release_pin.expires_at==lab.now+3300
    assert issue._live_proofs() is True
    # A gateway/feature flag is never authority without native current row.
    lab.controls["native"]=False
    assert issue._live_proofs() is False
    assert r._issue(ACTOR) is None and r._revoke(ACTOR) is not None


@pytest.mark.parametrize("mode",["unknown","owner_static_free_v2",None,4])
def test_owner_static_confused_mode_denied_without_legacy_fallback(lab,mode):
    lab.env[rt.STATIC_FREE_GATE]=rt.STATIC_FREE_MODE
    lab.day["admission_mode"]=mode
    r=lab.resolve()
    assert r._issue(ACTOR) is None
    assert r._revoke(ACTOR) is not None


def test_static_cutoff_revocation_generation_and_mode_invalidate_prior_pin(lab):
    lab.env[rt.STATIC_FREE_GATE]=rt.STATIC_FREE_MODE
    r=lab.resolve()
    observed=r._issue(ACTOR)
    assert observed is not None
    # Old observed permission cannot survive transition just because the
    # same historical seed generation is retained (mode and expiry bind).
    lab.day.update(admission_mode="owner_static_free_v3",expires_at=iso(lab.now+3300))
    assert not observed._live_proofs()
    static=r._issue(ACTOR)
    assert static is not None and static._live_proofs()
    lab.day["invalidated"]=True
    assert not static._live_proofs()
    assert r._issue(ACTOR) is None and r._revoke(ACTOR) is not None
