import json
from pathlib import Path

from backend.tests.test_v2_contracts import FIXTURES_PATH, PILOT_DIR, _parse_csv_surface, check_metrics
from backend.tests.test_v2_workspace import workspace


def test_student_has_no_metrics_access(workspace):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    c = TestClient(app, base_url="http://testserver/api/v2/")
    for path in ("admin/metrics","admin/metrics/export"):
        r=c.get(path)
        assert r.status_code==404 and r.headers["cache-control"]=="no-store"


def test_dated_data_ops_v2_7_analytics_json_and_csv_parity():
    catalog = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
    ops = catalog["operations"]
    observed_json = next(op for op in ops if op.get("scenario") == "observed_synthetic_snapshot")["response"]["data"]
    observed_csv = _parse_csv_surface((PILOT_DIR / "metrics-fixture.csv").read_text(encoding="utf-8"))
    assert check_metrics.common_projection(observed_json) == check_metrics.common_projection(observed_csv)
    by_metric = {row["metric"]: row for row in observed_json["metrics"]}
    assert (by_metric["dau"]["value"], by_metric["mau_30d"]["value"], by_metric["eligible_active"]["value"]) == (2, 4, 5)
    assert all(row["denominator"] == 6 and row["availability"] == "observed" for row in by_metric.values())

    midnight_csv = _parse_csv_surface((PILOT_DIR / "metrics-midnight-fixture.csv").read_text(encoding="utf-8"))
    midnight = {row["metric"]: row for row in midnight_csv["metrics"]}
    assert midnight["dau"]["value"] is None and midnight["dau"]["availability"] == "unavailable"
    assert (midnight["mau_30d"]["value"], midnight["mau_30d"]["availability"]) == (0, "partial")
    assert (midnight["eligible_active"]["value"], midnight["eligible_active"]["denominator"]) == (0, 6)

    unavailable_json = next(op for op in ops if op.get("scenario") == "unavailable_activity_source_null_handling")["response"]["data"]
    unavailable_csv = _parse_csv_surface(next(op for op in ops if op.get("scenario") == "unavailable_activity_source_csv")["response"])
    assert check_metrics.common_projection(unavailable_json) == check_metrics.common_projection(unavailable_csv)
    assert all(row["value"] is None and row["denominator"] is None and row["availability"] == "unavailable" for row in unavailable_json["metrics"])
