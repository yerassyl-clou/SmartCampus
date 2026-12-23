"""Explicit public-course assistant lane. Registration is opt-in by a trusted composer.

Existing Cloudflare/ordinary Groq consent, status, history and routing are
not overridden or replaced. API inputs never contain source text or questions.
"""
from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.responses import JSONResponse

from ...auth_v2 import require_actor
from ...services.assistant.axforge_public_delivery import PublicOutcome
from ...services.assistant.axforge_public_policy import BOUNDED, ONE_SHOT, MODEL, NOTICE, OPERATOR
from ...services.assistant.axforge_public_notice import DIGEST, DISCLOSURE
from .assistant import AssistantMessage

_PATH="/threads/{thread_id}/assistant/public-material"
_NOTICE={"version":NOTICE,"provider":"axforge","model":MODEL,"operator":OPERATOR,
         "sha256":DIGEST,"disclosure":dict(DISCLOSURE)}
_SAFE_ERRORS=frozenset(("disabled","unavailable_before_mark","send_pending","already_marked",
    "assistant_daily_limit","assistant_rate_limit","personal_window_refresh","capacity_unverified",
    "route_unverified","discarded","uncertain","invalid"))


class _Consent(BaseModel):
    model_config=ConfigDict(extra="forbid",frozen=True)
    notice: Literal["axforge-public-eea-overnight-ram-v1"]
    accepted: StrictBool
    notice_sha: Annotated[str, Field(strict=True, min_length=64, max_length=64, pattern=r"^[a-f0-9]+$")]


class _Question(BaseModel):
    model_config=ConfigDict(extra="forbid",frozen=True)
    intent: Literal["summary","objective","assessment","submission","deliverable"]
    language: Literal["ru","en","kk"]


class ActivatedPublicService(Protocol):
    async def scope_status(self,actor: str,thread_id: UUID) -> tuple[bool,bool,bool,str] | None: ...
    async def save_consent(self,actor: str,thread_id: UUID,key: UUID,accepted: bool) -> bool: ...
    async def public_message(self,actor: str,thread_id: UUID,key: UUID,intent: str,language: str) -> PublicOutcome: ...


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
    if (env.get("SMARTCAMPUS_ASSISTANT_AXFORGE_PUBLIC_GATE")!="signed-public-edition-v1"
        or env.get("VERCEL")!="1" or env.get("VERCEL_ENV")!=env.get("VERCEL_TARGET_ENV")
        or env.get("VERCEL_ENV")!="production"
        or env.get("SMARTCAMPUS_ASSISTANT_PERSONAL_METER_GATE")!="personal-canonical-v1"
        or service is None or not all(callable(getattr(service,n,None)) for n in ("scope_status","save_consent","public_message"))
        or getattr(api.state,"public_axforge_installed",False)):
        return False

    router=APIRouter()

    def reply(request,data,code=200):
        request_id=getattr(request.state,"request_id",None) or str(uuid4())
        return JSONResponse({"request_id":request_id,**({"data":data} if code==200 else {"error":{"code":data}})},status_code=code,
                            headers={"Cache-Control":"no-store"})

    @router.get(_PATH,include_in_schema=False)
    async def offer(thread_id: UUID,request: Request,actor: str=Depends(require_actor)):
        if thread_id.int==0 or request.url.query:
            return reply(request,"invalid_request",422)
        try:
            state=await service.scope_status(actor,thread_id)
            if (type(state) is tuple and len(state)==4 and all(type(v) is bool for v in state[:3])
                and state[3] in (ONE_SHOT,BOUNDED,"closed")
                and (state[0] or state[2]) and (not state[0] or state[3]!="closed")):
                ready,accepted,withdrawable,mode=state
                return reply(request,{"available":ready,"accepted":accepted,"withdrawable":withdrawable,
                                      "capacity_mode":mode,"notice":_NOTICE})
        except Exception:
            pass
        return reply(request,"disabled",404)

    @router.post(_PATH+"/consent",include_in_schema=False)
    async def consent(thread_id: UUID,body: _Consent,request: Request,actor: str=Depends(require_actor)):
        key=_idempotency(request)
        if thread_id.int==0 or request.url.query or key is None or body.notice_sha!=DIGEST:
            return reply(request,"invalid_request",422)
        try:
            if await service.save_consent(actor,thread_id,key,body.accepted) is True:
                return reply(request,{"accepted":body.accepted})
        except Exception:
            pass
        return reply(request,"disabled",404)

    @router.post(_PATH,include_in_schema=False)
    async def message(thread_id: UUID,body: _Question,request: Request,actor: str=Depends(require_actor)):
        key=_idempotency(request)
        if thread_id.int==0 or request.url.query or key is None:
            return reply(request,"invalid_request",422)
        try:
            out=await service.public_message(actor,thread_id,key,body.intent,body.language)
            if type(out) is not PublicOutcome:
                return reply(request,"send_pending",409)
            if (out.result in ("grounded","partial") and type(out.message) is AssistantMessage
                    and (out.message.provider,out.message.model,out.message.outcome)==("axforge",MODEL,out.result)):
                return reply(request,out.message.model_dump(mode="json"))
            problem=out.result if out.result in _SAFE_ERRORS else "send_pending"
            code=404 if problem=="disabled" else 429 if problem in ("assistant_daily_limit","assistant_rate_limit") else 409
            return reply(request,problem,code)
        except Exception:
            return reply(request,"send_pending",409)

    api.include_router(router)
    api.state.public_axforge_installed=True
    return True
