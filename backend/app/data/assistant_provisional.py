"""A temporary first-party excerpt. This path has no durable writer or provider."""
from .assistant_local_fallback import _canonical, _full_natural_result, _local_answer, _local_key
from .assistant_pg import _notice
from .assistant_publish_pg import _fresh_source
from .workspace_pg import transaction
from ..routes.v2.assistant import AssistantFailure, AssistantQuestion
from ..routes.v2.pg_chat import search_slot, thread

_PENDING = {"assistant": True, "pending": True}


def approved_notice_manifest(service, actor):
    """Get only the signed/current recipient manifest from the existing issuer.

    The issuer resolves local pins and first-party proof rows. It does not
    request credentials, send, reserve, or mark a provider attempt here.
    """
    from ..services.assistant.production_binding import _ProductionService
    from ..services.assistant.release_resolver import ProductionApprovalResolver
    from ..services.assistant.service import SynchronousAssistant

    if isinstance(service, ProductionApprovalResolver):
        service = service._issue(actor)
    if not isinstance(service, SynchronousAssistant) or service._enabled is not True:
        raise AssistantFailure("assistant_consent_required")
    if isinstance(service, _ProductionService) and (not service._live_host() or not service._live_proofs()):
        raise AssistantFailure("assistant_consent_required")
    return dict(service._approved_notices)


def _consent(db, actor, notice, approved_notices):
    current = _notice(db, actor, approved_notices)
    if current.rollout == "off" or current.version != notice or not current.recipient_ids:
        return None
    active = db.execute("""
        SELECT c.accepted_at, c.include_recent_context, c.include_tasks, c.recipients
        FROM smartcampus_private.assistant_consents c
        WHERE c.owner_key=%s AND c.notice_version=%s AND c.revoked_at IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM smartcampus_private.assistant_consents newer
              WHERE newer.owner_key=c.owner_key AND newer.accepted_at>c.accepted_at
          )
        FOR SHARE OF c
        """, (actor, notice)).fetchone()
    return active if active and tuple(active["recipients"]) == current.recipient_ids else None


def _pending_source(db, actor, thread_id, key, payload, fingerprint, notice, epoch):
    # Read the original slot even if the external request never reached this
    # app; a conflicting receipt, terminal refusal or active external result
    # must not become an unclassified local excerpt.
    row = db.execute("""
        SELECT r.fingerprint, r.result, o.id AS operation, o.state, o.error_class,
               o.thread_id::text AS thread_id, o.document_id::text AS document_id,
               o.source_fingerprint, o.request_fingerprint, o.notice_version, o.consent_epoch,
               o.message_id, EXISTS (
                   SELECT 1 FROM smartcampus_private.assistant_attempts a
                   WHERE a.operation_id=o.id AND a.status='blocked'
               ) AS blocked
        FROM smartcampus_private.workspace_requests r
        LEFT JOIN smartcampus_private.assistant_operations o
          ON o.owner_key=r.owner_key AND o.operation_key=r.operation_id
        WHERE r.owner_key=%s AND r.operation_id=%s
        """, (actor, key)).fetchone()
    existing_local = db.execute("""
        SELECT 1 FROM smartcampus_private.workspace_requests
        WHERE owner_key=%s AND operation_id=%s
        """, (actor, _local_key(actor, key))).fetchone()
    if existing_local is not None:
        raise AssistantFailure("assistant_operation_closed")
    if row is None:
        # The origin FK requires a receipt. Retain an explicit guard rather
        # than treating malformed/inconsistent DB state as a fresh request.
        if db.execute("""
            SELECT 1 FROM smartcampus_private.assistant_operations
            WHERE owner_key=%s AND operation_key=%s
            """, (actor, key)).fetchone():
            raise AssistantFailure("assistant_operation_closed")
        return None
    if (row["operation"] is None or row["result"] != _PENDING
            or row["state"] not in ("pending", "sending") or row["error_class"] is not None
            or row["message_id"] is not None or row["blocked"]
            or row["thread_id"] != str(thread_id) or row["document_id"] != str(payload.document_id)
            or row["fingerprint"] != fingerprint or row["request_fingerprint"] != fingerprint
            or row["notice_version"] != notice or row["consent_epoch"] != epoch):
        raise AssistantFailure("assistant_operation_closed")
    return row["source_fingerprint"]


def provisional_excerpt(actor, thread_id, key, request, *, approved_notices, qa_guard=None):
    original = AssistantQuestion(question=request.question, locale=request.locale, document_id=str(request.document_id),
                                 include_recent_context=request.include_recent_context)
    payload, fingerprint = _canonical(thread_id, original)
    with transaction(actor, consent=True) as db:
        db.execute("SET LOCAL statement_timeout = '2s'")
        active = thread(db, actor, thread_id)
        consent = _consent(db, actor, request.notice_version, approved_notices)
        if not consent or payload.include_recent_context and consent["include_recent_context"] is not True:
            raise AssistantFailure("assistant_consent_required")
        epoch = consent["accepted_at"]
        original_hash = _pending_source(db, actor, thread_id, key, payload, fingerprint, request.notice_version, epoch)
        if not search_slot(db, thread_id, local=True):
            raise AssistantFailure("assistant_busy")
        source = _fresh_source(db, actor, thread_id, payload.document_id)
        if (source.coverage != "manifest_verified" or
                original_hash is not None and original_hash != source.fingerprint):
            raise AssistantFailure("text_incomplete")
        if qa_guard:
            qa_guard(db, source)
        try:
            natural=_full_natural_result(payload,source,active["course_title"])
            result,_=natural if natural is not None else _local_answer(payload,source,active["course_title"])
        except AssistantFailure as exc:
            if exc.code != "assistant_local_no_evidence":
                raise
            cites = []
        else:
            # A provisional reply contains literal excerpts only: discard
            # the local answer's prose and keep at most two bounded citations.
            cites = [c for c in result["citations"] if len(c["quote"].encode("utf-8")) <= 600][:2]
        # Recheck just before returning, rather than serving a provisional
        # excerpt over a canonical receipt that became committed mid-search.
        live_consent = _consent(db, actor, request.notice_version, approved_notices)
        if not live_consent or live_consent["accepted_at"] != epoch:
            raise AssistantFailure("assistant_consent_required")
        bound_hash = _pending_source(db, actor, thread_id, key, payload, fingerprint, request.notice_version, epoch)
        if bound_hash is not None and bound_hash != source.fingerprint:
            raise AssistantFailure("text_incomplete")
        if qa_guard:
            qa_guard(db, source)
        return {"status": "provisional_excerpt" if cites else "no_matching_excerpt", "citations": cites}
