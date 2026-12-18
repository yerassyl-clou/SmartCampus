"""Single local rollback drill. Run from the repository root with backend dependencies."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

CURRENT = "5b96728cd616ed5c3236074f66be96c0d653d3f7"
PRIOR = "80816c6b8e8c8d04954eed3ee798c4ad9d15fabc"
PROBE = """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    health = client.get('/api/health')
    session = client.get('/api/v2/session')
    print(health.status_code, health.json(), session.status_code, flush=True)
    assert health.status_code == 200 and health.json()['app'] == 'SmartCampus'
    assert session.status_code == 404 and session.json()['detail'] == 'Workspace authentication is disabled.'
"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp).resolve(strict=True)
    source = root / "synthetic.bin"
    source.write_bytes(b"SmartCampus test" * 625000)
    snapshot = root / "snapshot"
    shutil.copyfile(source, snapshot)
    expected = digest(source)
    for sha in (CURRENT, PRIOR):
        release = root / sha
        release.mkdir()
        archive = subprocess.check_output(["git", "archive", sha, "frontend", "backend/app"])
        subprocess.run(["tar", "-xf", "-", "-C", release], input=archive, check=True)
        link = root / "next"
        link.symlink_to(release)
        link.replace(root / "active")
        active = (root / "active").resolve(strict=True)
        assert active == release and (active / "frontend/src/App.jsx").is_file()
        print(active.name, flush=True)
        subprocess.run([sys.executable, "-c", PROBE], cwd=active / "backend",
                       env={"VERCEL": "1", "VERCEL_ENV": "preview", "HOME": temp}, check=True)
    restored = root / "recovery" / source.name
    restored.parent.mkdir()
    shutil.copyfile(snapshot, restored)
    assert restored.stat().st_size == 10_000_000 and digest(restored) == expected == digest(source)
    print("Local copy restored", restored.stat().st_size, expected)
