
"""Explicit protected Preview QA route; never mounted on the student app.

A reviewed deployment profile and a separate owner-written native lease are
both required. The browser may only acknowledge the fixed notice, never
provide a question, context, account, fixture selection or credentials.
"""
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
from time import monotonic
from uuid import UUID
import json
import os
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, StrictBool

from .pg_chat import Question, select_answer
from .workspace import Payload, require_actor, response
from ...data.workspace_pg import transaction
from ...services.assistant.production_bootstrap import _PINS, _TOKENS, _public_keys
from ...services.assistant.vercel_identity import VerifiedPreviewIdentity, verify_vercel_preview_identity
from ...services.chat_v2 import groq_request_logging_safe
from ...services.ordinary_groq_authority import canonical


router=APIRouter()
PATH="/_ops/phase2/groq-canary"
BRANCH="integration/smartcampus-assistant-phase2"
TENANT="tuzspnktaesibhpecrzo"
ACTOR="b4f00ec9-00c7-46e2-9101-e07bf540851d"
FLAG="protected-one-shot-v1"
SCHEMA="groq-preview-protected-one-shot-v1"
COURSE="69377b6d-eb5d-4e2d-807d-b57439bf15df"
DOCUMENT="c3bf9790-8619-41f6-a02a-7dae38effec3"
CHUNK="1b5994f1-c10a-4665-8dab-93fdc027de25"
SOURCE_SHA="88bdd75322b6763c76aeb3f6bbadab0ce19075ea071f790e5a3490cbf8a1c187"
QUESTION="How do I withdraw Groq consent?"
QUOTE="To withdraw Groq consent, open Groq privacy in ordinary course chat and choose Withdraw Groq consent."
NOTICE=("Protected SmartCampus Preview only: Groq, Inc. receives exactly one SmartCampus-authored QA question "
        "and one public help quote. No student data, files or history. This Free GPT-OSS 20B Inference test requires "
        "ZDR; its automatic volatile prefix cache expires after two hours of inactivity. A confirmed attempt "
        "cannot be repeated.")

def _digest(value):
    return sha256(value.encode("ascii")).hexdigest()

NOTICE_SHA=_digest(NOTICE)
QUESTION_SHA=_digest(QUESTION)
QUOTE_SHA=_digest(QUOTE)
_FIELDS={"schema","branch","tenant","actor","git_sha","team_id","project_id","repo_id",
         "course_id","document_id","chunk_id","source_sha256","operation_id","account_tag","key_sha256","notice_sha256",
         "question_sha256","chunk_sha256"}


def _shape(value,pattern):
    return type(value) is str and bool(re.fullmatch(pattern,value,re.ASCII))


def _uuid(value):
    try:
        candidate=UUID(value)
        return type(value) is str and bool(candidate.int) and str(candidate)==value
    except (AttributeError,TypeError,ValueError):
        return False


def mountable(env):
    return (env.get("VERCEL")=="1" and env.get("VERCEL_ENV")=="preview"
            and env.get("VERCEL_TARGET_ENV")=="preview" and env.get("VERCEL_GIT_COMMIT_REF")==BRANCH
            and env.get("SMARTCAMPUS_RELEASE_MODE")=="workspace"
            and env.get("SMARTCAMPUS_WORKSPACE_SERVICE")=="1" and env.get("SMARTCAMPUS_WORKSPACE_AUTH")=="1"
            and env.get("SMARTCAMPUS_AI_MODE")!="groq"
            and env.get("SMARTCAMPUS_GROQ_PREVIEW_GATE")==FLAG
            and env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF")==TENANT
            and env.get("SMARTCAMPUS_SUPABASE_URL")==f"https://{TENANT}.supabase.co"
            and "GROQ_API_KEY" not in env
            and "SMARTCAMPUS_GROQ_PRODUCTION_KEY" not in env
            and not any(env.get(name) for name in ("SMARTCAMPUS_PRODUCTION_SUPABASE_REF",
                "SMARTCAMPUS_PRODUCTION_WORKSPACE","SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE",
                "SMARTCAMPUS_ASSISTANT_PREVIEW_GATE","SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE")))


@dataclass(frozen=True,slots=True)
class _Authority:
    profile_sha: str
    deployment: str
    hostname: str
    document: str
    chunk: str
    operation: str
    key_sha: str = field(repr=False)

    def scope(self):
        return self.profile_sha,self.deployment,self.hostname


def _authority(actor,env,*,key_present=True):
    if actor!=ACTOR or not mountable(env):
        return None
    try:
        raw=env.get("SMARTCAMPUS_GROQ_PREVIEW_PROFILE","")
        pinned=env.get("SMARTCAMPUS_GROQ_PREVIEW_PROFILE_SHA256","")
        if (type(raw) is not str or not raw.isascii() or not 0<len(raw)<=3000
                or not _shape(pinned,r"[a-f0-9]{64}") or not compare_digest(pinned,_digest(raw))):
            return None
        profile=json.loads(raw)
        if type(profile) is not dict or profile.keys()!=_FIELDS or canonical(profile)!=raw:
            return None
        fixed={"schema":SCHEMA,"branch":BRANCH,"tenant":TENANT,"actor":ACTOR,
               "course_id":COURSE,"document_id":DOCUMENT,"chunk_id":CHUNK,"source_sha256":SOURCE_SHA,
               "notice_sha256":NOTICE_SHA,"question_sha256":QUESTION_SHA,"chunk_sha256":QUOTE_SHA}
        if any(profile[k]!=v for k,v in fixed.items()) or not all(
                _uuid(profile[k]) for k in ("document_id","chunk_id","operation_id")):
            return None
        for k,pattern in (("git_sha",r"[a-f0-9]{40}"),("team_id",r"team_[A-Za-z0-9]{8,64}"),
                          ("project_id",r"prj_[A-Za-z0-9]{8,64}"),("repo_id",r"[1-9][0-9]{0,29}"),
                          ("key_sha256",r"[a-f0-9]{64}"),("account_tag",r"[a-z0-9][a-z0-9_-]{7,63}")):
            if not _shape(profile[k],pattern):
                return None
        live={"VERCEL_PROJECT_ID":profile["project_id"],"VERCEL_GIT_REPO_ID":profile["repo_id"],
              "VERCEL_GIT_COMMIT_SHA":profile["git_sha"],"VERCEL_GIT_PROVIDER":"github",
              "VERCEL_GIT_REPO_OWNER":"yerassyl-clou","VERCEL_GIT_REPO_SLUG":"SmartCampus"}
        if any(env.get(k)!=v for k,v in live.items()):
            return None
        deployment,hostname=env.get("VERCEL_DEPLOYMENT_ID"),env.get("VERCEL_URL")
        if (not _shape(deployment,r"dpl_[A-Za-z0-9]{8,64}") or
                not _shape(hostname,r"smartcampus-backend-[a-z0-9]{9}-yerassyl-clous-projects\.vercel\.app")):
            return None
        platform_keys,_=_public_keys(_PINS)
        candidates=_TOKENS.get()
        target=VerifiedPreviewIdentity(profile["team_id"],profile["project_id"],deployment)
        if (len(candidates)!=1 or
                verify_vercel_preview_identity(candidates[0],expected=target,public_keys=platform_keys) is not target):
            return None
        # Read-only status validates the reviewed lease and declaration, never
        # fetches or fingerprints the credential. Only a native candidate
        # mark in this request may attempt to read it before its commit.
        if key_present and "SMARTCAMPUS_GROQ_PREVIEW_KEY" not in env:
            return None
        return _Authority(pinned,deployment,hostname,profile["document_id"],profile["chunk_id"],
                          profile["operation_id"],profile["key_sha256"])
    except Exception:
        return None  # No supplied evidence, token or credential diagnostics.


def _scope(request,actor,*,key_present=True):
    if request.url.query:
        raise HTTPException(404,"resource_missing")
    auth=_authority(actor,os.environ,key_present=key_present)
    if auth is None:
        raise HTTPException(404,"resource_missing")
    return auth


def _live(actor,original,stage):
    if stage not in ("wire","readback"):
        return False
    try:
        if _authority(actor,os.environ)!=original:
            return False
        with transaction(actor) as db:
            row=db.execute("""SELECT smartcampus_private.groq_preview_live(%s,%s,%s,%s) AS ok""",
                           (*original.scope(),stage)).fetchone()
            return bool(row and row["ok"] is True)
    except Exception:
        return False


class Acknowledge(Payload):
    accepted: StrictBool
    notice_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.get(PATH)
def status(request:Request,actor=Depends(require_actor)):
    grant=_scope(request,actor)
    with transaction(actor) as db:
        row=db.execute("""SELECT smartcampus_private.groq_preview_status(%s,%s,%s) AS state""",grant.scope()).fetchone()
    state=row["state"] if row else None
    if state not in ("ready","marked","settled","uncertain","paused"):
        raise HTTPException(404,"resource_missing")
    return response(request,{"state":state,"notice":NOTICE,"notice_sha256":NOTICE_SHA})


@router.delete(PATH)
def revoke(request:Request,actor=Depends(require_actor)):
    grant=_scope(request,actor,key_present=False)
    with transaction(actor,consent=False) as db:
        row=db.execute("""SELECT smartcampus_private.groq_preview_revoke(%s,%s,%s) AS state""",grant.scope()).fetchone()
    if row and row["state"] in ("paused","already_paused"):
        return response(request,{"state":"paused"})
    raise HTTPException(404,"resource_missing")


@router.post(PATH)
def send(request:Request,body:Acknowledge,actor=Depends(require_actor)):
    grant=_scope(request,actor)
    if body.accepted is not True or body.notice_sha256!=NOTICE_SHA:
        raise HTTPException(409,"notice_changed")
    marker_attempted=marker_committed=False
    token_usage=None

    def observe(value):
        nonlocal token_usage
        token_usage=value if type(value) is int and 0<value<=1500 else None

    def mark():
        nonlocal marker_attempted,marker_committed
        if _authority(actor,os.environ)!=grant:
            raise HTTPException(404,"resource_missing")
        start=monotonic()
        with transaction(actor) as db:
            row=db.execute("""SELECT m.result,case when m.launch_not_after is not null then
               floor(extract(epoch from (m.launch_not_after-clock_timestamp()))*1000)::integer end AS remaining_ms
               FROM smartcampus_private.groq_preview_mark(%s,%s,%s,%s) m""",
               (*grant.scope(),NOTICE_SHA)).fetchone()
            if not row or row["result"]!="newly_marked":
                code=row["result"] if row else None
                if code in ("assistant_daily_limit","assistant_rate_limit","personal_window_refresh","quota"):
                    raise HTTPException(429,"chat_limit")
                if code in ("already_marked","operation_conflict"):
                    raise HTTPException(409,"send_pending")
                raise HTTPException(404,"resource_missing")
            if type(row["remaining_ms"]) is not int or not 0<row["remaining_ms"]<=5000:
                raise HTTPException(409,"provider_dispatch_expired")
            # No API key lookup happens before the native candidate proved
            # current actor, notice, exact fixture and all quota reservations.
            # A missing/wrong credential rolls THIS transaction back.
            secret=os.environ.get("SMARTCAMPUS_GROQ_PREVIEW_KEY","")
            if (not groq_request_logging_safe() or not _shape(secret,r"gsk_[A-Za-z0-9_-]{20,240}")
                    or not compare_digest(grant.key_sha,_digest(secret))):
                raise HTTPException(503,"provider_unavailable")
            marker_attempted=True
            try:
                db.commit()
            except Exception:
                # ACK ambiguity never permits any bytes, another attempt, or
                # settlement on this connection. Native hold remains if durable.
                try:
                    db.close()
                except Exception:
                    pass
                raise HTTPException(409,"send_pending") from None
            marker_committed=True
            return secret,start+row["remaining_ms"]/1000

    selection={"quote":QUOTE,"document_id":grant.document,"chunk_id":grant.chunk,"page_or_section":"paragraph:1"}
    result=None
    error=None
    try:
        secret,deadline=mark()
        result,_=select_answer(Question(question=QUESTION,locale="en"),[selection],secret,
                               lambda:deadline,observe,release_live=lambda:_live(actor,grant,"wire"))
    except Exception as exc:
        if not marker_committed:
            if marker_attempted:
                raise HTTPException(409,"send_pending") from None
            if isinstance(exc,HTTPException):
                raise
            raise HTTPException(503,"provider_unavailable") from None
        error=exc.detail if isinstance(exc,HTTPException) else "provider_error"

    if not marker_committed:
        raise HTTPException(409,"send_pending")
    if error is None and (token_usage is None or not result or result.get("citations")!=[selection]):
        error="provider_qa_not_grounded"
    outcome={
        None:"groq","provider_qa_not_grounded":"provider_qa_not_grounded","provider_rate_limit":"provider_rate_limit",
        "provider_invalid_response":"provider_protocol_rejected","provider_dispatch_expired":"provider_dispatch_expired"
    }.get(error,"provider_error")
    accounted=token_usage if outcome in ("groq","provider_protocol_rejected","provider_qa_not_grounded") else None
    with transaction(actor,consent=False) as db:
        row=db.execute("""SELECT smartcampus_private.groq_preview_settle(%s,%s,%s,%s,%s) AS state""",
                       (*grant.scope(),accounted,outcome)).fetchone()
    if not row or row["state"] not in ("settled","uncertain","already_settled"):
        raise HTTPException(409,"send_pending")
    if error=="provider_qa_not_grounded":
        raise HTTPException(409,"provider_invalid_response")
    if error:
        raise HTTPException(429 if error=="provider_rate_limit" else 503,"provider_unavailable")
    # Never store or return personal data, question, model text or candidates.
    # A late pause/withdrawal keeps the charge yet suppresses positive readback.
    if not _live(actor,grant,"readback"):
        raise HTTPException(409,"provider_privacy_revoked")
    return response(request,{"state":"settled","grounded":True,"tokens":accounted,"model":"openai/gpt-oss-20b"})
