import base64
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes import session


PATH = "/api/v2/session"
ORIGIN = "https://" + "s" * 20 + ".supabase.co"
KEY = "sb_publishable_test"
OWNER = "4b6a9d78-b0ba-45bf-8676-07ea8251cda6"


def bearer(**overrides):
    claims = {
        "sub": OWNER,
        "session_id": "78594b74-de8e-4f89-a5a5-22ec2df18057",
        "iss": ORIGIN + "/auth/v1",
        "aud": "authenticated",
        "role": "authenticated",
        "exp": int(time.time()) + 60,
        "is_anonymous": False,
        **overrides,
    }
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return {"Authorization": f"Bearer header.{payload}.signature"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("SMARTCAMPUS_WORKSPACE_AUTH", "1")
    monkeypatch.setenv("SMARTCAMPUS_SUPABASE_URL", ORIGIN)
    monkeypatch.setenv("SMARTCAMPUS_SUPABASE_PUBLISHABLE_KEY", KEY)
    return TestClient(app)


@pytest.fixture
def supabase(monkeypatch):
    def configure(*responses):
        replies = iter(responses)
        requests = []

        def dispatch(request):
            requests.append(request)
            response = next(replies)
            if isinstance(response, Exception):
                raise response
            return response

        def make_client(origin, publishable_key, token):
            return httpx.AsyncClient(
                base_url=origin,
                headers={"apikey": publishable_key, "Authorization": f"Bearer {token}"},
                transport=httpx.MockTransport(dispatch),
            )

        monkeypatch.setattr(session, "supabase_client", make_client)
        return requests

    return configure


def owner_user():
    return httpx.Response(200, json={
        "id": OWNER, "email": "owner@example.test", "user_metadata": {"full_name": "Sample Owner"},
    })


def test_workspace_is_disabled_by_default(client, supabase, monkeypatch):
    requests = supabase()
    monkeypatch.delenv("SMARTCAMPUS_WORKSPACE_AUTH")
    assert client.get(PATH, headers=bearer()).status_code == 404
    assert client.delete(PATH, headers=bearer()).status_code == 404
    assert client.get("/api/deadlines").status_code == 200
    assert requests == []


@pytest.mark.parametrize(("environment", "release", "status"), [
    ("production", "workspace", 404),
    ("preview", "synthetic", 404),
    ("preview", "workspace", 401),
])
def test_hosted_workspace_gate(client, supabase, monkeypatch, environment, release, status):
    requests = supabase()
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", environment)
    monkeypatch.setenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "s" * 20)
    monkeypatch.setenv("SMARTCAMPUS_RELEASE_MODE", release)
    assert client.get(PATH).status_code == status
    assert requests == []


def test_misconfigured_endpoint_fails_closed(client, supabase, monkeypatch):
    requests = supabase()
    monkeypatch.setenv("SMARTCAMPUS_SUPABASE_URL", "https://outside.test")
    response = client.get(PATH, headers=bearer())
    assert response.status_code == 503
    assert "no-store" in response.headers["cache-control"]
    assert requests == []


@pytest.mark.parametrize("claims", [
    {"iss": "https://anotherproject.supabase.co/auth/v1"},
    {"aud": "anon"},
    {"exp": 1},
    {"exp": "9999999999"},
    {"role": "service_role"},
    {"session_id": "malformed"},
    {"session_id": "00000000-0000-0000-0000-000000000000"},
    {"is_anonymous": True},
])
def test_rejects_bad_claims_before_network(client, supabase, claims):
    requests = supabase()
    assert client.get(PATH, headers=bearer(**claims)).status_code == 401
    assert requests == []


def test_rejects_missing_and_malformed_session(client, supabase):
    requests = supabase()
    assert client.get(PATH).status_code == 401
    assert client.get(PATH, headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401
    assert requests == []


def test_verifies_with_gotrue_and_rls_then_serves_owner(client, supabase):
    requests = supabase(owner_user(), httpx.Response(200, json="active"))
    headers = bearer(aud=["authenticated"])
    response = client.get(PATH, headers=headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {"data": {
        "verified": True, "allowed_mode": "workspace", "role": "owner",
        "email": "owner@example.test", "display_name": "Sample Owner",
    }}
    assert [(request.method, request.url.path) for request in requests] == [
        ("GET", "/auth/v1/user"), ("POST", "/rest/v1/rpc/workspace_session_access"),
    ]
    assert all(request.headers["Authorization"] == headers["Authorization"] for request in requests)
    assert all(request.headers["apikey"] == KEY for request in requests)


@pytest.mark.parametrize(("result", "status"), [("denied", 403), ("invalid", 401), (True, 503)])
def test_rpc_controls_access(client, supabase, result, status):
    supabase(owner_user(), httpx.Response(200, json=result))
    response = client.get(PATH, headers=bearer())
    assert response.status_code == status
    assert "owner@example.test" not in response.text
    assert "no-store" in response.headers["cache-control"]


def test_signature_rejection_or_mismatched_subject_cannot_reach_rpc(client, supabase):
    requests = supabase(httpx.Response(401), httpx.Response(200, json={"id": "different"}))
    assert client.get(PATH, headers=bearer()).status_code == 401
    assert client.get(PATH, headers=bearer()).status_code == 401
    assert [request.url.path for request in requests] == ["/auth/v1/user"] * 2


def test_logout_revokes_current_session_and_is_safe_to_retry(client, supabase):
    revoked = httpx.Response(403, json={"error_code": "session_not_found"})
    requests = supabase(httpx.Response(204), revoked, revoked)
    assert client.delete(PATH, headers=bearer()).status_code == 204
    assert client.get(PATH, headers=bearer()).status_code == 401
    assert client.delete(PATH, headers=bearer()).status_code == 204
    assert requests[0].url.path == "/auth/v1/logout"
    assert requests[0].url.params == httpx.QueryParams({"scope": "local"})


def test_logout_distinguishes_expiration_and_outage_from_revocation(client, supabase):
    requests = supabase(httpx.ReadTimeout("upstream timed out"), httpx.Response(401))
    assert client.delete(PATH, headers=bearer(exp=1)).status_code == 401
    assert client.delete(PATH, headers=bearer()).status_code == 503
    assert client.delete(PATH, headers=bearer()).status_code == 401
    assert len(requests) == 2


@pytest.fixture
def production_workspace(monkeypatch, client):
    project = "p" * 20
    values = {
        "VERCEL": "1", "VERCEL_ENV": "production", "VERCEL_GIT_COMMIT_REF": "rc/approved",
        "SMARTCAMPUS_PRODUCTION_REF": "rc/approved", "SMARTCAMPUS_PRODUCTION_WORKSPACE": "1",
        "SMARTCAMPUS_PRODUCTION_SUPABASE_REF": project, "SMARTCAMPUS_PREVIEW_SUPABASE_REF": "s" * 20,
        "SMARTCAMPUS_RELEASE_MODE": "workspace", "SMARTCAMPUS_WORKSPACE_SERVICE": "1",
        "SMARTCAMPUS_SUPABASE_URL": f"https://{project}.supabase.co",
        "SMARTCAMPUS_METRICS_WORKSPACE_ID": OWNER, "SMARTCAMPUS_METRICS_RELEASE_ID": "release-1",
        "SMARTCAMPUS_CAPTURE_FROM_INSTALL": "1",
        "SMARTCAMPUS_DATABASE_URL": f"host=aws-0-test.pooler.supabase.com user=fixture.{project}",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return values["SMARTCAMPUS_SUPABASE_URL"]


def test_production_rejects_preview_issuer_before_sending_token(client, supabase, production_workspace):
    requests = supabase(httpx.Response(401))
    assert client.get(PATH, headers=bearer()).status_code == 401
    assert client.delete(PATH, headers=bearer()).status_code == 401
    assert not requests
    valid = bearer(iss=production_workspace + "/auth/v1")
    assert client.get(PATH, headers=valid).status_code == 401
    assert [str(r.url) for r in requests] == [production_workspace + "/auth/v1/user"]


@pytest.mark.parametrize(("key", "value", "status"), [
    ("VERCEL", "", 404),
    ("VERCEL_GIT_COMMIT_REF", "rc/different", 404),
    ("SMARTCAMPUS_PRODUCTION_REF", "", 404),
    ("SMARTCAMPUS_PRODUCTION_WORKSPACE", "0", 404),
    ("SMARTCAMPUS_WORKSPACE_AUTH", "0", 404),
    ("SMARTCAMPUS_WORKSPACE_SERVICE", "0", 404),
    ("SMARTCAMPUS_RELEASE_MODE", "synthetic", 404),
    ("SMARTCAMPUS_PRODUCTION_SUPABASE_REF", "", 503),
    ("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "", 503),
    ("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "p" * 20, 503),
    ("SMARTCAMPUS_SUPABASE_URL", ORIGIN, 503),
    ("SMARTCAMPUS_DATABASE_URL", "host=aws-0-test.pooler.supabase.com user=fixture." + "s" * 20, 503),
    ("SMARTCAMPUS_DATABASE_URL", "", 503),
    ("SMARTCAMPUS_DATABASE_URL", "invalid", 503),
    ("SMARTCAMPUS_METRICS_RELEASE_ID", " ", 503),
    ("SMARTCAMPUS_METRICS_WORKSPACE_ID", "broken", 503),
    ("SMARTCAMPUS_METRICS_WORKSPACE_ID", "00000000-0000-0000-0000-000000000000", 503),
    ("SMARTCAMPUS_CAPTURE_FROM_INSTALL", "0", 503),
])
def test_production_invalid_config(client, supabase, production_workspace, monkeypatch, key, value, status):
    requests = supabase()
    monkeypatch.setenv(key, value)
    valid = bearer(iss=production_workspace + "/auth/v1")
    assert client.get(PATH, headers=valid).status_code == status
    assert client.delete(PATH, headers=valid).status_code == status
    assert not requests


def test_production_accepts_verified_service_session(client, supabase, production_workspace, monkeypatch):
    from app.data import workspace_pg

    requests = supabase(owner_user(), httpx.Response(200, json="active"))

    def session_info(actor):
        assert actor == OWNER
        return {"role": "student"}

    monkeypatch.setattr(workspace_pg, "session_info", session_info)
    result = client.get(PATH, headers=bearer(iss=production_workspace + "/auth/v1"))
    assert result.status_code == 200
    assert result.json()["data"]["role"] == "student"
    assert [str(r.url) for r in requests] == [
        production_workspace + "/auth/v1/user",
        production_workspace + "/rest/v1/rpc/workspace_session_access",
    ]

@pytest.mark.parametrize("inherited", ["all", "issuer", "database", "pin", "flag", "none"])
def test_preview_cannot_consume_live_config(client, supabase, production_workspace, monkeypatch, inherited):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    if inherited != "all":
        monkeypatch.delenv("SMARTCAMPUS_PRODUCTION_SUPABASE_REF")
        monkeypatch.delenv("SMARTCAMPUS_PRODUCTION_WORKSPACE")
        if inherited != "issuer":
            monkeypatch.setenv("SMARTCAMPUS_SUPABASE_URL", ORIGIN)
        if inherited != "database":
            monkeypatch.setenv("SMARTCAMPUS_DATABASE_URL", "host=aws-0-test.pooler.supabase.com user=fixture." + "s" * 20)
        if inherited == "pin":
            monkeypatch.delenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF")
        if inherited == "flag":
            monkeypatch.setenv("SMARTCAMPUS_PRODUCTION_WORKSPACE", "1")
    requests = supabase(httpx.Response(401))
    result = client.get(PATH, headers=bearer())
    if inherited == "none":
        assert result.status_code == 401
        assert [str(r.url) for r in requests] == [ORIGIN + "/auth/v1/user"]
    else:
        assert result.status_code == 503 and not requests
