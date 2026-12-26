import json
from unittest.mock import MagicMock

import pytest

from tools.full_syllabus import standing_cf_probe as probe


@pytest.mark.parametrize("failure", [None, 0, 1, 2, 3])
def test_probe_stops_and_redacts(monkeypatch, capsys, failure):
    for key, value in {
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REPOSITORY": "yerassyl-clou/SmartCampus",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_WORKFLOW_REF": "yerassyl-clou/SmartCampus/.github/workflows/standing-cf-probe.yml@refs/heads/main",
        "STANDING_CF_PROD_DSN": "private-fixture",
        "STANDING_CF_PREVIEW_DSN": "private-fixture",
    }.items():
        monkeypatch.setenv(key, value)
    phases = ["PROD_CONNECT", "PREVIEW_CONNECT", "PROD_READ", "PREVIEW_READ"]
    calls = []

    def connect(*args):
        calls.append(args)
        if failure == len(calls)-1:
            raise probe.psycopg.OperationalError("private-fixture")
        return MagicMock()

    def read(db):
        calls.append(db)
        return None if failure == len(calls)-1 else {"private-fixture": True}

    monkeypatch.setattr(probe.operator, "_connection", connect)
    monkeypatch.setattr(probe.operator, "_prod", read)
    monkeypatch.setattr(probe.operator, "_preview", read)
    for name in ("_apply", "_invalidate", "run_cycle", "read_subscriptions_observation"):
        monkeypatch.setattr(probe.operator, name, lambda *a, **kw: pytest.fail("unexpected side effect"))
    assert probe.main() == int(failure is not None)
    output = capsys.readouterr()
    assert "private-fixture" not in output.out and not output.err
    rows = [json.loads(line) for line in output.out.splitlines()]
    expected = 4 if failure is None else failure + 1
    assert len(calls) == expected
    assert [row["phase"] for row in rows] == phases[:expected]
    assert rows[-1]["result"] == ("ok" if failure is None else "failed" if failure < 2 else "empty")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/untrusted")
    assert probe.main() == 2 and len(calls) == expected
