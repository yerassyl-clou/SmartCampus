"""The default-off mount and trusted injection are exercised without cloud I/O."""
from dataclasses import replace
from time import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.app.routes.v2 import application, assistant
from backend.app.services.assistant import release_resolver
from backend.app.services.assistant import vercel_identity as platform
from backend.app.services.assistant.production_runtime import ProductionRuntimeAdapter
from backend.app.services.assistant.release_capsule import DeploymentIdentity


ACTOR = "11111111-1111-4111-8111-111111111111"
TARGET = DeploymentIdentity(
    "team_" + "T" * 24, "prj_" + "P" * 24, "dpl_" + "D" * 24,
    "smartcampus-backend-abc123def-yerassyl-clous-projects.vercel.app",
    "12345", "main", "a" * 40, "a" * 20, "z" * 20,
    "33333333-3333-4333-8333-333333333333", "fixture-release",
)


@pytest.fixture
def client(monkeypatch):
    api = FastAPI()
    api.middleware("http")(application.boundary)
    api.include_router(assistant.router)
    api.dependency_overrides[assistant.require_actor] = lambda: ACTOR
    for key in ("VERCEL_ENV", "VERCEL_TARGET_ENV"):
        monkeypatch.setenv(key, "production")
    monkeypatch.setenv("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE", "reviewed-ordinary-v1")
    monkeypatch.setenv("SMARTCAMPUS_ASSISTANT_PRODUCTION_REVOCATION_GATE", "host-pinned-revocation-v1")
    monkeypatch.setattr(application, "api", api)
    monkeypatch.setattr(application, "service", True)
    return TestClient(api)


@pytest.fixture
def signer():
    return platform_signer(TARGET)


def platform_signer(expected):
    jwt = pytest.importorskip("jwt")
    rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def mint(**overrides):
        now = int(time())
        claims = {
            "iss": platform._ISSUER, "aud": platform._AUDIENCE, "sub": platform._SUBJECT,
            "iat": now - 10, "nbf": now - 5, "exp": now + 300, "environment": "production",
            "owner": platform._TEAM, "owner_id": expected.vercel_team_id,
            "project": platform._PROJECT, "project_id": expected.vercel_project_id,
            "deployment_id": expected.vercel_deployment_id,
            **overrides,
        }
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "synthetic"})

    return {"synthetic": key.public_key()}, mint


def adapter(source, *, keys=None, expected=TARGET):
    return ProductionRuntimeAdapter(expected, keys or {}, {}, {}, source)


def test_no_implicit_mount_from_env_or_http_headers(client, monkeypatch):
    token = "opaque-client-token"
    monkeypatch.setenv("VERCEL_OIDC_TOKEN", token)
    failure = client.post("/assistant/consent", headers={
        "X-Vercel-OIDC-Token": token, "Idempotency-Key": "22222222-2222-4222-8222-222222222222",
    }, json={"accepted": True, "notice_version": "not-a-grant"})
    assert failure.status_code == 409 and failure.json()["error"]["code"] == "assistant_disabled"
    assert client.get("/assistant/status", headers={"X-Vercel-OIDC-Token": token}).json()["data"]["available"] is False


def test_preview_cannot_install_or_use_production_adapter(client, monkeypatch):
    configured = adapter(lambda: pytest.fail("Preview must not ask for a production token"))
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert application.install_production_assistant_runtime(configured) is False
    application.api.state.production_syllabus_runtime = configured
    assert client.get("/assistant/status").json()["data"]["available"] is False


def test_production_cannot_use_bound_preview_service(client):
    from backend.app.services.assistant.preview_binding import PreviewRevocationAssistant
    application.api.state.bound_syllabus_assistant = PreviewRevocationAssistant(
        lambda: pytest.fail("Production must not use the Preview binding"),
    )
    configured = adapter(lambda: pytest.fail("Ambiguous scope must deny"))
    assert application.install_production_assistant_runtime(configured) is False
    application.api.state.production_syllabus_runtime = configured
    assert client.get("/assistant/status").json()["data"]["available"] is False


def test_unsigned_arbitrary_resolver_cannot_be_installed(client):
    class Arbitrary:
        def resolve(self, *_):
            pytest.fail("Only the exact verified adapter type is accepted")
    fake = Arbitrary()
    assert application.install_production_assistant_runtime(fake) is False
    application.api.state.production_syllabus_runtime = fake
    assert client.get("/assistant/status").json()["data"]["available"] is False


def test_request_scoped_resolver_uses_fixed_target_and_no_fallback(client, signer, monkeypatch):
    keys, mint = signer
    trusted = [mint()]
    pinned = adapter(lambda: tuple(trusted), keys=keys)
    keys.clear()  # Mutation of the caller's key map cannot change enrollment.
    assert application.install_production_assistant_runtime(pinned) is True
    assert application.install_production_assistant_runtime(pinned) is False
    seen = []

    def status(resolver, *, actor):
        seen.append(resolver)
        assert actor == ACTOR and resolver._expected is TARGET
        assert resolver._attestation == ""  # Adapter never falls back to an env-supplied proof.
        return assistant.DisabledAssistant().status(actor=actor)

    monkeypatch.setattr(release_resolver.ProductionApprovalResolver, "status", status)
    assert client.get("/assistant/status").status_code == 200
    assert client.get("/assistant/status").status_code == 200
    assert len(seen) == 2 and seen[0] is not seen[1]

    token = trusted.pop()
    for rejected in ((), (token, token), (f"{token},{token}",),
                     (mint(deployment_id="dpl_" + "X" * 24),), (mint(environment="preview"),)):
        trusted[:] = rejected
        assert client.get("/assistant/status", headers={"X-Vercel-OIDC-Token": token}).status_code == 200
    assert len(seen) == 2  # No approval or fallback path after invalid platform proof.
    trusted[:] = [token]
    monkeypatch.setenv("VERCEL_TARGET_ENV", "preview")
    assert client.get("/assistant/status").status_code == 200
    assert len(seen) == 2


def test_signature_cannot_define_its_own_expected_deployment(signer):
    keys, mint = signer
    almost = replace(TARGET, vercel_deployment_id="dpl_" + "A" * 24)
    runtime = adapter(lambda: (mint(),), keys=keys, expected=almost)
    assert runtime.resolve({"VERCEL_ENV": "production", "VERCEL_TARGET_ENV": "production"}) is None


def test_unavailable_trusted_runtime_source_is_closed(client):
    def unavailable():
        raise RuntimeError("Do not disclose SDK error details")
    assert application.install_production_assistant_runtime(adapter(unavailable)) is True
    result = client.get("/assistant/status")
    assert result.status_code == 200 and result.json()["data"]["available"] is False
    assert "Do not disclose" not in result.text


def test_in_flight_resolver_rechecks_platform_proof_without_rereading_source(signer, monkeypatch):
    keys, mint = signer
    token, calls = mint(), []

    def source():
        calls.append("source")
        return (token,)

    monkeypatch.setattr(release_resolver.ProductionApprovalResolver, "_verified_host", lambda _: True)
    runtime = adapter(source, keys=keys)
    resolved = runtime.resolve({"VERCEL_ENV": "production", "VERCEL_TARGET_ENV": "production"})
    assert resolved._verified_host() is True
    from backend.app.services.assistant import production_runtime
    monkeypatch.setattr(production_runtime, "verify_vercel_identity", lambda *args, **kwargs: None)
    assert resolved._verified_host() is None
    assert calls == ["source"]
