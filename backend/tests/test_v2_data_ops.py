from datetime import datetime, timezone
from uuid import uuid4

import pytest

from backend.app.data.cleanup import (
    CleanupDependencyError,
    CleanupFailure,
    CleanupRepository,
)
from backend.app.data.rpc import DataOperationError
from backend.app.data.search import SearchRepository
from backend.app.data.usage import UsageRepository


class FakeResponse:
    def __init__(self, data=None, error=None):
        self.data = data
        self.error = error


class FakeCall:
    def __init__(self, response):
        self.response = response

    def execute(self):
        return self.response


class FakeRpc:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def rpc(self, function_name, params):
        self.calls.append((function_name, params))
        return FakeCall(self.responses.pop(0))


class FakeStorage:
    def __init__(self, fail=False):
        self.fail = fail
        self.deleted = []

    def delete_object(self, bucket_id, object_key):
        if self.fail:
            raise CleanupDependencyError("storage unavailable")
        self.deleted.append((bucket_id, object_key))


class FakeAuthAdmin:
    def __init__(self):
        self.deleted = []

    def delete_user(self, owner_key):
        self.deleted.append(owner_key)


def test_search_normalizes_unicode_and_preserves_owned_locators():
    chunk_id, document_id, course_id = uuid4(), uuid4(), uuid4()
    client = FakeRpc(
        [
            FakeResponse(
                [
                    {
                        "chunk_id": str(chunk_id),
                        "document_id": str(document_id),
                        "course_id": str(course_id),
                        "document_title": "Syllabus",
                        "locator": "page:3",
                        "excerpt": "Source passage",
                        "rank": 0.75,
                    }
                ]
            )
        ]
    )
    chunks = SearchRepository(client).read_context(course_id, "  Ａssignment  ")

    assert chunks[0].chunk_id == chunk_id
    assert chunks[0].locator == "page:3"
    assert client.calls[0][1]["p_query"] == "Assignment"


def test_search_rejects_invalid_limit_before_rpc():
    client = FakeRpc([])
    with pytest.raises(ValueError, match="invalid_context_limit"):
        SearchRepository(client).read_context(uuid4(), "question", limit=5)
    assert client.calls == []


def test_usage_duplicate_reservation_must_not_start_provider_call():
    operation_id = uuid4()
    row = {
        "operation_id": str(operation_id),
        "state": "reserved",
        "reserved_tokens": 1200,
        "charged_tokens": 0,
        "created": False,
    }
    repository = UsageRepository(FakeRpc([FakeResponse([row])]))

    reservation = repository.reserve_ai(operation_id, "registered", uuid4(), 1200)

    assert not reservation.may_start_provider_call


def test_usage_reservation_is_send_once_and_settlement_is_explicit():
    operation_id = uuid4()
    client = FakeRpc(
        [
            FakeResponse(
                [
                    {
                        "operation_id": str(operation_id),
                        "state": "reserved",
                        "reserved_tokens": 1000,
                        "charged_tokens": 0,
                        "created": True,
                    }
                ]
            ),
            FakeResponse(True),
            FakeResponse(False),
            FakeResponse(
                [{"operation_id": str(operation_id), "state": "uncertain", "charged_tokens": 1000}]
            ),
        ]
    )
    repository = UsageRepository(client)

    assert repository.reserve_ai(operation_id, "registered", uuid4(), 1000).may_start_provider_call
    assert repository.begin_ai_send(operation_id)
    assert not repository.begin_ai_send(operation_id)
    settled = repository.settle_ai(operation_id, 0, "provider_timeout", uncertain=True)

    assert settled["state"] == "uncertain"
    assert settled["charged_tokens"] == 1000
    assert client.calls[-1][1]["p_uncertain"] is True


def test_usage_reconciles_provider_settlement_overage():
    operation_id = uuid4()
    client = FakeRpc(
        [
            FakeResponse(
                [
                    {
                        "operation_id": str(operation_id),
                        "overage_tokens": 25,
                        "overage_status": "reconciled",
                    }
                ]
            )
        ]
    )
    repository = UsageRepository(client)

    result = repository.reconcile_ai_overage(operation_id, "billing_reviewed")

    assert result["overage_tokens"] == 25
    assert client.calls[0] == (
        "reconcile_ai_overage",
        {
            "p_operation_id": str(operation_id),
            "p_reconciliation_code": "billing_reviewed",
        },
    )


def test_live_rate_limit_source_uses_server_context_not_a_release_argument():
    operation, owner = uuid4(), uuid4()
    client = FakeRpc([FakeResponse(None), FakeResponse(None)])
    repository = UsageRepository(client)
    repository.configure_producer_instance_release("qa", "dedicated test database")
    repository.record_live_rate_limit_source(operation, owner, "request_quota")
    assert client.calls == [
        ("configure_producer_instance_release", {
            "p_release_id": "qa", "p_verification_ref": "dedicated test database",
        }),
        ("record_live_rate_limit_source", {
            "p_operation_id": str(operation), "p_owner_key": str(owner),
            "p_outcome_code": "request_quota",
        }),
    ]


def test_signup_and_metrics_use_durable_rpc_contract():
    snapshot_id = uuid4()
    service_client = FakeRpc(
        [FakeResponse([{"admitted": True, "created": True, "retry_after_seconds": None}])]
    )
    user_client = FakeRpc(
        [
            FakeResponse(str(snapshot_id)),
            FakeResponse([{"metric": "active_accounts", "value": 2}]),
        ]
    )
    repository = UsageRepository(service_client, user_client)
    admission = repository.reserve_signup(uuid4(), uuid4())
    metrics_snapshot = repository.create_metric_report_snapshot(
        uuid4(),
        "release-id",
        datetime(2026, 12, 1, tzinfo=timezone.utc),
        datetime(2026, 12, 2, tzinfo=timezone.utc),
        datetime(2026, 12, 1, tzinfo=timezone.utc),
        "complete",
        "auth-snapshot-v1",
    )
    metrics = repository.summarize(metrics_snapshot)

    assert admission.admitted and admission.created
    assert metrics_snapshot == snapshot_id
    assert metrics[0]["value"] == 2
    assert service_client.calls[0][0] == "reserve_signup"
    assert user_client.calls[0][0] == "create_metric_report_snapshot"
    assert user_client.calls[0][1]["p_from"] == "2026-12-01T00:00:00+00:00"
    assert user_client.calls[0][1]["p_cutoff"] is None
    assert user_client.calls[1] == ("summarize", {"p_snapshot_id": str(snapshot_id)})


def test_workspace_metrics_scope_uses_service_verified_registry():
    client = FakeRpc([FakeResponse(None), FakeResponse(None)])
    repository = UsageRepository(client)
    workspace_id, owner_key = uuid4(), uuid4()

    repository.register_workspace_release(
        workspace_id, "release-id", "verification record", "source-v1"
    )
    repository.record_workspace_release_account(
        workspace_id, owner_key, "membership evidence"
    )

    assert client.calls == [
        (
            "register_workspace_release",
            {
                "p_workspace_id": str(workspace_id),
                "p_release_id": "release-id",
                "p_verification_ref": "verification record",
                "p_source_version": "source-v1",
            },
        ),
        (
            "record_workspace_release_account",
            {
                "p_workspace_id": str(workspace_id),
                "p_owner_key": str(owner_key),
                "p_evidence_ref": "membership evidence",
            },
        ),
    ]


def test_cleanup_deletes_exact_storage_keys_before_completing_rows():
    job_id, owner_key = uuid4(), uuid4()
    service = FakeRpc(
        [
            FakeResponse(
                [
                    {
                        "job_id": str(job_id),
                        "owner_key": str(owner_key),
                        "target_type": "document",
                        "target_id": str(uuid4()),
                        "state": "claimed",
                        "objects": [
                            {
                                "bucket_id": "smartcampus-documents",
                                "object_key": "owner/course/document/object.pdf",
                            }
                        ],
                    }
                ]
            ),
            FakeResponse(True),
            FakeResponse("completed"),
        ]
    )
    storage = FakeStorage()
    auth_admin = FakeAuthAdmin()
    repository = CleanupRepository(FakeRpc([]), service, storage, auth_admin)

    assert repository.process(job_id) == "completed"
    assert storage.deleted == [
        ("smartcampus-documents", "owner/course/document/object.pdf")
    ]
    assert auth_admin.deleted == []
    assert [call[0] for call in service.calls] == [
        "claim_cleanup",
        "verify_cleanup_storage",
        "complete_cleanup",
    ]


def test_cleanup_dependency_failure_is_recorded_and_never_completes():
    job_id, owner_key = uuid4(), uuid4()
    service = FakeRpc(
        [
            FakeResponse(
                [
                    {
                        "job_id": str(job_id),
                        "owner_key": str(owner_key),
                        "target_type": "document",
                        "target_id": str(uuid4()),
                        "state": "claimed",
                        "objects": [
                            {
                                "bucket_id": "smartcampus-documents",
                                "object_key": "owner/course/document/object.pdf",
                            }
                        ],
                    }
                ]
            ),
            FakeResponse(None),
        ]
    )
    repository = CleanupRepository(
        FakeRpc([]), service, FakeStorage(fail=True), FakeAuthAdmin()
    )

    with pytest.raises(CleanupDependencyError):
        repository.process(job_id)

    assert [call[0] for call in service.calls] == ["claim_cleanup", "fail_cleanup"]


def test_cleanup_refuses_auth_removal_when_storage_verification_fails(monkeypatch):
    job_id, owner_key = uuid4(), uuid4()
    lease = uuid4()
    monkeypatch.setattr("backend.app.data.cleanup.uuid4",lambda:lease)
    service = FakeRpc(
        [
            FakeResponse(
                [
                    {
                        "job_id": str(job_id),
                        "owner_key": str(owner_key),
                        "target_type": "account",
                        "target_id": str(owner_key),
                        "state": "claimed",
                        "lease_token": str(lease),
                        "objects": [
                            {
                                "bucket_id": "smartcampus-documents",
                                "object_key": f"{owner_key}/{uuid4()}/{uuid4()}/{uuid4()}.pdf",
                            }
                        ],
                    }
                ]
            ),
            FakeResponse(True),  # native account-specific scope fence
            FakeResponse(False), # original exists
            FakeResponse(False), # original still remains after attempted removal
            FakeResponse(None),
        ]
    )
    auth_admin = FakeAuthAdmin()
    repository = CleanupRepository(
        FakeRpc([]), service, FakeStorage(), auth_admin
    )

    with pytest.raises(CleanupDependencyError, match="storage object remains"):
        repository.process(job_id)

    assert auth_admin.deleted == []
    assert [call[0] for call in service.calls] == [
        "claim_cleanup",
        "verify_account_cleanup_scope",
        "verify_cleanup_storage",
        "verify_cleanup_storage",
        "fail_cleanup",
    ]


def test_account_cleanup_rejects_foreign_storage_path_before_any_side_effect(monkeypatch):
    job_id,owner,foreign,lease=(uuid4() for _ in range(4))
    monkeypatch.setattr("backend.app.data.cleanup.uuid4",lambda:lease)
    service=FakeRpc([FakeResponse([{"job_id":str(job_id),"owner_key":str(owner),
        "target_type":"account","target_id":str(owner),"state":"claimed","lease_token":str(lease),
        "objects":[{"bucket_id":"smartcampus-documents","object_key":f"{foreign}/{uuid4()}/{uuid4()}/{uuid4()}.pdf"}]}]),
        FakeResponse(None)])
    storage,auth=FakeStorage(),FakeAuthAdmin()
    with pytest.raises(CleanupFailure,match="invalid_cleanup_object_list"):
        CleanupRepository(FakeRpc([]),service,storage,auth).process(job_id)
    assert not storage.deleted and not auth.deleted
    assert [call[0] for call in service.calls]==["claim_cleanup","fail_cleanup"]


def test_rpc_errors_are_not_returned_as_success_shaped_fallbacks():
    client = FakeRpc([FakeResponse(error=RuntimeError("private provider details"))])

    with pytest.raises(DataOperationError, match="data_operation_unavailable"):
        SearchRepository(client).read_context(uuid4(), "query")
