"""Versioned Auto turn API. Authentication and sender authority are unchanged."""
import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import Field, StrictBool, field_validator, model_validator
from starlette.responses import JSONResponse

from ...auth_v2 import require_actor
from ...data.assistant_auto_pin import AutoSourcePin, bind_auto_source
from ...data.auto_chat_turns_pg import close_child, open_turn, read_turns
from .assistant import AssistantFailure, AssistantQuestion, Locale, get_assistant_service
from .workspace import Key, Payload, response

router = APIRouter()
OptionalKey = Annotated[UUID | None, Header(alias="Idempotency-Key")]


class AutoQuestion(Payload):
    question: Annotated[str, Field(strict=True, min_length=1, max_length=600)]
    locale: Locale
    document_id: UUID | None = None
    local_only: StrictBool = False
    include_recent_context: StrictBool = False

    @field_validator("question", mode="before")
    @classmethod
    def clean_question(cls, value):
        return AssistantQuestion.clean_question(value)

    @field_validator("document_id", mode="before")
    @classmethod
    def clean_document_id(cls, value):
        return None if value is None else AssistantQuestion.require_uuid(value)

    @model_validator(mode="after")
    def scope(self):
        if self.local_only and self.include_recent_context:
            raise ValueError("local mode has no external continuity context")
        return self


def _enabled():
    # An application rollout flag, NOT an approval or provider gate.
    return os.getenv("SMARTCAMPUS_AUTO_TURNS") == "1"


def _receipt_response(request, data):
    # 202 only for a positively read committed active parent; no speculative
    # acknowledgement for a failed/ambiguous database commit.
    status = 202 if data.get("state") == "generating" else 200
    return JSONResponse(response(request, data), status_code=status,
                        headers={"Cache-Control": "private, no-store"})


@router.get("/threads/{ident}/turns")
def turns(request: Request, ident: UUID, key: OptionalKey = None, actor=Depends(require_actor)):
    data = read_turns(actor, ident, key=key)
    if key is None:
        data = {**data, "enabled": _enabled()}
    return _receipt_response(request, data)


@router.get("/threads/{ident}/turns/{turn_id}")
def turn_status(request: Request, ident: UUID, turn_id: UUID, actor=Depends(require_actor)):
    return _receipt_response(request, read_turns(actor, ident, turn=turn_id))


@router.post("/threads/{ident}/turns")
def post_turn(request: Request, ident: UUID, body: AutoQuestion, key: Key, actor=Depends(require_actor)):
    if not _enabled():
        raise HTTPException(404, "auto_turns_disabled")
    data, new_child = open_turn(actor, ident, key, body)
    if new_child is None:
        return _receipt_response(request, data)
    child_key, payload, source_fp, child_fp, broad_cf_only, *evidence = new_child
    compact_rows, = evidence or [()]
    turn = UUID(data["turn_id"])
    pin = AutoSourcePin(UUID(str(actor)), turn, ident, child_key, payload.document_id, source_fp, child_fp,
                        broad_cf_only=broad_cf_only, compact_rows=compact_rows)

    # This is after the positively acknowledged parent transaction.
    # A local completion, duplicate or rejected source never resolves a sender.
    # Held same-client Gemini lane: only a definite premark skip may continue
    # to the existing canonical CF path. The runtime flag is absent by default;
    # actual adult-client/provider/source/region admission is independent.
    public_routing=(os.getenv("SMARTCAMPUS_AUTO_PUBLIC_ROUTING")=="reviewed-public-fallback-v1"
                    and os.getenv("VERCEL")=="1" and os.getenv("VERCEL_ENV")=="production"
                    and os.getenv("VERCEL_TARGET_ENV")=="production")
    # Broad *raw* questions remain CF-only: optional public lanes can select
    # only an exact finite intent and their own reviewed public source.
    finite_public=False
    if public_routing:
        from ...services.assistant.gemini_main_auto import intent_for
        finite_public=(payload.include_recent_context is False and intent_for(payload.locale,payload.question,public_aliases=True) is not None)
    if (not broad_cf_only or finite_public) and os.getenv("SMARTCAMPUS_GEMINI_MAIN_AUTO") == "reviewed-public-excerpts-v1":
        from ...services.assistant.gemini_main_auto import Decision, try_main_gemini

        selected = try_main_gemini(actor=actor, pin=pin, payload=payload, request=request, parent_key=key, body=body)
        if selected is not Decision.CF_ALLOWED:
            return _receipt_response(request, read_turns(actor, ident, turn=turn))
    error = None
    try:
        with bind_auto_source(pin):
            if broad_cf_only:
                # Never resolve any optional sender for a broad raw question.
                from ...services.assistant.auto_broad_cf import ask_auto_cf_only
                ask_auto_cf_only(request,actor=actor,key=child_key,thread_id=ident,payload=payload)
            elif public_routing:
                from ...services.assistant.auto_broad_cf import ask_auto_primary_cf
                ask_auto_primary_cf(request,actor=actor,key=child_key,thread_id=ident,payload=payload)
            else:
                service = get_assistant_service(request, actor)
                from ...services.assistant.preview_local_recovery import PreviewLocalRecovery

                if type(service) is PreviewLocalRecovery:
                    raise AssistantFailure("assistant_disabled")
                service.ask(actor=actor, key=child_key, thread_id=ident, payload=payload)
        # The response itself is NOT a commit receipt. The native publisher
        # writes the parent/paired IDs atomically with its existing accounting.
    except AssistantFailure as exc:
        error = exc.code
    except HTTPException as exc:
        if exc.status_code in (401, 403):
            raise
    except Exception:
        # Unknown application/commit error: do not log the raw exception,
        # invent a terminal status or open a second sender.
        pass
    if error is None:
        return _receipt_response(request, read_turns(actor, ident, turn=turn))
    if public_routing and finite_public:
        from ...services.assistant.auto_public_axforge import Decision, SKIP_CODES, try_main_axforge
        if error in SKIP_CODES:
            selected=try_main_axforge(actor=actor,pin=pin,payload=payload,body=body,parent_key=key,error=error)
            if selected is not Decision.LOCAL_ALLOWED:
                # Native bridge claimed or may have claimed: original CF
                # child is retired and can no longer publish local history.
                return _receipt_response(request,read_turns(actor,ident,turn=turn))
    # Reuse the existing first-party recovery writer only after a durable
    # pre-send/fully-accounted terminal proof. No retry or unknown publication.
    from ...data.assistant_local_fallback import recover_auto_after_failure

    try:
        if recover_auto_after_failure(request, actor, ident, payload, pin, body, error) is not None:
            return _receipt_response(request, read_turns(actor, ident, turn=turn))
    except AssistantFailure:
        pass  # Missing/unsafe local evidence or unproved terminal: typed receipt below.
    except HTTPException as exc:
        if exc.status_code in (401, 403):
            raise
        return _receipt_response(request, read_turns(actor, ident, turn=turn))
    except Exception:
        # Ambiguous storage acknowledgement: status only.
        return _receipt_response(request, read_turns(actor, ident, turn=turn))
    return _receipt_response(request, close_child(actor, ident, turn, error))
