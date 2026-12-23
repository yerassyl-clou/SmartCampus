"""Server-only PostgreSQL access for authenticated v2 workspace requests."""
import hashlib
import json
import os
import re
from pathlib import Path
from contextlib import contextmanager
from uuid import UUID

from fastapi import HTTPException


# Supabase publishes the shared pooler trust anchor at
# https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt
# Package the public CA with the server. Never bootstrap trust from a live peer.
POOLER_CA = Path(__file__).resolve().with_name("supabase-root-2021.crt")


def hosted_tls(dsn):
    """Keep socket-only local fixtures independent of the hosted trust store."""
    if not os.getenv("VERCEL") and os.getenv("VERCEL_ENV") != "production":
        return {}
    from psycopg import ProgrammingError
    from psycopg.conninfo import conninfo_to_dict

    try:
        params = conninfo_to_dict(dsn)
    except ProgrammingError:
        raise HTTPException(503, "storage_unavailable") from None
    # Supavisor routes by login.<project-ref>. A trusted shared pooler
    # certificate alone cannot establish which tenant receives the request.
    preview = os.getenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "")
    live = os.getenv("SMARTCAMPUS_PRODUCTION_SUPABASE_REF", "")
    production = os.getenv("VERCEL_ENV") == "production"
    project = live if production else preview
    if (not re.fullmatch(r"[a-z0-9]{20}", preview)
            or (production and not re.fullmatch(r"[a-z0-9]{20}", live))
            or (not production and (live or os.getenv("VERCEL_ENV") != "preview"))
            or live == preview
            or os.getenv("SMARTCAMPUS_SUPABASE_URL") != f"https://{project}.supabase.co"
            or not re.fullmatch(r"[a-zA-Z0-9_-]+[.]" + project, params.get("user", ""))):
        raise HTTPException(503, "storage_unavailable")
    host = params.get("host", "")
    if (not re.fullmatch(r"[a-z0-9-]+\.pooler\.supabase\.com", host)
            or params.get("hostaddr") or params.get("service") or os.getenv("PGHOSTADDR")
            or os.getenv("PGSERVICE") or not POOLER_CA.is_file()):
        raise HTTPException(503, "storage_unavailable")
    # Keyword parameters override libpq URL defaults, including sslrootcert=system.
    return {"sslmode": "verify-full", "sslrootcert": str(POOLER_CA), "gssencmode": "disable"}


def failure_class(exc):
    """Only fixed diagnostic labels can enter runtime logs."""
    if exc.sqlstate:
        return "postgres"
    reason = str(exc).lower()
    if "certificate" in reason or "ssl" in reason or "tls" in reason:
        return "tls"
    if "timeout" in reason or "timed out" in reason:
        return "timeout"
    if "authentication" in reason or "tenant or user not found" in reason:
        return "authentication"
    return "connection"


def profile(db, actor):
    # api_profile reads auth.uid() inside its existing restricted definer.
    # Resolve the signed subject here without namespace access to managed Auth.
    row = db.execute("""
        SELECT * FROM smartcampus_private.api_profile()
        WHERE (nullif(current_setting('request.jwt.claims', true),'')::jsonb ->> 'sub')::uuid = %s
    """, (actor,)).fetchone()
    if not row:
        raise HTTPException(403, "workspace_denied")
    if not row["current_version"].strip():
        raise HTTPException(503, "notice_unavailable")
    return row


def require_metrics_scope(db):
    # A scope mismatch would drop the operation from all receipts.
    # This policy is visible only after the user has consented.
    from .activity import scope
    if not db.execute("""
        SELECT 1 FROM public.workspace_release_registry
        WHERE workspace_id=%s AND release_id=%s
          AND release_id=public.current_verified_producer_release()
    """, scope()).fetchone():
        raise HTTPException(503, "metrics_unavailable")


@contextmanager
def _verified_transaction(actor, consent=True, *, repeatable=False):
    import psycopg
    from psycopg.rows import dict_row

    dsn = os.getenv("SMARTCAMPUS_DATABASE_URL", "").strip()
    if not dsn:
        raise HTTPException(503, "storage_unavailable")
    from ..routes.session import verified_claims
    sub = str(UUID(str(actor)))
    claims = verified_claims.get()
    if not claims or claims.get("sub") != sub:
        raise HTTPException(401, "session_required")
    try:
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5, prepare_threshold=None,
                             **hosted_tls(dsn)) as db:
            if repeatable:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            db.execute("SET LOCAL ROLE smartcampus_workspace_api")
            db.execute("SET LOCAL search_path = pg_catalog, public")
            db.execute("SET LOCAL lock_timeout = '3s'")
            db.execute("SELECT set_config('request.jwt.claim.sub', %s, true), "
                       "set_config('request.jwt.claims', %s, true)",
                       (sub, json.dumps(claims)))
            # PostgREST already checked the invoker RPC as authenticated.
            # Repeat both checks under API RLS without resolving auth.uid()
            # directly. Managed Supabase owns the auth schema, not this role.
            verified = db.execute("""
                SELECT smartcampus_private.workspace_access_status() AS access
                FROM public.auth_profiles
                WHERE owner_key = %s AND owner_key =
                      nullif(current_setting('request.jwt.claim.sub', true),'')::uuid
            """, (sub,)).fetchone()
            if not verified or verified["access"] != "active":
                raise HTTPException(403, "workspace_denied")
            # The profile lock serializes mutations and quota checks per owner.
            row = profile(db, sub)
            if consent and row["consent_version"] != row["current_version"]:
                raise HTTPException(403, "consent_required")
            if consent and os.getenv("VERCEL"):
                require_metrics_scope(db)
            yield db, row
    except psycopg.Error as exc:
        # Keep SQL, constraint details, data and credentials out of API errors.
        import logging
        logging.getLogger(__name__).warning("workspace database error state=%s category=%s",
                                            exc.sqlstate, failure_class(exc))
        if exc.sqlstate == "42501":
            raise HTTPException(403, "access_denied") from None
        if exc.sqlstate == "P0002":
            raise HTTPException(404, "resource_missing") from None
        upload_codes = {
            "upload_daily_quota_reached": "upload_daily_limit",
            "processing_cpu_quota_reached": "processing_cpu_limit",
            "global_processing_quota_reached": "processing_daily_limit",
            "user_storage_quota_reached": "upload_storage_limit",
            "global_storage_quota_reached": "upload_capacity_limit",
        }
        if exc.sqlstate == "P0001" and exc.diag.message_primary in upload_codes:
            raise HTTPException(429, upload_codes[exc.diag.message_primary]) from None
        if exc.sqlstate == "P0001" and "quota" in (exc.diag.message_primary or ""):
            raise HTTPException(429, "quota_reached") from None
        if exc.sqlstate == "P0001" and exc.diag.message_primary in (
                "global_processing_in_progress", "user_processing_in_progress"):
            raise HTTPException(409, "processing_in_progress") from None
        if exc.sqlstate in ("23505", "55P03"):
            raise HTTPException(409, "operation_conflict") from None
        raise HTTPException(503, "storage_unavailable") from None


@contextmanager
def transaction(actor, consent=True, *, repeatable=False):
    # Keep the existing locked profile / role / RLS guard for every caller.
    with _verified_transaction(actor, consent, repeatable=repeatable) as (db, _):
        yield db


def cleanup_enabled():
    if os.getenv("SMARTCAMPUS_ACCOUNT_CLEANUP") != "1":
        return False
    vercel_env = os.getenv("VERCEL_ENV", "")
    if not os.getenv("VERCEL") and not vercel_env:
        return True  # Existing disposable Unix-socket integration tests.
    if vercel_env != "preview":
        return False
    preview_ref = os.getenv("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "")
    cleanup_ref = os.getenv("SMARTCAMPUS_ACCOUNT_CLEANUP_PREVIEW_REF", "")
    production_ref = os.getenv("SMARTCAMPUS_ACCOUNT_CLEANUP_DENIED_PRODUCTION_REF", "")
    return bool(
        re.fullmatch(r"[a-z0-9]{20}", preview_ref)
        and re.fullmatch(r"[a-z0-9]{20}", production_ref)
        and preview_ref == cleanup_ref
        and preview_ref != production_ref
        and os.getenv("SMARTCAMPUS_SUPABASE_URL") == f"https://{preview_ref}.supabase.co"
    )


def may_delete_account(db):
    if not cleanup_enabled():
        return False
    ready = db.execute("SELECT to_regprocedure('smartcampus_private.api_account_cleanup_allowed()') "
                       "IS NOT NULL AS installed").fetchone()["installed"]
    return ready and db.execute("SELECT smartcampus_private.api_account_cleanup_allowed() AS allowed").fetchone()["allowed"]


def session_info(actor):
    from .profile_names import owner_name
    # This is the same verified, locked profile selected by transaction setup.
    # It is not cached or shared outside this one transaction.
    with _verified_transaction(actor, consent=False) as (db, row):
        identity = owner_name(db, actor)
        deletion = may_delete_account(db)
    current, accepted = row["current_version"], row["consent_version"]
    state = ("accepted" if accepted == current else
             "declined" if row["declined_version"] == current else
             "stale" if accepted else "missing")
    return dict(**identity, role="admin" if row["admin"] else "student", verified=True,
                allowed_mode="workspace", current_notice_version=current, account_cleanup_available=deletion,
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
COURSE_PAGE = """
    WITH owner_courses AS MATERIALIZED (
        SELECT c.id, c.owner_key, c.title AS name, c.created_at
        FROM public.courses c
        WHERE c.owner_key=%s AND c.deleted_at IS NULL
    ), course_page AS MATERIALIZED (
        SELECT id, owner_key, name, created_at
        FROM owner_courses WHERE id>%s ORDER BY id LIMIT %s
    ), document_totals AS (
        SELECT d.course_id, count(*) AS document_count
        FROM public.documents d
        JOIN course_page p ON p.owner_key=d.owner_key AND p.id=d.course_id
        WHERE d.deleted_at IS NULL
        GROUP BY d.course_id
    ), owner_total AS (
        SELECT count(*) AS owned_count FROM owner_courses
    )
    SELECT p.id::text AS id, p.name, p.created_at,
           coalesce(d.document_count, 0) AS document_count, c.owned_count
    FROM owner_total c
    LEFT JOIN course_page p ON true
    LEFT JOIN document_totals d ON d.course_id=p.id
    ORDER BY p.id
"""


def course_page(db, actor, cursor, limit):
    rows = db.execute(COURSE_PAGE, (actor, cursor, limit + 1)).fetchall()
    # The left join retains the owner's total even when the visible page is
    # empty (including a cursor past the end). Do not emit the sentinel row.
    owned_count = rows[0]["owned_count"]
    items = [{k: row[k] for k in ("id", "name", "created_at", "document_count")}
             for row in rows if row["id"] is not None]
    return items, owned_count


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


def cleanup(request, actor, key, target, ident):
    from uuid import uuid4

    with transaction(actor) as db:
        def enqueue():
            target_id = ident
            if target == "upload":
                row = db.execute("""
                    SELECT i.document_id FROM public.upload_intents i
                    JOIN smartcampus_private.text_uploads t ON t.intent_id=i.id
                    WHERE i.owner_key=%s AND i.id=%s AND i.status IN ('reserved','uploading','expired')
                    FOR UPDATE OF i
                """, (actor, ident)).fetchone()
                if not row:
                    raise HTTPException(404, "resource_missing")
                target_id = row["document_id"]
            elif target == "course":
                owned_course(db, actor, ident)
            elif not db.execute("SELECT 1 FROM documents WHERE owner_key=%s AND id=%s "
                                "AND deleted_at IS NULL", (actor, ident)).fetchone():
                raise HTTPException(404, "resource_missing")
            job = db.execute("SELECT job_id FROM public.request_cleanup(%s,%s,%s)",
                             (kind, target_id, key)).fetchone()
            return {"job_id": str(job["job_id"]), "target_id": str(target_id)}

        kind = "document" if target == "upload" else target
        receipt = mutate(db, request, actor, key, {}, enqueue)
        job_id = receipt["job_id"]
        target_id = UUID(receipt.get("target_id", str(ident)))

        # The document tombstone trigger clears all in-flight parts.
        # Fail closed before committing if any object predates text-only
        # ingestion or if a staging part unexpectedly survived.
        if db.execute("""
            SELECT 1 FROM public.cleanup_job_objects o
            LEFT JOIN public.upload_intents i ON i.bucket_id=o.bucket_id AND i.object_key=o.object_key
              AND i.owner_key=%s
            LEFT JOIN smartcampus_private.text_uploads t ON t.intent_id=i.id
            WHERE o.job_id=%s AND (t.intent_id IS NULL OR EXISTS (
                SELECT FROM smartcampus_private.upload_parts p WHERE p.intent_id=t.intent_id))
        """, (actor, job_id)).fetchone():
            raise HTTPException(503, "cleanup_pending")

    # Commit the tombstone and discard staging together. A retry with the same key
    # resumes a failed cleanup without bringing private content back online.
    with transaction(actor) as db:
        lease = uuid4()
        job = db.execute("SELECT * FROM smartcampus_private.claim_cleanup(%s,%s,120)", (job_id, lease)).fetchone()
        if job["state"] != "completed":
            if str(job["owner_key"]) != actor or job["target_id"] != target_id or job["target_type"] != kind:
                raise HTTPException(409, "cleanup_mismatch")
            if not db.execute("SELECT smartcampus_private.verify_cleanup_storage(%s,%s) AS ok",
                              (job_id, lease)).fetchone()["ok"]:
                raise HTTPException(503, "cleanup_pending")
            db.execute("SELECT smartcampus_private.complete_cleanup(%s,%s)", (job_id, lease))
    return {"status": "deleted"}
