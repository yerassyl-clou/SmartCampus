"""Check the pinned V2 session boundary without contacting an identity provider."""
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.auth_v2 import require_actor
from app.main import app

ORIGIN = "https://smartcampus-fixture.supabase.co"
ACTOR = "10000000-0000-4000-8000-000000000001"
HEADERS = {"Authorization": "Bearer synthetic-session"}
ENVIRONMENT = {
    "SMARTCAMPUS_RELEASE_MODE": "workspace",
    "SUPABASE_URL": ORIGIN,
    "SUPABASE_PUBLISHABLE_KEY": "synthetic-public-key",
}


def verified_identity():
    return httpx.Response(
        200, request=httpx.Request("GET", ORIGIN + "/auth/v1/user"),
        json={"aud": "authenticated", "email_confirmed_at": "2026-12-08T00:00:00Z",
              "is_anonymous": False, "app_metadata": {"provider": "google"}, "id": ACTOR},
    )


class SessionBoundary(unittest.TestCase):
    @patch.dict(os.environ, ENVIRONMENT)
    @patch("app.auth_v2.httpx.get")
    def test_verified_google_fixture_resolves_actor(self, broker):
        broker.return_value = verified_identity()
        request = Request({"type": "http", "headers": [(b"authorization", HEADERS["Authorization"].encode())]})
        self.assertEqual(require_actor(request), ACTOR)
        broker.assert_called_once_with(
            ORIGIN + "/auth/v1/user",
            headers={**HEADERS, "apikey": ENVIRONMENT["SUPABASE_PUBLISHABLE_KEY"]},
            timeout=3, follow_redirects=False,
        )

    @patch.dict(os.environ, ENVIRONMENT)
    @patch("app.auth_v2.httpx.get")
    def test_readiness_at_pinned_fixture_revision(self, broker):
        broker.return_value = verified_identity()
        with TestClient(app) as client:
            session = client.get("/api/v2/session", headers=HEADERS)
            self.assertEqual(session.status_code, 503)
            self.assertEqual(session.json()["error"]["code"], "storage_unavailable")
            self.assertEqual(session.headers["cache-control"], "no-store")
            self.assertEqual(client.get("/api/v2/ready").json()["data"]["status"], "demo_only")
        broker.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
