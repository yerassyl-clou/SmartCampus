"""Held exact Gemini synthetic production lane; never ordinary student data."""
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import json
import re
import time
from uuid import UUID

from ...data.assistant_pg import PostgresAssistant, RecipientNotice
from ...data.assistant_release_pg import lock_production_release
from ...data.assistant_runtime_pg import ExternalRuntime, _stop
from ...data.workspace_pg import transaction
from ...routes.v2.assistant import AssistantFailure, DisabledAssistant
from .audience import GEMINI_SYNTHETIC_QUESTION as QUESTION, GEMINI_SYNTHETIC_RECIPIENT as RECIPIENT
from .context import ContextError, assemble_context
from .contracts import RoutePolicy, WireReply
from .orchestrator import ProviderRoute, RoutingSkip, RoutingStop
from .prompt import SYSTEM
from .providers import gemini_interactions as gi
from .providers._http import strict_json
from .service import SynchronousAssistant

GATE_KEY="SMARTCAMPUS_ASSISTANT_PRODUCTION_GEMINI_GATE"
GATE_VALUE="signed-synthetic-interactions-v1"
SCHEMA="synthetic-gemini-interactions-v1"
SUMMARY=("Google's free Gemini API receives only this reviewed synthetic QA syllabus and the fixed question. "
         "Google may review or use free-tier content for product improvement. No student documents, "
         "personal data, prior chat, tools or tasks. No zero-retention claim.")
_DIGEST=re.compile(r"[a-f0-9]{64}\Z",re.ASCII)
_FIELDS={"actor","document","original","text","chunks","project","policy","credential","evidence",
         "checked_at","expires_at","max_input","context","output",
         "free_unbilled_verified","exact_key_project_verified","adult_synthetic_only","no_paid_fallback"}


def _canon(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)


def _proof(raw,digest,now):
    try:
        if type(raw) is not str or not 0<len(raw.encode())<=12_000 or sha256(raw.encode()).hexdigest()!=digest:
            return None
        data=strict_json(raw)
        if _canon(data)!=raw or set(data)!={"schema","route"} or data["schema"]!=SCHEMA:
            return None
        p=data["route"]
        if type(p) is not dict or set(p)!=_FIELDS or any(p[k] is not True for k in (
                "free_unbilled_verified","exact_key_project_verified","adult_synthetic_only","no_paid_fallback")):
            return None
        if any(type(p[k]) is not str or not _DIGEST.fullmatch(p[k]) for k in
               ("original","text","project","policy","credential","evidence")):
            return None
        if any(str(UUID(p[k]))!=p[k] or not UUID(p[k]).int for k in ("actor","document")):
            return None
        if any(type(p[k]) is not int for k in ("checked_at","expires_at","chunks","max_input","context","output")):
            return None
        if (not p["checked_at"]<=now<p["expires_at"]<=p["checked_at"]+3600
                or not 1<=p["chunks"]<=500 or not 1<=p["max_input"]<=132096
                or not p["max_input"]+p["output"]<=p["context"]<=1048576 or not 1<=p["output"]<=2000):
            return None
        return p
    except (ValueError,TypeError,UnicodeError,RecursionError,AttributeError):
        return None


def _source_ok(p,prepared,actor):
    if (str(actor)!=p["actor"] or prepared is None or prepared.synthetic_approved is not True
            or prepared.production_scope is not True or prepared.rollout!="allowlist"
            or prepared.recipient_ids!=(RECIPIENT,) or prepared.declared_syllabus is not True
            or prepared.include_tasks is not False or prepared.include_recent_context is not False
            or prepared.follow_up_refs is not None or str(prepared.source.document_id)!=p["document"]
            or prepared.source.coverage!="manifest_verified"):
        return False
    source=prepared.source
    try:
        rebuilt=assemble_context(source.document_id,
            ({"chunk_id":s.chunk_id,"chunk_index":s.chunk_index,"locator":s.locator,"excerpt":s.excerpt} for s in source.spans),
            source_sha256=p["original"],expected_text_sha256=p["text"],expected_chunk_count=p["chunks"])
        return rebuilt.full_text==source.full_text and rebuilt.fingerprint==source.fingerprint
    except (ContextError,ValueError,TypeError):
        return False


def build_service(env,*,authorization,release_pin,approved_attestation,approval_alive,
                  host_ready,clock=time.time,monotone=time.monotonic,transport=None):
    """Dormant factory, not called by any native resolver or by application boot.

    Future additive integration must independently verify the synthetic
    issue/revoke capsule without taking over the signed ordinary service.
    """
    if env.get(GATE_KEY)!=GATE_VALUE or not host_ready() or not callable(approval_alive):
        return None
    if env.get("VERCEL_TARGET_ENV")!="production":
        return None
    p=_proof(approved_attestation,authorization.attestation_sha256,clock())
    if p is None:
        return None
    release_pin=replace(release_pin,expires_at=min(release_pin.expires_at,p["expires_at"]))
    if clock()>=release_pin.expires_at:
        return None
    notice=RecipientNotice(gi.PROVIDER,gi.MODEL,gi.OPERATOR,SUMMARY)
    policy=RoutePolicy(gi.PROVIDER,gi.MODEL,gi.OPERATOR,True,True,True,
                       p["max_input"],p["context"],p["output"],release_pin.expires_at)
    marked=ContextVar("gemini_synthetic_signed_mark",default=None)

    def locally_ready():
        return (env.get(GATE_KEY)==GATE_VALUE and env.get("VERCEL_TARGET_ENV")=="production"
                and env.get("VERCEL_DEPLOYMENT_ID")==release_pin.deployment_id and host_ready()
                and p["checked_at"]<=clock()<release_pin.expires_at)

    def ready():
        return locally_ready() and approval_alive() is True

    def routes(*,actor,prepared,system,user,deadline):
        if not ready() or not _source_ok(p,prepared,actor) or system!=SYSTEM or deadline<=monotone():
            return {}
        try:
            obj=strict_json(user)
            if (set(obj)!={"locale","today_almaty","question","syllabus_text"} or obj["question"]!=QUESTION
                    or obj["locale"]!="en" or obj["syllabus_text"]!=prepared.source.full_text):
                return {}
            prompt=gi.reviewed_prompt(system,user,p["output"])
            gi.build(prompt,policy,clock())
            return {gi.PROVIDER:ProviderRoute(policy,prompt,lambda:gi.build(prompt,policy,clock()),gi.parse)}
        except (ValueError,TypeError):
            return {}

    class Runtime(ExternalRuntime):
        def _accept_provider(self,provider):
            return provider==gi.PROVIDER

        def _validate_wire_binding(self,request):
            gi.verify(request,clock())

        def _check_current(self,db,*,provider=None,model=None,operator=None,replay=False):
            if (not locally_ready() or not _source_ok(p,self.prepared,self.actor) or self.payload.question!=QUESTION
                    or self.payload.locale!="en" or provider not in (None,gi.PROVIDER)
                    or model not in (None,gi.MODEL) or operator not in (None,gi.OPERATOR)):
                _stop("assistant_disabled")
            # A single known recipient; the inherited source/actor/current
            # operation and consent checks are unchanged.
            return super()._check_current(db,replay=replay)

        def revalidate(self,provider=None):
            if not ready():
                _stop("assistant_disabled")
            return super().revalidate(provider)

        def begin(self,request):
            marked.set(None)
            return super().begin(request)

        def mark(self,attempt,request):
            self._check_attempt(attempt,request)
            day=self._check_wire(request)
            started=monotone()
            wire=sha256(request.sealed).hexdigest()
            try:
                with transaction(self.actor,consent=True) as db:
                    self._configure_timeout(db)
                    self._lock(db)
                    self._wire_day(db,day)
                    self._check_current(db,provider=request.provider,model=request.model,operator=request.policy.operator)
                    lock_production_release(db,self.prepared)
                    row=db.execute("""
                        SELECT smartcampus_private.assistant_gemini_synthetic_mark(
                          %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) AS deadline
                        """,(self.operation,p["project"],p["policy"],p["credential"],p["evidence"],wire,
                             request.prompt.input_tokens,request.prompt.max_output_tokens,release_pin.deployment_id,
                             release_pin.issue_sequence,release_pin.revoke_sequence,release_pin.expires_at)).fetchone()
                    deadline=row["deadline"] if row else None
                    if type(deadline) is not datetime or deadline.utcoffset() is None:
                        _stop("operation_pending")
                    core = db.execute("""
                        SELECT smartcampus_private.assistant_mark_external_dispatch(%s,%s,%s,%s) AS outcome
                        """,(self.operation,gi.PROVIDER,self.prepared.notice_version,self.prepared.source.fingerprint)).fetchone()
                    if not core or core["outcome"]!="ok":
                        _stop("operation_pending")  # rolls back the vendor mark too
                marked.set((self,request,wire,deadline,started))
            except (AssistantFailure,RoutingSkip) as exc:
                _stop(exc.code if isinstance(exc,AssistantFailure) else "operation_pending")

        def replay(self,existing):
            if not ready() or str(self.actor)!=p["actor"]:
                _stop("assistant_disabled")
            message=super().replay(existing)
            if (message.provider,message.model)!=(gi.PROVIDER,gi.MODEL):
                _stop("operation_conflict")
            return message

        def cooldown(self,provider,seconds):
            # The private unresolved ledger conservatively freezes the project.
            return None

        def disable(self,provider):
            return None

    def send(request,*,timeout_seconds):
        pin=marked.get()
        marked.set(None)
        uncertain=WireReply(delivery_uncertain=True)
        if not pin or pin[1] is not request:
            return uncertain
        rt,_,wire,deadline,started=pin

        def wire_remaining():
            elapsed=monotone()-started
            if elapsed<0:
                return 0
            now=clock()
            return min(5-elapsed,deadline.timestamp()-now,release_pin.expires_at-now)

        def before_wire():
            return (ready() and _source_ok(p,rt.prepared,rt.actor)
                    and sha256(request.sealed).hexdigest()==wire)

        phase, reply="not_sent", uncertain
        if before_wire() and wire_remaining()>0:
            # The signed proof binds the Google project and exact key digest.
            # Do not even materialize the key after expiry or lost approval.
            key=env.get("GEMINI_API_KEY")
            phase,reply=gi.send_interactions(request,key=key,key_hash=p["credential"],
                    authorize=before_wire,lease_remaining=wire_remaining,
                    timeout=timeout_seconds,transport=transport)
        result=getattr(reply,"result",None)
        usage=((result.input_tokens,result.output_tokens) if result and result.usage_known is True else (None,None))
        try:
            with transaction(rt.actor,consent=False) as db:
                rt._configure_timeout(db)
                row=db.execute("""
                    SELECT smartcampus_private.assistant_gemini_synthetic_settle(%s,%s,%s,%s,%s,%s) AS okay
                    """,(rt.operation,p["project"],wire,phase,*usage)).fetchone()
                if not row or row["okay"] is not True:
                    _stop("operation_pending")
        except Exception:
            # An armed row remains a durable project freeze if settlement is lost.
            return uncertain
        return reply

    class SyntheticService(SynchronousAssistant):
        def status(self,*,actor):
            if str(actor)!=p["actor"]:
                return DisabledAssistant().status(actor=actor)
            return super().status(actor=actor) if ready() else PostgresAssistant().status(actor=actor)

        def consent(self,*,actor,key,payload):
            if not payload.accepted:
                return PostgresAssistant().consent(actor=actor,key=key,payload=payload)
            if (str(actor)!=p["actor"] or not ready() or payload.include_recent_context or payload.include_tasks):
                raise AssistantFailure("assistant_disabled")
            return super().consent(actor=actor,key=key,payload=payload)

        def ask(self,*,actor,key,thread_id,payload):
            if (not ready() or str(actor)!=p["actor"] or str(payload.document_id)!=p["document"]
                    or payload.question!=QUESTION or payload.locale!="en" or payload.include_recent_context):
                raise AssistantFailure("assistant_disabled")
            return super().ask(actor=actor,key=key,thread_id=thread_id,payload=payload)

    return SyntheticService({RECIPIENT:notice},routes,hooks_factory=Runtime,enabled=True,
                            send=send,monotonic=monotone,production_scope=True,release_pin=release_pin)
