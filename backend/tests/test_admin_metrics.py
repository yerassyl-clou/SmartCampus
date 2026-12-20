"""Synthetic PostgREST transport only. No project credentials or remote requests."""

import csv
import json
from io import StringIO
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from reference_admin_metrics import router
from fastapi.testclient import TestClient
from test_workspace_session import KEY, ORIGIN, bearer

app = FastAPI()
app.include_router(router)

ROOT = Path(__file__).resolve().parents[2]
BASE = "/api/v2/admin/metrics"
ROW = json.loads((ROOT / "contracts/DATA_OPS_V2_FIXTURES.json").read_text())["rpcs"]["summarize"][
    "success_row"
]
SID = ROW["snapshot_id"]
EXPORT = BASE + "/export?snapshot_id=" + SID
START = "2026-11-01T00:00:00+05:00"
END = "2026-12-08T10:00:00+05:00"


def synthetic(midnight=False):
    name = "metrics-midnight-fixture.csv" if midnight else "metrics-fixture.csv"
    with (ROOT / "docs/final-exam/pilot" / name).open() as stream:
        dau, mau, *_ = csv.DictReader(stream)
    end = dau["as_of"]
    common = dict(
        ROW,
        classification="registered",
        release_id=dau["release_id"],
        window_from=dau["observed_from"],
        window_until=end,
        observed_from=dau["observed_from"],
        as_of=end,
        coverage_as_of=end,
        effective_until=end,
        limitation=None,
    )
    rows = [
        dict(common, metric="total_registered", effective_from=end, value=6, denominator=None),
        dict(
            common,
            metric="new_registered",
            effective_from=dau["observed_from"],
            value=0,
            denominator=6,
        ),
    ]
    for metric, reference in (("active_accounts", dau), ("rolling_30_day_mau", mau)):
        status = reference["availability"].replace("observed", "complete")
        rows.append(
            dict(
                common,
                metric=metric,
                effective_from=reference["from"],
                value=int(reference["value"]) if reference["value"] else None,
                denominator=6,
                coverage_status=status,
                coverage_percent=100 if status == "complete" else None,
                limitation=reference["limitation"] or None,
            )
        )
    return rows


@pytest.fixture
def api(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    for key, value in {
        "WORKSPACE_AUTH": "1",
        "SUPABASE_URL": ORIGIN,
        "SUPABASE_PUBLISHABLE_KEY": KEY,
        "METRICS_WORKSPACE_ID": ROW["workspace_id"],
        "METRICS_RELEASE_ID": "fixture-release-a",
        "METRICS_OBSERVED_FROM": START,
    }.items():
        monkeypatch.setenv("SMARTCAMPUS_" + key, value)
    client = TestClient(app)
    client.headers.update(bearer())
    calls = []
    replies = []

    def post(self, url, **kwargs):
        assert self.headers["authorization"] == client.headers["authorization"]
        assert self.headers["apikey"] == KEY
        calls.append((url.split("/")[-1], kwargs["json"]))
        status, body = replies.pop(0)
        return httpx.Response(status, json=body)

    monkeypatch.setattr(httpx.Client, "post", post)
    return client, calls, replies


@pytest.mark.parametrize("midnight", [False, True])
def test_frozen_pair(api, midnight):
    client, calls, replies = api
    rows = synthetic(midnight)
    rows[0]["owner_key"] = "private"
    rows.extend([dict(ROW, metric="document_ready"), dict(rows[0], mode="demo", value=999)])
    replies.extend([(200, SID), (200, rows), (200, rows)])
    response = client.get(BASE, params={"from": rows[0]["window_from"], "to": rows[0]["as_of"]})
    export = client.get(EXPORT)
    for result in (response, export):
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        assert "private" not in result.text
    assert [name for name, _ in calls] == [
        "create_metric_report_snapshot",
        "summarize",
        "summarize",
    ]
    assert calls[0][1]["p_cutoff"] == rows[0]["as_of"]
    assert calls[1][1] == calls[2][1] == {"p_snapshot_id": SID}
    data = response.json()["data"]
    exported = list(csv.DictReader(StringIO(export.text)))
    # A request UUID can contain 999. Check the excluded demo value in its column.
    assert all(str(row["value"]) != "999" for row in [*data, *exported])
    assert exported == [
        {k: "null" if v is None else str(v) for k, v in row.items()} for row in data
    ]
    assert [r["value"] for r in data] == [
        6,
        0,
        None if midnight else 2,
        0 if midnight else 4,
        *([None] * 8),
    ]
    assert all(
        r["limitation"] and r["coverage_status"] == "unavailable"
        for r in data
        if r["value"] is None
    )
    if midnight:
        assert data[2]["effective_from"] == data[2]["effective_until"]
        assert data[3]["coverage_status"] == "partial" and data[3]["limitation"]


@pytest.mark.parametrize("path", [BASE + "?snapshot_id=" + SID, EXPORT])
@pytest.mark.parametrize("reason", ["operator_required", "active_workspace_session_required"])
def test_operator_required_on_every_read(api, path, reason):
    client, calls, replies = api
    replies.append((403, {"code": "42501", "message": reason}))
    client.headers.update(bearer(is_admin=True))
    result = client.get(path)
    assert result.status_code == 403 and result.headers["cache-control"] == "no-store"
    assert "data" not in result.json()
    del client.headers["authorization"]
    assert client.get(path).status_code == 401
    assert len(calls) == 1


@pytest.mark.parametrize(
    "key", ["workspace_id", "release_id", "as_of", "snapshot_id", "observed_from"]
)
def test_mixed_snapshot_fails_closed(api, key):
    client, _, replies = api
    rows = synthetic()
    rows[-1][key] = "different"
    replies.append((200, rows))
    assert client.get(EXPORT).status_code == 503


def test_invalid_window_and_export_without_snapshot(api):
    client, calls, _ = api
    assert client.get(BASE + "/export").status_code == 400
    assert client.get(BASE + "?from=2026-01-01&to=2026-12-31").status_code == 400
    assert not calls


def test_clipped_mau_and_unavailable_source(api):
    client, _, replies = api
    rows = synthetic()
    rows[-1]["effective_from"] = "2026-12-07T00:00:00+05:00"
    rows[1]["coverage_status"] = "unavailable"
    replies.append((200, rows))
    data = client.get(BASE, params={"snapshot_id": SID}).json()["data"]
    assert data[1]["value"] is None and data[1]["limitation"]
    assert data[3]["coverage_status"] == "partial" and data[3]["coverage_percent"] is None


def test_denied_creation_does_not_read(api):
    client, calls, replies = api
    replies.append((403, {"code": "42501"}))
    result = client.get(BASE, params={"from": START, "to": END})
    assert result.status_code == 403
    assert [name for name, _ in calls] == ["create_metric_report_snapshot"]


def test_checked_in_pair(api):
    client, _, replies = api
    replies.extend([(200, synthetic()), (200, synthetic())])
    folder = Path(__file__).parent / "fixtures/admin_metrics"
    result = client.get(BASE, params={"snapshot_id": SID})
    assert result.json()["data"] == json.loads((folder / "normal.json").read_text())["data"]
    assert client.get(EXPORT).text == (folder / "normal.csv").read_text()
