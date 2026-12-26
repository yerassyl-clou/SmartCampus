"""Local release authorization integration, offline and deliberately unmounted."""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.routes.v2.assistant import AssistantFailure, get_assistant_service
from backend.app.services.assistant import production_binding as binding
from backend.app.services.assistant import release_resolver as rr
from backend.app.services.assistant.release_capsule import DeploymentIdentity
from backend.tests.test_assistant_production_binding import fixtures as provider_fixtures, _encoded
from backend.tests.test_assistant_release_capsule import CapsuleTest, jwt, Ed25519PrivateKey

ACTOR = "11111111-1111-4111-8111-111111111111"


class Reader:
    def __init__(self):
        self.rows, self.reads = {}, []

    def __call__(self, *, actor, deployment_id, purpose):
        self.reads.append((actor, deployment_id, purpose))
        return self.rows.get(purpose)


@pytest.fixture
def lab():
    if jwt is None or Ed25519PrivateKey is None:
        pytest.skip("requires approved verification dependency")
    tokens = CapsuleTest("test_approved_issue_and_longer_purpose_limited_revoke")
    tokens.setUp()
    env, grant, bounds, manifest = provider_fixtures()
    now = int(time.time())
    for row in manifest["routes"]:
        row["checked_at"], row["expires_at"] = now-60, now+300
    proof = _encoded(manifest)
    digest = sha256(proof.encode()).hexdigest()
    env.update({
        "VERCEL_TARGET_ENV":"production", "VERCEL_PROJECT_ID":tokens.target.vercel_project_id,
        "VERCEL_DEPLOYMENT_ID":tokens.target.vercel_deployment_id, "VERCEL_GIT_PROVIDER":"github",
        "VERCEL_GIT_REPO_ID":tokens.target.git_repo_id, "VERCEL_GIT_REPO_OWNER":"yerassyl-clou",
        "VERCEL_GIT_REPO_SLUG":"SmartCampus",
        "SMARTCAMPUS_ASSISTANT_PRODUCTION_REVOCATION_GATE":"host-pinned-revocation-v1",
    })
    tokens.target = replace(tokens.target, backend_hostname=grant.backend_hostname,
        production_supabase_ref=grant.production_ref, preview_supabase_ref=grant.isolated_preview_ref,
        metrics_workspace_id=grant.metrics_workspace_id, metrics_release_id=grant.metrics_release_id)
    reader = Reader()
    reader.rows.update(issue={"sequence":7,"disabled":False,
                              "capsule":tokens.sign("issue",changes={"attestation_sha256":digest})},
                       revoke={"sequence":7,"disabled":False,"capsule":tokens.sign("revoke")})
    svc = rr.ProductionApprovalResolver(env,verified_deployment=tokens.target,public_keys=tokens.pins,
                                        token_bounds=bounds,read_approval=reader,approved_attestation=proof)
    return SimpleNamespace(env=env, reader=reader, svc=svc, tokens=tokens, digest=digest, bounds=bounds, proof=proof)


def error(code, fn):
    with pytest.raises(AssistantFailure) as exc:
        fn()
    assert exc.value.code == code


def test_real_factories_choose_exact_signed_both_without_startup_or_key_reads(lab):
    assert not lab.env.protected_reads
    assert get_assistant_service(SimpleNamespace(app=SimpleNamespace(
        state=SimpleNamespace(bound_syllabus_assistant=lab.svc)))).status(actor=ACTOR).available is False
    issue = lab.svc._issue(ACTOR)
    revoke = lab.svc._revoke(ACTOR)
    assert isinstance(issue,binding.SynchronousAssistant)
    assert type(revoke) is binding.ProductionRevocationAssistant
    assert not lab.env.protected_reads
    assert all(row == (ACTOR,lab.tokens.target.vercel_deployment_id,purpose)
               for row, purpose in zip(lab.reader.reads, ("issue","revoke","revoke")))


def test_a_trusted_identity_is_mandatory_before_checking_any_row(lab):
    nearly = rr.ProductionApprovalResolver(lab.env, verified_deployment=None, public_keys=lab.tokens.pins,
                token_bounds=lab.bounds, read_approval=lab.reader)
    assert not nearly.status(actor=ACTOR).available
    lab.env["VERCEL_DEPLOYMENT_ID"] = "dpl_"+"Y"*24
    assert lab.svc._issue(ACTOR) is None and lab.svc._revoke(ACTOR) is None
    assert lab.reader.reads == [] and not lab.env.protected_reads


@pytest.mark.parametrize("latest", [
    None,
    {"sequence":8,"disabled":True,"capsule":None},
    {"sequence":8,"disabled":False,"capsule":"invalid.prod.capsule"},
    {"sequence":8,"disabled":0,"capsule":"incorrect row type"},
])
def test_missing_invalid_tombstoned_issue_does_not_block_explicit_revoke(lab,monkeypatch,latest):
    lab.reader.rows["issue"] = latest
    assert lab.svc._issue(ACTOR) is None and lab.svc._revoke(ACTOR) is not None
    calls = []
    class Revoke:
        def consent(self, **kw):
            calls.append(kw)
            return object()
    monkeypatch.setattr(rr,"production_revoke_only_assistant",lambda *_a,**_kw:Revoke())
    monkeypatch.setattr(rr,"production_assistant",lambda *_a,**_kw:pytest.fail("must not compose issue"))
    start = len(lab.reader.reads)
    lab.svc.consent(actor=ACTOR,key=uuid4(),payload=SimpleNamespace(accepted=False))
    assert len(calls) == 1 and [r[2] for r in lab.reader.reads[start:]] == ["revoke"]
    error("assistant_disabled",lambda:lab.svc.consent(actor=ACTOR,key=uuid4(),payload=SimpleNamespace(accepted=True)))
    error("assistant_disabled",lambda:lab.svc.ask(actor=ACTOR,key=uuid4(),thread_id=uuid4(),payload=None))


def test_same_capsule_revalidation_stops_egress_and_current_issue_without_revoke(lab,monkeypatch):
    observed = []
    def template(_env, *, authorization, token_bounds, approval_alive, approved_attestation, release_pin):
        assert authorization.attestation_sha256 == lab.digest and approved_attestation == lab.proof
        assert (release_pin.deployment_id, release_pin.issue_sequence, release_pin.revoke_sequence) == (
            lab.tokens.target.vercel_deployment_id, lab.reader.rows["issue"]["sequence"],
            lab.reader.rows["revoke"]["sequence"])
        observed.append(approval_alive)
        return object()
    monkeypatch.setattr(rr,"production_assistant",template)
    assert lab.svc._issue(ACTOR) is not None
    current, = observed
    assert current() is True
    # A newly signed issue capsule does not replace the grant of an in-flight request.
    lab.reader.rows["issue"] = {"sequence":8,"disabled":False,"capsule":lab.tokens.sign(
        "issue",changes={"sequence":8,"attestation_sha256":lab.digest})}
    assert current() is False
    assert lab.svc._issue(ACTOR) is not None
    current = observed[-1]
    assert current() is True
    lab.reader.rows["revoke"] = {"sequence":8,"disabled":True,"capsule":None}
    assert current() is False and lab.svc._issue(ACTOR) is None
    error("assistant_unavailable",lambda:lab.svc.consent(actor=ACTOR,key=uuid4(),payload=SimpleNamespace(accepted=False)))


def test_reader_uses_fresh_auth_bound_transaction_and_only_latest_rpc(monkeypatch):
    calls = []
    row = {"sequence":7,"disabled":True,"capsule":None}
    class Database:
        def execute(self, sql, args=None):
            calls.append((sql,args))
            return self

        def fetchone(self):
            return row
    @contextmanager
    def transaction(actor,consent,repeatable):
        calls.append((actor,consent,repeatable))
        yield Database()
    monkeypatch.setattr(rr,"transaction",transaction)
    dep = "dpl_"+"D"*24
    assert rr.read_latest_release_approval(actor=ACTOR,deployment_id=dep,purpose="revoke") == row
    assert calls[0] == (ACTOR,False,False)
    assert calls[-1][1] == (dep,"revoke")
    assert "assistant_read_release_approval" in calls[-1][0] and len(calls) == 3


def test_invalidated_latest_row_stops_actual_factory_before_credential(lab, monkeypatch):
    import json
    from datetime import datetime, timezone

    source = SimpleNamespace(coverage="manifest_verified", full_text="Synthetic syllabus.")
    prepared = SimpleNamespace(
        source=source, recipient_ids=("openrouter-ordinary-v1","cloudflare-ordinary-v1"),
        declared_syllabus=True, synthetic_approved=False, rollout="all",
    )
    proof = json.loads(lab.proof)
    policies = [
        {"recipient_id":r["recipient_id"],"provider":r["provider"],"model":r["model"],"operator":r["operator"],
         "verified_free":True,"privacy_verified":True,"account_verified":True,"synthetic_only":False,
         "max_input_tokens":60000,"max_output_tokens":2000,"context_tokens":131072,
         "valid_until":datetime.fromtimestamp(time.time()+180, timezone.utc)}
        for r in proof["routes"]
    ]
    monkeypatch.setattr(binding.ServerRouteCatalog,"_policies",staticmethod(lambda *_args:policies))
    monkeypatch.setattr(binding,"send_once",lambda *_args,**_kw:pytest.fail("superseded release cannot send"))
    issue = lab.svc._issue(ACTOR)
    prompt = _encoded({"locale":"en","today_almaty":"2026-12-22","syllabus_text":source.full_text,"question":"Hello"})
    candidate = issue._routes_factory(actor=ACTOR,prepared=prepared,system="fixture",user=prompt,
                                      deadline=float("inf"))["openrouter"].build()
    assert not lab.env.protected_reads
    lab.reader.rows["issue"] = {"sequence":8,"disabled":True,"capsule":None}
    blocked = issue._send(candidate,timeout_seconds=0.8)
    assert blocked.delivery_uncertain is True and not lab.env.protected_reads


@pytest.mark.parametrize('primary,unrevoked,withdraw_reader,expected', [
    (True,True,True,'assistant_unavailable'),
    (False,True,True,'assistant_disabled'),
    (True,False,True,'assistant_disabled'),
    (True,True,False,'assistant_disabled'),
])
def test_expired_issue_is_known_pre_dispatch_only_with_current_revoke_and_prior_consent(
        lab,monkeypatch,primary,unrevoked,withdraw_reader,expected):
    from datetime import datetime,timezone
    from backend.app.routes.v2.assistant import AssistantQuestion, AssistantStatus, ConsentState
    now = datetime.now(timezone.utc)
    lab.reader.rows['issue']['capsule'] = lab.tokens.sign('issue',changes={
        'attestation_sha256':lab.digest, 'iat':lab.tokens.now-300, 'nbf':lab.tokens.now-250,
        'exp':lab.tokens.now-10,
    })
    if not withdraw_reader:
        lab.reader.rows['revoke'] = {'sequence':8,'disabled':True,'capsule':None}
    reads = []
    def status(self,*,actor):
        reads.append(actor)
        return AssistantStatus(available=False, used=0 if primary else None,
            consent=ConsentState(has_unrevoked=unrevoked),resets_at=now,server_time=now)
    monkeypatch.setattr(binding.PostgresAssistant,'status',status)
    monkeypatch.setattr(rr,'production_assistant',lambda *_a,**_kw:pytest.fail('issue composition after expiry'))
    question=AssistantQuestion(question='When is the project due?',locale='en',document_id=str(uuid4()))
    error(expected, lambda:lab.svc.ask(actor=ACTOR,key=uuid4(),thread_id=uuid4(),payload=question))
    assert reads==([ACTOR] if withdraw_reader else [])
    assert not lab.env.protected_reads


def test_disabled_from_already_composed_issue_is_not_reclassified(lab,monkeypatch):
    from backend.app.routes.v2.assistant import AssistantQuestion
    class Issue:
        def ask(self,**kw):
            raise AssistantFailure('assistant_disabled')
    monkeypatch.setattr(lab.svc,'_issue',lambda actor:Issue())
    monkeypatch.setattr(lab.svc,'_revoke',lambda actor:pytest.fail('not known pre-dispatch'))
    question=AssistantQuestion(question='When is the project due?',locale='en',document_id=str(uuid4()))
    error('assistant_disabled',lambda:lab.svc.ask(actor=ACTOR,key=uuid4(),thread_id=uuid4(),payload=question))
