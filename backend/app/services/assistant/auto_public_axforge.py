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
from .gemini_main_auto import intent_for, _body_matches
from .axforge_public_bootstrap import ProductionPublicService, PGPublicWriter, _value, public_pins
from .axforge_public_delivery import ReviewedSource, PublicOutcome, Marked, PriorAdmission, compile_public_wire, deliver_public
from .axforge_public_local_excerpt import KNOWN_INVALID, KNOWN_CANCELLED
from .axforge_public_notice import DIGEST, VERSION
from .axforge_public_policy import RECIPIENT, MODEL
from .timing import CANONICAL_CF_REQUEST_SECONDS

GATE="SMARTCAMPUS_AUTO_PUBLIC_ROUTING"
MODE="reviewed-public-fallback-v1"
# The common selector can be on for another reviewed public lane. It must
# never implicitly opt Auto into AxForge. The dedicated public gate, signed
# scope, consent and native writer checks remain independently mandatory.
AUTO_GATE="SMARTCAMPUS_AUTO_AXFORGE_FALLBACK"
AUTO_MODE="reviewed-public-axforge-v1"


def auto_enabled(env):
    return (env.get(GATE)==MODE and env.get(AUTO_GATE)==AUTO_MODE
            and env.get("VERCEL")=="1"
            and env.get("VERCEL_ENV")==env.get("VERCEL_TARGET_ENV")=="production")


# Read only: an uninstalled/partially installed held bridge is a known
# pre-claim skip, not a stranded generating parent. This check grants no
# authority. The exact native claim, mark and wire fences still decide.
_BRIDGE_READY_SQL="""
SELECT (
    NOT EXISTS (
        SELECT 1 FROM (VALUES
            ('smartcampus_private.claim_auto_axforge_public(uuid,uuid,uuid,uuid,text,text,uuid,text,text,text,text,text,jsonb)'),
            ('smartcampus_private.auto_axforge_parent_current(uuid)'),
            ('smartcampus_private.auto_axforge_prior_admission(uuid,jsonb)'),
            ('smartcampus_private.auto_axforge_mark_public(uuid,jsonb,text,integer,integer)'),
            ('smartcampus_private.close_auto_axforge_local(uuid)'),
            ('smartcampus_private.cancel_axforge_public_unmarked(uuid,jsonb)'),
            ('smartcampus_private.live_axforge_public(uuid,uuid,jsonb,text)'),
            ('smartcampus_private.settle_axforge_public(uuid,uuid,text,integer,integer,integer)'),
            ('smartcampus_private.public_axforge_publication_scope(uuid,uuid,jsonb,text)'),
            ('smartcampus_private.complete_axforge_public(uuid,uuid,uuid,jsonb,text,text,integer,integer,integer)')
        ) v(signature)
        LEFT JOIN pg_catalog.pg_proc p ON p.oid=pg_catalog.to_regprocedure(v.signature)
        WHERE p.oid IS NULL OR NOT coalesce(pg_catalog.has_function_privilege(p.oid,'EXECUTE'),false)
    ) AND NOT EXISTS (
        SELECT 1 FROM (VALUES
            ('smartcampus_private.assistant_operations','auto_public_bridge_success','check_success'),
            ('smartcampus_private.assistant_operations','auto_public_bridge_cf_retired','no_cf_reopen'),
            ('smartcampus_private.assistant_attempts','auto_public_bridge_no_cf_attempt','no_cf_attempt'),
            ('smartcampus_private.axp_charge','auto_public_bridge_mark','check_mark'),
            ('smartcampus_private.auto_chat_turns','auto_public_bridge_local_guard','parent_update'),
            ('smartcampus_private.auto_chat_turns','auto_public_bridge_external_parent','check_parent_external'),
            ('smartcampus_private.auto_chat_turns','auto_public_bridge_question_pin','keep_question'),
            ('sc_auto_public_bridge.turn','auto_public_bridge_local_close','check_local_close')
        ) v(relation_name,trigger_name,function_name)
        WHERE NOT EXISTS (
            SELECT 1 FROM pg_catalog.pg_trigger t
            JOIN pg_catalog.pg_class c ON c.oid=t.tgrelid
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            JOIN pg_catalog.pg_proc f ON f.oid=t.tgfoid
            JOIN pg_catalog.pg_namespace fn ON fn.oid=f.pronamespace
            WHERE fn.nspname='sc_auto_public_bridge' AND f.proname=v.function_name
              AND n.nspname||'.'||c.relname=v.relation_name
              AND t.tgname=v.trigger_name AND t.tgenabled IN ('O','A')
        )
    )
) AS ok
"""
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


def _checked_terminal_local_assessment(assessed,source,locale):
    """Validate fresh local evidence after native Ax closure, not egress.

    Eligibility may change after the original child. Preserve exact manifest,
    owned source, locale, unique literal citations and the native terminal
    budget without demanding a fresh external admission.
    """
    from ...data.auto_chat_assessment_pg import LocalAssessment, _verified_local
    if (type(assessed) is not LocalAssessment or assessed.outcome not in ("complete","partial")
            or assessed.document_id!=source.document_id
            or assessed.source_fingerprint not in (None,source.fingerprint)
            or source.coverage!="manifest_verified" or locale not in ("en","ru","kk")):
        raise ValueError("auto_public_local_assessment_changed")
    result=assessed.result
    rows=tuple(dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),
                    page_or_section=span.locator,quote=span.excerpt) for span in source.spans)
    if (type(result) is not dict or set(result)!={"kind","text","locale","citations"}
            or result["kind"]!="grounded" or result["locale"]!=locale
            or type(result["text"]) is not str or not result["text"].strip() or assessed.rows!=rows
            or type(result["citations"]) not in (list,tuple)
            or not 1<=len(result["citations"])<=32):
        raise ValueError("auto_public_local_assessment_changed")
    by_id={row["chunk_id"]:row for row in rows}
    seen=set()
    for citation in result["citations"]:
        if type(citation) is not dict or citation.keys()!={"document_id","chunk_id","page_or_section","quote"}:
            raise ValueError("auto_public_local_citation_changed")
        quote=citation["quote"]
        chunk=citation["chunk_id"]
        row=by_id.get(chunk) if type(chunk) is str else None
        item=(chunk,quote)
        if (row is None or type(quote) is not str or not quote
                or quote not in row["quote"] or row["quote"].index(quote)!=row["quote"].rfind(quote)
                or item in seen):
            raise ValueError("auto_public_local_citation_changed")
        seen.add(item)
    if not _verified_local(result,rows):
        raise ValueError("auto_public_local_citation_changed")
    return result,rows


class AutoPublicWriter(PGPublicWriter):
    def __init__(self,*args,pin,payload,body,parent_key,**kwargs):
        super().__init__(*args,**kwargs)
        if not _body_matches(pin,payload,body,parent_key):
            raise ValueError("auto_public_parent_mismatch")
        self.pin,self.payload,self.body,self.parent_key=pin,payload,body,parent_key

    def _parent_current(self,db):
        if not auto_enabled(self.s.env):
            return False
        row=db.execute("SELECT smartcampus_private.auto_axforge_parent_current(%s) AS ok",
                       (self.source.operation,)).fetchone()
        return row=={"ok":True}

    async def prior_admission(self,source):
        if not auto_enabled(self.s.env) or source is not self.source or not self.s.positive_enabled():
            return PriorAdmission("unavailable",self.source.operation)
        row=await run_in_threadpool(self.s.one,self.actor,
            "SELECT smartcampus_private.auto_axforge_prior_admission(%s,%s) AS state",
            (source.operation,self.params))
        return PriorAdmission(_value(row,"state"),source.operation)

    async def mark_public(self,source,grant,wire):
        if (not auto_enabled(self.s.env) or not self.s.positive_enabled() or source is not self.source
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
        if not auto_enabled(self.s.env):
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

    def record_uncertain_parent(self):
        """Best-effort status only after native uncertainty was committed.

        No settlement retry, message, quota mutation or fallback writer.
        The existing native parent trigger independently requires the linked
        Ax operation to be uncertain. A lost status commit is still HELD.
        """
        p=self.pin
        with self.s.tx(self.actor,consent=False) as db:
            db.execute("SET LOCAL statement_timeout='1400ms'")
            changed=db.execute("""UPDATE smartcampus_private.auto_chat_turns
                SET state='uncertain',error_code='assistant_delivery_uncertain',
                    next_action='check_status',budget='unknown'
                WHERE owner_key=%s AND id=%s AND thread_id=%s AND child_key=%s
                  AND document_id=%s AND source_fingerprint=%s AND child_fingerprint=%s
                  AND request_key=%s AND fingerprint=%s
                  AND state='generating' AND route='external' AND question IS NOT NULL
                  AND user_message_id IS NULL AND assistant_message_id IS NULL""",
                (p.owner,p.turn,p.thread,p.child,p.document,p.source_fingerprint,
                 p.child_fingerprint,self.parent_key,_fp(p.thread,self.body)))
            return changed.rowcount==1

    def close_local(self):
        """Native terminal proof + same-source local assessment in one tx.

        Unknown/inflight Ax remains held; no generic CF recovery can publish
        against a bridge. A settled failure retains exact external accounting.
        """
        from ...data.auto_chat_assessment_pg import LocalAssessment, evaluate_local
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
            if (source.document_id!=p.document or source.fingerprint!=p.source_fingerprint
                    or source.coverage!="manifest_verified"):
                raise ValueError("auto_public_local_scope_changed")
            active=thread(db,self.actor,p.thread)
            assessed=evaluate_local(db,self.actor,active,self.body)
            if (type(assessed) is not LocalAssessment or assessed.document_id!=p.document
                    or assessed.source_fingerprint not in (None,p.source_fingerprint)):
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
            result,rows=_checked_terminal_local_assessment(assessed,source,self.payload.locale)
            result={**result,"text":_LABEL[result["locale"]]+"\n"+result["text"]}
            saved=save_turn(db,self.actor,p.thread,self.payload,result,rows,include_user_id=True)
            if not bind_local_recovery_pair(db,p,saved["user_id"],saved["id"],budget):
                raise RuntimeError("auto_public_local_conflict")
            record(db,self.actor,p.child,"user_messages"); record(db,self.actor,p.child,"assistant_messages")
            record(db,self.actor,saved["id"],"grounded_chat")
        return True


async def attempt(service,actor,pin,payload,body,parent_key,error):
    if error not in SKIP_CODES or not _body_matches(pin,payload,body,parent_key) or str(pin.owner)!=str(actor):
        return Decision.HELD
    intent=public_intent(payload)
    if intent is None or not auto_enabled(service.env) or not service.positive_enabled():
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
        if not service.positive_enabled() or not auto_enabled(service.env):
            return Decision.LOCAL_ALLOWED
        ready=await run_in_threadpool(service.one,actor,_BRIDGE_READY_SQL,(),consent=True)
        if (type(ready) is not dict or ready.get("ok") is not True
                or not auto_enabled(service.env) or not service.positive_enabled()
                or deadline-service.mono()<wire.response_seconds+4):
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
            return (auto_enabled(service.env) and service.platform(x.identity) is True
                    and service.now()<min(x.guard["base_expires"],x.guard["ax_expires"]))
        outcome=await deliver_public(service.env,source,x.grant,intent=intent,language=payload.locale,
            native=writer,platform_current=platform_current,request_deadline=deadline,
            long_budget_verified=enable_long,clock=service.now,mono=service.mono)
        if type(outcome) is PublicOutcome and outcome.result in ("grounded","partial"):
            return Decision.COMMITTED  # canonical history/parent witness already committed
        if type(outcome) is PublicOutcome and outcome.result=="uncertain":
            # Native finish acknowledged the retained unknown charge. Report
            # that immediately rather than keeping a spinner until expiry.
            # Neither this status write nor any failure may reopen delivery.
            await run_in_threadpool(writer.record_uncertain_parent)
            return Decision.HELD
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
    if (not auto_enabled(os.environ) or error not in SKIP_CODES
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
