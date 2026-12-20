"""Count committed operations only. No filenames, message bodies or excerpts."""
import os
from uuid import UUID


def scope():
    return UUID(os.environ["SMARTCAMPUS_METRICS_WORKSPACE_ID"]), os.environ["SMARTCAMPUS_METRICS_RELEASE_ID"]


def record(db, actor, operation, kind, syllabus=None):
    if not os.getenv("SMARTCAMPUS_METRICS_RELEASE_ID"):
        return
    workspace, release = scope()
    db.execute("""
        INSERT INTO smartcampus_private.activity_receipts
          (release_id,owner_key,operation_id,kind,syllabus,run_id)
        SELECT r.release_id,p.owner_key,%s,%s,%s,l.run_id
        FROM public.auth_profiles p CROSS JOIN public.workspace_release_registry r
        LEFT JOIN public.workspace_release_accounts a
          ON a.owner_key=p.owner_key AND a.workspace_id=r.workspace_id
        JOIN smartcampus_private.api_accounts u ON u.id=p.owner_key
        LEFT JOIN smartcampus_private.launch_participants l ON l.owner_key=p.owner_key
        WHERE (l.owner_key IS NULL OR l.role='student')
          AND u.email_confirmed_at<=statement_timestamp() AND u.deleted_at IS NULL
          AND (a.verified_at<=statement_timestamp() OR l.role='student')
          AND r.workspace_id=%s AND r.release_id=%s AND p.owner_key=%s AND NOT p.is_admin
          AND p.account_class='registered' AND p.account_status='active'
          AND r.release_id=public.current_verified_producer_release()
        ON CONFLICT DO NOTHING
    """, (operation, kind, syllabus, workspace, release, actor))


def freeze_accounts(db, snapshot, workspace, release, run_id, lower, day, end, covered):
    """One row per verified member, including members with no activity."""
    return db.execute("""
        WITH members AS (
            SELECT p.owner_key, u.email_confirmed_at
            FROM public.auth_profiles p
            LEFT JOIN public.workspace_release_accounts a
              ON a.owner_key=p.owner_key AND a.workspace_id=%(workspace)s
            JOIN smartcampus_private.api_accounts u ON u.id=p.owner_key
            LEFT JOIN smartcampus_private.launch_participants l ON l.owner_key=p.owner_key
            WHERE (a.verified_at<=%(end)s OR l.role='student')
              AND u.email_confirmed_at<=%(end)s AND u.deleted_at IS NULL
              AND p.account_class='registered' AND NOT p.is_admin
              AND (l.owner_key IS NULL OR l.role='student')
              AND l.run_id IS NOT DISTINCT FROM %(run)s::text
        ), totals AS (
            SELECT m.owner_key, m.email_confirmed_at,
              count(*) FILTER (WHERE kind='document_uploaded') AS uploaded,
              count(*) FILTER (WHERE kind='document_ready') AS ready,
              count(*) FILTER (WHERE kind='document_uploaded' AND syllabus) AS syllabus_uploaded,
              count(*) FILTER (WHERE kind='document_ready' AND syllabus) AS syllabus_ready,
              count(*) FILTER (WHERE kind='user_messages') AS inbound,
              count(*) FILTER (WHERE kind='assistant_messages') AS outbound,
              max(occurred_at) FILTER (
                WHERE kind IN ('document_ready','grounded_chat','deadline_saved')
              ) AS last_active
            FROM members m LEFT JOIN smartcampus_private.activity_receipts r
              ON r.owner_key=m.owner_key AND r.release_id=%(release)s
              AND r.run_id IS NOT DISTINCT FROM %(run)s::text
              AND r.occurred_at>=%(lower)s AND r.occurred_at<%(end)s
            GROUP BY m.owner_key, m.email_confirmed_at
        ), frozen AS (
            INSERT INTO smartcampus_private.report_accounts
              (snapshot_id,account_id,document_uploaded,user_messages)
            SELECT %(sid)s,owner_key,CASE WHEN %(covered)s THEN uploaded END,
                   CASE WHEN %(covered)s THEN inbound END FROM totals
        )
        SELECT count(*) AS total_registered,
          count(*) FILTER (WHERE email_confirmed_at >= %(lower)s AND email_confirmed_at < %(end)s)
            AS new_registered,
          coalesce(sum(uploaded),0)::bigint AS document_uploaded,
          coalesce(sum(ready),0)::bigint AS document_ready,
          coalesce(sum(syllabus_uploaded),0)::bigint AS syllabus_uploaded,
          coalesce(sum(syllabus_ready),0)::bigint AS syllabus_ready,
          coalesce(sum(inbound),0)::bigint AS user_messages,
          coalesce(sum(outbound),0)::bigint AS assistant_messages,
          count(*) FILTER (WHERE inbound>0) AS chat_users,
          count(*) FILTER (WHERE last_active >= %(day)s) AS active_accounts,
          count(last_active) AS rolling_30_day_mau
        FROM totals
    """, dict(workspace=workspace, release=release, run=run_id, sid=snapshot,
              lower=lower, day=day, end=end, covered=covered)).fetchone()
