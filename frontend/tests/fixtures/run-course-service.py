"""Run the test-only course UI against a local V2 candidate and disposable SQLite."""

import argparse
import hmac
import json
import os
import secrets
import select
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


def serve_fixture(database):
    import uvicorn
    from fastapi import HTTPException, Request

    from backend.app.auth_v2 import require_actor
    from backend.app.main import app
    from backend.app.routes.v2.application import api
    from backend.app.routes.v2.workspace import FixtureStore, store

    fixture = FixtureStore(database)
    actors = json.loads(os.environ["COURSE_SERVICE_FIXTURE_ACTORS"])

    def fixture_actor(request: Request):
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() == "bearer":
            for approved, actor in actors.items():
                if hmac.compare_digest(token, approved):
                    return actor
        raise HTTPException(401, "session_required")

    api.dependency_overrides.update({require_actor: fixture_actor, store: lambda: fixture})

    class FixtureServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                print(listener.getsockname()[1], flush=True)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        server = FixtureServer(uvicorn.Config(app, access_log=False, log_level="warning"))
        server.run(sockets=[listener])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--captures", type=Path)
    args = parser.parse_args()
    candidate = args.candidate_root.resolve(strict=True)
    if (candidate / "backend" / ".env").exists():
        parser.error("Use a clean candidate checkout without backend/.env")
    frontend = Path(__file__).resolve().parents[2]
    token_by_role = {role: secrets.token_hex(32) for role in ("375", "1440", "denied")}
    actors = {token: str(uuid4()) for token in token_by_role.values()}
    backend_env = {
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(candidate),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "COURSE_SERVICE_FIXTURE_ACTORS": json.dumps(actors),
    }

    with TemporaryDirectory(prefix="course-service-") as directory:
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--serve-fixture", str(Path(directory) / "workspace.sqlite")],
            cwd=candidate, env=backend_env, stdout=subprocess.PIPE, text=True,
        )
        try:
            ready, _, _ = select.select([process.stdout], [], [], 10)
            if not ready:
                raise RuntimeError("The candidate server did not start in time")
            port = int(process.stdout.readline())
            env = dict(os.environ,
                       WORKSPACE_BROWSER_API_TARGET=f"http://127.0.0.1:{port}",
                       WORKSPACE_BROWSER_FIXTURE_TOKENS=json.dumps(token_by_role))
            if args.captures:
                env["WORKSPACE_BROWSER_CAPTURE_DIR"] = str(args.captures.resolve())
            subprocess.run(
                ["./node_modules/.bin/playwright", "test", "--config=playwright.workspace-service.config.js"],
                cwd=frontend, env=env, check=True, timeout=60,
            )
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--serve-fixture":
        serve_fixture(Path(sys.argv[2]))
    else:
        main()
