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
          (release_id,owner_key,operation_id,kind,syllabus)
        SELECT r.release_id,p.owner_key,%s,%s,%s
        FROM public.auth_profiles p JOIN public.workspace_release_accounts a ON a.owner_key=p.owner_key
        JOIN public.workspace_release_registry r ON a.workspace_id=r.workspace_id
        WHERE r.workspace_id=%s AND r.release_id=%s AND p.owner_key=%s AND NOT p.is_admin
          AND p.account_class='registered' AND p.account_status='active'
          AND r.release_id=public.current_verified_producer_release()
        ON CONFLICT DO NOTHING
    """, (operation, kind, syllabus, workspace, release, actor))
