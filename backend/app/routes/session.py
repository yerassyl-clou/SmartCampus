"""Verify and revoke the current Supabase Auth session for the private workspace."""

from __future__ import annotations

import base64
from contextvars import ContextVar
from starlette.concurrency import run_in_threadpool
import json
import os
import re
import time
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Header, HTTPException, Response
from fastapi.responses import JSONResponse


router = APIRouter(prefix="/api/v2/session")
PRIVATE_HEADERS = {"Cache-Control": "private, no-store", "Vary": "Authorization"}
BEARER = re.compile(r"Bearer ([\w-]+\.[\w-]+\.[\w-]+)", re.ASCII | re.IGNORECASE)


def unavailable() -> HTTPException:
    return HTTPException(503, "Workspace verification is temporarily unavailable.", PRIVATE_HEADERS)


def unauthenticated() -> HTTPException:
    return HTTPException(
        401, "A valid session is required.", {**PRIVATE_HEADERS, "WWW-Authenticate": "Bearer"}
    )


def workspace_denied() -> HTTPException:
    return HTTPException(403, "This account cannot access the workspace.", PRIVATE_HEADERS)


def auth_settings() -> tuple[str, str]:
    target = os.getenv("VERCEL_ENV")
    hosted = bool(os.getenv("VERCEL")) or target == "production"
    ref = os.getenv("SMARTCAMPUS_PRODUCTION_REF", "")
    production = (
        target == "production" and os.getenv("VERCEL") == "1"
        and os.getenv("SMARTCAMPUS_PRODUCTION_WORKSPACE") == "1"
        and os.getenv("SMARTCAMPUS_WORKSPACE_SERVICE") == "1"
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]*", ref)
        and os.getenv("VERCEL_GIT_COMMIT_REF") == ref
    )
    enabled = os.getenv("SMARTCAMPUS_RELEASE_MODE") == "workspace" and (target == "preview" or production)
    if os.getenv("SMARTCAMPUS_WORKSPACE_AUTH") != "1" or (hosted and not enabled):
        raise HTTPException(404, "Workspace authentication is disabled.", PRIVATE_HEADERS)
    if hosted and target == "preview":
        preview = os.getenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "")
        if (not re.fullmatch(r"[a-z0-9]{20}", preview)
                or os.getenv("SMARTCAMPUS_PRODUCTION_SUPABASE_REF")
                or os.getenv("SMARTCAMPUS_PRODUCTION_WORKSPACE")
                or os.getenv("SMARTCAMPUS_SUPABASE_URL") != f"https://{preview}.supabase.co"):
            raise unavailable()
    if hosted and os.getenv("SMARTCAMPUS_WORKSPACE_SERVICE") == "1":
        # Reject a mismatched Auth issuer and database tenant before sending a bearer.
        from ..data.workspace_pg import hosted_tls
        from ..data.activity import scope
        hosted_tls(os.getenv("SMARTCAMPUS_DATABASE_URL", ""))
        try:
            workspace, release = scope()
        except (KeyError, ValueError):
            raise unavailable() from None
        if (not workspace.int or not release.strip() or release != release.strip()
                or os.getenv("SMARTCAMPUS_CAPTURE_FROM_INSTALL") != "1"):
            raise unavailable()
    origin = os.getenv("SMARTCAMPUS_SUPABASE_URL", "").rstrip("/")
    publishable_key = os.getenv("SMARTCAMPUS_SUPABASE_PUBLISHABLE_KEY", "")
    if not re.fullmatch(r"https://[a-z0-9]+\.supabase\.co", origin) or not re.fullmatch(
        r"sb_publishable_[A-Za-z0-9_-]+", publishable_key
    ):
        raise unavailable()
    return origin, publishable_key


def session_credentials(authorization: str | None, issuer: str) -> tuple[str, str]:
    if not authorization or len(authorization) > 16000:
        raise unauthenticated()
    match = BEARER.fullmatch(authorization)
    if not match:
        raise unauthenticated()
    token = match[1]

    # These claims can reject a token early. GoTrue verifies its signature and
    # PostgREST checks access independently before a session is accepted.
    payload = token.split(".")[1]
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        subject = str(UUID(claims["sub"]))
        session_id = UUID(claims["session_id"])
        expiration = claims["exp"]
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        raise unauthenticated() from None
    if (
        claims.get("iss") != issuer
        or claims.get("aud") not in ("authenticated", ["authenticated"])
        or claims.get("role") != "authenticated"
        or claims.get("is_anonymous") is not False
        or type(expiration) is not int
        or expiration <= time.time()
        or session_id.int == 0
        or str(session_id) != claims["session_id"]
    ):
        raise unauthenticated()
    return token, subject


def supabase_client(origin: str, publishable_key: str, token: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=origin,
        headers={"apikey": publishable_key, "Authorization": f"Bearer {token}"},
        timeout=3.0,
        follow_redirects=False,
        trust_env=False,
    )


def response_json(response: httpx.Response):
    try:
        return response.json()
    except (ValueError, RecursionError):
        raise unavailable() from None


def supabase_error_code(response: httpx.Response) -> str | None:
    if response.status_code in (401, 403, 404):
        try:
            body = response.json()
        except (ValueError, RecursionError):
            return None
        if isinstance(body, dict):
            return body.get("error_code")
    return None


# Scoped to this ASGI request. Set only after both GoTrue and the access RPC succeed.
verified_claims = ContextVar("verified_claims", default=None)


async def verified_user(authorization: str | None) -> tuple[str, dict]:
    origin, publishable_key = auth_settings()
    token, subject = session_credentials(authorization, origin + "/auth/v1")
    try:
        async with supabase_client(origin, publishable_key, token) as client:
            response = await client.get("/auth/v1/user")
            if response.status_code in (401, 403) or supabase_error_code(response) == "user_not_found":
                raise unauthenticated()
            if response.status_code != 200:
                raise unavailable()
            user = response_json(response)
            if not isinstance(user, dict) or user.get("id") != subject:
                raise unauthenticated()

            access_response = await client.post("/rest/v1/rpc/workspace_session_access", json={})
    except httpx.RequestError:
        raise unavailable() from None

    if access_response.status_code == 401:
        raise unauthenticated()
    if access_response.status_code != 200:
        raise unavailable()
    access = response_json(access_response)
    if access == "invalid":
        raise unauthenticated()
    if access == "denied":
        raise workspace_denied()
    if access != "active":
        raise unavailable()

    payload = token.split(".")[1]
    verified_claims.set(json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))))
    return subject, user


@router.get("")
async def get_session(authorization: Annotated[str | None, Header()] = None) -> JSONResponse:
    subject, user = await verified_user(authorization)
    email = user.get("email")
    if not isinstance(email, str) or not email:
        raise unavailable()
    data = {"verified": True, "allowed_mode": "workspace", "role": "owner",
            "email": email}
    if os.getenv("SMARTCAMPUS_WORKSPACE_SERVICE") == "1":
        from ..data.workspace_pg import session_info
        data.update(await run_in_threadpool(session_info, subject))
    else:
        # Standalone authentication preview has no workspace profile storage.
        metadata = user.get("user_metadata")
        name = metadata.get("full_name") if isinstance(metadata, dict) else None
        data["display_name"] = name.strip()[:120] if isinstance(name, str) else ""
    return JSONResponse({"data": data}, headers=PRIVATE_HEADERS)


@router.delete("", status_code=204)
async def delete_session(authorization: Annotated[str | None, Header()] = None) -> Response:
    origin, publishable_key = auth_settings()
    token, _ = session_credentials(authorization, origin + "/auth/v1")
    try:
        async with supabase_client(origin, publishable_key, token) as client:
            response = await client.post("/auth/v1/logout", params={"scope": "local"})
    except httpx.RequestError:
        raise unavailable() from None

    if response.status_code == 204 or supabase_error_code(response) in ("session_not_found", "user_not_found"):
        return Response(status_code=204, headers=PRIVATE_HEADERS)
    if response.status_code in (401, 403):
        raise unauthenticated()
    raise unavailable()
