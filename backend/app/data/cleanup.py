"""Leased, owner-scoped Storage and row cleanup orchestration."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Protocol
from uuid import UUID, uuid4

from .rpc import RpcClient, call_rpc


class PrivateStorageCleanup(Protocol):
    def delete_object(self, bucket_id: str, object_key: str) -> None: ...


class AuthIdentityCleanup(Protocol):
    def delete_user(self, owner_key: UUID) -> None: ...


class CleanupFailure(RuntimeError):
    """A cleanup dependency failed; the leased job remains retryable."""


class CleanupDependencyError(CleanupFailure):
    """A Storage or Auth adapter failed in a way that should be recorded."""


@dataclass(frozen=True)
class CleanupJob:
    job_id: UUID
    owner_key: UUID
    target_type: str
    target_id: UUID
    state: str
    objects: List[Dict[str, str]]
    lease_token: UUID


class CleanupRepository:
    BUCKET_ID = "smartcampus-documents"
    _UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"

    def __init__(
        self,
        user_client: RpcClient,
        service_client: RpcClient,
        storage: PrivateStorageCleanup,
        auth_admin: AuthIdentityCleanup,
    ):
        self._user_client = user_client
        self._service_client = service_client
        self._storage = storage
        self._auth_admin = auth_admin

    def request(self, target_type: str, target_id: UUID, operation_id: UUID) -> Dict[str, Any]:
        rows = call_rpc(
            self._user_client,
            "request_cleanup",
            {
                "p_target_type": target_type,
                "p_target_id": str(target_id),
                "p_operation_id": str(operation_id),
            },
        )
        row = rows[0]
        return {"job_id": UUID(row["job_id"]), "state": row["state"], "created": bool(row["created"])}

    def process(self, job_id: UUID, lease_seconds: int = 120) -> str:
        lease_token = uuid4()
        rows = call_rpc(
            self._service_client,
            "claim_cleanup",
            {
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_lease_seconds": lease_seconds,
            },
        )
        try:
            if (not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict)
                    or UUID(str(rows[0].get("job_id"))) != job_id):
                raise CleanupFailure("invalid_cleanup_receipt")
            job = rows[0]
            if job["state"] == "completed":
                return "completed"
            if job["state"] != "claimed" or job["target_type"] not in ("document", "course", "account"):
                raise CleanupFailure("invalid_cleanup_receipt")
            owner = UUID(str(job["owner_key"]))
            account = job["target_type"] == "account"
            if account and (UUID(str(job["target_id"])) != owner
                            or UUID(str(job.get("lease_token"))) != lease_token):
                raise CleanupFailure("invalid_cleanup_receipt")
            objects = job["objects"]
            if not isinstance(objects, list) or any(
                not isinstance(item, dict)
                or set(item) != {"bucket_id", "object_key"}
                or item["bucket_id"] != self.BUCKET_ID
                or not isinstance(item["object_key"], str)
                or (account and not re.fullmatch(
                    rf"{owner}/{self._UUID}/{self._UUID}/{self._UUID}\.(?:pdf|docx)", item["object_key"]))
                for item in objects
            ):
                raise CleanupFailure("invalid_cleanup_object_list")
            scope = {"p_job_id": str(job_id), "p_lease_token": str(lease_token)}
            if account:
                if call_rpc(self._service_client,"verify_account_cleanup_scope",scope) is not True:
                    raise CleanupDependencyError("account_cleanup_not_ready")
                # Avoid another irreversible call after a lost ACK or when
                # the text-only upload never created an original object.
                storage_verified = call_rpc(self._service_client,"verify_cleanup_storage",scope)
                if storage_verified is not True and storage_verified is not False:
                    raise CleanupDependencyError("storage_cleanup_unverified")
            else:
                storage_verified = False
            if storage_verified is not True:
                for item in objects:
                    self._storage.delete_object(item["bucket_id"], item["object_key"])
                storage_verified = call_rpc(self._service_client,"verify_cleanup_storage",scope)
            if storage_verified is not True:
                raise CleanupDependencyError("storage object remains after delete")
            if account:
                ready = call_rpc(
                    self._service_client, "verify_account_cleanup_ready",
                    {"p_job_id": str(job_id), "p_lease_token": str(lease_token)},
                )
                if ready is not True:
                    raise CleanupDependencyError("account_cleanup_not_ready")
                # Adapter retries must be idempotent; native complete_cleanup
                # independently confirms the Auth user is absent (including
                # after a lost response). An HTTP 404 alone is not proof.
                self._auth_admin.delete_user(owner)
            result = call_rpc(
                self._service_client,
                "complete_cleanup",
                {"p_job_id": str(job_id), "p_lease_token": str(lease_token)},
            )
            if result != "completed":
                raise CleanupDependencyError("cleanup_completion_unverified")
            return "completed"
        except Exception as exc:
            # A dependency exception or lost ACK must leave the exact job
            # retryable. Never log provider diagnostics/keys or guess success.
            try:
                call_rpc(self._service_client, "fail_cleanup", {
                    "p_job_id": str(job_id), "p_lease_token": str(lease_token),
                    "p_error_code": "cleanup_dependency_unavailable",
                })
            except Exception:
                pass  # lease expiry or a positively committed completion
            if isinstance(exc, (CleanupFailure, CleanupDependencyError)):
                raise
            raise CleanupDependencyError("cleanup_dependency_unavailable") from None
