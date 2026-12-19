"""Use the same GoTrue and workspace-session checks on every private route."""
from fastapi import HTTPException, Request
from .routes import session


async def require_actor(request: Request) -> str:
    if not request.headers.get("authorization"):
        raise HTTPException(401, "session_required")
    actor, _ = await session.verified_user(request.headers["authorization"])
    return actor
