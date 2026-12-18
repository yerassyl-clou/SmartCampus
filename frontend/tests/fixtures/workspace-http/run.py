"""Run one acceptance scenario with fresh Node and Uvicorn processes per phase."""

import argparse
import hashlib
import json
import os
import secrets
import select
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


HERE = Path(__file__).resolve().parent


@contextmanager
def serve(root, db, actors):
    environment = {
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(root),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "WORKSPACE_SMOKE_ACTORS": json.dumps(actors),
    }
    process = subprocess.Popen(
        [sys.executable, str(HERE / "fixture_server.py"), str(db)],
        cwd=root,
        env=environment,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        readable, _, _ = select.select([process.stdout], [], [], 10)
        if not readable:
            raise RuntimeError("Fixture server did not start within 10 seconds")
        port = int(process.stdout.readline())
        yield f"http://127.0.0.1:{port}", process.pid
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise RuntimeError("Fixture server did not stop cleanly")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--client", type=Path, required=True)
    args = parser.parse_args()
    candidate = args.candidate_root.resolve(strict=True)
    client = args.client.resolve(strict=True)
    if (candidate / "backend" / ".env").exists():
        parser.error("Use a clean candidate worktree without backend/.env")
    print(f"workspaceClient.js sha256 {hashlib.sha256(client.read_bytes()).hexdigest()}", flush=True)

    owner, neighbor = str(uuid4()), str(uuid4())
    tokens = {name: secrets.token_hex(32) for name in ("initial", "reload", "restart", "final", "neighbor")}
    actors = {token: neighbor if name == "neighbor" else owner for name, token in tokens.items()}
    with TemporaryDirectory(prefix="run-", dir=HERE) as directory:
        database = Path(directory) / "workspace.sqlite"
        state = Path(directory) / "run-state.json"
        for phase in ("seed", "restart", "verify-deletion"):
            with serve(candidate, database, actors) as (origin, pid):
                print(f"Starting {phase} with Uvicorn PID {pid} on {origin}", flush=True)
                subprocess.run(
                    ["node", str(HERE / "smoke.mjs"), str(client), origin, phase, str(state)],
                    env={"PATH": os.environ["PATH"], "WORKSPACE_SMOKE_TOKENS": json.dumps(tokens)},
                    check=True,
                    timeout=30,
                )
    print("PASS: real HTTP client, fresh sessions, and two full fixture server restarts", flush=True)


if __name__ == "__main__":
    main()
