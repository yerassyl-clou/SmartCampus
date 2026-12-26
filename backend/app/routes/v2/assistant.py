"""Full-syllabus API transport. Implementation is fail-closed until the DB service is bound.

No provider, secrets, environment-controlled bypass, or production database is
used by this module. The service owns admission/retention and transaction rules.
"""
from contextvars import ContextVar
from datetime import datetime, time, timedelta, timezone
import os
import re
import unicodedata
from typing import Annotated, Literal, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, StrictBool, field_validator, model_validator
from starlette.responses import JSONResponse

from ...auth_v2 import require_actor
from .workspace import Key, Payload, response

router = APIRouter()
request_start_monotonic: ContextVar[float | None] = ContextVar("assistant_request_start_monotonic", default=None)
ALMATY = ZoneInfo("Asia/Almaty")
Locale = Literal["ru", "en", "kk"]
Provider = Literal["openrouter", "gemini", "cloudflare", "groq", "axforge"]
Notice = Annotated[str, Field(strict=True, min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")]
Identifier = Annotated[str, Field(strict=True, min_length=1, max_length=120)]
ERRORS = {
    "session_required": 401,
    "workspace_denied": 403,
    "consent_required": 403,  # existing workspace consent only
    "resource_missing": 404,
    "assistant_disabled": 409,
    "assistant_consent_required": 409,  # independent external AI agreement
    "assistant_notice_changed": 409,
    "assistant_follow_up_changed": 409,
    "processing": 409,
    "text_incomplete": 409,
    "idempotency_conflict": 409,
    "operation_conflict": 409,
    "send_pending": 409,
    "assistant_delivery_uncertain": 409,
    "assistant_operation_closed": 409,
    "assistant_local_no_evidence": 409,
    "context_too_large": 422,
    "assistant_rate_limit": 429,
    "assistant_daily_limit": 429,
    "assistant_personal_budget_limit": 429,
    "assistant_busy": 429,
    "assistant_provider_limit": 429,
    "assistant_provider_minute_limit": 429,
    "assistant_provider_daily_limit": 429,
    "assistant_unavailable": 503,
    "assistant_invalid_output": 503,
    "assistant_timeout": 504,
}


class ConsentWrite(Payload):
    notice_version: Notice
    accepted: StrictBool
    include_recent_context: StrictBool = False
    include_tasks: StrictBool = False

    @model_validator(mode="after")
    def reject_scopes_on_revocation(self):
        if not self.accepted and (self.include_recent_context or self.include_tasks):
            raise ValueError("revocation has no scopes")
        return self


class AssistantQuestion(Payload):
    question: Annotated[str, Field(strict=True, min_length=1, max_length=600)]
    locale: Locale
    document_id: UUID
    include_recent_context: StrictBool = False

    @field_validator("question", mode="before")
    @classmethod
    def clean_question(cls, value):
        if not isinstance(value, str):
            return value
        if any((unicodedata.category(ch) in {"Cc", "Cs"} and ch not in "\n\t")
               or ch in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069" for ch in value):
            raise ValueError("invalid question characters")
        return value.strip()

    @field_validator("document_id", mode="before")
    @classmethod
    def require_uuid(cls, value):
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value
        ):
            raise ValueError("document_id must be a UUID string")
        return value


class ProvisionalQuestion(AssistantQuestion):
    notice_version: Notice


class ConsentState(Payload):
    accepted: StrictBool = False
    has_unrevoked: StrictBool = False
    notice_version: Notice | None = None
    include_recent_context: StrictBool = False
    include_tasks: StrictBool = False


class Recipient(Payload):
    provider: Provider
    model: Identifier
    operator: Identifier
    privacy_summary: Annotated[str, Field(strict=True, min_length=1, max_length=1500)]


class AssistantBudgetV1(Payload):
    version: Literal[1] = 1
    provider: Literal["cloudflare"] = "cloudflare"
    resource: Literal["neurons"] = "neurons"
    state: Literal["available", "limited", "unavailable"]
    remaining_percent: Annotated[int, Field(strict=True, ge=0, le=100)] | None
    entitlement_units: Annotated[int, Field(strict=True, ge=0, le=7000)] | None
    accounted_units: Annotated[int, Field(strict=True, ge=0)] | None
    held_units: Annotated[int, Field(strict=True, ge=0)] | None
    shared_burst_available: StrictBool
    resets_at: datetime

    @model_validator(mode="after")
    def check_own_balance(self):
        values = (self.remaining_percent, self.entitlement_units, self.accounted_units, self.held_units)
        if self.resets_at.utcoffset() != timedelta(0) or self.resets_at.time() != time.min:
            raise ValueError("invalid UTC budget boundary")
        if self.state == "unavailable":
            if any(value is not None for value in values) or self.shared_burst_available:
                raise ValueError("unavailable budget has no balance")
        else:
            if any(value is None for value in values):
                raise ValueError("incomplete budget balance")
            remaining = max(0, self.entitlement_units - self.accounted_units - self.held_units)
            if (self.remaining_percent != min(100, 100 * remaining // max(1, self.entitlement_units))
                    or self.state == "limited" and self.shared_burst_available
                    or self.state == "available" and remaining == 0 and not self.shared_burst_available):
                raise ValueError("inconsistent budget balance")
        return self


class AssistantStatus(Payload):
    available: StrictBool = False
    follow_up_references: StrictBool = False
    notice_version: Notice | None = None
    consent: ConsentState = Field(default_factory=ConsentState)
    recipients: Annotated[list[Recipient], Field(max_length=4)] = Field(default_factory=list)
    used: Annotated[int, Field(strict=True, ge=0)] | None = None
    daily_limit: Annotated[int, Field(strict=True, ge=1)] = 15
    resets_at: datetime
    server_time: datetime
    budget: AssistantBudgetV1 | None = None

    def wire_status(self):
        # Preserve the previous exact envelope when the new meter is dormant,
        # absent, or not the app's sole verified live Cloudflare route.
        return self.model_dump(mode="json", exclude={"budget"} if self.budget is None else None)


class Citation(Payload):
    document_id: UUID
    chunk_id: UUID
    page_or_section: Annotated[str, Field(strict=True, min_length=1, max_length=300)]
    quote: Annotated[str, Field(strict=True, min_length=1, max_length=12000)]


class ProvisionalExcerpt(Payload):
    status: Literal["provisional_excerpt", "no_matching_excerpt"]
    citations: Annotated[list[Citation], Field(max_length=2)]

    @model_validator(mode="after")
    def check_result_shape(self):
        if bool(self.citations) != (self.status == "provisional_excerpt"):
            raise ValueError("inconsistent provisional result")
        return self


class AssistantMessage(Payload):
    id: UUID
    role: Literal["assistant"]
    text: Annotated[str, Field(strict=True, min_length=1, max_length=12000)]
    locale: Locale
    # Keep legacy messageRow consumer working: map partial/conflict→grounded
    # and missing/clarify/social→insufficient, while preserving outcome separately.
    kind: Literal["grounded", "insufficient"]
    citations: Annotated[list[Citation], Field(max_length=32)]
    outcome: Literal["grounded", "partial", "conflict", "missing", "clarify", "social"]
    provider: Provider
    model: Identifier

    @model_validator(mode="after")
    def check_result_shape(self):
        sourced = self.outcome in ("grounded", "partial", "conflict")
        if sourced != (self.kind == "grounded") or sourced != bool(self.citations):
            raise ValueError("inconsistent result shape")
        return self


class AssistantFailure(Exception):
    """Only this closed vocabulary is projected as a service-level problem."""
    def __init__(self, code: str, *, retry_after_seconds: int | None = None):
        self.code = code if code in ERRORS else "assistant_unavailable"
        self.retry_after_seconds = (
            retry_after_seconds if type(retry_after_seconds) is int and 0 < retry_after_seconds <= 86400
            and self.code in {"assistant_rate_limit", "assistant_daily_limit", "assistant_busy",
                              "assistant_provider_limit", "assistant_unavailable"}
            else None
        )
        super().__init__(self.code)


class AssistantService(Protocol):
    """Only the explicit server service may persist writes and dispatch.

    status: verify active workspace consent, invitation/mode and current notice.
    consent: authorize current actor; mutate atomically by key, with revocation
      still available while off. Never copy or update legacy consent.
    ask: authorize source/thread, validate consent scopes, use durable attempts
      and finalized receipt with same key; no network inside database transaction.
    """
    def status(self, *, actor: str) -> AssistantStatus: ...
    def consent(self, *, actor: str, key: UUID, payload: ConsentWrite) -> AssistantStatus: ...
    def ask(self, *, actor: str, key: UUID, thread_id: UUID, payload: AssistantQuestion) -> AssistantMessage: ...


class DisabledAssistant:
    """Idle installation. It cannot claim an unrecorded acceptance or revocation."""
    def status(self, *, actor: str) -> AssistantStatus:
        now = datetime.now(timezone.utc)
        tomorrow = now.astimezone(ALMATY).date() + timedelta(days=1)
        return AssistantStatus(server_time=now, resets_at=datetime.combine(tomorrow, time.min, ALMATY))

    def consent(self, *, actor: str, key: UUID, payload: ConsentWrite) -> AssistantStatus:
        if payload.accepted:
            raise AssistantFailure("assistant_disabled")
        raise AssistantFailure("assistant_unavailable")

    def ask(self, *, actor: str, key: UUID, thread_id: UUID, payload: AssistantQuestion) -> AssistantMessage:
        raise AssistantFailure("assistant_disabled")


def get_assistant_service(request: Request, actor=Depends(require_actor)) -> AssistantService:
    # The composition is a trusted in-process server object, never an HTTP,
    # database-supplied class name or environment-only enablement.
    bound = getattr(request.app.state, "bound_syllabus_assistant", None)
    if os.getenv("VERCEL_ENV") == "production":
        adapter = getattr(request.app.state, "production_syllabus_runtime", None)
        if bound is not None:
            return DisabledAssistant()
        if adapter is None:
            from ...services.assistant.production_bootstrap import resolve_production
            return resolve_production(os.environ, actor) or DisabledAssistant()
        from ...services.assistant.production_runtime import ProductionRuntimeAdapter
        if type(adapter) is not ProductionRuntimeAdapter:
            return DisabledAssistant()
        # Never assign the result globally or feed it any request headers.
        return adapter.resolve(os.environ) or DisabledAssistant()
    from ...services.assistant.preview_local_recovery import PreviewLocalRecovery, is_recovery_preview
    if is_recovery_preview(os.environ):
        return bound if type(bound) is PreviewLocalRecovery and bound.allows(request, actor) else DisabledAssistant()
    if bound is None:
        return DisabledAssistant()
    if (os.getenv("VERCEL_ENV") == "preview" and os.getenv("VERCEL_TARGET_ENV") == "preview"
            and "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE" in os.environ):
        from ...services.assistant.preview_binding_v2 import _DiagnosedFixtureAssistant
        if type(bound) is _DiagnosedFixtureAssistant:
            return bound
    from ...services.assistant.service import SynchronousAssistant
    if isinstance(bound, SynchronousAssistant):
        return bound
    from ...services.assistant.preview_binding import PreviewRevocationAssistant
    from ...services.assistant.production_binding import ProductionRevocationAssistant
    return bound if type(bound) in (PreviewRevocationAssistant, ProductionRevocationAssistant) else DisabledAssistant()


def assistant_problem(request: Request, failure: AssistantFailure):
    headers = {"Cache-Control": "no-store"}
    error = {"code": failure.code, "message_key": "errors." + failure.code}
    if failure.retry_after_seconds is not None:
        headers["Retry-After"] = str(failure.retry_after_seconds)
        error["retry_after_seconds"] = failure.retry_after_seconds
    return JSONResponse({"error": error, "request_id": request.state.request_id},
                        status_code=ERRORS[failure.code], headers=headers)


@router.get("/assistant/status")
def status(request: Request, actor=Depends(require_actor), service=Depends(get_assistant_service)):
    try:
        data = service.status(actor=actor)
    except AssistantFailure as exc:
        return assistant_problem(request, exc)
    return response(request, data.wire_status())


@router.post("/assistant/consent")
def write_consent(request: Request, payload: ConsentWrite, key: Key,
                  actor=Depends(require_actor), service=Depends(get_assistant_service)):
    try:
        data = service.consent(actor=actor, key=key, payload=payload)
    except AssistantFailure as exc:
        return assistant_problem(request, exc)
    return response(request, data.wire_status())


@router.post("/threads/{ident}/assistant/messages")
def ask(request: Request, ident: UUID, payload: AssistantQuestion, key: Key,
        actor=Depends(require_actor), service=Depends(get_assistant_service)):
    from ...services.assistant.preview_local_recovery import PreviewLocalRecovery

    if type(service) is PreviewLocalRecovery:
        try:
            code = service.simulate(actor, ident, key, payload)
        except AssistantFailure as exc:
            return assistant_problem(request, exc)
        if code is None:
            # Deliberate opaque fault for the fixed synthetic key; no origin is
            # claimed and no typed pre-send fallback code is generated.
            return JSONResponse({"detail": "protected Preview fault simulation"}, status_code=503,
                                headers={"Cache-Control": "private, no-store"})
        return assistant_problem(request, AssistantFailure(code))

    try:
        data = service.ask(actor=actor, key=key, thread_id=ident, payload=payload)
        if any(citation.document_id != payload.document_id for citation in data.citations):
            raise AssistantFailure("assistant_unavailable")
    except AssistantFailure as exc:
        from ...data.assistant_local_fallback import close_before_dispatch

        try:
            close_before_dispatch(actor, ident, key, payload, exc.code)
        except (AssistantFailure, HTTPException):
            # Do not mask the original outcome or imply a local receipt when
            # its ownership, source eligibility, or commit is not confirmed.
            pass
        return assistant_problem(request, exc)
    return response(request, data.model_dump(mode="json"))


def _preview_recovery_scope(request, actor, ident, key, payload=None, *, lane, service=None):
    from ...services.assistant.preview_local_recovery import PreviewLocalRecovery, is_recovery_preview

    if not is_recovery_preview(os.environ):
        return None
    if service is None:
        service = get_assistant_service(request, actor)
    if type(service) is not PreviewLocalRecovery:
        raise AssistantFailure("assistant_disabled")
    kind = service.key_scope(ident, key, payload)
    if (lane == "local" and kind == "opaque") or (lane == "excerpt" and kind != "opaque"):
        raise AssistantFailure("assistant_operation_closed")
    return service


@router.get("/threads/{ident}/assistant/local-answer")
def local_answer_status(request: Request, ident: UUID, key: Key, actor=Depends(require_actor)):
    from ...data.assistant_local_fallback import recovery_status

    try:
        qa = _preview_recovery_scope(request, actor, ident, key, lane="status")
        opts = {"qa_guard": qa.db_guard} if qa else {}
        return response(request, recovery_status(actor, ident, key, **opts))
    except AssistantFailure as exc:
        return assistant_problem(request, exc)


@router.post("/threads/{ident}/assistant/local-answer")
def recover_local_answer(request: Request, ident: UUID, payload: AssistantQuestion, key: Key,
                         actor=Depends(require_actor)):
    """No model, external consent update, provider retry or provider result."""
    from ...data.assistant_local_fallback import local_after_terminal

    try:
        qa = _preview_recovery_scope(request, actor, ident, key, payload, lane="local")
        opts = {"qa_guard": qa.db_guard} if qa else {}
        data = local_after_terminal(request, actor, ident, key, payload, **opts)
    except AssistantFailure as exc:
        return assistant_problem(request, exc)
    return response(request, data)

@router.post("/threads/{ident}/assistant/local-excerpt")
def view_provisional_excerpt(request: Request, ident: UUID, payload: ProvisionalQuestion, key: Key,
                             actor=Depends(require_actor), service=Depends(get_assistant_service)):
    """Read only. Never publishes a chat message or starts a provider request."""
    from ...data.assistant_provisional import approved_notice_manifest, provisional_excerpt

    try:
        qa = _preview_recovery_scope(request, actor, ident, key, payload, lane="excerpt", service=service)
        approved = qa.notices() if qa else approved_notice_manifest(service, actor)
        opts = {"qa_guard": qa.db_guard} if qa else {}
        result = ProvisionalExcerpt.model_validate(
            provisional_excerpt(actor, ident, key, payload, approved_notices=approved, **opts)
        )
    except AssistantFailure as exc:
        return assistant_problem(request, exc)
    return JSONResponse(response(request, result.model_dump(mode="json")),
                        headers={"Cache-Control": "private, no-store"})
