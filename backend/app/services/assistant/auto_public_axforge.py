"""Private Auto fallback, never an HTTP route or a raw-content AxForge sender.

Gemini must have returned definite before-mark skip. Cloudflare must have
returned a typed unavailable/quota code AND the new native transaction must
prove no earlier marks/held usage or ambiguous receipts on this same parent.
The existing reviewed public sender, consent, scope, meter and publication
witness remain authoritative. A possibly committed bridge is not replayed.
"""
from dataclasses import replace
from enum import Enum
from functools import partial
from hashlib import sha256
from uuid import UUID
import os

from starlette.concurrency import run_in_threadpool
from anyio.from_thread import run
from psycopg.types.json import Jsonb

from ...data.assistant_auto_pin import bind_auto_source, bind_local_recovery_pair
from ...data.assistant_publish_pg import CheckedDelivery, _fresh_source, _persist_verified
from ...data.auto_chat_turns_pg import _fp
from ...data.activity import record
from ...routes.v2.assistant import request_start_monotonic
from ...routes.v2.pg_chat import save_turn, thread
from .gemini_main_auto import intent_for, _body_matches, _checked_local_assessment
from .axforge_public_bootstrap import ProductionPublicService, PGPublicWriter, _value, public_pins
from .axforge_public_delivery import ReviewedSource, PublicOutcome, Marked, PriorAdmission, compile_public_wire, deliver_public
from .axforge_public_local_excerpt import KNOWN_INVALID, KNOWN_CANCELLED
from .axforge_public_notice import DIGEST, VERSION
from .axforge_public_policy import RECIPIENT, MODEL
from .timing import CANONICAL_CF_REQUEST_SECONDS

GATE="SMARTCAMPUS_AUTO_PUBLIC_ROUTING"
MODE="reviewed-public-fallback-v1"
SKIP_CODES=frozenset(("assistant_disabled","assistant_unavailable","assistant_provider_limit",
                      "assistant_provider_minute_limit","assistant_provider_daily_limit","assistant_personal_budget_limit"))
_INTENTS={"overview":"summary","outline":"summary","objective":"objective",
          "grading":"assessment","deadlines":"submission","deliverable":"deliverable"}


class Decision(Enum):
    LOCAL_ALLOWED="definite_no_ax_claim"
    HELD="claimed_or_ambiguous"  # status only; no other sender/local writer
    COMMITTED="same_parent_completed"


def public_intent(payload):
    if payload.include_recent_context is not False:
        return None
    return _INTENTS.get(intent_for(payload.locale,payload.question,public_aliases=True))


class AutoPublicWriter(PGPublicWriter):
    def __init__(self,*args,pin,payload,body,parent_key,**kwargs):
        super().__init__(*args,**kwargs)
        if not _body_matches(pin,payload,body,parent_key):
            raise ValueError("auto_public_parent_mismatch")
        self.pin,self.payload,self.body,self.parent_key=pin,payload,body,parent_key

    def _parent_current(self,db):
        if self.s.env.get(GATE)!=MODE:
            return False
        row=db.execute("SELECT smartcampus_private.auto_axforge_parent_current(%s) AS ok",
                       (self.source.operation,)).fetchone()
        return row=={"ok":True}

    async def prior_admission(self,source):
        if self.s.env.get(GATE)!=MODE or source is not self.source or not self.s.positive_enabled():
            return PriorAdmission("unavailable",self.source.operation)
        row=await run_in_threadpool(self.s.one,self.actor,
            "SELECT smartcampus_private.auto_axforge_prior_admission(%s,%s) AS state",
            (source.operation,self.params))
        return PriorAdmission(_value(row,"state"),source.operation)

    async def mark_public(self,source,grant,wire):
        if (self.s.env.get(GATE)!=MODE or not self.s.positive_enabled() or source is not self.source
                or grant is not self.x.grant or wire!=self.wire):
            return "route_unverified"
        row=await run_in_threadpool(self.s.one,self.actor,
            "SELECT * FROM smartcampus_private.auto_axforge_mark_public(%s,%s,%s,%s,%s)",
            (source.operation,self.params,wire.digest,wire.input_ceiling,wire.output_ceiling))
        if _value(row,"result")!="newly_marked":
            return _value(row,"result")
        return Marked(source.operation,row["receipt"],source.source_fingerprint,source.accept_epoch,wire.digest,
                      grant.approval_sha,row["launch_not_after"])

    async def live_public(self,source,grant,mark):
        if self.s.env.get(GATE)!=MODE:
            return False
        # Exact native live_axforge_public now checks bridge + actual wire
        # authorization inside one committed transaction, for all callers.
        return await super().live_public(source,grant,mark)

    def _persist_checked(self,db,source,live,result,answer):
        # Wire was compiled solely from fixed canonical public intent and
        # immutable reviewed sections. The original user text stays here,
        # and the canonical linked pair is published exactly once.
        p=self.pin
        if (source.thread,source.document,live.fingerprint)!=(p.thread,p.document,p.source_fingerprint):
            raise ValueError("auto_public_source_changed")
        checked=CheckedDelivery("axforge",MODEL,result.input_tokens,result.output_tokens,
                                live.fingerprint,p.child_fingerprint,answer)
        with bind_auto_source(p):
            return _persist_verified(db,actor=self.actor,key=p.child,thread=p.thread,payload=self.payload,
                                     source=live,checked=checked,witnessed_metadata=True)

    def close_local(self):
        """Native terminal proof + same-source local assessment in one tx.

        Unknown/inflight Ax remains held; no generic CF recovery can publish
        against a bridge. A settled failure retains exact external accounting.
        """
        from ...data.auto_chat_assessment_pg import evaluate_local
        from ...data.assistant_local_fallback import _LABEL
        p=self.pin
        with self.s.tx(self.actor,consent=True) as db:
            db.execute("SET LOCAL statement_timeout='4s'")
            close=db.execute("SELECT smartcampus_private.close_auto_axforge_local(%s) AS budget",
                             (self.source.operation,)).fetchone()
            budget=_value(close,"budget")
            if budget not in ("local_zero","external_metered"):
                return False
            source=_fresh_source(db,self.actor,p.thread,p.document)
            if source.fingerprint!=p.source_fingerprint or source.coverage!="manifest_verified":
                raise ValueError("auto_public_local_scope_changed")
            active=thread(db,self.actor,p.thread)
            assessed=evaluate_local(db,self.actor,active,self.body)
            if (assessed.document_id!=p.document or assessed.source_fingerprint!=p.source_fingerprint
                    or not assessed.external_eligible):
                raise ValueError("auto_public_local_assessment_changed")
            if assessed.outcome=="not_found" and assessed.result is None:
                # Native closure is positive, but no verified evidence.
                changed=db.execute("""UPDATE smartcampus_private.auto_chat_turns
                  SET state='rejected',error_code='auto_no_evidence',next_action='new_question',budget=%s
                  WHERE owner_key=%s AND id=%s AND thread_id=%s AND child_key=%s AND document_id=%s
                    AND child_fingerprint=%s AND source_fingerprint=%s AND fingerprint=%s AND request_key=%s
                    AND state='generating' AND route='external' AND check_until>clock_timestamp()""",
                    ("none" if budget=="local_zero" else budget,p.owner,p.turn,p.thread,p.child,p.document,
                     p.child_fingerprint,p.source_fingerprint,_fp(p.thread,self.body),self.parent_key))
                if changed.rowcount!=1:
                    raise RuntimeError("auto_public_local_conflict")
                return True
            result,rows=_checked_local_assessment(assessed,source,self.payload.locale)
            result={**result,"text":_LABEL[result["locale"]]+"\n"+result["text"]}
            saved=save_turn(db,self.actor,p.thread,self.payload,result,rows,include_user_id=True)
            if not bind_local_recovery_pair(db,p,saved["user_id"],saved["id"],budget):
                raise RuntimeError("auto_public_local_conflict")
            record(db,self.actor,p.child,"user_messages"); record(db,self.actor,p.child,"assistant_messages")
            record(db,self.actor,saved["id"],"grounded_chat")
        return True


async def attempt(service,actor,pin,payload,body,parent_key,error):
    if error not in SKIP_CODES or not _body_matches(pin,payload,body,parent_key):
        return Decision.HELD
    intent=public_intent(payload)
    if intent is None or service.env.get(GATE)!=MODE or not service.positive_enabled():
        return Decision.LOCAL_ALLOWED
    started=service.mono()
    entry=request_start_monotonic.get()
    claim_started=False
    try:
        x=await run_in_threadpool(service.current,actor,pin.thread)
        if (x is None or x.guard is None or type(_value(x.row,"consent_epoch")) is not int
                or _value(x.row,"consent_notice_sha")!=DIGEST
                or _value(x.row,"document_id")!=pin.document
                or _value(x.row,"source_fingerprint")!=pin.source_fingerprint):
            return Decision.LOCAL_ALLOWED
        enable_long=(x.grant.long_budget and service.env.get("SMARTCAMPUS_ASSISTANT_AXFORGE_PUBLIC_LONG_GATE")=="reviewed-public-long-v1")
        deadline=min(started+(63 if enable_long else 26),
                     (min(started,entry) if type(entry) in (int,float) else started)+CANONICAL_CF_REQUEST_SECONDS)
        preliminary=ReviewedSource(UUID(actor),pin.document,pin.thread,pin.child,pin.source_fingerprint,
            _value(x.row,"edition_id"),_value(x.row,"canonical_sections"),RECIPIENT,VERSION,
            x.row["consent_epoch"],False,False)
        wire=compile_public_wire(x.grant,preliminary,intent=intent,language=payload.locale,
                                 long_budget_verified=enable_long)
        if wire is None or deadline-service.mono()<wire.response_seconds+4:
            return Decision.LOCAL_ALLOWED
        if not service.positive_enabled() or service.env.get(GATE)!=MODE:
            return Decision.LOCAL_ALLOWED
        # Atomic native bridge, exact same Auto owner/thread/source/request,
        # older CF receipt retained, no Gemini or other prior debit/hold.
        claim_started=True
        row=await run_in_threadpool(service.one,actor,
          "SELECT * FROM smartcampus_private.claim_auto_axforge_public(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
          (pin.turn,pin.thread,pin.child,pin.document,pin.source_fingerprint,pin.child_fingerprint,
           parent_key,_fp(pin.thread,body),sha256(payload.question.encode("utf-8")).hexdigest(),intent,payload.locale,error,Jsonb(x.guard)),consent=True)
        if type(row) is not dict:
            return Decision.HELD
        if row.get("result")=="bridge_unavailable" and all(row.get(k) is None for k in
             ("operation_id","operation_key","document_id","source_fingerprint","edition_id","canonical_sections","consent_epoch")):
            return Decision.LOCAL_ALLOWED
        if row.get("result")!="newly_claimed":
            return Decision.HELD
        op,key=row.get("operation_id"),row.get("operation_key")
        if type(op) is not UUID or type(key) is not UUID or not op.int or not key.int:
            return Decision.HELD
        if any(_value(row,k)!=_value(x.row,k) for k in
                ("document_id","source_fingerprint","edition_id","canonical_sections","consent_epoch")):
            return Decision.HELD   # claimed but no proof of normal deployment
        source=replace(preliminary,operation=op)
        writer=AutoPublicWriter(service,actor,key,source,x,wire,intent,payload.locale,deadline,
              pin=pin,payload=payload,body=body,parent_key=parent_key)
        def platform_current(*_):
            return (service.env.get(GATE)==MODE and service.platform(x.identity) is True
                    and service.now()<min(x.guard["base_expires"],x.guard["ax_expires"]))
        outcome=await deliver_public(service.env,source,x.grant,intent=intent,language=payload.locale,
            native=writer,platform_current=platform_current,request_deadline=deadline,
            long_budget_verified=enable_long,clock=service.now,mono=service.mono)
        if type(outcome) is PublicOutcome and outcome.result in ("grounded","partial"):
            return Decision.COMMITTED  # canonical history/parent witness already committed
        if type(outcome) is PublicOutcome and (writer.local_terminal in (KNOWN_INVALID,KNOWN_CANCELLED)
                or outcome.result=="discarded"):
            if await run_in_threadpool(writer.close_local):
                return Decision.COMMITTED
        return Decision.HELD
    except Exception:
        return Decision.HELD if claim_started else Decision.LOCAL_ALLOWED


def try_main_axforge(*,actor,pin,payload,body,parent_key,error):
    # Synchronous FastAPI worker; anyio from_thread preserves request ContextVars.
    # Never start a separate browser/client request or retry after ambiguous ACK.
    if (os.getenv(GATE)!=MODE or os.getenv("VERCEL")!="1" or os.getenv("VERCEL_ENV")!="production"
            or os.getenv("VERCEL_TARGET_ENV")!="production" or error not in SKIP_CODES
            or public_intent(payload) is None):
        return Decision.LOCAL_ALLOWED
    try:
        service=ProductionPublicService(os.environ,public_pins())
    except Exception:
        return Decision.LOCAL_ALLOWED
    try:
        return run(partial(attempt,service,actor,pin,payload,body,parent_key,error))
    except Exception:
        return Decision.HELD
