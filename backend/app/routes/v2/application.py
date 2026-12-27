import os
import re
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from .documents import router as document_router
from .chat import router as chat_router, demo_router
from .workspace import router, response, pg_router

def _bind_hosted_preview_assistant(env):
    if env.get("VERCEL_ENV") != "preview":
        return None
    from ...services.assistant.preview_local_recovery import is_recovery_preview, preview_local_recovery
    if is_recovery_preview(env):
        # Exclusive even when absent or invalid. Never fall through to a sender.
        return preview_local_recovery(env)
    if "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE" in env:
        from ...services.assistant.preview_binding import preview_revocation_assistant
        from ...services.assistant.preview_binding_v2 import preview_assistant_v2
        return preview_assistant_v2(env) or preview_revocation_assistant(env)
    if (env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_GATE")
            or env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE")):
        from ...services.assistant.preview_binding import preview_assistant, preview_revocation_assistant
        return preview_assistant(env) or preview_revocation_assistant(env)
    return None


service = os.getenv("SMARTCAMPUS_WORKSPACE_SERVICE") == "1"
api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
api.include_router(demo_router)
if service:
    from .assistant import router as assistant_router
    from .auto_turns import router as auto_turns_router
    from .pg_chat import router as pg_chat_router
    from .files import router as files_router
    from .reports import router as reports_router
    api.include_router(reports_router)
    api.include_router(files_router)
    api.include_router(pg_router)
    api.include_router(pg_chat_router)
    api.include_router(assistant_router)
    api.include_router(auto_turns_router)
    # Optional student worksheet only; no change to default hosted routes.
    if os.getenv("SMARTCAMPUS_COURSE_GRADES") == "1":
        from .course_grades import router as course_grades_router
        api.include_router(course_grades_router)
    if os.getenv("VERCEL_ENV") == "production" and os.getenv("VERCEL_TARGET_ENV") == "production":
        from ...services.assistant.production_bootstrap import FunctionIdentityBoundary
        api.add_middleware(FunctionIdentityBoundary)
        # The narrow authenticated notice supports withdrawal even after the
        # Gemini runtime flag/provider policy is disabled. No API sender here.
        from .gemini_main_consent import router as gemini_main_consent_router
        api.include_router(gemini_main_consent_router)
        # Canonical privacy-only route remains mounted across an Ax wire OFF.
        # The binder independently verifies the exact production tenant/host.
        from ...services.assistant.axforge_public_bootstrap import bind_public_axforge
        bind_public_axforge(api,os.environ)
    elif (os.getenv("VERCEL_ENV") == "preview" and os.getenv("VERCEL_TARGET_ENV") == "preview"
          and os.getenv("VERCEL_GIT_COMMIT_REF") != "integration/smartcampus-assistant-local-recovery"):
        # All dedicated canary routers must share this single trusted request
        # identity boundary. No inference adapter is added to ordinary chat.
        preview_needs_platform_identity = False
        if os.getenv("SMARTCAMPUS_GROQ_R3_SYNTHETIC_PREVIEW_GATE") == "protected-no-provider-v1":
            from .groq_professional_recovery_preview import mountable as recovery_mountable, router as recovery_router
            if recovery_mountable(os.environ):
                preview_needs_platform_identity = True
                api.include_router(recovery_router)
        if os.getenv("SMARTCAMPUS_GROQ_PREVIEW_GATE") == "protected-one-shot-v1":
            from .groq_preview_canary import mountable, router as groq_preview_router
            if mountable(os.environ):
                preview_needs_platform_identity = True
                api.include_router(groq_preview_router)
        if os.getenv("SMARTCAMPUS_PHASE2_PREVIEW_AXFORGE_GATE") == "phase2-preview-axforge-canary-v1":
            from .phase2_axforge import bind_phase2_axforge
            if bind_phase2_axforge(api, os.environ):
                preview_needs_platform_identity = True
        if os.getenv("SMARTCAMPUS_PHASE2_PREVIEW_NATIVE_PDF_GATE") == "phase2-preview-native-pdf-upload-v1":
            from ...services.assistant.phase2_native_source_proof import bind_phase2_native_proof
            if bind_phase2_native_proof(api,os.environ):
                preview_needs_platform_identity = True
        if preview_needs_platform_identity:
            from ...services.assistant.production_bootstrap import FunctionIdentityBoundary
            api.add_middleware(FunctionIdentityBoundary)
    bound = _bind_hosted_preview_assistant(os.environ)
    if bound is not None:
        api.state.bound_syllabus_assistant = bound
        from ...services.assistant.preview_local_recovery import PreviewLocalRecovery
        if type(bound) is PreviewLocalRecovery:
            from ...services.assistant.production_bootstrap import FunctionIdentityBoundary
            api.add_middleware(FunctionIdentityBoundary)


def install_preview_source_proof_runtime(adapter):
    """Explicit protected fixture upload boot hook; no default caller."""
    if (not service or getattr(api.state, "preview_source_proof_runtime", None) is not None
            or getattr(api.state, "production_syllabus_runtime", None) is not None):
        return False
    from ...services.assistant.preview_source_proof_runtime import PreviewSourceProofRuntime
    if type(adapter) is not PreviewSourceProofRuntime or not adapter.host_matches(os.environ):
        return False
    api.state.preview_source_proof_runtime = adapter
    return True


def install_production_assistant_runtime(adapter):
    """Explicit trusted boot hook. There are intentionally no default callers."""
    if (not service or os.getenv("VERCEL_ENV") != "production"
            or os.getenv("VERCEL_TARGET_ENV") != "production"
            or getattr(api.state, "bound_syllabus_assistant", None) is not None
            or getattr(api.state, "production_syllabus_runtime", None) is not None):
        return False
    from ...services.assistant.production_runtime import ProductionRuntimeAdapter
    if type(adapter) is not ProductionRuntimeAdapter:
        return False
    api.state.production_syllabus_runtime = adapter
    return True


def problem(request, status, code):
    return JSONResponse({"error":{"code":code,"message_key":"errors."+code},
                         "request_id":request.state.request_id}, status_code=status,
                        headers={"Cache-Control":"no-store"})


@api.middleware("http")
async def boundary(request: Request, call_next):
    assistant_started = time.monotonic()
    request.state.request_id = str(uuid4())
    if request.method in {"POST","PATCH","PUT","DELETE"}:
        size = 0
        chunks = []
        async for chunk in request.stream():
            size += len(chunk)
            if size > 65_536:
                return problem(request,413,"body_too_large")
            chunks.append(chunk)
        # Starlette forwards the cached body to the mounted route.
        request._body = b"".join(chunks)
        if size and request.headers.get("content-type","").split(";")[0].strip() != "application/json":
            return problem(request,415,"json_required")
    if service and request.method == "POST" and re.fullmatch(
        r"(?:/api/v2)?/threads/[^/]+/(?:assistant/messages|turns)", request.url.path
    ):
        from .assistant import request_start_monotonic
        token = request_start_monotonic.set(assistant_started)
        try:
            reply = await call_next(request)
        finally:
            request_start_monotonic.reset(token)
    else:
        reply = await call_next(request)
    reply.headers["Cache-Control"] = "no-store"
    return reply


@api.exception_handler(HTTPException)
async def http_error(request, exc):
    code = exc.detail if isinstance(exc.detail,str) and exc.detail.isidentifier() else "request_error"
    return problem(request,exc.status_code,code)


@api.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return problem(request,422,"invalid_request")


@api.get("/health")
def health(request: Request):
    data = {"status": "ok", "mode": "workspace" if service else "public-demo"}
    revision = os.getenv("VERCEL_GIT_COMMIT_SHA", "")
    if re.fullmatch("[0-9a-f]{40}", revision):
        data["revision"] = revision
    return response(request, data)


@api.get("/ready")
async def ready(request: Request):
    if service:
        from ...data.workspace_pg import session_info
        from ...auth_v2 import require_actor
        from starlette.concurrency import run_in_threadpool
        actor = await require_actor(request)
        await run_in_threadpool(session_info, actor)
        return response(request, {"status":"ready", "mode":"workspace"})
    return response(request,{"status":"demo_only","mode":"public-demo"})

# Deliberately separate from the ASGI entrypoint: fixture routes never shadow
# Google session verification or the operator-only report in a deployment.
def make_fixture_api():
    fixture = FastAPI()
    fixture.middleware("http")(boundary)
    fixture.exception_handler(HTTPException)(http_error)
    fixture.exception_handler(RequestValidationError)(validation_error)
    fixture.include_router(router)
    fixture.include_router(chat_router)
    fixture.include_router(document_router)
    return fixture
