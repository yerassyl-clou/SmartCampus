"""Offline #76 reference transport only. Both requests use the caller's JWT, including CSV replays."""

import os
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app.data.admin_metrics import export_csv, project
from app.data.usage import UsageRepository
from app.routes import session

router = APIRouter(prefix="/api/v2/admin/metrics")
HEADERS = {"Cache-Control": "no-store", "Vary": "Authorization"}
ALMATY = ZoneInfo("Asia/Almaty")


class OperatorRPC:
    def __init__(self, client: httpx.Client):
        self.client = client

    def rpc(self, function_name, params):
        def execute():
            response = self.client.post("/rest/v1/rpc/" + function_name, json=params)
            if response.status_code == 401:
                raise session.unauthenticated()
            if response.status_code == 403:
                raise HTTPException(403, "admin_required")
            if response.is_error:
                code = response.json().get("code")
                if code == "P0002":
                    raise HTTPException(404, "snapshot_missing")
                if code == "22023":
                    raise HTTPException(400, "invalid_report")
                raise session.unavailable()
            return SimpleNamespace(data=response.json())

        return SimpleNamespace(execute=execute)


def instant(value: str) -> datetime:
    if len(value) == 10:
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=ALMATY)
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("timezone required")
    return parsed


def report(request: Request, *, download: bool):
    request_id = str(uuid4())

    def error(status, code):
        return JSONResponse(
            {"error": {"code": code, "message_key": code}, "request_id": request_id},
            status,
            headers=HEADERS,
        )

    try:
        origin, key = session.auth_settings()
        token, _ = session.session_credentials(
            request.headers.get("authorization"), origin + "/auth/v1"
        )
        workspace = UUID(os.environ["SMARTCAMPUS_METRICS_WORKSPACE_ID"])
        release = os.environ["SMARTCAMPUS_METRICS_RELEASE_ID"]
        observed = instant(os.environ["SMARTCAMPUS_METRICS_OBSERVED_FROM"])
        query = request.query_params
        try:
            if download or "snapshot_id" in query:
                snapshot = UUID(query["snapshot_id"])
            else:
                start, end = instant(query["from"]), instant(query["to"])
                if not timedelta(0) < end - start <= timedelta(days=90):
                    return error(400, "invalid_report")
                snapshot = None
        except (ValueError, KeyError):
            return error(400, "invalid_report")

        # PostgREST verifies the JWT. Both #70 functions enforce #74 and operator_acl.
        with httpx.Client(
            base_url=origin,
            headers={"apikey": key, "Authorization": f"Bearer {token}"},
            timeout=5,
            trust_env=False,
        ) as client:
            operator = OperatorRPC(client)
            repository = UsageRepository(operator, user_client=operator)
            if snapshot is None:
                # Only dated evidence at this exact cutoff can establish eligibility.
                snapshot = repository.create_metric_report_snapshot(
                    workspace,
                    release,
                    start,
                    end,
                    observed,
                    "unavailable",
                    cutoff=end,
                )
            rows = project(repository.summarize(snapshot), snapshot, workspace, release)
    except HTTPException as exc:
        return error(
            exc.status_code,
            {
                401: "unauthenticated",
                403: "admin_required",
                404: "resource_missing",
                400: "invalid_report",
            }.get(exc.status_code, "metrics_unavailable"),
        )
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return error(503, "metrics_unavailable")

    if download:
        return Response(
            export_csv(rows),
            media_type="text/csv",
            headers={
                **HEADERS,
                "Content-Disposition": 'attachment; filename="metrics.csv"',
            },
        )
    return JSONResponse({"data": rows, "request_id": request_id}, headers=HEADERS)


@router.get("")
def metrics(request: Request):
    return report(request, download=False)


@router.get("/export")
def download_metrics(request: Request):
    return report(request, download=True)
