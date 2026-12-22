import json
from runpy import run_path

import pytest

from backend.app.routes.v2 import application
from backend.app.routes.v2.assistant import AssistantFailure
from backend.app.services.assistant import preview_binding as binding
from backend.app.services.assistant.preview_binding import preview_assistant
from backend.app.services.assistant.service import SynchronousAssistant

BRANCH = "feature/full-syllabus-assistant"
REF = "abcdefghijklmnopqrst"


def fixture():
    manifest = [{"recipient_id":"openrouter-qa", "provider":"openrouter",
                 "model":"nvidia/nemotron-3.5-super-vl:free", "operator":"nvidia",
                 "privacy_summary":"Policy verified for synthetic samples only.",
                 "max_input_tokens":100_000, "context_tokens":131_072,
                 "max_output_tokens":2_000, "expires_at":20_000, "account_free_verified":True,
                 "synthetic_data_allowed":True, "token_bound_verified":True}]
    return {
        "VERCEL":"1", "VERCEL_ENV":"preview", "VERCEL_GIT_COMMIT_REF":BRANCH,
        "SMARTCAMPUS_RELEASE_MODE":"workspace", "SMARTCAMPUS_WORKSPACE_SERVICE":"1",
        "SMARTCAMPUS_PREVIEW_SUPABASE_REF":REF, "SMARTCAMPUS_SUPABASE_URL":f"https://{REF}.supabase.co",
        "SMARTCAMPUS_ASSISTANT_PREVIEW_GATE":"protected-synthetic-v1",
        "SMARTCAMPUS_ASSISTANT_PREVIEW_VERIFIED_ROUTES":json.dumps(manifest),
    }


@pytest.mark.parametrize(("key", "value"), [
    ("VERCEL_ENV","production"), ("VERCEL_GIT_COMMIT_REF","main"),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_GATE","on"), ("SMARTCAMPUS_PRODUCTION_WORKSPACE","1"),
    ("SMARTCAMPUS_SUPABASE_URL","https://wrong.supabase.co"),
    ("SMARTCAMPUS_ASSISTANT_PREVIEW_VERIFIED_ROUTES",'[{"provider":"unverified"}]'),
])
def test_binding_fails_closed_by_environment_and_proof(key, value):
    assert preview_assistant({**fixture(),key:value},clock=lambda:100) is None


def test_existing_default_never_decrypts_or_reads_secrets():
    class NoSecrets(dict):
        def get(self, name, default=None):
            assert name not in {"OPENROUTER_API_KEY","CLOUDFLARE_API_TOKEN"}
            return super().get(name, default)
    assert isinstance(preview_assistant(NoSecrets(fixture()),clock=lambda:100), SynchronousAssistant)
    assert preview_assistant(NoSecrets(fixture()),clock=lambda:21_000) is None


@pytest.mark.parametrize("account", [None, "b" * 31, "A" * 32, "a" * 32])
def test_cloudflare_preview_proof_requires_exact_account_identifier(account):
    env = fixture()
    manifest = json.loads(env["SMARTCAMPUS_ASSISTANT_PREVIEW_VERIFIED_ROUTES"])
    manifest[0].update(provider="cloudflare", model="@cf/zai-org/glm-4.7-flash", operator="cloudflare",
                       expected_account_id=account)
    env["SMARTCAMPUS_ASSISTANT_PREVIEW_VERIFIED_ROUTES"] = json.dumps(manifest)
    assert (preview_assistant(env, clock=lambda:100) is not None) is (account == "a" * 32)


def test_composition_is_bound_to_mounted_v2_app(monkeypatch):
    env = fixture()
    doc = json.loads(env["SMARTCAMPUS_ASSISTANT_PREVIEW_VERIFIED_ROUTES"])
    import time
    doc[0]["expires_at"] = int(time.time()) + 1800
    env["SMARTCAMPUS_ASSISTANT_PREVIEW_VERIFIED_ROUTES"] = json.dumps(doc)
    for k,v in env.items():
        monkeypatch.setenv(k,v)
    api = run_path(application.__file__,run_name="backend.app.routes.v2.test_application")["api"]
    assert isinstance(api.state.bound_syllabus_assistant,SynchronousAssistant)
    monkeypatch.setenv("VERCEL_ENV","production")
    api = run_path(application.__file__,run_name="backend.app.routes.v2.test_application")["api"]
    assert getattr(api.state,"bound_syllabus_assistant",None) is None


def test_expired_preview_can_only_revoke_through_an_explicit_tenant_pin(monkeypatch):
    from types import SimpleNamespace
    env = {**fixture(), "SMARTCAMPUS_WORKSPACE_AUTH": "1",
           "SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE": "protected-synthetic-revocation-v1"}
    events = []
    class Store:
        def status(self, **values):
            events.append(("status", values["actor"]))
            return "status"
        def consent(self, **values):
            assert values["payload"].accepted is False
            events.append(("revoke", values["actor"]))
            return "revoked"
    monkeypatch.setattr(binding, "PostgresAssistant", Store)
    clock = [100]
    warm = preview_assistant(env, clock=lambda:clock[0])
    clock[0] = 21_000
    assert preview_assistant(env, clock=lambda:clock[0]) is None
    env.pop("SMARTCAMPUS_ASSISTANT_PREVIEW_GATE")
    cold = binding.preview_revocation_assistant(env)
    for service in (warm,cold):
        assert service.status(actor="fixture") == "status"
        assert service.consent(actor="fixture", key="stable", payload=SimpleNamespace(accepted=False)) == "revoked"
        with pytest.raises(AssistantFailure, match="assistant_disabled"):
            service.consent(actor="fixture", key="new", payload=SimpleNamespace(accepted=True))
        with pytest.raises(AssistantFailure, match="assistant_disabled"):
            service.ask(actor="fixture", key="new", thread_id="no", payload=None)
    assert events == [("status","fixture"),("revoke","fixture")]*2
    env["SMARTCAMPUS_SUPABASE_URL"] = 'https://wrong.supabase.co'
    assert binding.preview_revocation_assistant(env) is None
    with pytest.raises(AssistantFailure, match="assistant_unavailable"):
        cold.consent(actor="fixture", key="stable", payload=SimpleNamespace(accepted=False))
    assert len(events) == 4
