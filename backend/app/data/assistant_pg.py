"""Transaction-only groundwork for full-syllabus consent and preparation.

No adapter, HTTP, ledger claim, or message write is imported or called here.
The deployed router remains explicitly disabled until a verified service binds
quota, leases, fresh boundaries, successful receipt, and provider delivery.
"""
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from hashlib import sha256
import json
from uuid import UUID

from .assistant_follow_up_pg import FollowUpReferences, find_references
from .assistant_release_pg import ReleaseSequencePin
from .workspace_pg import profile, transaction
from ..routes.v2.assistant import (
    ALMATY, AssistantFailure, AssistantStatus, ConsentState, Recipient,
)
from ..services.assistant.context import ContextError, FullSyllabusContext, MAX_CHUNKS, assemble_context

ORDER = ("openrouter", "gemini", "cloudflare", "groq")
ACCOUNT_DATA_VERSION = "whole-text-question-v2 optional-canonical-syllabus-line-references"


@dataclass(frozen=True)
class RecipientNotice:
    """Approved prose for a verified recipient ID, not API or storage metadata."""
    provider: str
    model: str
    operator: str
    summary: str


@dataclass(frozen=True)
class NoticeSnapshot:
    version: str
    recipients: tuple[Recipient, ...]
    recipient_ids: tuple[str, ...]
    rollout: str


@dataclass(frozen=True)
class PreparedRequest:
    notice_version: str
    recipient_ids: tuple[str, ...]
    include_recent_context: bool
    include_tasks: bool
    request_fingerprint: str = field(repr=False)
    source: FullSyllabusContext = field(repr=False)
    consent_epoch: datetime | None = field(default=None, repr=False)
    synthetic_approved: bool = False
    follow_up_refs: FollowUpReferences | None = field(default=None, repr=False)
    rollout: str | None = None
    declared_syllabus: bool = False
    production_scope: bool = False
    release_pin: ReleaseSequencePin | None = field(default=None, repr=False)


def matches_prepared_source(live: FullSyllabusContext, prepared: PreparedRequest) -> bool:
    """Never downgrade the stored proof held when the provider route was authorized."""
    prior = prepared.source
    must_keep_manifest = prepared.synthetic_approved or prior.coverage == "manifest_verified"
    return (live.fingerprint == prior.fingerprint and live.full_text == prior.full_text
            and (not must_keep_manifest or live.coverage == "manifest_verified"))


@dataclass(frozen=True)
class ExistingOperation:
    state: str
    message_id: UUID | None = field(repr=False)


def _hash(values):
    # Preserve existing workspace_requests normalization, including key ordering.
    return sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _notice(db, actor, approved_notices):
    cfg = db.execute("""
        SELECT rollout,notice_version FROM smartcampus_private.assistant_config
        WHERE config_key=1
    """).fetchone()
    if not cfg:
        raise AssistantFailure("assistant_unavailable")
    rollout = cfg["rollout"]
    if rollout == "allowlist" and not db.execute("""
            SELECT 1 FROM smartcampus_private.assistant_allowlist
            WHERE owner_key=%s AND expires_at>statement_timestamp()
        """, (actor,)).fetchone():
        rollout = "off"
    # A synthetic recipient may be disclosed to an actor who owns an approved
    # QA fixture. Every actual send still requires the exact fixture document.
    show_synthetic = rollout == "allowlist" and _synthetic_allowed(db)
    policies = db.execute("""
        SELECT provider,model,operator,recipient_id
        FROM smartcampus_private.assistant_provider_policy
        WHERE approved AND verified_free AND privacy_verified AND account_verified
          AND (NOT synthetic_only OR %s) AND valid_until>statement_timestamp()
    """, (show_synthetic,)).fetchall()
    ranked = sorted(policies, key=lambda p: ORDER.index(p["provider"]))
    ids, recipients, binding = [], [], []
    for p in ranked:
        expected = approved_notices.get(p["recipient_id"])
        if not expected or (expected.provider, expected.model, expected.operator) != (
            p["provider"], p["model"], p["operator"]
        ):
            continue  # Do not invent conditions or display a mismatched endpoint.
        recipient = Recipient(provider=expected.provider, model=expected.model,
                              operator=expected.operator, privacy_summary=expected.summary)
        ids.append(p["recipient_id"])
        recipients.append(recipient)
        binding.append([p["recipient_id"], recipient.model_dump(mode="json")])
    version = cfg["notice_version"][:23] + "-" + _hash([
        cfg["notice_version"], ACCOUNT_DATA_VERSION, binding,
    ])[:24]
    return NoticeSnapshot(version, tuple(recipients), tuple(ids), rollout)


def _consent_state(db, actor, notice):
    active = db.execute("""
        SELECT recipients,include_recent_context,include_tasks
        FROM smartcampus_private.assistant_consents
        WHERE owner_key=%s AND notice_version=%s AND revoked_at IS NULL
        """, (actor, notice.version)).fetchone()
    if not active or tuple(active["recipients"]) != notice.recipient_ids:
        stale = db.execute("""
            SELECT notice_version FROM smartcampus_private.assistant_consents
            WHERE owner_key=%s AND revoked_at IS NULL ORDER BY accepted_at DESC LIMIT 1
            """, (actor,)).fetchone()
        return ConsentState(has_unrevoked=stale is not None,
                            notice_version=stale["notice_version"] if stale else None)
    return ConsentState(accepted=True, has_unrevoked=True, notice_version=notice.version,
                        include_recent_context=active["include_recent_context"],
                        include_tasks=active["include_tasks"])


def _status(db, actor, approved_notices, *, dispatch_ready):
    notice = _notice(db, actor, approved_notices)
    now = db.execute("SELECT statement_timestamp() AS ts").fetchone()["ts"]
    tomorrow = now.astimezone(ALMATY).date() + timedelta(days=1)
    primary_ok = _primary_consent(db, actor)
    used = None
    if primary_ok:
        used = db.execute("""
            SELECT count(*) AS n FROM smartcampus_private.assistant_operations
            WHERE owner_key=%s AND day_almaty=(%s::timestamptz AT TIME ZONE 'Asia/Almaty')::date
              AND first_sent_at IS NOT NULL
            """, (actor, now)).fetchone()["n"]
    available = dispatch_ready and primary_ok and notice.rollout != "off" and bool(notice.recipients)
    return AssistantStatus(
        available=available, follow_up_references=available,
        notice_version=notice.version,
        recipients=list(notice.recipients),
        consent=_consent_state(db, actor, notice),
        used=used, daily_limit=15, server_time=now.astimezone(timezone.utc),
        resets_at=datetime.combine(tomorrow, time.min, ALMATY),
    )


def _primary_consent(db, actor):
    main = profile(db, actor)
    return main["current_version"] == main["consent_version"]


def _receipt(db, actor, key, fingerprint):
    row = db.execute("""
        SELECT fingerprint,result FROM smartcampus_private.workspace_requests
        WHERE owner_key=%s AND operation_id=%s
    """, (actor, key)).fetchone()
    if row and row["fingerprint"] != fingerprint:
        raise AssistantFailure("idempotency_conflict")
    return row


def _current_consent_epoch(db, actor, notice_version):
    current = db.execute("""
        SELECT accepted_at FROM smartcampus_private.assistant_consents
        WHERE owner_key=%s AND notice_version=%s AND revoked_at IS NULL
    """, (actor, notice_version)).fetchone()
    return current["accepted_at"] if current else None


def _synthetic_allowed(db, document_id=None):
    # Check last deploy's schema first. Missing helpers mean no synthetic right.
    signature = ("smartcampus_private.assistant_has_synthetic_fixture()" if document_id is None
                 else "smartcampus_private.assistant_synthetic_fixture_allowed(uuid)")
    installed = db.execute("SELECT to_regprocedure(%s) IS NOT NULL AS installed", (signature,)).fetchone()
    if not installed or installed["installed"] is not True:
        return False
    if document_id is None:
        row = db.execute("SELECT smartcampus_private.assistant_has_synthetic_fixture() AS allowed").fetchone()
    else:
        row = db.execute("SELECT smartcampus_private.assistant_synthetic_fixture_allowed(%s) AS allowed",
                         (document_id,)).fetchone()
    return bool(row and row["allowed"] is True)


def _assemble_locked_source(db, actor, document_id, records, source_sha256):
    # Call only while the Ready document is already locked by its scoped
    # owner/course query. Historical documents never acquire a retroactive proof.
    feature = db.execute("""
        SELECT to_regclass('smartcampus_private.document_text_manifests') IS NOT NULL AS installed
        """).fetchone()
    manifest = None
    if feature and feature["installed"]:
        manifest = db.execute("""
            SELECT chunk_count,text_sha256 FROM smartcampus_private.document_text_manifests
            WHERE owner_key=%s AND document_id=%s
            """, (actor, document_id)).fetchone()
    values = {"expected_chunk_count":manifest["chunk_count"],
              "expected_text_sha256":manifest["text_sha256"]} if manifest else {}
    return assemble_context(document_id, records, source_sha256=source_sha256, **values)


def _write_consent(db, *, actor, key, payload, approved_notices, dispatch_ready):
    incoming = payload.model_dump(mode="json")
    fingerprint = _hash(["POST", "/api/v2/assistant/consent", incoming])
    receipt = _receipt(db, actor, key, fingerprint)
    if not receipt:
        if payload.accepted:
            if not dispatch_ready:
                raise AssistantFailure("assistant_disabled")
            notice = _notice(db, actor, approved_notices)
            if notice.rollout == "off" or not notice.recipient_ids:
                raise AssistantFailure("assistant_disabled")
            if payload.notice_version != notice.version:
                raise AssistantFailure("assistant_notice_changed")
            if not _primary_consent(db, actor):
                raise AssistantFailure("consent_required")
            db.execute("""
                INSERT INTO smartcampus_private.assistant_consents
                  (owner_key,notice_version,recipients,include_recent_context,include_tasks)
                VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT (owner_key,notice_version) DO UPDATE
                SET recipients=excluded.recipients,include_recent_context=excluded.include_recent_context,
                    include_tasks=excluded.include_tasks,accepted_at=clock_timestamp(),revoked_at=NULL
                """, (actor, notice.version, list(notice.recipient_ids), payload.include_recent_context,
                        payload.include_tasks))
        else:
            # A stale UI can turn off AI for this actor. Never require the
            # latest notice, rollout, primary consent, or current provider.
            db.execute("""
                UPDATE smartcampus_private.assistant_consents
                SET revoked_at=greatest(clock_timestamp(),accepted_at)
                WHERE owner_key=%s AND revoked_at IS NULL
            """, (actor,))
        db.execute("""
            INSERT INTO smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
            VALUES (%s,%s,%s,'{"assistant_consent":true}'::jsonb)
        """, (actor, key, fingerprint))
    # A replay does not act again or lie about current consent.
    return _status(db, actor, approved_notices, dispatch_ready=dispatch_ready)


class PostgresAssistant:
    """Disabled backend seam: real status and revoke, never a dispatch or enable."""
    def __init__(self, approved_notices=None):
        self._approved_notices = dict(approved_notices or {})

    def status(self, *, actor):
        with transaction(actor, consent=False) as db:
            return _status(db, actor, self._approved_notices, dispatch_ready=False)

    def consent(self, *, actor, key, payload):
        with transaction(actor, consent=False) as db:
            return _write_consent(db, actor=actor, key=key, payload=payload,
                                  approved_notices=self._approved_notices, dispatch_ready=False)

    def ask(self, *, actor, key, thread_id, payload):
        raise AssistantFailure("assistant_disabled")


def prepare_request(*, actor, key, thread_id, payload, approved_notices, dispatch_ready=False):
    """Read a short claim-free snapshot. A future attempt must reauthorize it.
    Existing receipts carry only state and ID; never return stale assistant text.
    """
    if not dispatch_ready:
        raise AssistantFailure("assistant_disabled")
    with transaction(actor, consent=True, repeatable=True) as db:
        notice = _notice(db, actor, approved_notices)
        if notice.rollout == "off" or not notice.recipient_ids:
            raise AssistantFailure("assistant_disabled")
        row = db.execute("""
            SELECT d.ingestion_status,d.source_sha256,d.is_syllabus
            FROM public.threads t
            JOIN public.courses c ON (c.owner_key,c.id)=(t.owner_key,t.course_id)
            JOIN public.documents d ON (d.owner_key,d.course_id)=(c.owner_key,c.id)
            WHERE t.owner_key=%s AND t.id=%s AND d.id=%s
              AND t.deleted_at IS NULL AND c.deleted_at IS NULL AND d.deleted_at IS NULL
            FOR SHARE OF c,t,d
            """, (actor, thread_id, payload.document_id)).fetchone()
        if not row:
            raise AssistantFailure("resource_missing")
        consent = _consent_state(db, actor, notice)
        if not consent.accepted or payload.include_recent_context and not consent.include_recent_context:
            raise AssistantFailure("assistant_consent_required")
        fingerprint = _hash(["POST", "/api/v2/threads/" + str(thread_id) + "/assistant/messages",
                             payload.model_dump(mode="json")])
        if _receipt(db, actor, key, fingerprint):
            op = db.execute("""
                SELECT state,message_id FROM smartcampus_private.assistant_operations
                WHERE owner_key=%s AND operation_key=%s AND thread_id=%s AND document_id=%s
                  AND request_fingerprint=%s
            """, (actor, key, thread_id, payload.document_id, fingerprint)).fetchone()
            if not op:
                raise AssistantFailure("operation_conflict")
            return ExistingOperation(op["state"], op["message_id"])
        if row["ingestion_status"] != "ready":
            raise AssistantFailure("text_incomplete" if row["ingestion_status"] == "failed" else "processing")
        records = db.execute("""
            SELECT id AS chunk_id,document_id,chunk_index,locator,excerpt
            FROM public.document_chunks WHERE owner_key=%s AND document_id=%s
              AND deleted_at IS NULL ORDER BY chunk_index LIMIT %s FOR SHARE
            """, (actor, payload.document_id, MAX_CHUNKS + 1)).fetchall()
        try:
            source = _assemble_locked_source(db, actor, payload.document_id, records, row["source_sha256"])
        except ContextError as exc:
            raise AssistantFailure(exc.code) from None
        epoch = _current_consent_epoch(db, actor, notice.version)
        if epoch is None:
            raise AssistantFailure("assistant_consent_required")
        synthetic = notice.rollout == "allowlist" and _synthetic_allowed(db, payload.document_id)
        refs = (find_references(db, actor, thread_id, source, notice.version, epoch)
                if payload.include_recent_context else None)
        return PreparedRequest(notice.version, notice.recipient_ids, payload.include_recent_context,
                               consent.include_tasks, fingerprint, source, epoch, synthetic, refs,
                               notice.rollout, row.get("is_syllabus") is True)
