"""Server-only Supabase Auth adapter for an already-authorized cleanup worker.

This does not enable deletion or load secrets from app configuration. The caller
must validate the bound job and clear its Storage obligations before invoking it.
"""

import json
import re
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from uuid import UUID

from .cleanup import CleanupDependencyError


_PROJECT_REF = re.compile(r"[a-z0-9]{20}")
_SECRET_KEY = re.compile(r"sb_secret_[A-Za-z0-9_.-]{8,200}")
_BODY_LIMIT = 8192
_TIMEOUT_SECONDS = 5


class SupabaseAuthIdentityCleanup:
    """Hard-delete an owned UUID through the pinned project's Auth admin API."""

    def __init__(self, *, project_ref: str, secret_key: str):
        if not isinstance(project_ref, str) or not _PROJECT_REF.fullmatch(project_ref):
            raise ValueError("invalid_cleanup_project")
        if not isinstance(secret_key, str) or not _SECRET_KEY.fullmatch(secret_key):
            raise ValueError("invalid_cleanup_service_key")
        self._host = f"{project_ref}.supabase.co"
        self._secret_key = secret_key

    def delete_user(self, owner_key: UUID) -> None:
        if not isinstance(owner_key, UUID) or not owner_key.int:
            raise CleanupDependencyError("cleanup_auth_target_invalid")
        # The raw connection uses default certificate and hostname verification
        # and does not follow redirects or select an environment proxy.
        try:
            with closing(HTTPSConnection(self._host, timeout=_TIMEOUT_SECONDS)) as connection:
                connection.request(
                    "DELETE",
                    f"/auth/v1/admin/users/{owner_key}",
                    body=b'{"should_soft_delete":false}',
                    headers={
                        "apikey": self._secret_key,
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                    },
                )
                with connection.getresponse() as response:
                    if response.status in (200, 204):
                        return
                    if response.status == 404 and _user_not_found(response):
                        # A previous lease may have finished the Auth step. Do not
                        # interpret a generic 404 as proof the identity is absent.
                        return
        except (OSError, HTTPException):
            raise CleanupDependencyError("cleanup_auth_unavailable") from None
        raise CleanupDependencyError("cleanup_auth_unavailable")


def _user_not_found(response) -> bool:
    raw = response.read(_BODY_LIMIT + 1)
    if len(raw) > _BODY_LIMIT:
        return False
    try:
        payload = json.loads(raw)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return False
    return isinstance(payload, dict) and payload.get("error_code") == "user_not_found"
