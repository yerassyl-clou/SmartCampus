"""Resolve private identity through the configured Supabase Auth project."""
import os
from uuid import UUID
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException, Request


def require_actor(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 8192:
        raise HTTPException(401, "session_required")
    origin = os.getenv("SUPABASE_URL", "")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    url = urlsplit(origin)
    if (os.getenv("SMARTCAMPUS_RELEASE_MODE") != "workspace" or not key
            or url.scheme != "https" or not (url.hostname or "").endswith(".supabase.co")
            or url.netloc != url.hostname or url.path not in ("", "/") or url.query or url.fragment):
        raise HTTPException(503, "workspace_unavailable")
    try:
        response = httpx.get(origin.rstrip("/") + "/auth/v1/user",
                             headers={"Authorization": "Bearer " + token, "apikey": key},
                             timeout=3, follow_redirects=False)
        if response.status_code in (401, 403):
            raise HTTPException(401, "session_invalid")
        response.raise_for_status()
        user = response.json()
        if (user.get("aud") != "authenticated" or not user.get("email_confirmed_at")
                or user.get("is_anonymous") or user.get("app_metadata", {}).get("provider") != "google"):
            raise HTTPException(403, "identity_unverified")
        return str(UUID(user["id"]))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "auth_unavailable") from None
