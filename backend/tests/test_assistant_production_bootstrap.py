"""Real mounted FastAPI composition with two independent synthetic signers."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from runpy import run_path
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from jwt.utils import base64url_encode
import pytest

from backend.app.auth_v2 import require_actor
from backend.app.data import assistant_release_pg
from backend.app.routes.v2 import application, assistant
from backend.app.services.assistant import production_bootstrap as boot, production_binding, release_resolver
from backend.tests.test_assistant_production_binding import _encoded
from backend.tests.test_assistant_production_runtime import ACTOR, platform_signer
from backend.tests.test_assistant_release_resolver import lab


def test_bundled_pins_are_public_and_purpose_separated():
    platform, release = boot._public_keys(boot._PINS)
    assert platform and all(2048 <= key.key_size <= 4096 for key in platform.values())
    assert {pin.purpose for pin in release.values()} == {"issue", "revoke", "groq-ordinary"}
    assert len({pin.public_key.public_bytes_raw() for pin in release.values()}) == len(release)


@pytest.fixture
def mounted(lab, monkeypatch, tmp_path):
    for key, value in lab.env.items():
        monkeypatch.setenv(key, value)
    keys, mint = platform_signer(lab.tokens.target)
    public = {
        "platform": {"keys": [dict(RSAAlgorithm.to_jwk(keys["synthetic"], as_dict=True), kid="synthetic")]},
        "release": [dict(kid=k, purpose=p.purpose, valid_from=p.valid_from, valid_until=p.valid_until,
                         public_key=base64url_encode(p.public_key.public_bytes_raw()).decode("ascii"))
                    for k, p in lab.tokens.pins.items()],
    }
    path = tmp_path / "pins.json"
    path.write_text(json.dumps(public))
    monkeypatch.setattr(boot, "_PINS", path)
    proof = json.loads(lab.proof)
    cloudflare, = [r for r in proof["routes"] if r["provider"] == "cloudflare"]
    cloudflare["token_bound_id"] = "cloudflare.utf8.v1"
    proof["routes"] = [cloudflare]
    encoded = _encoded(proof)
    lab.reader.rows["issue"]["capsule"] = lab.tokens.sign("issue", changes={
        "attestation_sha256": sha256(encoded.encode()).hexdigest(),
    })
    seen = []

    class Database:
        def execute(self, _, args=None):
            if args:
                deployment, purpose = args
                assert deployment == lab.tokens.target.vercel_deployment_id
                return SimpleNamespace(fetchone=lambda: lab.reader(actor=ACTOR, deployment_id=deployment, purpose=purpose))

    @contextmanager
    def transaction(actor, *, consent, repeatable):
        assert actor == ACTOR and not consent and not repeatable
        yield Database()

    def read_attestation(*, actor, deployment_id):
        assert actor == ACTOR and deployment_id == lab.tokens.target.vercel_deployment_id
        seen.append("proof")
        return encoded

    now = datetime.now(timezone.utc)

    def status(service, *, actor):
        assert actor == ACTOR
        assert list(service._approved_notices) == [cloudflare["recipient_id"]]
        assert service._production_scope and not service._v2 and service._live_proofs()
        seen.append("issue")
        return assistant.AssistantStatus(available=True, server_time=now, resets_at=now + timedelta(hours=1))

    class Revoke:
        def status(self, *, actor):
            assert actor == ACTOR
            seen.append("revoke")
            return assistant.DisabledAssistant().status(actor=actor)

        def consent(self, *, actor, key, payload):
            assert not payload.accepted and actor == ACTOR
            seen.append("withdraw")
            return assistant.DisabledAssistant().status(actor=actor)

    monkeypatch.setattr(release_resolver, "transaction", transaction)
    monkeypatch.setattr(assistant_release_pg, "read_attestation", read_attestation, raising=False)
    monkeypatch.setattr(production_binding.SynchronousAssistant, "status", status)
    monkeypatch.setattr(production_binding, "PostgresAssistant", Revoke)
    monkeypatch.setattr(production_binding, "send_once", lambda *_a, **_kw: pytest.fail("external dispatch"))
    api = run_path(application.__file__, run_name="backend.app.routes.v2.test_application")["api"]

    def actor(request: Request):
        assert "x-vercel-oidc-token" not in request.headers
        return ACTOR

    api.dependency_overrides[require_actor] = actor
    app = FastAPI()
    app.mount("/api/v2", api)
    with TestClient(app) as client:
        yield SimpleNamespace(client=client, mint=mint, lab=lab, seen=seen, public=public)


STATUS = "/api/v2/assistant/status"
OIDC = "x-vercel-oidc-token"


def test_boot_requires_dual_proof_per_request_and_never_reuses_an_approval(mounted):
    m = mounted
    token = m.mint()
    response = m.client.get(STATUS, headers={OIDC: token})
    assert response.json()["data"]["available"] is True
    assert token not in response.text and m.seen == ["proof", "issue"]
    assert m.client.get(STATUS).json()["data"]["available"] is False
    m.lab.reader.rows["issue"] = {"sequence": 8, "disabled": True, "capsule": None}
    assert m.client.get(STATUS, headers={OIDC: token}).json()["data"]["available"] is False
    assert m.seen == ["proof", "issue", "revoke"]
    m.lab.reader.rows["revoke"] = {"sequence": 8, "disabled": True, "capsule": None}
    assert m.client.get(STATUS, headers={OIDC: token}).json()["data"]["available"] is False
    assert m.seen == ["proof", "issue", "revoke"]


def test_legacy_v1_does_not_import_optional_standing_runtime(mounted,monkeypatch):
    import builtins
    real_import=builtins.__import__
    seen=[]
    def guarded(name,*args,**kwargs):
        if name.endswith("standing_runtime_v2"):
            seen.append(name)
            raise ImportError("fixture optional standing module unavailable")
        return real_import(name,*args,**kwargs)
    monkeypatch.setattr(builtins,"__import__",guarded)
    response=mounted.client.get(STATUS,headers={OIDC:mounted.mint()})
    assert response.json()["data"]["available"] is True and not seen


def test_ambiguous_unknown_or_foreign_runtime_proof_never_authorizes(mounted, monkeypatch):
    m = mounted
    token = m.mint()
    monkeypatch.setenv("VERCEL_OIDC_TOKEN", token)
    for headers in (
        {}, {"x-forwarded-vercel-oidc-token": token}, [(OIDC, token), (OIDC.upper(), token)],
        {OIDC: token + "," + token}, {OIDC: "untrusted.opaque.token"}, {OIDC: m.mint(environment="preview")},
        {OIDC: m.mint(deployment_id="dpl_" + "X" * 24)}, {OIDC: m.mint(project_id="prj_" + "X" * 24)},
    ):
        assert not m.client.get(STATUS, headers=headers).json()["data"]["available"]
    assert not m.seen
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "9" * 40)
    assert not m.client.get(STATUS, headers={OIDC: token}).json()["data"]["available"]
    assert not m.seen


def test_signed_target_mismatch_and_bad_signer_never_authorize(mounted):
    m = mounted
    authority = m.lab.tokens
    valid = m.lab.reader.rows["revoke"]["capsule"]
    wrong = replace(authority.target, production_supabase_ref="x" * 20)
    for revocation in (
        authority.sign("revoke", changes={"target": wrong.target_claim()}),
        authority.sign("revoke", signer=authority.signers["issue"]),
        authority.sign("revoke", changes={"sequence": 8}), valid + "x",
    ):
        m.lab.reader.rows["revoke"]["capsule"] = revocation
        assert not m.client.get(STATUS, headers={OIDC: m.mint()}).json()["data"]["available"]
    assert not m.seen


def test_attestation_outage_preserves_independent_withdrawal(mounted, monkeypatch):
    m = mounted

    def fail(**_):
        m.seen.append("outage")
        raise RuntimeError("internal data")

    monkeypatch.setattr(assistant_release_pg, "read_attestation", fail)
    headers = {OIDC: m.mint(), "Idempotency-Key": "22222222-2222-4222-8222-222222222222"}
    response = m.client.get(STATUS, headers=headers)
    assert not response.json()["data"]["available"] and "internal data" not in response.text
    assert m.seen == ["outage", "revoke"]
    response = m.client.post("/api/v2/assistant/consent", headers=headers,
                             json={"notice_version": "prior-notice", "accepted": False})
    assert response.status_code == 200 and m.seen == ["outage", "revoke", "withdraw"]


def test_duplicate_or_non_public_key_configuration_rejected(mounted, tmp_path):
    pins = mounted.public
    for index, key in enumerate(("platform", "release", "private")):
        config = json.loads(json.dumps(pins))
        if key == "private":
            config["platform"]["keys"][0]["d"] = "invalid"
        else:
            rows = config["platform"]["keys"] if key == "platform" else config["release"]
            rows.append(rows[0])
        path = tmp_path / f"invalid-{index}.json"
        path.write_text(json.dumps(config))
        with pytest.raises(ValueError):
            boot._public_keys(path)


def test_signed_student_request_reaches_only_cloudflare_with_plain_full_text(mounted, monkeypatch):
    """Real endpoint, production factory, framing, orchestration and validation. Stub PG and wire."""
    from uuid import uuid4
    from backend.app.data.assistant_pg import PreparedRequest
    from backend.app.services.assistant import service
    from backend.app.services.assistant.context import assemble_context
    from backend.app.services.assistant.contracts import WireReply

    doc, chunk, thread = uuid4(), uuid4(), uuid4()
    quote = "The final exam is worth 42.5%."
    text = "Synthetic course.\n" + quote + "\nLast line."
    source = assemble_context(doc, [dict(id=chunk, chunk_index=0, locator="page:1", excerpt=text)],
                              source_sha256="c"*64, expected_chunk_count=1,
                              expected_text_sha256=sha256(text.encode()).hexdigest())
    recipient = "cloudflare-ordinary-v1"
    now = datetime.now(timezone.utc)
    prepared = PreparedRequest("current", (recipient,), False, False, "d"*64, source,
                               now, rollout="all", declared_syllabus=True)
    policy = dict(recipient_id=recipient, provider="cloudflare", model=boot.cloudflare.MODEL,
                  operator="cloudflare", verified_free=True, privacy_verified=True, account_verified=True,
                  max_input_tokens=60000, max_output_tokens=2000, context_tokens=131072,
                  synthetic_only=False, valid_until=now+timedelta(minutes=3))

    def claim(**kw):
        assert kw["prepared"].production_scope
        assert kw["prepared"].release_pin.issue_sequence == kw["prepared"].release_pin.revoke_sequence == 7
        assert "routing_policy_version" not in kw
        return uuid4(), "pending", True

    class Runtime:
        def __init__(self, **kw):
            pass

        def revalidate(self, provider=None):
            pass

        def begin(self, request):
            mounted.seen.append("hold")
            return request.provider

        def mark(self, attempt, request):
            mounted.seen.append("mark")

        def abandon_before_send(self, attempt):
            pytest.fail("unexpected abandon")

        def terminal(self, code):
            pytest.fail(code)

    def wire(request, *, timeout_seconds):
        assert request.provider == "cloudflare" and request.policy.operator == "cloudflare"
        assert json.loads(request.prompt.user)["syllabus_text"] == text
        assert request.prompt.input_tokens == boot.cloudflare.utf8_token_bound(request.prompt.system, request.prompt.user)
        mounted.seen.append("wire")
        answer = _encoded(dict(status="grounded", claims=[dict(text=quote, quotes=[quote])], note=""))
        return WireReply(200, {"success": True, "result": {
            "model": request.model, "usage": {"prompt_tokens": 900, "completion_tokens": 100},
            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": answer}}],
        }})

    def publish(*, checked, **kw):
        citation, = checked.body.citations
        assert text[citation.quote_start:citation.quote_end] == quote
        mounted.seen.append("publish")
        return assistant.AssistantMessage(
            id=uuid4(), role="assistant", kind=checked.body.kind, outcome=checked.body.status, locale="en",
            provider=checked.provider, model=checked.model, text=checked.body.text,
            citations=[assistant.Citation(document_id=doc, chunk_id=chunk, page_or_section=citation.locator, quote=quote)],
        )

    monkeypatch.setattr(production_binding.ServerRouteCatalog, "_policies", staticmethod(lambda *_: [policy]))
    monkeypatch.setattr(production_binding, "ExternalRuntime", Runtime)
    monkeypatch.setattr(production_binding, "send_once", wire)
    monkeypatch.setattr(service, "prepare_request", lambda **_: prepared)
    monkeypatch.setattr(service, "claim_prepared", claim)
    monkeypatch.setattr(service, "publish_external", publish)
    response = mounted.client.post(f"/api/v2/threads/{thread}/assistant/messages",
                                   headers={OIDC: mounted.mint(), "Idempotency-Key": str(uuid4())},
                                   json=dict(question="What is the final exam weight?", locale="en", document_id=str(doc)))
    assert response.status_code == 200
    assert response.json()["data"]["citations"][0]["quote"] == quote
    assert mounted.seen == ["proof", "hold", "mark", "wire", "publish"]
