"""Opt-in, one-tick worker for account cleanup in a disposable Preview.

This module is not registered as a web route or deployed/scheduled by the app.
The database must explicitly arm its retention and worker readiness controls.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from uuid import UUID, uuid4

from .cleanup import CleanupDependencyError, CleanupRepository
from .supabase_auth_cleanup import SupabaseAuthIdentityCleanup, _user_not_found


_PROJECT_REF = re.compile(r"[a-z0-9]{20}")
_SECRET_KEY = re.compile(r"sb_secret_[A-Za-z0-9_.-]{8,200}")
_FUNCTIONS = {
    "list_account_cleanup_jobs", "claim_cleanup", "verify_cleanup_storage",
    "scrub_account_cleanup_reports", "complete_cleanup", "fail_cleanup",
    "record_account_cleanup_worker_ready",
}
_MAX_RESPONSE_BYTES = 256 * 1024
_MAX_OBJECTS_PER_JOB = 512
_BUCKET = CleanupRepository.BUCKET_ID
_LEASE_SECONDS = 120


class ManagedCleanupWorkerApi:
    """Fixed-project PostgREST and Storage access; never exposed to the app."""

    def __init__(self, project_ref: str, secret_key: str):
        if not _PROJECT_REF.fullmatch(project_ref) or not _SECRET_KEY.fullmatch(secret_key):
            raise ValueError("cleanup_preview_config_invalid")
        self._host = f"{project_ref}.supabase.co"
        self._secret_key = secret_key

    def _request(self, method: str, path: str, data: dict | None = None, *, probe: bool = False):
        headers = {"apikey": self._secret_key, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        body = json.dumps(data, separators=(",", ":")).encode("utf-8") if data is not None else None
        # Direct TLS with default certificate and hostname verification. This
        # does not follow redirects or consult a proxy environment variable.
        try:
            with closing(HTTPSConnection(self._host, timeout=5)) as connection:
                connection.request(method, path, body=body, headers=headers)
                with connection.getresponse() as response:
                    if probe:
                        if response.status == 404 and _user_not_found(response):
                            return True
                    elif response.status == 204:
                        return None
                    elif response.status == 200:
                        raw = response.read(_MAX_RESPONSE_BYTES + 1)
                        if len(raw) <= _MAX_RESPONSE_BYTES:
                            return json.loads(raw)
        except (OSError, HTTPException, UnicodeError, ValueError, RecursionError):
            raise CleanupDependencyError("cleanup_worker_dependency_unavailable") from None
        raise CleanupDependencyError("cleanup_worker_dependency_unavailable")

    def check_auth_admin(self) -> None:
        # Read the reserved nil UUID (not an actual account or a users list).
        # Only a provider-specific absence proves the expected admin API path.
        self._request("GET", f"/auth/v1/admin/users/{UUID(int=0)}", probe=True)

    def rpc(self, name: str, params: dict):
        if name not in _FUNCTIONS:
            raise CleanupDependencyError("cleanup_worker_rpc_denied")
        return self._request("POST", f"/rest/v1/rpc/{name}", params)

    def remove_objects(self, owner: UUID, object_keys: list[str]) -> None:
        # Supabase Storage expects exact keys under the historical "prefixes"
        # payload name. It never receives a caller-provided bucket/path prefix.
        if not object_keys or any(not _owned_object_key(owner, key) for key in object_keys):
            raise CleanupDependencyError("cleanup_worker_object_scope_invalid")
        self._request("DELETE", f"/storage/v1/object/{_BUCKET}", {"prefixes": object_keys})


def _uuid(value) -> UUID:
    if not isinstance(value, str):
        raise TypeError("expected UUID text")
    result = UUID(value)
    if not result.int or str(result) != value:
        raise ValueError("expected canonical non-nil UUID")
    return result


def _owned_object_key(owner: UUID, key) -> bool:
    if not isinstance(key, str):
        return False
    parts = key.split("/")
    if len(parts) != 4 or parts[0] != str(owner):
        return False
    ident, sep, extension = parts[3].partition(".")
    if not sep or extension not in {"pdf", "docx"}:
        return False
    try:
        for part in (*parts[1:3], ident):
            _uuid(part)
    except (TypeError, ValueError):
        return False
    return True


@dataclass(frozen=True)
class CleanupTick:
    completed: int
    failed: int
    ready: bool


class AccountCleanupWorker:
    """Poll once, lease each job, never use an arbitrary caller's account ID."""

    def __init__(self, service: ManagedCleanupWorkerApi, auth: SupabaseAuthIdentityCleanup):
        self._service = service
        self._auth = auth

    def tick(self, limit: int = 3) -> CleanupTick:
        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError("cleanup_worker_limit_invalid")
        self._service.check_auth_admin()
        rows = self._service.rpc("list_account_cleanup_jobs", {"p_limit": limit})
        if not isinstance(rows, list) or len(rows) > limit:
            raise CleanupDependencyError("cleanup_worker_queue_invalid")
        try:
            identifiers = [_uuid(row["job_id"]) for row in rows
                           if isinstance(row, dict) and set(row) == {"job_id"}]
        except (KeyError, TypeError, ValueError):
            raise CleanupDependencyError("cleanup_worker_queue_invalid") from None
        if len(identifiers) != len(rows) or len(set(identifiers)) != len(rows):
            raise CleanupDependencyError("cleanup_worker_queue_invalid")
        completed = failed = 0
        for job_id in identifiers:
            try:
                self._process(job_id)
            except CleanupDependencyError:
                failed += 1
            else:
                completed += 1
        # A failed tick never extends signup of new deletion work. Existing
        # jobs remain retryable independently of the public request switch.
        ready = (not failed
                 and self._service.rpc("record_account_cleanup_worker_ready", {}) is True)
        return CleanupTick(completed=completed, failed=failed, ready=bool(ready))

    def _process(self, job_id: UUID) -> None:
        lease = {
            "p_job_id": str(job_id),
            "p_lease_token": str(uuid4()),
        }
        rows = self._service.rpc("claim_cleanup", {**lease, "p_lease_seconds": _LEASE_SECONDS})
        if (not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict)
                or rows[0].get("job_id") != str(job_id) or rows[0].get("target_type") != "account"):
            raise CleanupDependencyError("cleanup_worker_claim_invalid")
        job = rows[0]
        if job.get("state") == "completed":
            return
        if job.get("state") != "claimed" or job.get("lease_token") != lease["p_lease_token"]:
            raise CleanupDependencyError("cleanup_worker_claim_invalid")
        try:
            owner = _uuid(job.get("owner_key"))
            if _uuid(job.get("target_id")) != owner:
                raise ValueError("target does not match owner")
            rows = job.get("objects")
            if not isinstance(rows, list) or len(rows) > _MAX_OBJECTS_PER_JOB:
                raise ValueError("invalid object count")
            keys = []
            for row in rows:
                if (not isinstance(row, dict) or set(row) != {"bucket_id", "object_key"}
                        or row["bucket_id"] != _BUCKET or not _owned_object_key(owner, row["object_key"])):
                    raise ValueError("invalid cleanup object")
                keys.append(row["object_key"])
            storage_verified = self._service.rpc("verify_cleanup_storage", lease)
            if storage_verified is False and keys:
                self._service.remove_objects(owner, sorted(set(keys)))
                storage_verified = self._service.rpc("verify_cleanup_storage", lease)
            if storage_verified is not True:
                raise CleanupDependencyError("cleanup_worker_storage_not_verified")
            if self._service.rpc("scrub_account_cleanup_reports", lease) is not True:
                raise CleanupDependencyError("cleanup_worker_report_scrub_not_verified")
            self._auth.delete_user(owner)
            if self._service.rpc("complete_cleanup", lease) != "completed":
                raise CleanupDependencyError("cleanup_worker_completion_not_verified")
        except (TypeError, ValueError, CleanupDependencyError):
            # If the lease was lost, the failure receipt can itself fail. A
            # later worker will pick up the expired lease. Never log IDs/data.
            try:
                self._service.rpc("fail_cleanup", {**lease, "p_error_code": "cleanup_worker_failed"})
            except CleanupDependencyError:
                pass
            raise CleanupDependencyError("cleanup_worker_job_incomplete") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one account cleanup tick in disposable Preview.")
    parser.add_argument("--preview-project-ref", required=True)
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args(argv)
    expected = os.environ.get("SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_REF", "")
    production = os.environ.get("SMARTCAMPUS_PRODUCTION_SUPABASE_REF", "")
    secret = os.environ.get("SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_SECRET_KEY", "")
    try:
        if (not _PROJECT_REF.fullmatch(expected) or not _PROJECT_REF.fullmatch(production)
                or expected != args.preview_project_ref or expected == production):
            raise ValueError("cleanup_preview_config_invalid")
        service = ManagedCleanupWorkerApi(expected, secret)
        auth = SupabaseAuthIdentityCleanup(project_ref=expected, secret_key=secret)
        result = AccountCleanupWorker(service, auth).tick(args.limit)
    except (CleanupDependencyError, ValueError):
        print("Account cleanup worker unavailable")
        return 1
    print(f"completed={result.completed} failed={result.failed} ready={result.ready}")
    return 1 if result.failed or not result.ready else 0


if __name__ == "__main__":
    raise SystemExit(main())
