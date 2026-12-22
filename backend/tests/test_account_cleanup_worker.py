"""Unit tests for one inactive Preview worker tick: no provider clients are real."""

import json
import os
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from backend.app.data.account_cleanup_worker import (
    AccountCleanupWorker, ManagedCleanupWorkerApi, main,
)
from backend.app.data.cleanup import CleanupDependencyError


PREVIEW = "a" * 20
PRODUCTION = "b" * 20
KEY = "sb_secret_syntheticWorkerFixture"
OWNER = UUID("1d110d90-cd61-46b4-85a9-d775e199563b")
OTHER = UUID("1d110d90-cd61-46b4-85a9-d775e199563c")
JOB = UUID("c8745397-1071-4d37-98e7-0cccfbf5325d")
OBJECT = "8f261615-c817-474d-bdda-ce6356b21c17/c11bcefd-568e-4603-b221-c1e87515044f/18fd471a-fb7c-42c1-aa32-4ccc38531550.pdf"


class TestAccountCleanupWorker(unittest.TestCase):
    def setUp(self):
        self.history = []
        self.service = Mock()
        self.auth = Mock()
        self.service.check_auth_admin.side_effect = lambda: self.history.append("auth_probe")
        self.auth.delete_user.side_effect = lambda user: self.history.append(("auth", user))
        self.service.remove_objects.side_effect = lambda user, keys: self.history.append(("remove", user, keys))
        self.rows = [{"job_id": str(JOB)}]
        self.claim = {}
        self.storage = iter([True])
        self.reports_scrubbed = True
        self.completion = "completed"
        self.armed = True

        def rpc(name, params):
            self.history.append(name)
            if name == "list_account_cleanup_jobs":
                return self.rows
            if name == "claim_cleanup":
                return [dict({"job_id": str(JOB), "target_type": "account",
                              "target_id": str(OWNER), "owner_key": str(OWNER),
                              "state": "claimed", "objects": []},
                             lease_token=params["p_lease_token"], **self.claim)]
            if name == "verify_cleanup_storage":
                return next(self.storage)
            if name == "scrub_account_cleanup_reports":
                return self.reports_scrubbed
            if name == "complete_cleanup":
                return self.completion
            if name == "record_account_cleanup_worker_ready":
                return self.armed
            if name == "fail_cleanup":
                return None
            raise AssertionError(name)

        self.service.rpc.side_effect = rpc
        self.worker = AccountCleanupWorker(self.service, self.auth)

    def test_clean_text_only_account_completes_in_order(self):
        result = self.worker.tick()
        self.assertEqual((result.completed, result.failed, result.ready), (1, 0, True))
        self.assertEqual(self.history, [
            "auth_probe", "list_account_cleanup_jobs", "claim_cleanup", "verify_cleanup_storage",
            "scrub_account_cleanup_reports", ("auth", OWNER), "complete_cleanup",
            "record_account_cleanup_worker_ready",
        ])
        self.assertEqual(self.service.rpc.call_args_list[0].args[1], {"p_limit": 3})
        lease = self.service.rpc.call_args_list[1].args[1]
        for call in self.service.rpc.call_args_list[2:5]:
            self.assertEqual(call.args[1], {k: lease[k] for k in ("p_job_id", "p_lease_token")})
        self.service.remove_objects.assert_not_called()

    def test_existing_objects_are_removed_and_checked_again(self):
        key = f"{OWNER}/{OBJECT}"
        self.claim["objects"] = [{"bucket_id": "smartcampus-documents", "object_key": key}]
        self.storage = iter([False, True])
        self.assertTrue(self.worker.tick().ready)
        self.assertEqual(self.history[3:7], [
            "verify_cleanup_storage", ("remove", OWNER, [key]),
            "verify_cleanup_storage", "scrub_account_cleanup_reports",
        ])

    def test_unverified_storage_never_scrubs_reports_or_deletes_auth(self):
        self.storage = iter([False])
        result = self.worker.tick()
        self.assertEqual((result.completed, result.failed, result.ready), (0, 1, False))
        self.assertEqual(self.history[-1], "fail_cleanup")
        self.assertNotIn("scrub_account_cleanup_reports", self.history)
        self.auth.delete_user.assert_not_called()

    def test_unverified_report_cleanup_never_deletes_auth(self):
        self.reports_scrubbed = False
        result = self.worker.tick()
        self.assertFalse(result.ready)
        self.assertEqual(self.history[-2:], ["scrub_account_cleanup_reports", "fail_cleanup"])
        self.auth.delete_user.assert_not_called()

    def test_unavailable_auth_does_not_complete_or_extend_readiness(self):
        self.auth.delete_user.side_effect = CleanupDependencyError("cleanup_auth_unavailable")
        result = self.worker.tick()
        self.assertEqual((result.completed, result.failed, result.ready), (0, 1, False))
        self.assertNotIn("complete_cleanup", self.history)
        self.assertNotIn("record_account_cleanup_worker_ready", self.history)
        self.assertEqual(self.history[-1], "fail_cleanup")

    def test_other_owner_object_and_wrong_account_target_fail_closed(self):
        for override in (
            {"target_id": str(OTHER)},
            {"objects": [{"bucket_id": "smartcampus-documents", "object_key": f"{OTHER}/{OBJECT}"}]},
        ):
            with self.subTest(override=override):
                self.claim = override
                self.assertEqual(self.worker.tick().failed, 1)
                self.assertEqual(self.history[-1], "fail_cleanup")
        self.service.remove_objects.assert_not_called()
        self.auth.delete_user.assert_not_called()

    def test_closed_arming_with_empty_queue_is_not_ready(self):
        self.rows = []
        self.armed = False
        result = self.worker.tick()
        self.assertEqual((result.completed, result.failed, result.ready), (0, 0, False))
        self.assertEqual(self.history, ["auth_probe", "list_account_cleanup_jobs",
                                        "record_account_cleanup_worker_ready"])

    def test_invalid_service_probe_stops_before_claim_and_heartbeat(self):
        self.service.check_auth_admin.side_effect = CleanupDependencyError("probe_failed")
        with self.assertRaises(CleanupDependencyError):
            self.worker.tick()
        self.service.rpc.assert_not_called()

    def test_never_process_duplicate_queue_entries(self):
        self.rows *= 2
        with self.assertRaisesRegex(CleanupDependencyError, "^cleanup_worker_queue_invalid$"):
            self.worker.tick()
        self.assertEqual(self.history, ["auth_probe", "list_account_cleanup_jobs"])

    def test_wrong_target_type_cannot_reach_delete_path(self):
        self.claim["target_type"] = "course"
        self.assertEqual(self.worker.tick().failed, 1)
        self.assertEqual(self.history[-1], "claim_cleanup")
        self.auth.delete_user.assert_not_called()

    def test_invalid_limit_never_uses_service(self):
        for limit in (False, 0, 11):
            with self.assertRaises(ValueError):
                self.worker.tick(limit)
        self.assertEqual(self.history, [])


class TestManagedCleanupWorkerApi(unittest.TestCase):
    def setUp(self):
        self.api = ManagedCleanupWorkerApi(PREVIEW, KEY)
        https = patch("backend.app.data.account_cleanup_worker.HTTPSConnection")
        self.factory = https.start()
        self.addCleanup(https.stop)
        self.connection = self.factory.return_value
        self.response = self.connection.getresponse.return_value.__enter__.return_value

    def test_auth_probe_uses_reserved_uuid_and_checks_typed_response(self):
        self.response.status = 404
        self.response.read.return_value = b'{"error_code":"user_not_found"}'
        self.api.check_auth_admin()
        self.assertEqual(self.connection.request.call_args.args, (
            "GET", "/auth/v1/admin/users/00000000-0000-0000-0000-000000000000",
        ))
        self.response.read.return_value = b"not found"
        with self.assertRaises(CleanupDependencyError):
            self.api.check_auth_admin()

    def test_storage_removes_only_explicit_keys_in_fixed_bucket(self):
        key = f"{OWNER}/{OBJECT}"
        self.response.status = 200
        self.response.read.return_value = b"[]"
        self.api.remove_objects(OWNER, [key])
        self.factory.assert_called_once_with(f"{PREVIEW}.supabase.co", timeout=5)
        self.assertEqual(self.connection.request.call_args.args,
                         ("DELETE", "/storage/v1/object/smartcampus-documents"))
        kwargs = self.connection.request.call_args.kwargs
        self.assertEqual(json.loads(kwargs["body"]), {"prefixes": [key]})
        self.assertEqual(kwargs["headers"]["apikey"], KEY)
        self.assertNotIn("Authorization", kwargs["headers"])
        with self.assertRaises(CleanupDependencyError):
            self.api.remove_objects(OTHER, [key])
        self.factory.assert_called_once()

    def test_disallowed_rpc_never_makes_egress(self):
        with self.assertRaises(CleanupDependencyError):
            self.api.rpc("request_cleanup", {})
        self.factory.assert_not_called()


class TestPreviewOnlyEntrypoint(unittest.TestCase):
    def test_production_and_mismatched_project_fail_before_secret_use(self):
        environ = {
            "SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_REF": PREVIEW,
            "SMARTCAMPUS_PRODUCTION_SUPABASE_REF": PREVIEW,
            "SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_SECRET_KEY": KEY,
        }
        with (patch.dict(os.environ, environ, clear=True),
              patch("backend.app.data.account_cleanup_worker.ManagedCleanupWorkerApi") as provider,
              patch("builtins.print")):
            self.assertEqual(main(["--preview-project-ref", PREVIEW]), 1)
            self.assertEqual(main(["--preview-project-ref", PRODUCTION]), 1)
        provider.assert_not_called()

    def test_explicitly_pinned_disposable_preview_constructs_adapters(self):
        environ = {
            "SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_REF": PREVIEW,
            "SMARTCAMPUS_PRODUCTION_SUPABASE_REF": PRODUCTION,
            "SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_SECRET_KEY": KEY,
        }
        with (patch.dict(os.environ, environ, clear=True),
              patch("backend.app.data.account_cleanup_worker.ManagedCleanupWorkerApi") as provider,
              patch("backend.app.data.account_cleanup_worker.AccountCleanupWorker") as worker,
              patch("builtins.print")):
            worker.return_value.tick.return_value = Mock(completed=0, failed=0, ready=True)
            self.assertEqual(main(["--preview-project-ref", PREVIEW, "--limit", "2"]), 0)
        provider.assert_called_once_with(PREVIEW, KEY)
        worker.return_value.tick.assert_called_once_with(2)


class TestHostedCleanupRequestGuard(unittest.TestCase):
    def test_hosted_requires_explicit_distinct_preview_pin_and_origin(self):
        from backend.app.data.workspace_pg import cleanup_enabled
        allowed = {
            "VERCEL": "1",
            "VERCEL_ENV": "preview",
            "SMARTCAMPUS_ACCOUNT_CLEANUP": "1",
            "SMARTCAMPUS_PREVIEW_SUPABASE_REF": PREVIEW,
            "SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_REF": PREVIEW,
            "SMARTCAMPUS_ACCOUNT_CLEANUP_DENIED_PRODUCTION_REF": PRODUCTION,
            "SMARTCAMPUS_SUPABASE_URL": f"https://{PREVIEW}.supabase.co",
        }
        cases = [
            ({}, True),
            ({"SMARTCAMPUS_ACCOUNT_CLEANUP": ""}, False),
            ({"VERCEL_ENV": "production"}, False),
            ({"VERCEL": "", "VERCEL_ENV": "production"}, False),
            ({"SMARTCAMPUS_ACCOUNT_CLEANUP_DENIED_PRODUCTION_REF": PREVIEW}, False),
            ({"SMARTCAMPUS_ACCOUNT_CLEANUP_DENIED_PRODUCTION_REF": ""}, False),
            ({"SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_REF": PRODUCTION}, False),
            ({"SMARTCAMPUS_SUPABASE_URL": f"https://{PRODUCTION}.supabase.co"}, False),
        ]
        for overrides, expected in cases:
            with self.subTest(overrides=overrides), patch.dict(os.environ, allowed | overrides, clear=True):
                self.assertIs(cleanup_enabled(), expected)

    def test_offline_fixture_flag_behavior_preserved(self):
        from backend.app.data.workspace_pg import cleanup_enabled
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(cleanup_enabled())
            os.environ["SMARTCAMPUS_ACCOUNT_CLEANUP"] = "1"
            self.assertTrue(cleanup_enabled())
