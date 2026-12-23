"""Protected workspace rehearsal: fixed simulated failures, no inference runtime."""
from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
import json
import math
import re
import time
from typing import Literal
from uuid import UUID

from ...data.assistant_pg import RecipientNotice, _status, _synthetic_allowed, _write_consent
from ...data.assistant_provisional import _consent
from ...data.assistant_publish_pg import _fresh_source
from ...data.workspace_pg import transaction
from ...routes.v2.assistant import AssistantFailure, AssistantQuestion, AssistantStatus, ProvisionalQuestion
from ...routes.v2.workspace import Payload
from .context import ContextError, assemble_context
from .preview_fixture_v2 import _FIXTURES

BRANCH = "integration/smartcampus-assistant-local-recovery"
TENANT = "tuzspnktaesibhpecrzo"
FLAG = "SMARTCAMPUS_ASSISTANT_LOCAL_RECOVERY_PREVIEW_GATE"
PROFILE = "SMARTCAMPUS_ASSISTANT_LOCAL_RECOVERY_PREVIEW_PROFILE"
QUESTION = "What is the final exam weight?"
_NOTICE_RECIPIENT = "cloudflare.glm47.flash.v2qa"
_NOTICE = RecipientNotice("cloudflare", "@cf/zai-org/glm-4.7-flash", "Cloudflare",
    "Protected SmartCampus synthetic fault rehearsal only. The registered Cloudflare route is not connected "
    "here. No external AI receives any question, syllabus, chat, or tasks. The app can display a source "
    "excerpt or save a local answer to this single synthetic QA thread.")
_TEXT = "1129a5d1d552291d65ad304658aa2544602ae0e270e6335c8b9cdba98cc35ec2"
_FAULTS = ("rate", "unavailable", "opaque")
_CODES = {"rate": "assistant_provider_minute_limit", "unavailable": "assistant_unavailable"}
_OWN_ENV = frozenset((FLAG, PROFILE, PROFILE + "_SHA256"))
# Vercel inherits these exact project entries. Only their names participate in
# this predicate. No credential or model value is read, copied, or passed on
# by the Preview-only lane. GROQ_MODEL is an inert legacy model setting here.
_INHERITED_NAMES = frozenset((
    "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "AXFORGE_API_KEY",
    "ZAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_MODEL",
))
_BLOCKED = re.compile(
    r"^(?:(?:SMARTCAMPUS_)?(?:OPENAI|AZURE_OPENAI|OPENROUTER|CLOUDFLARE|GROQ|GEMINI|GOOGLE_AI|"
    r"GOOGLE_GENERATIVE_AI|ZAI|Z_AI|ZHIPU|AXFORGE|AI_GATEWAY|ORDINARY_GROQ|ANTHROPIC|"
    r"DEEPSEEK|MISTRAL|COHERE|BEDROCK|TOGETHER)_|SMARTCAMPUS_(?:ASSISTANT_|PHASE2_)|"
    r".*_(?:API_KEY|API_TOKEN)$|SMARTCAMPUS_.*_(?:GATE|PROOF|CANARY|GO)$)", re.ASCII)
_JSON = {"actor", "course", "thread", "document", "operations", "issued_at", "expires_at",
         "team", "project", "repo", "sha"}


def is_recovery_preview(env):
    return env.get("VERCEL_ENV") == "preview" and env.get("VERCEL_GIT_COMMIT_REF") == BRANCH


def _shape(value, pattern):
    return type(value) is str and re.fullmatch(pattern, value, re.ASCII) is not None


def _uuid(value):
    try:
        parsed = UUID(value)
        return parsed.int != 0 and str(parsed) == value
    except (TypeError, ValueError, AttributeError):
        return False


@dataclass(frozen=True, slots=True)
class _Pin:
    actor: str = field(repr=False)
    course: str = field(repr=False)
    thread: str = field(repr=False)
    document: str = field(repr=False)
    operations: tuple = field(repr=False)
    team: str
    project: str
    deployment: str
    hostname: str
    profile_sha256: str


def _pin(env, now):
    if (not isinstance(env, Mapping) or not is_recovery_preview(env)
            or env.get("VERCEL") != "1" or env.get("VERCEL_TARGET_ENV") != "preview"
            or env.get(FLAG) != "protected-no-transport-v1"
            or env.get("SMARTCAMPUS_RELEASE_MODE") != "workspace"
            or env.get("SMARTCAMPUS_WORKSPACE_SERVICE") != "1"
            or env.get("SMARTCAMPUS_WORKSPACE_AUTH") != "1"
            or env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF") != TENANT
            or env.get("SMARTCAMPUS_SUPABASE_URL") != f"https://{TENANT}.supabase.co"
            or env.get("SMARTCAMPUS_AI_MODE") != "extractive"
            or any(env.get(key) for key in ("SMARTCAMPUS_PRODUCTION_REF",
                   "SMARTCAMPUS_PRODUCTION_SUPABASE_REF", "SMARTCAMPUS_PRODUCTION_WORKSPACE"))
            or any(type(name) is not str or (
                name not in _INHERITED_NAMES and name not in _OWN_ENV and _BLOCKED.match(name)
            ) for name in env)
            or type(now) not in (int, float) or not math.isfinite(now)):
        return None
    raw, digest = env.get(PROFILE), env.get(PROFILE + "_SHA256")
    if (type(raw) is not str or not raw.isascii() or not 0 < len(raw) <= 2500
            or not _shape(digest, r"[0-9a-f]{64}")
            or not compare_digest(sha256(raw.encode("ascii")).hexdigest(), digest)):
        return None
    try:
        row = json.loads(raw)
        if (type(row) is not dict or row.keys() != _JSON
                or raw != json.dumps(row, sort_keys=True, separators=(",", ":"))
                or not all(_uuid(row[k]) for k in ("actor", "course", "thread", "document"))
                or type(row["operations"]) is not dict or set(row["operations"]) != set(_FAULTS)
                or not all(_uuid(value) for value in row["operations"].values())
                or len(set(row["operations"].values())) != len(_FAULTS)
                or type(row["issued_at"]) is not int or type(row["expires_at"]) is not int
                or not 0 < row["issued_at"] <= now < row["expires_at"] <= row["issued_at"] + 1800):
            return None
        for name, envname, pattern in (
            ("project", "VERCEL_PROJECT_ID", r"prj_[A-Za-z0-9]{8,64}"),
            ("repo", "VERCEL_GIT_REPO_ID", r"[1-9][0-9]{0,29}"),
            ("sha", "VERCEL_GIT_COMMIT_SHA", r"[a-f0-9]{40}"),
        ):
            if not _shape(row[name], pattern) or env.get(envname) != row[name]:
                return None
        # Vercel allocates these after profile preparation. Capture the
        # immutable system values at cold boot, never accept identity fields
        # from the client/profile. Every request also requires Vercel's signed
        # deployment ID, team, project, issuer/audience and the exact host.
        deployment, host = env.get("VERCEL_DEPLOYMENT_ID"), env.get("VERCEL_URL")
        if (not _shape(deployment, r"dpl_[A-Za-z0-9]{8,64}")
                or not _shape(host, r"smartcampus-backend-[a-z0-9]{9}-yerassyl-clous-projects\.vercel\.app")
                or not _shape(row["team"], r"team_[A-Za-z0-9]{8,64}")
                or env.get("VERCEL_GIT_PROVIDER") != "github"
                or env.get("VERCEL_GIT_REPO_OWNER") != "yerassyl-clou"
                or env.get("VERCEL_GIT_REPO_SLUG") != "SmartCampus"):
            return None
        return _Pin(row["actor"], row["course"], row["thread"], row["document"],
                    tuple((row["operations"][kind], kind) for kind in _FAULTS),
                    row["team"], row["project"], deployment, host, digest)
    except (TypeError, ValueError, RecursionError):
        return None


def _known_source(source):
    try:
        fixture = _FIXTURES[_TEXT]
        if (source.coverage != "manifest_verified" or len(source.spans) != fixture.chunk_count
                or sha256(source.full_text.encode("utf-8")).hexdigest() != fixture.text_sha256):
            return False
        expect = assemble_context(source.document_id,
            ({"chunk_id": s.chunk_id, "chunk_index": s.chunk_index, "locator": s.locator, "excerpt": s.excerpt}
             for s in source.spans), source_sha256=fixture.original_sha256,
            expected_text_sha256=fixture.text_sha256, expected_chunk_count=fixture.chunk_count)
        return (expect.fingerprint == source.fingerprint and expect.full_text == source.full_text
                and expect.spans == source.spans)
    except (AttributeError, ContextError, KeyError, ValueError, TypeError):
        return False


class _RecoveryDrill(Payload):
    course_id: UUID
    thread_id: UUID
    document_id: UUID
    question: Literal["What is the final exam weight?"] = QUESTION
    operations: dict[Literal["rate", "unavailable", "opaque"], UUID]


class _DrillStatus(AssistantStatus):
    qa_no_transport: Literal[True] = True
    qa_recovery: _RecoveryDrill | None = None


class PreviewLocalRecovery:
    """No provider class, credentials, transport, attempt, or issue capability."""
    def __init__(self, env, pin, clock):
        self._env, self._pin, self._clock = env, pin, clock

    def allows(self, request, actor):
        if (actor != self._pin.actor or request.scope.get("query_string")
                or request.headers.getlist("host") != [self._pin.hostname]
                or _pin(self._env, self._clock()) != self._pin):
            return False
        from .production_bootstrap import _PINS, _TOKENS, _public_keys
        from .vercel_identity import VerifiedPreviewIdentity, verify_vercel_preview_identity
        try:
            tokens = _TOKENS.get()
            expected = VerifiedPreviewIdentity(self._pin.team, self._pin.project, self._pin.deployment)
            return (len(tokens) == 1 and verify_vercel_preview_identity(
                tokens[0], expected=expected, public_keys=_public_keys(_PINS)[0]) is expected)
        except Exception:
            return False

    def key_scope(self, thread, key, payload=None):
        kind = dict(self._pin.operations).get(str(key))
        if (str(thread) != self._pin.thread or kind is None or (payload is not None and (
                type(payload) not in (AssistantQuestion, ProvisionalQuestion)
                or str(payload.document_id) != self._pin.document or payload.question != QUESTION
                or payload.locale != "en" or payload.include_recent_context is not False))):
            raise AssistantFailure("assistant_disabled")
        return kind

    def notices(self):
        return {_NOTICE_RECIPIENT: _NOTICE}

    def db_guard(self, db, source=None, *, require_vote=True):
        pin = self._pin
        # Check the scope before reading the source and lock the QA syllabus row.
        row = db.execute("""
            SELECT 1 FROM public.threads t
            JOIN public.courses c ON (c.owner_key,c.id)=(t.owner_key,t.course_id)
            JOIN public.documents d ON (d.owner_key,d.course_id)=(c.owner_key,c.id)
            WHERE t.owner_key=%s AND c.id=%s AND t.id=%s AND d.id=%s
              AND t.deleted_at IS NULL AND c.deleted_at IS NULL AND d.deleted_at IS NULL
              AND d.is_syllabus AND d.ingestion_status='ready' AND d.source_sha256=%s
            FOR SHARE OF c,t,d
            """, (pin.actor, pin.course, pin.thread, pin.document, _FIXTURES[_TEXT].original_sha256)).fetchone()
        if not row or not _synthetic_allowed(db, UUID(pin.document)):
            raise AssistantFailure("assistant_disabled")
        # The live notice needs this existing synthetic policy, but no
        # Preview sender may reserve the Cloudflare lane without a daily cap.
        if not db.execute("""
            SELECT 1 FROM smartcampus_private.assistant_provider_policy p
            WHERE p.provider='cloudflare' AND p.quota_scope='preview-cloudflare'
              AND p.recipient_id=%s AND p.model=%s AND p.operator=%s
              AND p.synthetic_only AND p.approved AND p.units_day IS NULL
              AND p.verified_free AND p.privacy_verified AND p.account_verified
              AND p.valid_until>statement_timestamp()
              AND NOT EXISTS (SELECT 1 FROM smartcampus_private.assistant_provider_policy other
                  WHERE other.provider<>p.provider AND other.approved AND other.valid_until>statement_timestamp())
            """, (_NOTICE_RECIPIENT, _NOTICE.model, _NOTICE.operator)).fetchone():
            raise AssistantFailure("assistant_disabled")
        if source is None:
            source = _fresh_source(db, pin.actor, pin.thread, pin.document)
        if str(source.document_id) != pin.document or not _known_source(source):
            raise AssistantFailure("assistant_disabled")
        from ...data.assistant_pg import _notice
        manifest = self.notices()
        notice = _notice(db, pin.actor, manifest)
        if notice.rollout != "allowlist" or notice.recipient_ids != (_NOTICE_RECIPIENT,):
            raise AssistantFailure("assistant_disabled")
        if require_vote:
            row = _consent(db, pin.actor, notice.version, manifest)
            if not row or row["include_recent_context"] is not False or row["include_tasks"] is not False:
                raise AssistantFailure("assistant_consent_required")
        if _pin(self._env, self._clock()) != pin:
            raise AssistantFailure("assistant_disabled")

    def verify_read(self, actor):
        if actor != self._pin.actor:
            raise AssistantFailure("assistant_disabled")
        with transaction(actor) as db:
            db.execute("SET LOCAL statement_timeout = '2s'")
            self.db_guard(db)

    def status(self, *, actor):
        if actor != self._pin.actor:
            raise AssistantFailure("assistant_disabled")
        with transaction(actor) as db:
            db.execute("SET LOCAL statement_timeout = '2s'")
            self.db_guard(db, require_vote=False)
            status = _status(db, actor, self.notices(), dispatch_ready=True)
            plan = None
            if (status.available and status.consent.accepted and not status.consent.include_recent_context
                    and not status.consent.include_tasks):
                vote = _consent(db, actor, status.notice_version, self.notices())
                if vote and vote["include_recent_context"] is False and vote["include_tasks"] is False:
                    pin = self._pin
                    # Never offer an already-recorded key. The transient opaque
                    # test intentionally leaves no server receipt; the UI consumes
                    # that choice for this browser page without changing storage.
                    spent = {row["key"] for row in db.execute("""
                        SELECT operation_id::text AS key FROM smartcampus_private.workspace_requests
                        WHERE owner_key=%s AND operation_id=ANY(%s::uuid[])
                        """, (actor, [UUID(key) for key, _ in pin.operations])).fetchall()}
                    plan = _RecoveryDrill(course_id=pin.course, thread_id=pin.thread, document_id=pin.document,
                                          operations={kind: key for key, kind in pin.operations if key not in spent})
            if _pin(self._env, self._clock()) != self._pin:
                raise AssistantFailure("assistant_disabled")
            return _DrillStatus(**(status.model_dump() | {"follow_up_references": False}), qa_recovery=plan)

    def consent(self, *, actor, key, payload):
        if (actor != self._pin.actor or str(key) in dict(self._pin.operations)
                or payload.include_recent_context or payload.include_tasks):
            raise AssistantFailure("assistant_disabled")
        with transaction(actor, consent=payload.accepted) as db:
            db.execute("SET LOCAL statement_timeout = '2s'")
            if payload.accepted:
                self.db_guard(db, require_vote=False)
            result = _write_consent(db, actor=actor, key=key, payload=payload,
                                    approved_notices=self.notices(), dispatch_ready=payload.accepted)
            if payload.accepted and _pin(self._env, self._clock()) != self._pin:
                raise AssistantFailure("assistant_disabled")
            return result.model_copy(update={"follow_up_references": False})

    def simulate(self, actor, thread, key, payload):
        kind = self.key_scope(thread, key, payload)
        if kind == "opaque":
            self.verify_read(actor)
            return None  # intentionally no classified failure/receipt, nor any send
        from ...data.assistant_local_fallback import close_before_dispatch
        code = _CODES[kind]
        close_before_dispatch(actor, thread, key, payload, code, qa_guard=self.db_guard)
        return code


def preview_local_recovery(env, *, clock=time.time):
    current = _pin(env, clock())
    return PreviewLocalRecovery(env, current, clock) if current else None
