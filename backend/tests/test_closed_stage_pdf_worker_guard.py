"""The local-stage network guard permits only the intended offline decoder."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tools.closed_stage.emulator import _stage_network_guard


def test_stage_guard_permits_exact_partial_ocr_and_no_extra_commands():
    root = Path(__file__).resolve().parents[2]
    home = Path("/tmp/sc-stage-guard-fixture")
    guard = _stage_network_guard(root, home)
    worker = str(root / "backend/app/services/pdf_worker.py")
    runtime = {"PYTHONPATH": os.pathsep.join(p for p in sys.path if os.path.isabs(p)),
               "OMP_THREAD_LIMIT": "1", "OPENBLAS_NUM_THREADS": "1"}
    base = [sys.executable, "-B", worker]
    guard("subprocess.Popen", (sys.executable, base, None, runtime))
    guard("subprocess.Popen", (sys.executable, [*base, "--partial-ocr-v1"], None, runtime))
    for args in (
        (sys.executable, [*base, "--partial-ocr-v1", "extra"], None, runtime),
        (sys.executable, [*base, "--source-proof-v1"], None, runtime),
        (sys.executable, [*base, "--partial-ocr-v1"], None, dict(runtime, SYNTHETIC="forbidden")),
        (sys.executable, [*base, "--partial-ocr-v1"], str(home), runtime),
        ("/ignored", [*base, "--partial-ocr-v1"], None, runtime),
    ):
        with pytest.raises(PermissionError):
            guard("subprocess.Popen", args)
    guard("socket.connect", (None, str(home / ".s.PGSQL.55497")))
    for event, args in (
        ("socket.connect", (None, ("127.0.0.1", 443))),
        ("socket.getaddrinfo", ("example.test", 443)),
        ("os.system", ("synthetic",)),
        ("os.posix_spawn", ("/ignored",)),
    ):
        with pytest.raises(PermissionError):
            guard(event, args)


def test_unmodified_ordinary_stage_decoder_under_real_audit_hook():
    root = Path(__file__).resolve().parents[2]
    script = """
from pathlib import Path
import os, sys
from backend.tests.test_v2_ingestion import make_pdf
from tools.closed_stage.emulator import _stage_network_guard
from backend.app.services.document_ingestion import ingest_document

root=Path.cwd()
sys.addaudithook(_stage_network_guard(root,Path("/tmp/sc-stage-guard-fixture")))
result = ingest_document(make_pdf("Synthetic"), "fixture.pdf", "application/pdf", partial_ocr=True)
assert result.page_count == 1 and result.missing_pages == ()
assert result.chunks == (("page:1", "Synthetic"),)
"""
    subprocess.run([sys.executable, "-B", "-c", script], cwd=root,
                   env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(root)},
                   check=True, timeout=20)
