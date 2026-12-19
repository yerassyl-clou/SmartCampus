"""Create and replay a single frozen operator report in the workspace service."""
import json
import os
from datetime import timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ...data import workspace_pg as pg
from ...data.activity import scope
from ...data.admin_metrics import export_csv, project
from .workspace import Key, Payload, require_actor, response

router = APIRouter(prefix="/admin/metrics")
ALMATY = ZoneInfo("Asia/Almaty")


class ReportRequest(Payload):
    """The caller cannot select their cohort, release, role or cutoff."""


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


def freeze(db, workspace, release, observed):
    # Both the SQL report and the additional counters see the same committed operations.
    end = db.execute("SELECT statement_timestamp() AS cutoff").fetchone()["cutoff"]
    day = end.astimezone(ALMATY).replace(hour=0, minute=0, second=0, microsecond=0)
    start = day - timedelta(days=29)
    lower = max(start, observed)
    sid = db.execute("""SELECT public.create_metric_report_snapshot(
        %s,%s,%s,%s,%s,'unavailable',null,null,%s) AS id""",
        (workspace, release, start, end, observed, end)).fetchone()["id"]
    counts = {}
    # This proof is supplied by the dedicated local producer only. A hosted
    # instance without a coverage receipt must not report simulated zeros.
    if os.getenv("SMARTCAMPUS_CAPTURE_FROM_INSTALL") == "1" and lower < end:
        counts = db.execute("""
            SELECT count(*) FILTER (WHERE kind='document_uploaded') AS document_uploaded,
              count(*) FILTER (WHERE kind='document_ready') AS document_ready,
              count(*) FILTER (WHERE kind='document_uploaded' AND syllabus) AS syllabus_uploaded,
              count(*) FILTER (WHERE kind='document_ready' AND syllabus) AS syllabus_ready,
              count(*) FILTER (WHERE kind='user_messages') AS user_messages,
              count(*) FILTER (WHERE kind='assistant_messages') AS assistant_messages,
              count(DISTINCT owner_key) FILTER (WHERE kind='user_messages') AS chat_users,
              count(DISTINCT owner_key) FILTER (WHERE kind IN ('document_ready','grounded_chat','deadline_saved')
                AND occurred_at >= %s) AS active_accounts,
              count(DISTINCT owner_key) FILTER (WHERE kind IN ('document_ready','grounded_chat','deadline_saved'))
                AS rolling_30_day_mau
            FROM smartcampus_private.activity_receipts
            WHERE release_id=%s AND occurred_at>=%s AND occurred_at<%s
        """, (day, release, lower, end)).fetchone()
        counts.update(db.execute("""
            SELECT count(*) AS total_registered,
              count(*) FILTER (WHERE u.email_confirmed_at >= %s AND u.email_confirmed_at < %s)
                AS new_registered
            FROM public.workspace_release_accounts a
            JOIN auth.users u ON u.id=a.owner_key
            JOIN public.auth_profiles p ON p.owner_key=a.owner_key
            WHERE a.workspace_id=%s AND a.verified_at<=%s AND u.email_confirmed_at<=%s
              AND u.deleted_at IS NULL AND p.account_class='registered' AND NOT p.is_admin
        """, (lower, end, workspace, end, end)).fetchone())
        if day == end:
            counts.pop("active_accounts")
    db.execute("INSERT INTO smartcampus_private.report_extensions VALUES (%s,%s::jsonb)",
               (sid, json.dumps(counts)))
    return {"snapshot_id": str(sid)}


def replay(db, sid, workspace, release):
    source = db.execute("""
        SELECT to_jsonb(s) AS item, e.counts FROM public.summarize(%s) s
        JOIN smartcampus_private.report_extensions e USING(snapshot_id)
        WHERE s.workspace_id=%s AND s.release_id=%s
    """, (sid, workspace, release)).fetchall()
    if not source:
        raise HTTPException(404, "snapshot_missing")
    rows = project([row["item"] for row in source], sid, workspace, release)
    counts = source[0]["counts"]
    from datetime import datetime
    for row in rows:
        key = row["metric"]
        if key not in counts:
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


@router.post("")
def create_report(request: Request, key: Key, body: ReportRequest, actor=Depends(require_actor)):
    with pg.transaction(actor, repeatable=True) as db:
        workspace, release, observed = operator(db, actor)
        receipt = pg.mutate(db, request, actor, key, {"release": release},
                            lambda: freeze(db, workspace, release, observed))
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
