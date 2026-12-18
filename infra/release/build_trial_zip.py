#!/usr/bin/env python3
"""Build a fictional-data trial or offline exam ZIP from a pinned commit."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
EXACT_FILES = (
    "backend/requirements.txt",
    "database/seed.py",
    "database/schema.sql",
    "database/mock_data/courses.json",
    "frontend/index.html",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/vite.config.js",
)
DIRECTORY_EXTENSIONS = {
    "backend/app": frozenset({".py"}),
    "frontend/src": frozenset({".js", ".jsx", ".css"}),
    "frontend/public": frozenset({".svg"}),
}
PATHS = (*EXACT_FILES, *DIRECTORY_EXTENSIONS)
BLOCKED_NAMES = {"node_modules", ".git", ".venv", "venv", "__pycache__"}
BLOCKED_EXTENSIONS = {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".p12", ".pfx"}
EXAM_PATHS = tuple(name for name in PATHS if name.startswith("frontend/"))
EXAM_REQUIRED = (
    *(name for name in EXACT_FILES if name.startswith("frontend/")),
    "frontend/src/app/entry.jsx",
    "frontend/src/features/demo/syntheticReplay.js",
)
EXAM_ASSETS = {".css", ".html", ".js", ".svg"}

README = '''# SmartCampus - source-only trial, not a release

This archive is an unqualified, fictional-data dry run. It does not represent a
production release or a working integrated personal workspace. No live service
or authorized backup URL is included. The accepted release package must identify
its qualified revision and include verified accessible live and backup links.

Source commit: {sha}

Requirements: Python 3.11+, Node.js 20+, npm, internet for package installation.
Run in a disposable directory; no credentials or real user data are needed.

```sh
python3 database/seed.py --db "$PWD/trial.db"
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.txt
SMARTCAMPUS_DB_PATH="$PWD/trial.db" uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In a second terminal, from this archive's root:

```sh
cd frontend
npm ci
npm run build
npm run dev -- --host 127.0.0.1
```

Open http://127.0.0.1:5173. The backend health endpoint is
http://127.0.0.1:8000/api/health. A successful health response is liveness
only. The sample seed contains fictional data. Chat requiring a provider,
authentication, private storage and service-backed integration are not verified
by these steps. Do not put secrets into the archive or the frontend.
'''

EXAM_README = '''# SmartCampus · Offline exam prototype

This read-only prototype is built from accepted main at `{sha}`. It runs on your
computer with fictional course material. The public release is on HOLD.

## Run offline

1. Extract the entire ZIP into a new folder. Python 3.9+ and a modern browser
   are sufficient. The archive includes the built site. No internet, package
   installation, accounts or credentials are needed.
2. Open a terminal in the extracted folder and run `python3 run_demo.py`
   (on Windows, `py -3 run_demo.py`). Open the loopback address printed by the
   command in your browser. Keep the terminal open while using the demo. Press
   Ctrl+C to stop it.
3. Select **Try the demo**. Open the Design Research course, explore the
   sample deadline and syllabus, then select **Play sample answer** and open the
   citation. You can switch the language and theme in the header.

The course, deadlines, syllabus and cited answer are authored samples. Workspace
login, live AI, personal uploads, parsing, private storage, editing and pilot
analytics are unavailable. Service-backed FINAL-13, independent FINAL-14 release
qualification and operator approval remain pending.

## Build from the included source

The `frontend/` directory contains the pinned source and npm lock file. The
archive was built with Node.js 24.18.0 and npm 11.16.0. In a clean environment,
run `npm ci` inside `frontend/` (this step can require the internet). On
macOS/Linux, run:

```sh
VITE_RELEASE_MODE=synthetic npm run build
```

In PowerShell, set `$env:VITE_RELEASE_MODE = 'synthetic'` before `npm run build`.
Replace `offline` with the generated `frontend/dist` in a disposable extract to
preview that rebuild. Keep other `VITE_` settings and `.env` files out of the
build environment.
'''


def allowed_source(name):
    """Apply the source whitelist and reject sensitive paths at any depth."""
    path = Path(name)
    parts = path.parts
    if path.is_absolute() or not parts or ".." in parts:
        return False
    lowered = [part.lower() for part in parts]
    if any(part in BLOCKED_NAMES or part.startswith(".env") for part in lowered):
        return False
    if path.suffix.lower() in BLOCKED_EXTENSIONS:
        return False
    if name in EXACT_FILES:
        return True
    for directory, extensions in DIRECTORY_EXTENSIONS.items():
        prefix = directory + "/"
        if name.startswith(prefix) and path.suffix.lower() in extensions:
            return True
    return False


def build_offline(items):
    """Build the allowlisted frontend in a clean directory in synthetic mode."""
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith("VITE_")}
    env.update(VITE_RELEASE_MODE="synthetic", NODE_ENV="production")
    with tempfile.TemporaryDirectory(prefix="smartcampus-build-") as directory:
        build_root = Path(directory)
        for name, content in items.items():
            target = build_root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        frontend = build_root / "frontend"
        subprocess.run(["npm", "ci", "--include=dev", "--prefer-offline", "--no-audit", "--no-fund"],
                       cwd=frontend, env=env, check=True)
        subprocess.run(["npm", "run", "build"], cwd=frontend, env=env, check=True)
        dist = frontend / "dist"
        if not (dist / "index.html").is_file():
            raise ValueError("offline build did not produce index.html")
        for path in dist.rglob("*"):
            if path.is_dir() and not path.is_symlink():
                continue
            if path.is_symlink() or not path.is_file() or path.suffix not in EXAM_ASSETS:
                raise ValueError("unexpected offline build artifact: " + path.name)
            items["offline/" + path.relative_to(dist).as_posix()] = path.read_bytes()
    items["run_demo.py"] = Path(__file__).with_name("run_demo.py").read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="Full 40-character Git commit SHA")
    parser.add_argument("--output", required=True, type=Path, help="New ZIP path outside checkout")
    parser.add_argument("--exam-fallback", action="store_true",
                        help="Include a prebuilt offline demo and its frontend source")
    args = parser.parse_args()
    sha = args.commit.lower()
    if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
        parser.error("commit must be a full hexadecimal SHA")
    actual = subprocess.check_output(
        ["git", "rev-parse", "--verify", sha + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    if actual != sha:
        parser.error("commit does not resolve exactly")

    requested = args.output.expanduser()
    output = requested.parent.resolve() / requested.name
    if output.is_relative_to(ROOT.resolve()):
        parser.error("output must be outside the checkout")
    output.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(output):
        parser.error("output already exists")

    paths = EXAM_PATHS if args.exam_fallback else PATHS
    required = EXAM_REQUIRED if args.exam_fallback else EXACT_FILES
    data = subprocess.check_output(["git", "archive", "--format=tar", sha, "--", *paths], cwd=ROOT)
    items = {}
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for item in archive:
            if item.isdir():
                continue
            if not item.isfile() or not allowed_source(item.name):
                raise ValueError("disallowed archive member: " + item.name)
            if item.name in items:
                raise ValueError("duplicate archive member: " + item.name)
            items[item.name] = archive.extractfile(item).read()
    if any(name not in items for name in required):
        raise ValueError("missing required source files")
    if args.exam_fallback:
        build_offline(items)
        items["README.md"] = EXAM_README.format(sha=sha).encode()
    else:
        items["README-TRIAL.md"] = README.format(sha=sha).encode()

    # Build on the destination filesystem, then link atomically without overwrite.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix=".trial-", delete=False) as handle:
            temporary = Path(handle.name)
            with zipfile.ZipFile(handle, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
                for name, content in sorted(items.items()):
                    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o100644 << 16
                    archive.writestr(info, content)
        os.link(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f"{output} | sha256={digest} | source={sha} | files={len(items)}")


if __name__ == "__main__":
    main()
