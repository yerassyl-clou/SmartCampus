"""HELD, mock-executable account worker. No credential loading or live transport.

The only entry point selects one due *account* job through a positively bound
native service RPC. It reuses CleanupRepository's existing lease, scope,
Storage verification, Auth and completion protocol; enclosing adapters add
an exact per-target native attempt fence and do not send a second DELETE
when an earlier response was ambiguous.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import re
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx

from .cleanup import CleanupDependencyError, CleanupRepository

# Public project identity pinned in the existing production operation sources;
# this is not a credential. No custom hostname, DSN, environment or URL input.
PROJECT_REF = "xfixvobhhzdvxajjwjlj"
ORIGIN = f"https://{PROJECT_REF}.supabase.co"
BUCKET = CleanupRepository.BUCKET_ID
LEASE_SECONDS = 120
# Purely synthetic, not a valid Supabase key or JWT.
MOCK_CREDENTIAL = "smartcampus-held-synthetic-not-a-service-key"
_UUID_TEXT = re.compile(CleanupRepository._UUID, re.ASCII)
_OBJECT = re.compile(rf"{CleanupRepository._UUID}/{CleanupRepository._UUID}/"
                     rf"{CleanupRepository._UUID}/{CleanupRepository._UUID}\.(?:pdf|docx)", re.ASCII)
_RPC_NAMES = frozenset({
    "account_cleanup_worker_next", "account_cleanup_worker_probe", "claim_cleanup",
    "verify_account_cleanup_scope", "verify_cleanup_storage", "verify_account_cleanup_ready",
    "complete_cleanup", "fail_cleanup",
})


def _held() -> CleanupDependencyError:
    # Never expose an exception from HTTP, response body, object key, owner or
    # bearer to an operator log. The stored fail_cleanup code is also fixed.
    return CleanupDependencyError("account_worker_held")


def _uuid(value: object) -> UUID:
    if type(value) is not str or not _UUID_TEXT.fullmatch(value):
        raise _held()
    parsed = UUID(value)
    if not parsed.int or str(parsed) != value:
        raise _held()
    return parsed


def _pin(value: object, length: int) -> bool:
    return (type(value) is str and re.fullmatch(rf"[a-f0-9]{{{length}}}", value, re.ASCII) is not None
            and value != "0" * length)


@dataclass(frozen=True, slots=True)
class WorkerWitness:
    """Operator-bound witness, not a bearer credential, never app input."""
    project_ref: str
    release_sha: str
    worker_pin: str = field(repr=False)
    approval_pin: str = field(repr=False)

    def parameters(self) -> dict[str, str]:
        if (self.project_ref != PROJECT_REF or not _pin(self.release_sha, 40)
                or not _pin(self.worker_pin, 64) or not _pin(self.approval_pin, 64)):
            raise _held()
        return {"p_project_ref": self.project_ref, "p_release_sha": self.release_sha,
                "p_worker_pin": self.worker_pin, "p_approval_pin": self.approval_pin}


class _MockHTTPS:
    """Intentionally impossible to bind a real httpx transport in this draft.

    Exact REST/Auth/Storage request shapes can be inspected in local tests.
    No env proxy, redirects, mutable base URL, session cookies or retries.
    A real transport with audited total physical deadline, TLS/credential and
    managed API semantics remains a separate approval and implementation.
    """
    def __init__(self, transport: httpx.MockTransport):
        if type(transport) is not httpx.MockTransport:
            raise _held()
        self._transport = transport

    def _request(self, method: str, path: str, body: dict, *, rpc: bool) -> object:
        # Defense in depth: even internal callers cannot submit a foreign
        # origin, generic REST query, arbitrary bucket/path, or Auth action.
        if rpc:
            valid = method == "POST" and path in {f"/rest/v1/rpc/{name}" for name in _RPC_NAMES}
        else:
            valid = method == "DELETE" and (
                path == f"/storage/v1/object/{BUCKET}" and set(body) == {"prefixes"}
                and type(body["prefixes"]) is list and len(body["prefixes"]) == 1
                and type(body["prefixes"][0]) is str and _OBJECT.fullmatch(body["prefixes"][0]) is not None
                or re.fullmatch(rf"/auth/v1/admin/users/{CleanupRepository._UUID}", path, re.ASCII) is not None
                and body == {"should_soft_delete": False})
        if not valid:
            raise _held()
        try:
            url = httpx.URL(ORIGIN + path)
            if (url.scheme != "https" or url.host != PROJECT_REF + ".supabase.co"
                    or url.port is not None or url.path != path or url.query or url.fragment
                    or url.username or url.password):
                raise _held()
            request = httpx.Request(method, url, json=body, headers={
                "apikey": MOCK_CREDENTIAL, "Authorization": f"Bearer {MOCK_CREDENTIAL}",
                "Accept": "application/json", "Content-Type": "application/json",
            }, extensions={"timeout": httpx.Timeout(5.0).as_dict()})
            # Direct MockTransport dispatch: no Client, no redirect/cookie/
            # proxy/session handling, and crucially no httpx Client INFO log
            # of the Auth URL (which would contain an owner UUID). The timeout
            # extension describes a proposed request only; a mock cannot prove
            # actual elapsed/physical-wire deadlines.
            response = self._transport.handle_request(request)
            try:
                # Non-200 DELETE (including 404) or transport error is never
                # proof of absence. Native verification is the only evidence.
                if rpc and path.endswith("/fail_cleanup") and response.status_code in (200, 204):
                    return None
                if response.status_code != 200:
                    raise _held()
                if not rpc:
                    return None  # discard response; may contain identifiers
                if len(response.content) > 2_000_000:
                    raise _held()
                return response.json()
            finally:
                response.close()
        except Exception:
            raise _held() from None

    def rpc(self, name: str, params: dict) -> object:
        if name not in _RPC_NAMES:
            raise _held()
        return self._request("POST", f"/rest/v1/rpc/{name}", params, rpc=True)

    def storage_delete(self, object_key: str) -> None:
        self._request("DELETE", f"/storage/v1/object/{BUCKET}", {"prefixes": [object_key]}, rpc=False)

    def auth_delete(self, owner: UUID) -> None:
        self._request("DELETE", f"/auth/v1/admin/users/{owner}", {"should_soft_delete": False}, rpc=False)


class _BoundJob:
    """One native-selected job, newly claimed lease; no arbitrary user client."""
    def __init__(self, wire: _MockHTTPS, witness: WorkerWitness, job_id: UUID):
        self._wire, self._witness, self._job_id = wire, witness, job_id
        self._owner: UUID | None = None
        self._lease: UUID | None = None
        self._objects: frozenset[str] = frozenset()

    def _probe(self, stage: str, *, object_key: str | None = None) -> str:
        token = uuid4() if stage in ("storage", "auth") else None
        result = self._wire.rpc("account_cleanup_worker_probe", {
            **self._witness.parameters(), "p_job_id": str(self._job_id), "p_stage": stage,
            "p_lease_token": None if stage == "claim" else str(self._lease),
            "p_bucket": BUCKET if stage == "storage" else None, "p_object_key": object_key,
            "p_attempt_token": str(token) if token else None,
        })
        if type(result) is not dict:
            raise _held()
        status = result.get("status")
        allowed = ("marked", "absent") if token else ("ready",)
        fields = {"status", "owner", "attempt_token"} if status == "marked" else {"status", "owner"}
        if status not in allowed or set(result) != fields:
            raise _held()
        owner = _uuid(result["owner"])
        if stage == "claim":
            if self._owner is not None:
                raise _held()
            self._owner = owner
        elif owner != self._owner:
            raise _held()
        if status == "marked" and _uuid(result["attempt_token"]) != token:
            raise _held()
        return status

    def _claim(self, params: dict) -> object:
        if (set(params) != {"p_job_id", "p_lease_token", "p_lease_seconds"}
                or params["p_job_id"] != str(self._job_id) or type(params["p_lease_seconds"]) is not int
                or params["p_lease_seconds"] != LEASE_SECONDS or self._lease is not None):
            raise _held()
        lease = _uuid(params["p_lease_token"])
        self._probe("claim")
        data = self._wire.rpc("claim_cleanup", params)
        if type(data) is not list or len(data) != 1 or type(data[0]) is not dict:
            raise _held()
        job = data[0]
        if (set(job) != {"job_id", "owner_key", "target_type", "target_id", "state", "objects", "lease_token", "lease_expires_at"}
                or _uuid(job["job_id"]) != self._job_id or job["target_type"] != "account" or job["state"] != "claimed"
                or _uuid(job["owner_key"]) != self._owner or _uuid(job["target_id"]) != self._owner
                or _uuid(job["lease_token"]) != lease or type(job["lease_expires_at"]) is not str):
            raise _held()
        try:
            if datetime.fromisoformat(job["lease_expires_at"]).utcoffset() is None:
                raise _held()
        except (TypeError, ValueError):
            raise _held() from None
        objects = job["objects"]
        if type(objects) is not list:
            raise _held()
        keys = set()
        for item in objects:
            if (type(item) is not dict or set(item) != {"bucket_id", "object_key"} or item["bucket_id"] != BUCKET
                    or type(item["object_key"]) is not str or not _OBJECT.fullmatch(item["object_key"])
                    or not item["object_key"].startswith(f"{self._owner}/") or item["object_key"] in keys):
                raise _held()
            keys.add(item["object_key"])
        # Don't grant adapters any lease before exact receipt and scope match.
        self._objects, self._lease = frozenset(keys), lease
        self._probe("lease")
        return data

    def rpc(self, name: str, params: dict):
        """RpcClient protocol consumed only by CleanupRepository.process."""
        def execute():
            if name == "claim_cleanup":
                return SimpleNamespace(data=self._claim(params))
            expected = {"p_job_id": str(self._job_id), "p_lease_token": str(self._lease)}
            if name == "fail_cleanup":
                expected["p_error_code"] = "cleanup_dependency_unavailable"
            elif name not in {"verify_account_cleanup_scope", "verify_cleanup_storage", "verify_account_cleanup_ready", "complete_cleanup"}:
                raise _held()
            if self._lease is None or params != expected:
                raise _held()
            self._probe("complete" if name == "complete_cleanup" else "lease")
            return SimpleNamespace(data=self._wire.rpc(name, params))
        return SimpleNamespace(execute=execute)

    def delete_object(self, bucket_id: str, object_key: str) -> None:
        if self._lease is None or bucket_id != BUCKET or object_key not in self._objects:
            raise _held()
        if self._probe("storage", object_key=object_key) == "marked":
            self._wire.storage_delete(object_key)
        # "absent" is positive native same-project proof; no DELETE repeated.

    def delete_user(self, owner_key: UUID) -> None:
        if self._lease is None or type(owner_key) is not UUID or owner_key != self._owner:
            raise _held()
        if self._probe("auth") == "marked":
            self._wire.auth_delete(owner_key)


class _NoUserClient:
    def rpc(self, *_args, **_kwargs):
        raise _held()


class HeldAccountWorker:
    """Mock-only one-shot candidate. Not referenced by routes or a scheduler."""
    def __init__(self, witness: WorkerWitness, *, transport: httpx.MockTransport, enabled: bool = False):
        if type(witness) is not WorkerWitness or type(enabled) is not bool:
            raise _held()
        self._witness, self._wire, self._enabled = witness, _MockHTTPS(transport), enabled

    def run_once(self) -> str:
        if not self._enabled:
            return "disabled"  # no HTTP, no credentials, no selection
        try:
            selection = self._wire.rpc("account_cleanup_worker_next", self._witness.parameters())
            if selection == {"status": "empty"}:
                return "empty"
            if type(selection) is not dict or set(selection) != {"status", "job_id"} or selection["status"] != "selected":
                return "held"
            job_id = _uuid(selection["job_id"])
            adapter = _BoundJob(self._wire, self._witness, job_id)
            result = CleanupRepository(_NoUserClient(), adapter, adapter, adapter).process(job_id, LEASE_SECONDS)
            return "completed" if result == "completed" else "held"
        except Exception:
            # A claim/mark/HTTP/completion ACK may have been lost. Leave the
            # existing receipt/lease/attempt pins alone. No automatic retry,
            # arbitrary second job, diagnostic leak or assumed success.
            return "held"
