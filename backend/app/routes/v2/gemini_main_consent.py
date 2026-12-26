"""Explicit, ordered Google Free recipient notice. No provider send."""
import os
import time
from typing import Annotated,Literal
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import Field,StrictBool
from ...auth_v2 import require_actor
from ...data.workspace_pg import transaction
from ...services.assistant.gemini_main_auto import GATE,current_grant,credential_ready
from ...services.assistant.gemini_main_authority import NOTICE,DISCLOSURE,Grant,verify_main_host_release
from ...services.assistant.production_bootstrap import resolve_production
from .workspace import Key,Payload,response

router=APIRouter()
_COPY=DISCLOSURE
_MAX_REVISION=9_007_199_254_740_991

class Choice(Payload):
    notice:Literal["workspace-gemini-free-v1"]
    accepted:StrictBool
    expected_revision:Annotated[int,Field(strict=True,ge=0,le=_MAX_REVISION-1)]


def _grant(actor):
    # Ready must mean actual current provider-specific cryptographic authority,
    # not a native row or environment flag alone. A missing/invalid canonical host or
    # provider grant is closed, never disables an own-subject withdrawal.
    if os.getenv(GATE)!="reviewed-public-excerpts-v1" or os.getenv("SMARTCAMPUS_AUTO_TURNS")!="1":
        return None
    try:
        resolver=resolve_production(os.environ,actor,ordinary_only=True)
        if resolver is None:
            return None
        release=verify_main_host_release(resolver,actor)
        if release is None:
            return None
        g=current_grant(resolver,actor,release,now=int(time.time()))
        return g if credential_ready(os.environ,g) else None
    except Exception:
        return None


def _absent():
    return {"ready":False,"accepted":False,"notice":NOTICE,"revision":0,"text":_COPY}


def _valid_state(val):
    return (type(val) is dict and set(val)=={"ready","accepted","notice","revision"} and val["notice"]==NOTICE
            and type(val["ready"]) is bool and type(val["accepted"]) is bool
            and type(val["revision"]) is int and 0<=val["revision"]<=_MAX_REVISION)


def _display(val,actor):
    if not _valid_state(val):
        raise HTTPException(503,"gemini_notice_unavailable")
    return {**val,"ready":val["ready"] and _grant(actor) is not None,"text":_COPY}


def _state(actor):
    with transaction(actor,consent=False) as db:
        support=db.execute("""SELECT coalesce(has_function_privilege(
          to_regprocedure('smartcampus_private.main_gemini_consent_state()'),'EXECUTE'),false) AS installed""").fetchone()
        if type(support) is not dict or support.get("installed") is not True:
            return _absent()
        row=db.execute("SELECT smartcampus_private.main_gemini_consent_state() AS value").fetchone()
    return _display(row.get("value") if type(row) is dict else None,actor)


def _result(row):
    if type(row) is not dict or set(row)!={"value"} or type(row["value"]) is not dict:
        raise HTTPException(503,"gemini_notice_unavailable")
    r=row["value"]
    if r.get("result") in ("unseen","replayed","applied"):
        if set(r)!={"result","state"} or not _valid_state(r["state"]):
            raise HTTPException(503,"gemini_notice_unavailable")
    elif not (set(r)=={"result"} and r.get("result") in ("conflict","denied")):
        raise HTTPException(503,"gemini_notice_unavailable")
    return r


@router.get("/assistant/gemini-consent")
def state(request:Request,actor=Depends(require_actor)):
    return response(request,_state(actor))


@router.post("/assistant/gemini-consent")
def choice(request:Request,body:Choice,key:Key,actor=Depends(require_actor)):
    from psycopg.types.json import Jsonb
    args=(body.notice,body.accepted,key,body.expected_revision)
    # Read own durable operation receipt first. A replay of an old accept
    # after withdrawal does not require positive provider authority, and
    # returns current honest state, regardless of the original body.
    with transaction(actor,consent=False) as db:
        support=db.execute("""SELECT coalesce(has_function_privilege(
          to_regprocedure('smartcampus_private.main_gemini_consent_receipt(text,boolean,uuid,bigint)'),'EXECUTE'),false)
          AND coalesce(has_function_privilege(
          to_regprocedure('smartcampus_private.main_gemini_consent(text,boolean,uuid,bigint,jsonb)'),'EXECUTE'),false) AS installed""").fetchone()
        if type(support) is not dict or support.get("installed") is not True:
            # No durable receipt means do not claim withdrawal succeeded.
            # Actual paused-but-installed consent remains withdrawable.
            raise HTTPException(409 if body.accepted else 503,"gemini_notice_unavailable")
        old=_result(db.execute("SELECT smartcampus_private.main_gemini_consent_receipt(%s,%s,%s,%s) AS value",args).fetchone())
    if old["result"]=="conflict":
        raise HTTPException(409,"idempotency_conflict")
    if old["result"]=="denied":
        raise HTTPException(409,"gemini_notice_unavailable")
    if old["result"]=="replayed":
        return response(request,_state(actor))
    if old["result"]!="unseen":
        raise HTTPException(503,"gemini_notice_unavailable")
    authority=None
    if body.accepted:
        g=_grant(actor)
        if g is None:
            raise HTTPException(409,"gemini_not_available")
        pins={"sequence":g.sequence,"manifest":g.manifest_sha,"capsule":g.capsule_sha}
        if g.standing is not None:
            pins["standing"]=g.standing.native()
        authority=Jsonb(pins)
    with transaction(actor,consent=body.accepted) as db:
        r=_result(db.execute("SELECT smartcampus_private.main_gemini_consent(%s,%s,%s,%s,%s) AS value",
                             (*args,authority)).fetchone())
    # Native transaction has repeated exact receipt/revision and grant checks.
    if r["result"]=="conflict":
        raise HTTPException(409,"idempotency_conflict")
    if r["result"] not in ("applied","replayed"):
        raise HTTPException(409,"gemini_notice_unavailable")
    return response(request,_state(actor))
