from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from .documents import router as document_router
from .chat import router as chat_router
from .workspace import router, response

api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
api.include_router(router)
api.include_router(chat_router)
api.include_router(document_router)


def problem(request, status, code):
    return JSONResponse({"error":{"code":code,"message_key":"errors."+code},
                         "request_id":request.state.request_id}, status_code=status,
                        headers={"Cache-Control":"no-store"})


@api.middleware("http")
async def boundary(request: Request, call_next):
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
    return response(request,{"status":"ok","mode":"public-demo"})


@api.get("/ready")
def ready(request: Request):
    return response(request,{"status":"demo_only","mode":"public-demo"})
