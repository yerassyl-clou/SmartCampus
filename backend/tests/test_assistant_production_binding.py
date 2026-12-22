"""Offline tests for the deliberately unmounted production composition."""
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from runpy import run_path
from types import SimpleNamespace

import httpx
import pytest

from backend.app.routes.v2 import application
from backend.app.routes.v2.assistant import AssistantFailure
from backend.app.services.assistant import production_binding as gate
from backend.app.services.assistant.contracts import WireReply
from backend.app.services.assistant.providers import _http
from backend.app.services.assistant.service import SynchronousAssistant

NOW = 1_797_900_000
SHA = "a" * 40
LIVE = "abcdefghijklmnopqrst"
STAGE = "zyxwvutsrqponmlkjihg"
HOST = "smartcampus-backend-12ab34cd5-yerassyl-clous-projects.vercel.app"
ACCOUNT = "b" * 32
DEPLOYMENT_ID = "dpl_" + "D" * 24
RELEASE_PIN = gate.ReleaseSequencePin(DEPLOYMENT_ID, 7, 7, NOW+3600)
# Imaginary test marker strings, not real keys or fingerprints derived from real keys.
FAKE_OR = "fixture_noncredential_openrouter"
FAKE_CF = "fixture_noncredential_cloudflare"
KEYS = {"OPENROUTER_API_KEY", "CLOUDFLARE_API_TOKEN", "SMARTCAMPUS_DATABASE_URL"}


def _digest(text):
    return sha256(text.encode()).hexdigest()


def _encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class Watch(dict):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.protected_reads = []

    def get(self, k, default=None):
        if k in KEYS:
            self.protected_reads.append(k)
        return super().get(k, default)

    def __getitem__(self, k):
        if k in KEYS:
            self.protected_reads.append(k)
        return super().__getitem__(k)


def fixtures():
    pairs = [
        ("openrouter", "nvidia/nemotron-3.5-super-vl:free", "nvidia", FAKE_OR),
        ("cloudflare", "@cf/zai-org/glm-4.7-flash", "cloudflare", FAKE_CF),
    ]
    entries, bounds = [], {}
    for provider, model, operator, fake in pairs:
        row = {
            "recipient_id": provider + "-ordinary-v1", "provider": provider, "model": model, "operator": operator,
            "privacy_summary": "Synthetic test evidence, not actual provider terms.",
            "evidence_id": provider + "-record-v1", "checked_at": NOW - 300, "expires_at": NOW + 300,
            "max_input_tokens": 60000, "max_context_tokens": 131072, "max_output_tokens": 2000,
            "ordinary_student_data_allowed": True, "free_account_verified": True,
            "provider_policy_verified": True, "no_paid_fallback": True,
            "zero_charge": {"input":0,"output":0,"request":0,"other":0},
            "profile_totals_verified": [12000, 23000], "token_bound_id": provider+"-tokenizer-v1",
            "credential_fingerprint": _digest(fake),
        }
        if provider == "cloudflare":
            row["account_id"] = ACCOUNT
        entries.append(row)
        bounds[row["token_bound_id"]] = gate.TokenBound(provider, model, operator, lambda system, body: 120)
    manifest = {"schema":"ordinary-v1","routes":entries}
    raw = _encoded(manifest)
    wsid = "33333333-3333-4333-8333-333333333333"
    approval = gate.ProductionAuthorization(SHA, "main", HOST, "https://smartcampus.live", LIVE, STAGE, wsid,
                                            "fixture-release", _digest(raw))
    env = Watch({
        "VERCEL":"1", "VERCEL_ENV":"production", "VERCEL_URL":HOST, "VERCEL_GIT_COMMIT_REF":"main",
        "VERCEL_GIT_COMMIT_SHA":SHA, "VERCEL_DEPLOYMENT_ID":DEPLOYMENT_ID, "SMARTCAMPUS_PRODUCTION_REF":"main",
        "SMARTCAMPUS_PRODUCTION_WORKSPACE":"1", "SMARTCAMPUS_WORKSPACE_SERVICE":"1", "SMARTCAMPUS_WORKSPACE_AUTH":"1",
        "SMARTCAMPUS_RELEASE_MODE":"workspace", "SMARTCAMPUS_CAPTURE_FROM_INSTALL":"1",
        "SMARTCAMPUS_PRODUCTION_SUPABASE_REF":LIVE, "SMARTCAMPUS_PREVIEW_SUPABASE_REF":STAGE,
        "SMARTCAMPUS_SUPABASE_URL":"https://"+LIVE+".supabase.co",
        "SMARTCAMPUS_METRICS_WORKSPACE_ID":wsid, "SMARTCAMPUS_METRICS_RELEASE_ID":"fixture-release",
        "SMARTCAMPUS_ASSISTANT_PRODUCTION_ORIGIN":"https://smartcampus.live",
        "SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE":"reviewed-ordinary-v1",
        "SMARTCAMPUS_ASSISTANT_PRODUCTION_ATTESTATION":raw,
        "OPENROUTER_API_KEY":FAKE_OR, "CLOUDFLARE_API_TOKEN":FAKE_CF,
        "SMARTCAMPUS_DATABASE_URL":"secret-boundary-placeholder",
    })
    return env, approval, bounds, manifest


def test_default_gates_do_not_mount_production(monkeypatch):
    env, approval, bounds, _ = fixtures()
    assert gate.production_assistant(env, clock=lambda:NOW) is None
    assert not env.protected_reads
    for k, v in env.items():
        monkeypatch.setenv(k,v)
    api = run_path(application.__file__, run_name="backend.app.routes.v2.test_application")["api"]
    assert getattr(api.state,"bound_syllabus_assistant",None) is None
    assert isinstance(gate.production_assistant(env, authorization=approval, token_bounds=bounds,
                                               release_pin=RELEASE_PIN, approval_alive=lambda:True, clock=lambda:NOW), SynchronousAssistant)
    assert not env.protected_reads


@pytest.mark.parametrize("runtime,value", [
    ("VERCEL_ENV","preview"), ("VERCEL","0"), ("VERCEL_URL","moving-alias.vercel.app"),
    ("VERCEL_GIT_COMMIT_REF","feature/fake"), ("VERCEL_GIT_COMMIT_SHA","f"*40),
    ("SMARTCAMPUS_SUPABASE_URL","https://preview-ref.supabase.co"),
    ("SMARTCAMPUS_PREVIEW_SUPABASE_REF",LIVE), ("SMARTCAMPUS_PRODUCTION_SUPABASE_REF",STAGE),
    ("SMARTCAMPUS_WORKSPACE_SERVICE","0"), ("SMARTCAMPUS_WORKSPACE_AUTH","0"),
    ("SMARTCAMPUS_METRICS_RELEASE_ID","another-release"),
    ("SMARTCAMPUS_ASSISTANT_PRODUCTION_ORIGIN","https://wrong.example"),
    ("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE","on"),
    ("SMARTCAMPUS_ASSISTANT_PRODUCTION_ATTESTATION","{}"),
])
def test_tenant_release_and_preview_mismatch_do_not_read_secrets(runtime, value):
    env, approval, bounds, _ = fixtures()
    env[runtime] = value
    assert gate.production_assistant(env, authorization=approval, token_bounds=bounds, release_pin=RELEASE_PIN,
                                     approval_alive=lambda:True, clock=lambda:NOW) is None
    assert not env.protected_reads


@pytest.mark.parametrize("route,mutate", [
    (0, lambda r: r.update(ordinary_student_data_allowed=False)),
    (0, lambda r: r.update(zero_charge={"input":False,"output":0,"request":0,"other":0})),
    (0, lambda r: r.update(zero_charge={"input":1,"output":0,"request":0,"other":0})),
    (0, lambda r: r.update(provider_policy_verified=False)),
    (0, lambda r: r.update(checked_at=NOW+10)),
    (0, lambda r: r.update(expires_at=NOW)),
    (0, lambda r: r.update(expires_at=NOW+90000)),
    (0, lambda r: r.update(model="openai/gpt-oss-120b")),
    (0, lambda r: r.update(max_output_tokens=2001)),
    (0, lambda r: r.update(profile_totals_verified=[12000,23000.0])),
    (0, lambda r: r.update(token_bound_id="unreviewed-estimator")),
    (0, lambda r: r.update(operator="different-final-processor")),
    (1, lambda r: r.pop("account_id")),
    (1, lambda r: r.update(account_id="not-account")),
    (1, lambda r: r.update(max_context_tokens=900000)),
])
def test_rejects_wrong_evidence_even_if_pinned(route, mutate):
    env, approval, bounds, manifest = fixtures()
    mutate(manifest["routes"][route])
    env["SMARTCAMPUS_ASSISTANT_PRODUCTION_ATTESTATION"] = raw = _encoded(manifest)
    approval = replace(approval, attestation_sha256=_digest(raw))
    assert gate.production_assistant(env, authorization=approval, token_bounds=bounds, release_pin=RELEASE_PIN,
                                     approval_alive=lambda:True, clock=lambda:NOW) is None
    assert not env.protected_reads


def test_requires_primary_route_and_canonical_unambiguous_evidence():
    env, approval, bounds, manifest = fixtures()
    for raw in (
        _encoded({"schema":"ordinary-v1","routes":manifest["routes"][1:]}),
        _encoded({"schema":"ordinary-v1","routes":list(reversed(manifest["routes"]))}),
        json.dumps(manifest, indent=2),
        _encoded(manifest).replace('"schema":"ordinary-v1"', '"schema":"bad","schema":"ordinary-v1"'),
    ):
        env["SMARTCAMPUS_ASSISTANT_PRODUCTION_ATTESTATION"] = raw
        assert gate.production_assistant(env, authorization=replace(approval, attestation_sha256=_digest(raw)),
                                         token_bounds=bounds, release_pin=RELEASE_PIN,
                                     approval_alive=lambda:True, clock=lambda:NOW) is None
        assert not env.protected_reads


def _candidates(monkeypatch, env, approval, bounds, proofs, clock):
    policies = [
        {"recipient_id":r["recipient_id"], "provider":r["provider"], "model":r["model"], "operator":r["operator"],
         "verified_free": True, "privacy_verified": True, "account_verified": True, "max_input_tokens":60000,
         "context_tokens":131072, "max_output_tokens":2000, "synthetic_only":False,
         "valid_until":datetime.fromtimestamp(NOW+200, timezone.utc)} for r in proofs["routes"]
    ]
    monkeypatch.setattr(gate.ServerRouteCatalog, "_policies", staticmethod(lambda actor, prepared: policies))
    service = gate.production_assistant(env, authorization=approval, token_bounds=bounds, release_pin=RELEASE_PIN, approval_alive=lambda:True, clock=clock)
    source = SimpleNamespace(coverage="manifest_verified", full_text="Exact stored text.")
    prepared = SimpleNamespace(source=source, recipient_ids=tuple(r["recipient_id"] for r in proofs["routes"]),
                               synthetic_approved=False, declared_syllabus=True, rollout="all")
    user = _encoded({"locale":"en","today_almaty":"2026-12-22","syllabus_text":source.full_text,"question":"Hello"})
    kwargs = dict(actor="fixture", prepared=prepared, system="system", user=user, deadline=float("inf"))
    return service, kwargs


def test_deferred_header_never_leaves_shared_transport_and_materializes_only_in_sender(monkeypatch):
    env, approval, bounds, proofs = fixtures()
    service, kwargs = _candidates(monkeypatch,env,approval,bounds,proofs,lambda:NOW)
    candidates = service._routes_factory(**kwargs)
    assert set(candidates) == {"openrouter","cloudflare"}
    openrouter = candidates["openrouter"].build()
    cloudflare = candidates["cloudflare"].build()
    assert ACCOUNT in cloudflare.url and cloudflare.headers["Authorization"] == "Bearer " + _http.WITHHELD_CREDENTIAL
    assert not env.protected_reads
    monkeypatch.setattr(_http, "_validate_binding", lambda *_args, **_kw: None)
    resp = _http.send_once(cloudflare, timeout_seconds=1, transport=httpx.MockTransport(
        lambda _req: pytest.fail("the unmaterialized bearer must never leave this process")))
    assert resp.error_class == "skipped_policy"
    calls = []
    monkeypatch.setattr(gate,"send_once",lambda request, **opts: calls.append((request, opts)) or WireReply(200))
    assert service._send(openrouter, timeout_seconds=5).status_code == 200
    assert env.protected_reads == ["OPENROUTER_API_KEY"]
    assert len(calls) == 1 and calls[0][0].headers["Authorization"] == "Bearer " + FAKE_OR
    assert calls[0][0].payload == openrouter.payload and calls[0][0].url == openrouter.url
    assert 0 < calls[0][1]["timeout_seconds"] <= 5
    env["CLOUDFLARE_API_TOKEN"] = "a-different-test-sentinel-account-token"
    assert service._send(cloudflare, timeout_seconds=5).delivery_uncertain
    assert len(calls) == 1 and env.protected_reads[-1] == "CLOUDFLARE_API_TOKEN"


def test_expired_proof_or_noncanonical_source_cannot_look_up_provider_secrets(monkeypatch):
    env, approval, bounds, proofs = fixtures()
    now = [NOW]
    service, kwargs = _candidates(monkeypatch,env,approval,bounds,proofs,lambda:now[0])
    candidate = service._routes_factory(**kwargs)["openrouter"].build()
    assert service._routes_factory(**{**kwargs,"user":_encoded({"syllabus_text":"wrong"})}) == {}
    kwargs["prepared"].source.coverage = "legacy_contiguous_only"
    assert service._routes_factory(**kwargs) == {}
    now[0] = NOW+301
    monkeypatch.setattr(gate,"send_once",lambda *_args,**_kw: pytest.fail("expired attempt"))
    assert service._send(candidate, timeout_seconds=5).delivery_uncertain
    with pytest.raises(AssistantFailure) as exc:
        service.ask(actor="fixture", key="fixture", thread_id="fixture", payload=None)
    assert exc.value.code == "assistant_disabled" and not env.protected_reads


def test_only_the_canonical_consented_line_hint_can_enter_production_envelope(monkeypatch):
    env, approval, bounds, proofs = fixtures()
    service, kwargs = _candidates(monkeypatch, env, approval, bounds, proofs, lambda: NOW)
    prepared = kwargs["prepared"]
    prepared.follow_up_refs = SimpleNamespace(lines=((1, 1),))
    prepared.include_recent_context = True
    body = json.loads(kwargs["user"])
    approved = {**body, "syllabus_reference_lines": [[1, 1]]}
    assert set(service._routes_factory(**{**kwargs, "user": _encoded(approved)})) == {"openrouter", "cloudflare"}
    for mismatch in (body, {**approved, "syllabus_reference_lines": [[2, 2]]}, {**approved, "history": "old text"}):
        assert service._routes_factory(**{**kwargs, "user": _encoded(mismatch)}) == {}
    prepared.include_recent_context = False
    assert service._routes_factory(**{**kwargs, "user": _encoded(approved)}) == {}
    assert not env.protected_reads


def revocation_fixture():
    env, ordinary, _, _ = fixtures()
    protected = KEYS | {"SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE", "SMARTCAMPUS_ASSISTANT_PRODUCTION_ATTESTATION"}

    class RevocationEnvironment(Watch):
        def get(self, key, default=None):
            assert key not in protected, "the revoke-only binding must not read inference settings or keys"
            return super().get(key, default)

    for k in protected:
        env.pop(k, None)
    env["SMARTCAMPUS_ASSISTANT_PRODUCTION_REVOCATION_GATE"] = "host-pinned-revocation-v1"
    pin = gate.ProductionRevocationAuthorization(
        ordinary.deployment_sha, ordinary.branch, ordinary.backend_hostname, ordinary.origin,
        ordinary.production_ref, ordinary.isolated_preview_ref, ordinary.metrics_workspace_id,
        ordinary.metrics_release_id,
    )
    return RevocationEnvironment(env), pin


def test_revocation_only_separate_explicit_pin_and_not_auto_mounted(monkeypatch):
    env, pin = revocation_fixture()
    assert gate.production_revoke_only_assistant(env) is None
    _, ordinary, bounds, _ = fixtures()
    assert gate.production_revoke_only_assistant(env, authorization=ordinary) is None
    assert gate.production_assistant(env, authorization=pin, token_bounds=bounds, release_pin=RELEASE_PIN,
                                     approval_alive=lambda:True, clock=lambda:NOW) is None
    result = gate.production_revoke_only_assistant(env, authorization=pin)
    assert isinstance(result, gate.ProductionRevocationAssistant)
    assert not isinstance(result, SynchronousAssistant)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    api = run_path(application.__file__, run_name="backend.app.routes.v2.test_application")["api"]
    assert getattr(api.state,"bound_syllabus_assistant",None) is None


@pytest.mark.parametrize("runtime,wrong", [
    ("VERCEL_ENV","preview"),
    ("VERCEL_URL","smartcampus-backend-fake.test"),
    ("VERCEL_GIT_COMMIT_SHA","d"*40),
    ("VERCEL_GIT_COMMIT_REF","feature/wrong"),
    ("SMARTCAMPUS_PRODUCTION_SUPABASE_REF",STAGE),
    ("SMARTCAMPUS_PREVIEW_SUPABASE_REF",LIVE),
    ("SMARTCAMPUS_SUPABASE_URL","https://wrong-tenant.supabase.co"),
    ("SMARTCAMPUS_METRICS_RELEASE_ID","scope-from-preview"),
    ("SMARTCAMPUS_ASSISTANT_PRODUCTION_REVOCATION_GATE","off"),
])
def test_revocation_binding_checks_host_each_call_and_never_writes_with_drift(monkeypatch,runtime,wrong):
    from backend.app.routes.v2.assistant import ConsentWrite

    env, pin = revocation_fixture()
    monkeypatch.setattr(gate,"PostgresAssistant",lambda:pytest.fail("untrusted tenant must not access the DB"))
    service = gate.production_revoke_only_assistant(env, authorization=pin)
    env[runtime] = wrong
    assert gate.production_revoke_only_assistant(env, authorization=pin) is None
    assert service.status(actor="fixture").available is False
    revoke = ConsentWrite(accepted=False, notice_version="stale-policy")
    with pytest.raises(AssistantFailure) as exc:
        service.consent(actor="fixture", key="fixture", payload=revoke)
    assert exc.value.code == "assistant_unavailable"


def test_mounted_revocation_surface_blocks_acceptance_inference_and_anonymous_calls(monkeypatch):
    from fastapi.testclient import TestClient
    from backend.app.auth_v2 import require_actor
    from backend.app.routes.v2.assistant import ALMATY, AssistantStatus, ConsentState

    env, pin = revocation_fixture()
    for k,v in env.items():
        monkeypatch.setenv(k,v)
    api = run_path(application.__file__,run_name="backend.app.routes.v2.test_application")["api"]
    api.state.bound_syllabus_assistant = gate.production_revoke_only_assistant(env, authorization=pin)
    seen = []
    token = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"

    class FakePostgres:
        def status(self, *, actor):
            seen.append(("status",actor))
            return status(False)

        def consent(self, *, actor, key, payload):
            assert payload.accepted is False and payload.notice_version == "old-ui-version"
            seen.append(("revoke",actor,str(key)))
            return status(True)

        def ask(self, **kw):
            pytest.fail("the revoke-only class must not attempt inference")

    def status(revoked):
        now = datetime.now(ALMATY)
        return AssistantStatus(available=False,notice_version="current-ui-version",server_time=now,resets_at=now,
            consent=ConsentState(accepted=False,has_unrevoked=not revoked,
                                 notice_version=None if revoked else "old-ui-version"))

    monkeypatch.setattr(gate,"PostgresAssistant",FakePostgres)
    monkeypatch.setattr(gate,"send_once",lambda *_args,**_kw:pytest.fail("provider transport"))
    with TestClient(api) as client:
        assert client.get("/assistant/status").status_code == 401
        assert client.post("/assistant/consent",headers={"Idempotency-Key":token},
                           json={"notice_version":"old-ui-version","accepted":False}).status_code == 401
        assert not seen
        api.dependency_overrides[require_actor] = lambda: "verified-actor"
        st = client.get("/assistant/status")
        assert st.status_code == 200 and st.json()["data"]["consent"]["has_unrevoked"]
        base = {"headers":{"Idempotency-Key":token}}
        accept = client.post("/assistant/consent",json={"notice_version":"current-ui-version","accepted":True},**base)
        assert ((accept.status_code,accept.json()["error"]["code"]) == (409,"assistant_disabled"))
        generate = client.post(f"/threads/{token}/assistant/messages",
                            json={"question":"Hello","locale":"en","document_id":token},**base)
        assert (generate.status_code,generate.json()["error"]["code"]) == (409,"assistant_disabled")
        good = client.post("/assistant/consent",json={"notice_version":"old-ui-version","accepted":False},**base)
        assert good.status_code == 200 and not good.json()["data"]["consent"]["has_unrevoked"]
    assert seen == [("status","verified-actor"),("revoke","verified-actor",token)]


def test_allowlist_admits_only_pinned_synthetic_syllabus_and_question(monkeypatch):
    env, approval, bounds, proofs = fixtures()
    service, kwargs = _candidates(monkeypatch, env, approval, bounds, proofs, lambda:NOW)
    prepared = kwargs["prepared"]
    prepared.rollout = "allowlist"
    prepared.synthetic_approved = True
    body = json.loads(kwargs["user"])
    body["question"] = "What does the final line say about the capstone?"
    assert set(service._routes_factory(**{**kwargs, "user":_encoded(body)})) == {"openrouter","cloudflare"}
    assert service._routes_factory(**kwargs) == {}  # nonapproved question
    prepared.synthetic_approved = False
    assert service._routes_factory(**{**kwargs, "user":_encoded(body)}) == {}
    prepared.rollout = "all"
    assert set(service._routes_factory(**kwargs)) == {"openrouter","cloudflare"}
    prepared.declared_syllabus = False
    assert service._routes_factory(**kwargs) == {}


def test_in_flight_mode_change_does_not_reinterpret_existing_canary():
    from backend.app.data.assistant_audience_pg import check_production_audience
    class Calls:
        def __init__(self): self.read = False
        def execute(self, _query, _params):
            self.read = True
            return SimpleNamespace(fetchone=lambda:{"admitted":True})
    db = Calls()
    prepared = SimpleNamespace(production_scope=True, declared_syllabus=True,
                               rollout="allowlist", synthetic_approved=True)
    payload = SimpleNamespace(document_id="offline",question="What is the final exam weight?")
    with pytest.raises(AssistantFailure,match="assistant_disabled"):
        check_production_audience(db, payload, prepared, "all")
    assert not db.read
    check_production_audience(db, payload, prepared, "allowlist")
    assert db.read
