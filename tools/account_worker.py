"""Single scheduled account-only tick. Never imported by the browser/API."""
import os
import re
from types import SimpleNamespace
from uuid import UUID

import httpx

from backend.app.data.cleanup import CleanupDependencyError, CleanupRepository


def _reject():
    raise CleanupDependencyError("account_worker_unavailable")


class _Service:
    def __init__(self, transport, ref, secret):
        self._transport = transport
        self._origin = f"https://{ref}.supabase.co"
        self._secret = secret
        self.scope = None

    def _request(self, method, path, payload):
        # Client.send emits the full URL at INFO, including the Auth owner.
        # Use the synchronous transport directly for every worker request.
        # No client logger, redirects, cookie jar or process-wide log changes.
        request = httpx.Request(
            method, self._origin + path, headers={"apikey": self._secret}, json=payload,
            extensions={"timeout": httpx.Timeout(5).as_dict()},
        )
        response = self._transport.handle_request(request)
        try:
            if response.status_code not in (200, 204):
                _reject()
            response.read()
            return response
        finally:
            response.close()

    def post(self, name, params):
        response = self._request("POST", "/rest/v1/rpc/" + name, params)
        if response.status_code != 200:
            _reject()
        return response.json()

    def rpc(self, name, params):
        def execute():
            if name == "claim_cleanup":
                if self.scope is not None:
                    _reject()
                data = self.post(name, params)
                if not isinstance(data, list) or len(data) != 1 or data[0].get("target_type") != "account":
                    _reject()
                self.scope = {k: params[k] for k in ("p_job_id", "p_lease_token")}
                self.owner = str(UUID(data[0]["owner_key"]))
            else:
                if name not in {"verify_account_cleanup_scope", "verify_cleanup_storage",
                                "verify_account_cleanup_ready", "fail_cleanup", "complete_cleanup"}:
                    _reject()
                if not self.scope or any(params.get(k) != v for k, v in self.scope.items()):
                    _reject()
                data = self.post(name, params)
            return SimpleNamespace(data=data)
        return SimpleNamespace(execute=execute)

    def step(self, key=None):
        if not self.scope:
            _reject()
        return self.post("account_cleanup_step", dict(self.scope, p_owner=self.owner, p_key=key))

    def delete_object(self, bucket_id, object_key):
        if bucket_id != CleanupRepository.BUCKET_ID or not object_key.startswith(self.owner + "/"):
            _reject()
        action = self.step(object_key)
        if action == "absent":
            return
        if action != "storage":
            _reject()
        response = self._request("DELETE", "/storage/v1/object/" + bucket_id,
                                 {"prefixes": [object_key]})
        if response.status_code != 200:
            _reject()
        rows = response.json()
        if not isinstance(rows, list) or len(rows) != 1 or rows[0].get("name") != object_key:
            _reject()

    def delete_user(self, owner_key):
        if str(owner_key) != self.owner:
            _reject()
        action = self.step()
        if action == "absent":
            return
        if action != "auth":
            _reject()
        self._request("DELETE", "/auth/v1/admin/users/" + self.owner,
                      {"should_soft_delete": False})
        # complete_cleanup independently verifies auth.users and Storage.


def tick(config, *, transport=None):
    """One job per invocation, with no owner/job/path supplied by the caller."""
    ref = config.get("SC_WORKER_PROJECT", "")
    secret = config.get("SC_WORKER_SECRET", "")
    if (not re.fullmatch("[a-z0-9]{20}", ref)
            or config.get("SC_WORKER_APPROVED_PROJECT") != ref
            or config.get("SC_WORKER_ENABLE") != "account-worker-held-v1"
            or not re.fullmatch(r"sb_secret_[a-zA-Z0-9_-]{20,}", secret)
            or config.get("VERCEL") or config.get("VERCEL_ENV")):
        return "disabled"
    try:
        if transport is None:
            transport = httpx.HTTPTransport(trust_env=False, retries=0)
        with transport:
            service = _Service(transport, ref, secret)
            job = service.post("next_account_cleanup", {})
            if job is None:
                return "idle"
            if not isinstance(job, str) or str(UUID(job)) != job:
                _reject()
            return CleanupRepository(None, service, service, service).process(UUID(job))
    except Exception:
        # No raw provider details, paths, job IDs or credentials in scheduler output.
        return "held"


if __name__ == "__main__":
    status = tick(os.environ)
    print(status)
    raise SystemExit(0 if status in {"completed", "idle"} else 1)
