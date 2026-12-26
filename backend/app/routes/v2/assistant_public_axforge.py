"""Explicit public-course assistant lane. Registration is opt-in by a trusted composer.

Existing Cloudflare/ordinary Groq consent, status, history and routing are
not overridden or replaced. API inputs never contain source text or questions.
"""
from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator
from starlette.responses import JSONResponse

from ...auth_v2 import require_actor
from ...services.assistant.axforge_public_delivery import PublicOutcome
from ...services.assistant.axforge_public_local_excerpt import LocalPublicExcerpt, LocalPublicSaved, KNOWN_CANCELLED, KNOWN_INVALID
from ...services.assistant.axforge_public_policy import BOUNDED, ONE_SHOT, MODEL, NOTICE, OPERATOR
from ...services.assistant.axforge_public_notice import DIGEST, DISCLOSURE, LEGACY_VERSION, LEGACY_DIGEST
from .assistant import AssistantMessage, Citation

_PATH="/threads/{thread_id}/assistant/public-material"
_NOTICE={"version":NOTICE,"provider":"axforge","model":MODEL,"operator":OPERATOR,
         "sha256":DIGEST,"disclosure":dict(DISCLOSURE)}
_SAFE_ERRORS=frozenset(("disabled","unavailable_before_mark","send_pending","already_marked",
    "assistant_daily_limit","assistant_rate_limit","personal_window_refresh","capacity_unverified",
    "route_unverified","discarded","uncertain","invalid"))


def _document(value):
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError("document_id must be a canonical UUID")
    parsed = UUID(value)
    if not parsed.int or str(parsed) != value:
        raise ValueError("document_id must be a canonical UUID")
    return value


class _Consent(BaseModel):
    model_config=ConfigDict(extra="forbid",frozen=True)
    notice: Literal["axforge-public-eea-pair-overnight-ram-v2","axforge-public-eea-overnight-ram-v1"]
    accepted: StrictBool
    notice_sha: Annotated[str, Field(strict=True, min_length=64, max_length=64, pattern=r"^[a-f0-9]+$")]
    document_id: UUID | None = None
    expected_revision: Annotated[int, Field(strict=True, ge=0, le=9007199254740991)] | None = None

    _check_doc = field_validator("document_id", mode="before")(_document)

    @model_validator(mode="after")
    def selected_only_for_accept(self):
        if self.accepted and self.expected_revision is None:
            raise ValueError("Current observed consent revision required")
        if self.accepted != (self.document_id is not None):
            raise ValueError("Select the reviewed public document before accepting")
        return self


class _PrivacyWithdrawal(BaseModel):
    model_config=ConfigDict(extra="forbid",frozen=True)
    expected_revision: Annotated[int,Field(strict=True,ge=0,le=9007199254740991)]


class _Question(BaseModel):
    model_config=ConfigDict(extra="forbid",frozen=True)
    intent: Literal["summary","objective","assessment","submission","deliverable"]
    language: Literal["ru","en","kk"]
    document_id: UUID
    _check_doc = field_validator("document_id", mode="before")(_document)


class ActivatedPublicService(Protocol):
    async def scope_status(self,actor: str,thread_id: UUID) -> tuple[bool,bool,bool,str,UUID | None,int] | None: ...
    async def save_consent(self,actor: str,thread_id: UUID,key: UUID,accepted: bool,document_id: UUID | None,expected_revision: int | None) -> bool | Literal["operation_conflict"]: ...
    async def privacy_status(self,actor: str,thread_id: UUID) -> tuple[bool,int] | None: ...
    async def privacy_withdraw(self,actor: str,thread_id: UUID,key: UUID,expected_revision: int) -> bool | Literal["operation_conflict"]: ...
    async def public_message(self,actor: str,thread_id: UUID,key: UUID,intent: str,language: str,document_id: UUID) -> PublicOutcome | LocalPublicExcerpt: ...


def _idempotency(request):
    values=request.headers.getlist("idempotency-key")
    try:
        key=UUID(values[0])
        return key if len(values)==1 and key.int and str(key)==values[0] else None
    except (IndexError,TypeError,ValueError):
        return None


def install_public_axforge_router(api,env,service: ActivatedPublicService | None):
    """Caller supplies a reviewed exact-native binder after production identity.

    This function never interprets the runtime feature switch as authorization.
    All handler operations are separately gated by the supplied native service.
    """
    # Mount a minimal privacy-only router under the exact production reference.
    # The service independently verifies the current platform-signed host,
    # actor, static revoke and ownership before every privacy request.
    if (env.get("VERCEL")!="1" or env.get("VERCEL_ENV")!="production"
        or env.get("VERCEL_TARGET_ENV")!="production"
        or env.get("SMARTCAMPUS_PRODUCTION_SUPABASE_REF")!="xfixvobhhzdvxajjwjlj"
        or service is None or not all(callable(getattr(service,n,None)) for n in ("privacy_status","privacy_withdraw","scope_status","save_consent","public_message"))
        or getattr(api.state,"public_axforge_installed",False)):
        return False

    def wire_enabled():
        return (env.get("SMARTCAMPUS_ASSISTANT_AXFORGE_PUBLIC_GATE")=="signed-public-edition-v1"
                and env.get("SMARTCAMPUS_ASSISTANT_PERSONAL_METER_GATE")=="personal-canonical-v1"
                and (env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")!="reviewed-ordinary-v2-standing-cf"
                     or env.get("SMARTCAMPUS_ASSISTANT_AXFORGE_STANDING_GATE")=="reviewed-ax-public-standing-static-v2"))

    privacy=APIRouter()
    router=APIRouter()

    def reply(request,data,code=200):
        request_id=getattr(request.state,"request_id",None) or str(uuid4())
        return JSONResponse({"request_id":request_id,**({"data":data} if code==200 else {"error":{"code":data}})},status_code=code,
                            headers={"Cache-Control":"no-store"})

    @privacy.get(_PATH+"/privacy",include_in_schema=False)
    async def privacy_status(thread_id: UUID,request: Request,actor: str=Depends(require_actor)):
        if thread_id.int==0 or request.url.query:
            return reply(request,"invalid_request",422)
        try:
            status=await service.privacy_status(actor,thread_id)
            if (type(status) is tuple and len(status)==2 and type(status[0]) is bool
                and type(status[1]) is int and 0<=status[1]<=9007199254740991):
                return reply(request,{"withdrawable":status[0],"consent_revision":status[1]})
        except Exception:
            pass
        return reply(request,"disabled",404)

    @privacy.post(_PATH+"/privacy",include_in_schema=False)
    async def privacy_withdraw(thread_id: UUID,body: _PrivacyWithdrawal,request: Request,actor: str=Depends(require_actor)):
        key=_idempotency(request)
        if thread_id.int==0 or request.url.query or key is None:
            return reply(request,"invalid_request",422)
        try:
            outcome=await service.privacy_withdraw(actor,thread_id,key,body.expected_revision)
            if outcome is True:
                return reply(request,{"withdrawn":True})
            if outcome=="operation_conflict":
                return reply(request,"operation_conflict",409)
        except Exception:
            pass
        return reply(request,"disabled",404)

    @router.get(_PATH,include_in_schema=False)
    async def offer(thread_id: UUID,request: Request,actor: str=Depends(require_actor)):
        if not wire_enabled(): return reply(request,"disabled",404)
        if thread_id.int==0 or request.url.query:
            return reply(request,"invalid_request",422)
        try:
            state=await service.scope_status(actor,thread_id)
            if (type(state) is tuple and len(state)==6 and all(type(v) is bool for v in state[:3])
                and state[3] in (ONE_SHOT,BOUNDED,"closed")
                and (state[4] is None or (type(state[4]) is UUID and state[4].int))
                and (not (state[0] or state[1]) or state[4] is not None)
                and type(state[5]) is int and 0<=state[5]<=9007199254740991
                and (state[0] or state[2]) and (not state[0] or state[3]!="closed")):
                ready,accepted,withdrawable,mode,doc,revision=state
                return reply(request,{"available":ready,"accepted":accepted,"withdrawable":withdrawable,
                                      "capacity_mode":mode,"document_id":str(doc) if doc else None,"consent_revision":revision,"notice":_NOTICE})
        except Exception:
            pass
        return reply(request,"disabled",404)

    @router.post(_PATH+"/consent",include_in_schema=False)
    async def consent(thread_id: UUID,body: _Consent,request: Request,actor: str=Depends(require_actor)):
        if body.accepted and not wire_enabled(): return reply(request,"disabled",404)
        key=_idempotency(request)
        current=(body.notice,body.notice_sha)==(NOTICE,DIGEST)
        legacy_withdrawal=(not body.accepted and (body.notice,body.notice_sha)==(LEGACY_VERSION,LEGACY_DIGEST))
        if thread_id.int==0 or request.url.query or key is None or not (current or legacy_withdrawal):
            return reply(request,"invalid_request",422)
        try:
            outcome=await service.save_consent(actor,thread_id,key,body.accepted,body.document_id,body.expected_revision)
            if outcome is True:
                return reply(request,{"accepted":body.accepted})
            if outcome=="operation_conflict":
                return reply(request,"operation_conflict",409)
        except Exception:
            pass
        return reply(request,"disabled",404)

    @router.post(_PATH,include_in_schema=False)
    async def message(thread_id: UUID,body: _Question,request: Request,actor: str=Depends(require_actor)):
        if not wire_enabled(): return reply(request,"disabled",404)
        key=_idempotency(request)
        if thread_id.int==0 or request.url.query or key is None:
            return reply(request,"invalid_request",422)
        try:
            out=await service.public_message(actor,thread_id,key,body.intent,body.language,body.document_id)
            if type(out) is LocalPublicSaved:
                item=out.message
                try:
                    cites=tuple(Citation.model_validate(c) for c in item["citations"])
                    mid=UUID(item["id"])
                    if (out.reason==KNOWN_INVALID and type(out.receipt_key) is UUID and out.receipt_key.int
                            and out.receipt_key!=key and type(item) is dict
                            and set(item)=={"id","role","text","locale","kind","citations"}
                            and mid.int and str(mid)==item["id"] and item["role"]=="assistant"
                            and item["locale"]==body.language and item["kind"]=="grounded"
                            and type(item["text"]) is str and bool(item["text"].strip())
                            and 1<=len(cites)<=4 and len({c.chunk_id for c in cites})==len(cites)
                            and all(c.chunk_id.int and c.document_id==body.document_id and 12<=len(c.quote)<=350 for c in cites)):
                        return reply(request,{"kind":"local_public_saved","reason":out.reason,
                                              "receipt_key":str(out.receipt_key),"message":item})
                except (ValueError,TypeError,KeyError,AttributeError):
                    pass
                return reply(request,"send_pending",409)
            if type(out) is LocalPublicExcerpt:
                if (out.reason in (KNOWN_INVALID,KNOWN_CANCELLED) and type(out.citations) is tuple
                        and 1<=len(out.citations)<=4 and len({c.chunk_id for c in out.citations})==len(out.citations)
                        and all(type(c) is Citation and c.chunk_id.int and c.document_id==body.document_id and 12<=len(c.quote)<=350
                                for c in out.citations)):
                    return reply(request,{"kind":"local_public_excerpt","reason":out.reason,
                                          "citations":[c.model_dump(mode="json") for c in out.citations]})
                return reply(request,"send_pending",409)
            if type(out) is not PublicOutcome:
                return reply(request,"send_pending",409)
            if (out.result in ("grounded","partial") and type(out.message) is AssistantMessage
                    and (out.message.provider,out.message.model,out.message.outcome)==("axforge",MODEL,out.result)
                    and out.message.citations and all(c.document_id==body.document_id for c in out.message.citations)):
                return reply(request,out.message.model_dump(mode="json"))
            problem=out.result if out.result in _SAFE_ERRORS else "send_pending"
            code=404 if problem=="disabled" else 429 if problem in ("assistant_daily_limit","assistant_rate_limit") else 409
            return reply(request,problem,code)
        except Exception:
            return reply(request,"send_pending",409)

    api.include_router(privacy)
    if wire_enabled(): api.include_router(router)
    api.state.public_axforge_installed=True
    return True
