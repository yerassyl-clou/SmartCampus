from backend.tests.test_v2_workspace import workspace


def test_student_has_no_metrics_access(workspace):
    c,_=workspace
    for path in ("admin/metrics","admin/metrics/export"):
        r=c.get(path)
        assert r.status_code==403 and r.headers["cache-control"]=="no-store"
