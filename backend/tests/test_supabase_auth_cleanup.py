"""Managed Auth adapter contract tests; all provider calls are synthetic."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import UUID

from backend.app.data.cleanup import CleanupDependencyError, CleanupRepository
from backend.app.data.supabase_auth_cleanup import SupabaseAuthIdentityCleanup


PROJECT = "a" * 20
KEY = "sb_secret_syntheticWorkerFixture"
OWNER = UUID("ce8d1b82-513e-4ed2-a369-0f71651f196a")


class TestSupabaseAuthIdentityCleanup(unittest.TestCase):
    def setUp(self):
        self.adapter = SupabaseAuthIdentityCleanup(project_ref=PROJECT, secret_key=KEY)
        client_patch = patch("backend.app.data.supabase_auth_cleanup.HTTPSConnection")
        self.addCleanup(client_patch.stop)
        self.factory = client_patch.start()
        self.connection = self.factory.return_value
        self.response = MagicMock()
        self.connection.getresponse.return_value.__enter__.return_value = self.response

    def test_sends_hard_delete_to_pinned_project(self):
        self.response.status = 200
        self.adapter.delete_user(OWNER)
        self.factory.assert_called_once_with(f"{PROJECT}.supabase.co", timeout=5)
        method, path = self.connection.request.call_args.args
        self.assertEqual((method, path), ("DELETE", f"/auth/v1/admin/users/{OWNER}"))
        kwargs = self.connection.request.call_args.kwargs
        self.assertEqual(json.loads(kwargs["body"]), {"should_soft_delete": False})
        self.assertEqual(kwargs["headers"]["apikey"], KEY)
        self.assertNotIn("Authorization", kwargs["headers"])
        self.response.read.assert_not_called()
        self.connection.close.assert_called_once()

    def test_no_content_success_ignores_response_payload(self):
        self.response.status = 204
        self.adapter.delete_user(OWNER)
        self.response.read.assert_not_called()
        self.connection.close.assert_called_once()

    def test_typed_absence_is_idempotent(self):
        self.response.status = 404
        self.response.read.return_value = b'{"error_code":"user_not_found"}'
        self.adapter.delete_user(OWNER)
        self.response.read.assert_called_once_with(8193)

    def test_other_provider_failures_do_not_complete_the_job(self):
        for status, body in [(302, b""), (401, b""), (403, b""), (404, b"not found"),
                             (404, b'{"error_code":"route_not_found"}'),
                             (404, b'["user_not_found"]'),
                             (404, b'{"error_code":"user_not_found"}' + b" " * 8192),
                             (429, b""), (500, b"")]:
            with self.subTest(status=status, body_length=len(body)):
                self.response.status = status
                self.response.read.return_value = body
                with self.assertRaisesRegex(CleanupDependencyError, "^cleanup_auth_unavailable$"):
                    self.adapter.delete_user(OWNER)

    def test_transport_error_is_sanitized_and_closes_connection(self):
        self.connection.request.side_effect = OSError(f"synthetic sensitive request: {KEY}")
        with self.assertRaisesRegex(CleanupDependencyError, "^cleanup_auth_unavailable$") as caught:
            self.adapter.delete_user(OWNER)
        self.assertTrue(caught.exception.__suppress_context__)
        self.connection.close.assert_called_once()

    def test_does_not_issue_request_for_non_uuid_and_empty_uuid(self):
        for owner in (str(OWNER), UUID(int=0), None):
            with self.subTest(owner=owner), self.assertRaisesRegex(
                CleanupDependencyError, "^cleanup_auth_target_invalid$"
            ):
                self.adapter.delete_user(owner)
        self.factory.assert_not_called()

    def test_rejects_unpinned_host_and_non_worker_key(self):
        with self.assertRaisesRegex(ValueError, "^invalid_cleanup_project$"):
            SupabaseAuthIdentityCleanup(project_ref="https://other.example", secret_key=KEY)
        for key in ("sb_publishable_synthetic", "Bearer anything", KEY + "\n"):
            with self.subTest(key=key), self.assertRaisesRegex(
                ValueError, "^invalid_cleanup_service_key$"
            ):
                SupabaseAuthIdentityCleanup(project_ref=PROJECT, secret_key=key)
        self.factory.assert_not_called()

    def test_existing_worker_waits_for_verified_storage_before_auth(self):
        history = []
        job_id = UUID("2a3681e9-cd3f-468f-ac98-f6304cb15d32")
        service = Mock()

        def service_rpc(name, params):
            history.append(name)
            if name == "claim_cleanup":
                result = [{"state": "claimed", "target_type": "account",
                           "owner_key": str(OWNER), "objects": []}]
            elif name == "verify_cleanup_storage":
                result = False
            elif name == "fail_cleanup":
                result = "failed"
            else:
                raise AssertionError("unexpected completion")
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=result))

        service.rpc.side_effect = service_rpc
        repo = CleanupRepository(Mock(), service, Mock(), self.adapter)
        with self.assertRaises(CleanupDependencyError):
            repo.process(job_id)
        self.assertEqual(history, ["claim_cleanup", "verify_cleanup_storage", "fail_cleanup"])
        self.factory.assert_not_called()

    def test_existing_worker_marks_auth_failure_retryable_without_completing(self):
        history = []
        job_id = UUID("c8745397-1071-4d37-98e7-0cccfbf5325d")
        service = Mock()

        def service_rpc(name, params):
            history.append(name)
            if name == "claim_cleanup":
                result = [{"state": "claimed", "target_type": "account",
                           "owner_key": str(OWNER), "objects": []}]
            elif name == "verify_cleanup_storage":
                result = True
            elif name == "fail_cleanup":
                result = "failed"
            else:
                raise AssertionError("unexpected completion")
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=result))

        service.rpc.side_effect = service_rpc
        self.response.status = 503
        repo = CleanupRepository(Mock(), service, Mock(), self.adapter)
        with self.assertRaisesRegex(CleanupDependencyError, "^cleanup_auth_unavailable$"):
            repo.process(job_id)
        self.assertEqual(history, ["claim_cleanup", "verify_cleanup_storage", "fail_cleanup"])
        self.factory.assert_called_once()
