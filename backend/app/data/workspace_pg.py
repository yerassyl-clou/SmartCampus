"""Server-only PostgreSQL access for authenticated v2 workspace requests."""
import hashlib
import json
import os
from contextlib import contextmanager
from uuid import UUID

from fastapi import HTTPException


def profile(db, actor):
    row = db.execute("""
        SELECT p.consent_version, p.declined_version, policy.current_version,
               p.is_admin AND EXISTS (
                   SELECT FROM public.operator_acl acl
                   WHERE acl.owner_key=p.owner_key AND active AND revoked_at IS NULL
                   AND (expires_at IS NULL OR expires_at > statement_timestamp())
               ) AS admin
        FROM public.auth_profiles p
        JOIN auth.users u ON u.id=p.owner_key
        JOIN public.consent_policy policy ON policy.policy_key=1
        WHERE p.owner_key=%s AND p.account_status='active'
          AND u.email_confirmed_at <= statement_timestamp() AND u.deleted_at IS NULL
          AND (u.banned_until IS NULL OR u.banned_until <= statement_timestamp())
        FOR UPDATE OF p FOR SHARE OF policy
    """, (actor,)).fetchone()
    if not row:
        raise HTTPException(403, "workspace_denied")
    if not row["current_version"].strip():
        raise HTTPException(503, "notice_unavailable")
    return row


@contextmanager
def transaction(actor, consent=True):
    import psycopg
    from psycopg.rows import dict_row

    dsn = os.getenv("SMARTCAMPUS_DATABASE_URL", "").strip()
    if not dsn:
        raise HTTPException(503, "storage_unavailable")
    sub = str(UUID(str(actor)))
    try:
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as db:
            db.execute("SELECT set_config('request.jwt.claim.sub', %s, true), "
                       "set_config('request.jwt.claims', %s, true)",
                       (sub, json.dumps({"sub": sub, "role": "authenticated"})))
            # The profile lock serializes mutations and quota checks per owner.
            row = profile(db, sub)
            if consent and row["consent_version"] != row["current_version"]:
                raise HTTPException(403, "consent_required")
            yield db
    except psycopg.Error:
        raise HTTPException(503, "storage_unavailable") from None


def session_info(actor):
    with transaction(actor, consent=False) as db:
        row = profile(db, actor)
    current, accepted = row["current_version"], row["consent_version"]
    state = ("accepted" if accepted == current else
             "declined" if row["declined_version"] == current else
             "stale" if accepted else "missing")
    return dict(role="admin" if row["admin"] else "student", verified=True,
                allowed_mode="workspace", current_notice_version=current,
                notice_version=accepted, consent_state=state,
                prefs={"locale": "en", "theme": "light"})


def mutate(db, request, actor, key, payload, fn):
    """Run inside transaction(). Return a JSON receipt, preferably IDs only."""
    raw = json.dumps([request.method, request.url.path, payload], sort_keys=True)
    fingerprint = hashlib.sha256(raw.encode()).hexdigest()
    old = db.execute("""
        SELECT fingerprint,result FROM smartcampus_private.workspace_requests
        WHERE owner_key=%s AND operation_id=%s
    """, (actor, key)).fetchone()
    if old:
        if old["fingerprint"] != fingerprint:
            raise HTTPException(409, "idempotency_conflict")
        return old["result"]
    result = fn()
    db.execute("""
        INSERT INTO smartcampus_private.workspace_requests
            (owner_key,operation_id,fingerprint,result) VALUES (%s,%s,%s,%s::jsonb)
    """, (actor, key, fingerprint, json.dumps(result)))
    return result


COURSES = """
    SELECT c.id::text AS id,c.title AS name,c.created_at,
           (SELECT count(*) FROM public.documents d
            WHERE d.owner_key=c.owner_key AND d.course_id=c.id
            AND d.deleted_at IS NULL) AS document_count
    FROM public.courses c WHERE c.owner_key=%s AND c.deleted_at IS NULL
"""
DEADLINES = """
    SELECT d.id::text AS id,d.course_id::text AS course_id,d.title,
           to_char(d.due_on,'YYYY-MM-DD') AS date,d.status='completed' AS completed,
           CASE WHEN d.origin='extracted' THEN 'document' ELSE 'manual' END AS origin
    FROM public.deadlines d JOIN public.courses c ON c.owner_key=d.owner_key AND c.id=d.course_id
    WHERE d.owner_key=%s AND d.deleted_at IS NULL AND c.deleted_at IS NULL AND d.due_on IS NOT NULL
"""


def owned_course(db, actor, ident):
    row = db.execute(COURSES + " AND c.id=%s FOR UPDATE OF c", (actor, ident)).fetchone()
    if not row:
        raise HTTPException(404, "resource_missing")
    return row


def owned_deadline(db, actor, ident):
    from ..routes.v2.workspace import format_deadline
    row = db.execute(DEADLINES + " AND d.id=%s FOR UPDATE OF d", (actor, ident)).fetchone()
    if not row:
        raise HTTPException(404, "resource_missing")
    return format_deadline(row)


def delete_course(db, actor, ident, key):
    # Mirror the owner-scoped SQL lifecycle and enqueue object cleanup. The
    # single-owner Google RPC cannot authenticate a v2 multi-user session.
    owned_course(db, actor, ident)
    args = (actor, ident)
    db.execute("""UPDATE public.product_events SET activity_id=NULL, activity_course_id=NULL
                  WHERE owner_key=%s AND activity_course_id=%s""", args)
    db.execute("""UPDATE public.messages m SET deleted_at=now() FROM public.threads t
                  WHERE t.owner_key=%s AND t.course_id=%s AND m.owner_key=t.owner_key
                  AND m.thread_id=t.id AND m.deleted_at IS NULL""", args)
    db.execute("""UPDATE public.document_chunks ch SET deleted_at=now() FROM public.documents d
                  WHERE d.owner_key=%s AND d.course_id=%s AND ch.owner_key=d.owner_key
                  AND ch.document_id=d.id AND ch.deleted_at IS NULL""", args)
    for table in ("threads", "deadlines", "documents"):
        db.execute(f"UPDATE public.{table} SET deleted_at=now() "
                   "WHERE owner_key=%s AND course_id=%s AND deleted_at IS NULL", args)
    db.execute("UPDATE public.courses SET deleted_at=now() WHERE owner_key=%s AND id=%s", args)
    job = db.execute("""
        INSERT INTO public.cleanup_jobs(owner_key,operation_id,target_type,target_id)
        VALUES (%s,%s,'course',%s) RETURNING id
    """, (actor, key, ident)).fetchone()
    db.execute("""
        INSERT INTO public.cleanup_job_objects(job_id,bucket_id,object_key)
        SELECT %s,source_bucket,source_key FROM public.documents
        WHERE owner_key=%s AND course_id=%s AND source_key IS NOT NULL
        UNION SELECT %s,bucket_id,object_key FROM public.upload_intents
        WHERE owner_key=%s AND course_id=%s
    """, (job["id"], *args, job["id"], *args))
    return {"status": "deleted"}
