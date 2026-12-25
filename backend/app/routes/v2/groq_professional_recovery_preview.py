"""Protected Preview-only synthetic test of R3 local recovery. Never a sender.

No external provider key/account, no historical canary, no production
issuer, and no production ledger operations. A current native owner-reviewed
synthetic lease + exact Preview OIDC host + one fixed idempotency operation
are mandatory. Faults are code-owned simulation only.
"""
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
from time import time
from uuid import UUID
import json
import os
import re
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, StrictBool
from starlette.responses import JSONResponse

from .workspace import Key, Payload, require_actor, response
from .pg_chat import OrdinaryQuestion, save_turn, messages
from ...data.workspace_pg import transaction, mutate
from ...services import ordinary_groq_local_recovery as recovery
from ...services.assistant.vercel_identity import VerifiedPreviewIdentity, verify_vercel_preview_identity

router=APIRouter()
PATH="/_ops/phase3/groq-professional-local-recovery"
BRANCH="integration/smartcampus-groq-professional-r3"
TENANT="tuzspnktaesibhpecrzo"
FLAG="SMARTCAMPUS_GROQ_R3_SYNTHETIC_PREVIEW_GATE"
PROFILE="SMARTCAMPUS_GROQ_R3_SYNTHETIC_PREVIEW_PROFILE"
MODE="protected-no-provider-v1"
SCHEMA="groq-professional-local-recovery-preview-v1"
NOTICE="Protected Preview synthetic recovery drill only. No provider is called and no vendor or production usage is recorded."
NOTICE_SHA=sha256(NOTICE.encode()).hexdigest()
FAULTS=frozenset(("invalid_known","rate_limit","timeout_uncertain","ambiguous_commit"))
_FIELDS=frozenset(("schema","tenant","branch","actor","course","thread","document","chunk","operation",
    "deployment","host","team","project","repo","git_sha","fault","issued_at","expires_at","notice_sha256","synthetic_only"))
_OWN={FLAG,PROFILE,PROFILE+"_SHA256"}
_BLOCKED=re.compile(r"^(?:(?:SMARTCAMPUS_)?(?:OPENAI|AZURE_OPENAI|OPENROUTER|CLOUDFLARE|GROQ|GEMINI|GOOGLE_AI|GOOGLE_GENERATIVE_AI|ZAI|Z_AI|ZHIPU|AXFORGE|AI_GATEWAY|ORDINARY_GROQ|ANTHROPIC|DEEPSEEK|MISTRAL|COHERE|BEDROCK|TOGETHER)_|SMARTCAMPUS_(?:ASSISTANT_|PHASE2_)|.*_(?:API_KEY|API_TOKEN)$|SMARTCAMPUS_.*_(?:GATE|PROOF|CANARY|GO)$)",re.ASCII)

def _shape(v,expr):
    return type(v) is str and re.fullmatch(expr,v,re.ASCII) is not None

def _uuid(v):
    try:
        u=UUID(v)
        return type(v) is str and bool(u.int) and str(u)==v
    except (TypeError,ValueError,AttributeError):
        return False

def mountable(env):
    # No provider variables at all in this dedicated no-egress branch. No
    # production settings or old preview canary gate/secret in scope.
    return (env.get("VERCEL")=="1" and env.get("VERCEL_ENV")=="preview" and env.get("VERCEL_TARGET_ENV")=="preview"
        and env.get("VERCEL_GIT_COMMIT_REF")==BRANCH and env.get(FLAG)==MODE
        and env.get("SMARTCAMPUS_RELEASE_MODE")=="workspace" and env.get("SMARTCAMPUS_WORKSPACE_SERVICE")=="1"
        and env.get("SMARTCAMPUS_WORKSPACE_AUTH")=="1" and env.get("SMARTCAMPUS_AI_MODE")=="extractive"
        and env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF")==TENANT
        and env.get("SMARTCAMPUS_SUPABASE_URL")==f"https://{TENANT}.supabase.co"
        and not any(k.startswith("SMARTCAMPUS_PRODUCTION_") for k in env)
        and not any(k not in _OWN and _BLOCKED.match(k) for k in env))

@dataclass(frozen=True,slots=True)
class Fixture:
    manifest_sha: str
    actor: str=field(repr=False)
    thread: str=field(repr=False)
    operation: str=field(repr=False)
    fault: str
    deployment: str
    host: str
    team: str
    project: str


def _fixture(env,now):
    if not mountable(env):
        return None
    raw,digest=env.get(PROFILE),env.get(PROFILE+"_SHA256")
    if (type(raw) is not str or not raw.isascii() or not 0<len(raw)<=3000 or
        not _shape(digest,r"[a-f0-9]{64}") or not compare_digest(sha256(raw.encode()).hexdigest(),digest)):
        return None
    try:
        v=json.loads(raw)
        if (type(v) is not dict or set(v)!=_FIELDS or json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False)!=raw
            or v["schema"]!=SCHEMA or v["tenant"]!=TENANT or v["branch"]!=BRANCH or v["synthetic_only"] is not True
            or v["notice_sha256"]!=NOTICE_SHA or v["fault"] not in FAULTS
            or not all(_uuid(v[k]) for k in ("actor","course","thread","document","chunk","operation"))
            or len({v[k] for k in ("course","thread","document","chunk","operation")})!=5
            or type(v["issued_at"]) is not int or type(v["expires_at"]) is not int
            or not 0<v["issued_at"]<=now<v["expires_at"]<=v["issued_at"]+1800):
            return None
        for k,pattern in (("deployment",r"dpl_[A-Za-z0-9]{8,64}"),("host",r"smartcampus-backend-[a-z0-9]{9}-yerassyl-clous-projects\.vercel\.app"),
                          ("team",r"team_[A-Za-z0-9]{8,64}"),("project",r"prj_[A-Za-z0-9]{8,64}"),
                          ("repo",r"[1-9][0-9]{0,29}"),("git_sha",r"[a-f0-9]{40}")):
            if not _shape(v[k],pattern):
                return None
        if any(env.get(name)!=v[k] for name,k in (("VERCEL_DEPLOYMENT_ID","deployment"),("VERCEL_URL","host"),
            ("VERCEL_PROJECT_ID","project"),("VERCEL_GIT_REPO_ID","repo"),("VERCEL_GIT_COMMIT_SHA","git_sha"))):
            return None
        if any(env.get(k)!=value for k,value in (("VERCEL_GIT_PROVIDER","github"),("VERCEL_GIT_REPO_OWNER","yerassyl-clou"),("VERCEL_GIT_REPO_SLUG","SmartCampus"))):
            return None
        return Fixture(digest,v["actor"],v["thread"],v["operation"],v["fault"],v["deployment"],v["host"],v["team"],v["project"])
    except (TypeError,ValueError,KeyError,RecursionError):
        return None

def _scope(request,actor,key):
    # Exactly the protected single operation and actual trusted host identity.
    pin=_fixture(os.environ,time())
    if (pin is None or actor!=pin.actor or str(key)!=pin.operation
            or request.url.query or request.headers.getlist("host")!=[pin.host]):
        raise HTTPException(404,"resource_missing")
    from ...services.assistant.production_bootstrap import _PINS, _TOKENS, _public_keys
    try:
        tokens=_TOKENS.get()
        expected=VerifiedPreviewIdentity(pin.team,pin.project,pin.deployment)
        if len(tokens)!=1 or verify_vercel_preview_identity(tokens[0],expected=expected,public_keys=_public_keys(_PINS)[0]) is not expected:
            raise ValueError
    except Exception:
        raise HTTPException(404,"resource_missing") from None
    return pin

def _native(db,pin,claim=False):
    row=db.execute("""SELECT * FROM smartcampus_private.groq_r3_preview_recovery_scope(%s,%s,%s,%s,%s)""",
              (pin.manifest_sha,pin.deployment,pin.host,pin.operation,claim)).fetchone()
    if not row or row["fault"]!=pin.fault or row["delivery_state"] not in ("settled","uncertain") or recovery.verify_source(row) is None:
        raise HTTPException(404,"resource_missing")
    return row

class Acknowledge(Payload):
    accepted: StrictBool
    notice_sha256: str=Field(pattern=r"^[a-f0-9]{64}$")

@router.get(PATH)
def status(request:Request,key:Key,actor=Depends(require_actor)):
    pin=_scope(request,actor,key)
    with transaction(actor) as db:
        row=_native(db,pin)
    return JSONResponse(response(request,{"simulated":True,"provider_calls":0,"charged_tokens":0,
        "notice":NOTICE,"notice_sha256":NOTICE_SHA,"fault":pin.fault,"claimed":row["claimed"] is True}),
        headers={"Cache-Control":"private, no-store"})

@router.post(PATH)
def rehearsal(request:Request,body:Acknowledge,key:Key,actor=Depends(require_actor)):
    pin=_scope(request,actor,key)
    if body.accepted is not True or body.notice_sha256!=NOTICE_SHA:
        raise HTTPException(422,"notice_changed")
    with transaction(actor) as db:
        # Every replay rechecks scope and source; it does not simulate a new
        # mark. No AI ledger, provider call, usage update or production writer.
        row=_native(db,pin)
        def claim():
            selected=_native(db,pin,claim=True)
            if not selected["new_claim"]:
                raise HTTPException(409,"operation_conflict")
            if selected["delivery_state"]=="settled":
                local=recovery.known_local(selected)
                turn=save_turn(db,actor,UUID(pin.thread),OrdinaryQuestion(question=recovery.QUESTION,locale="en"),
                               local,local["citations"])
                return {"id":turn["id"]}
            return {"temporary":True}
        result=mutate(db,request,actor,key,body.model_dump(mode="json"),claim)
        if row["delivery_state"]=="settled" and "id" in result:
            items=messages(db,actor,UUID(pin.thread),message_id=result["id"])["items"]
            if len(items)!=1 or items[0]["role"]!="assistant" or items[0]["text"]!=recovery.LOCAL_TEXT:
                raise HTTPException(404,"resource_missing")
            data=items[0]
        elif row["delivery_state"]=="uncertain" and result=={"temporary":True}:
            data=recovery.temporary(row)
        else:
            raise HTTPException(409,"operation_conflict")
    return JSONResponse(response(request,{"simulated":True,"provider_calls":0,"charged_tokens":0,
        "fault":pin.fault,"result":data}),headers={"Cache-Control":"private, no-store"})
