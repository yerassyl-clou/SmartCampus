"""Leased, owner-scoped Storage and row cleanup orchestration."""

from __future__ import annotations

from dataclasses import dataclass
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
        job = rows[0]
        if job["state"] == "completed":
            return "completed"
        objects = job["objects"] or []
        if not isinstance(objects, list) or any(
            not isinstance(item, dict)
            or set(item) != {"bucket_id", "object_key"}
            or item["bucket_id"] != self.BUCKET_ID
            or not isinstance(item["object_key"], str)
            for item in objects
        ):
            raise CleanupFailure("invalid_cleanup_object_list")
        try:
            for item in objects:
                self._storage.delete_object(item["bucket_id"], item["object_key"])
            storage_verified = call_rpc(
                self._service_client,
                "verify_cleanup_storage",
                {"p_job_id": str(job_id), "p_lease_token": str(lease_token)},
            )
            if not storage_verified:
                raise CleanupDependencyError("storage object remains after delete")
            if job["target_type"] == "account":
                self._auth_admin.delete_user(UUID(job["owner_key"]))
        except CleanupDependencyError:
            call_rpc(
                self._service_client,
                "fail_cleanup",
                {
                    "p_job_id": str(job_id),
                    "p_lease_token": str(lease_token),
                    "p_error_code": "cleanup_dependency_unavailable",
                },
            )
            raise
        result = call_rpc(
            self._service_client,
            "complete_cleanup",
            {"p_job_id": str(job_id), "p_lease_token": str(lease_token)},
        )
        return str(result)
