"""Create and replay a single frozen operator report in the workspace service."""
import json
import os
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from ...data import workspace_pg as pg
from ...data.profile_names import names
from ...data.activity import freeze_accounts, scope
from ...data.admin_metrics import ACCOUNT_FIELDS, ACCOUNT_SCOPE, export_csv, project
from .workspace import Key, Payload, require_actor, response

router = APIRouter(prefix="/admin/metrics")
ALMATY = ZoneInfo("Asia/Almaty")


class ReportRequest(Payload):
    """Only the server selects the run ID, release, role and cutoff."""


def operator(db, actor):
    if not pg.profile(db, actor)["admin"]:
        raise HTTPException(403, "admin_required")
    workspace, release = scope()
    r = db.execute("""SELECT verified_at FROM workspace_release_registry
        WHERE workspace_id=%s AND release_id=%s AND release_id=current_verified_producer_release()""",
        (workspace, release)).fetchone()
    if not r:
        raise HTTPException(503, "metrics_unavailable")
    return workspace, release, r["verified_at"]


def freeze(db, workspace, release, observed, run_id):
    # Both the SQL report and the additional counters see the same committed operations.
    end = db.execute("SELECT statement_timestamp() AS cutoff").fetchone()["cutoff"]
    day = end.astimezone(ALMATY).replace(hour=0, minute=0, second=0, microsecond=0)
    start = day - timedelta(days=29)
    lower = max(start, observed)
    sid = db.execute("""SELECT public.create_metric_report_snapshot(
        %s,%s,%s,%s,%s,'unavailable',null,null,%s) AS id""",
        (workspace, release, start, end, observed, end)).fetchone()["id"]
    covered = os.getenv("SMARTCAMPUS_CAPTURE_FROM_INSTALL") == "1" and lower < end
    counts = freeze_accounts(db, sid, workspace, release, run_id, lower, day, end, covered)
    if not covered:
        counts = {"total_registered": counts["total_registered"]}
    if day == end:
        counts.pop("active_accounts", None)
    db.execute("""INSERT INTO smartcampus_private.report_extensions
                  (snapshot_id,counts,run_id,has_roster) VALUES (%s,%s::jsonb,%s,true)""",
               (sid, json.dumps(counts), run_id))
    return {"snapshot_id": str(sid)}


def replay(db, sid, workspace, release):
    source = db.execute("""
        SELECT to_jsonb(s) AS item, e.counts, e.run_id FROM public.summarize(%s) s
        JOIN smartcampus_private.report_extensions e USING(snapshot_id)
        WHERE s.workspace_id=%s AND s.release_id=%s AND e.has_roster
          AND (e.run_id IS NULL OR e.run_id=%s)
    """, (sid, workspace, release, configured_run())).fetchall()
    if not source:
        raise HTTPException(404, "snapshot_missing")
    rows = project([row["item"] for row in source], sid, workspace, release)
    counts = source[0]["counts"]
    for row in rows:
        if source[0]["run_id"] is not None:
            row.update(classification="synthetic", mode="test")
        key = row["metric"]
        if key not in counts:
            # Never fall back to the unsegmented legacy SQL population.
            if key != "daily_active_history":
                row.update(value=None, denominator=None, coverage_status="unavailable",
                           coverage_percent=None, coverage_as_of=None, source_version=None,
                           effective_from=None, effective_until=None,
                           limitation="No verified activity coverage for this interval")
            continue
        end = datetime.fromisoformat(row["as_of"])
        lower = datetime.fromisoformat(row["window_from"])
        if key == "active_accounts":
            lower = end.astimezone(ALMATY).replace(hour=0,minute=0,second=0,microsecond=0)
        if key == "total_registered":
            lower = end
        start = max(lower, datetime.fromisoformat(row["observed_from"]))
        partial = start > lower
        row.update(value=counts[key], denominator=None,
                   effective_from=start.isoformat(), effective_until=end.isoformat(),
                   coverage_as_of=row["as_of"], coverage_percent=None if partial else 100,
                   coverage_status="partial" if partial else "complete",
                   source_version="workspace_membership_v1" if key.endswith("registered") else "activity_receipts_v1",
                   limitation="Observation starts after the requested window opens" if partial else None)
    return rows


def configured_run():
    return os.getenv("SMARTCAMPUS_TEST_RUN_ID", "").strip() or None


@router.post("")
def create_report(request: Request, key: Key, body: ReportRequest, synthetic: bool = False,
                  actor=Depends(require_actor)):
    with pg.transaction(actor, repeatable=True) as db:
        workspace, release, observed = operator(db, actor)
        run_id = configured_run() if synthetic else None
        if synthetic and not run_id:
            raise HTTPException(404, "test_run_unavailable")
        context = {"release": release, "workspace": str(workspace), "run": run_id}
        receipt = pg.mutate(db, request, actor, key, context,
                            lambda: freeze(db, workspace, release, observed, run_id))
        return response(request, replay(db, UUID(receipt["snapshot_id"]), workspace, release))


def read(actor, snapshot):
    with pg.transaction(actor) as db:
        workspace, release, _ = operator(db, actor)
        return replay(db, snapshot, workspace, release)


@router.get("")
def get_report(request: Request, snapshot_id: UUID, actor=Depends(require_actor)):
    return response(request, read(actor, snapshot_id))


@router.get("/export")
def export(snapshot_id: UUID, actor=Depends(require_actor)):
    return Response(export_csv(read(actor, snapshot_id)), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="metrics.csv"', "Vary":"Authorization"})


def account_page(actor, snapshot, page, page_size):
    with pg.transaction(actor) as db:
        workspace, release, _ = operator(db, actor)
        metrics = {row["metric"]: row for row in replay(db, snapshot, workspace, release)}
        scope_fields = {k: metrics["document_uploaded"][k] for k in ACCOUNT_SCOPE}
        # Frozen aggregate counts never change when an account is erased.
        # Count only the surviving roster rows in the same statement as the page.
        page_rows = db.execute("""
            SELECT roster.total, entries.account_id::text,
                   entries.document_uploaded, entries.user_messages
            FROM (SELECT count(*) AS total FROM smartcampus_private.report_accounts
                  WHERE snapshot_id=%s) AS roster
            LEFT JOIN LATERAL (
                SELECT account_id, document_uploaded, user_messages
                FROM smartcampus_private.report_accounts
                WHERE snapshot_id=%s ORDER BY account_id LIMIT %s OFFSET %s
            ) AS entries ON true
            ORDER BY entries.account_id
        """, (snapshot, snapshot, page_size, (page - 1) * (page_size or 0))).fetchall()
        total = page_rows[0]["total"]  # LEFT JOIN retains the count on an empty page.
        accounts = [{k: v for k, v in row.items() if k != "total"}
                    for row in page_rows if row["account_id"] is not None]
        # The unpaged CSV path never fetches names.
        if page_size is not None and accounts:
            current = names(db, [row["account_id"] for row in accounts], snapshot)
            for row in accounts:
                identity = current.get(row["account_id"])
                row["display_name"] = identity["display_name"] if identity else None
                if identity and identity["name_source"] == "default":
                    row["default_name"] = True
        frozen_total = metrics["total_registered"]["value"]
        if isinstance(frozen_total, int) and frozen_total > total:
            scope_fields["omitted_accounts"] = frozen_total - total
        return dict(scope_fields, page=page, page_size=page_size,
                    total=total, accounts=accounts)


@router.get("/accounts")
def accounts(request: Request, snapshot_id: UUID, page: int = Query(1, ge=1, le=2147483647),
             page_size: int = Query(25, ge=1, le=100), actor=Depends(require_actor)):
    return response(request, account_page(actor, snapshot_id, page, page_size))


@router.get("/accounts/export")
def export_accounts(snapshot_id: UUID, actor=Depends(require_actor)):
    data = account_page(actor, snapshot_id, 1, None)
    rows = [{key: data[key] for key in ACCOUNT_SCOPE} | row for row in data["accounts"]]
    return Response(export_csv(rows, ACCOUNT_FIELDS), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="accounts.csv"',
                             "Cache-Control": "private, no-store", "Vary": "Authorization"})
