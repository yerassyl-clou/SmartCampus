"""Serve the pinned candidate with only its upstream QA dependency seam."""

import hmac
import json
import os
import socket
import sys
from pathlib import Path

import uvicorn
from fastapi import HTTPException, Request

from backend.app.auth_v2 import require_actor
from backend.app.main import app
from backend.app.routes.v2.application import api
from backend.app.routes.v2.workspace import FixtureStore, store


def main():
    fixture_db = FixtureStore(Path(sys.argv[1]))
    actors = json.loads(os.environ["WORKSPACE_SMOKE_ACTORS"])

    def fixture_actor(request: Request):
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() == "bearer":
            for approved_token, actor in actors.items():
                if hmac.compare_digest(token, approved_token):
                    return actor
        raise HTTPException(401, "session_required")

    api.dependency_overrides.update(
        {require_actor: fixture_actor, store: lambda: fixture_db}
    )

    class FixtureServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                print(listener.getsockname()[1], flush=True)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        server = FixtureServer(
            uvicorn.Config(app, access_log=False, log_level="warning", lifespan="on")
        )
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
