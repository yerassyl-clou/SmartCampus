"""Separate phase2 operator canary. Never changes the normal Assistant service."""
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import ConfigDict, BaseModel
from typing import Literal
from starlette.responses import JSONResponse

from ...auth_v2 import require_actor
from ...services.assistant.phase2_axforge_preview import PATH, PreviewStore, canary, preview_readiness, target_from_env


class _CanaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    confirmation: Literal["synthetic-only"]


def install_phase2_axforge(api,env,*,keys,platform_ok,store=None):
    """Only the host composer may install. Empty scoped public pins => no route."""
    if target_from_env(env) is None or not keys or not callable(platform_ok):
        return False
    if getattr(api.state,"phase2_axforge_installed",False):
        return False
    router=APIRouter()
    backend=store if store is not None else PreviewStore()

    def envelope(request,data,http_status=200):
        request_id=getattr(request.state,"request_id",None) or str(uuid4())
        if http_status==200:
            body={"request_id":request_id,"data":data}
        else:
            code="phase2_axforge_"+data["status"]
            body={"request_id":request_id,"error":{"code":code,"message_key":"errors."+code}}
        return JSONResponse(body,status_code=http_status,headers={"Cache-Control":"no-store"})

    @router.get(PATH,include_in_schema=False)
    async def phase2_axforge_review(request: Request, actor: str = Depends(require_actor)):
        if request.url.query:
            return envelope(request,{"status":"invalid_request"},422)
        ok=await preview_readiness(env,actor,request=request,keys=keys,platform_ok=platform_ok,store=backend)
        return envelope(request,{"status":"reviewed" if ok else "disabled"},200 if ok else 404)

    @router.post(PATH,include_in_schema=False)
    async def phase2_axforge(request: Request, body: _CanaryRequest, actor: str = Depends(require_actor)):
        if request.url.query:
            return envelope(request,{"status":"invalid_request"},422)
        value=request.headers.getlist("idempotency-key")
        try:
            op=UUID(value[0])
            if len(value)!=1 or not op.int or str(op)!=value[0]:
                raise ValueError
        except (ValueError,IndexError,AttributeError):
            return envelope(request,{"status":"invalid_request"},422)
        result=await canary(env,actor,op,request=request,keys=keys,platform_ok=platform_ok,store=backend)
        status=result["status"]
        http_status=404 if status=="disabled" else 409 if status in ("already_marked","capacity_unverified") else 200
        return envelope(request,result,http_status)

    api.include_router(router)
    api.state.phase2_axforge_installed=True
    return True



def bind_phase2_axforge(api,env):
    """Shared host composition hook; no real Ax review key is included here."""
    if target_from_env(env) is None:
        return False
    try:
        from ...services.assistant.production_bootstrap import _PINS, _TOKENS, _public_keys
        from ...services.assistant.vercel_identity import VerifiedPreviewIdentity, verify_vercel_preview_identity
        from ...services.assistant.phase2_axforge_authority import load_public_review_pins
        platform_pins, release_pins = _public_keys(_PINS)
        # The separate Ax map is never returned to production or Groq and
        # cannot grant either release purpose. The shared map is read only
        # for platform verification and to reject reused public material.
        keys = load_public_review_pins(other_release_pins=release_pins)
        if not keys or not platform_pins:
            return False
    except (ImportError,ValueError,TypeError,OSError,AttributeError,KeyError):
        return False

    def platform_ok(_request,permit):
        tokens=_TOKENS.get()
        if len(tokens)!=1:
            return False
        expected=VerifiedPreviewIdentity(permit.vercel_team_id,permit.vercel_project_id,permit.vercel_deployment_id)
        return verify_vercel_preview_identity(tokens[0],expected=expected,public_keys=platform_pins) is expected

    return install_phase2_axforge(api,env,keys=keys,platform_ok=platform_ok)
