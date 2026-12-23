"""Exact production public AxForge composer and native transaction adapter.

No override of the Cloudflare resolver, native quota/wakeup, or Groq writer.
The bundled AxForge-public keys are empty until separately authorized. A
mounted route can read/revoke a prior scope while positive issuance is closed.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import UUID
import time
import re

from psycopg import Error as PgError
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from ...data.assistant_publish_pg import CheckedDelivery, _fresh_source, _load_saved, _persist_verified
from ...data.workspace_pg import transaction
from ...routes.v2.assistant import AssistantFailure, AssistantQuestion, AssistantMessage
from .axforge_public_delivery import (GATE, MODE, MODEL, Marked, PriorAdmission, PublicOutcome, ReviewedSource,
    compile_public_wire, deliver_public, prepare_public_history)
from .axforge_public_notice import DIGEST, VERSION
from .axforge_public_policy import BOUNDED, ONE_SHOT, DIRECT, RECIPIENT, _digest, verify_public_policy
from .phase2_axforge_authority import load_public_review_pins as load_preview_pins
from .production_bootstrap import _PINS, _TOKENS, _public_keys, resolve_production
from .vercel_identity import verify_vercel_identity
from .release_capsule import PinnedPublicKey, _unique_pairs

_PUBLIC_PINS=Path(__file__).with_name("axforge_public_production_pins.json")
_KID=re.compile(r"axforge-public-v1-(?:issue|revoke)-[a-z0-9._-]{1,44}\Z",re.ASCII)
_SAFE_CLAIMS={
    "already_marked":"send_pending","operation_pending":"send_pending","already_pending":"send_pending",
    "send_pending":"send_pending","operation_conflict":"send_pending","cancelled":"unavailable_before_mark",
    "assistant_daily_limit":"assistant_daily_limit","assistant_rate_limit":"assistant_rate_limit",
    "personal_window_refresh":"personal_window_refresh","capacity_unverified":"capacity_unverified",
    "route_unverified":"route_unverified","both_unavailable_before_any_mark":"unavailable_before_mark",
    "primary_available":"unavailable_before_mark","primary_unverified":"unavailable_before_mark",
}
_LABELS={
    "en":{"summary":"Find excerpts from the public syllabus","objective":"Find public syllabus objectives",
          "assessment":"Find public syllabus grading","submission":"Find public syllabus deadlines","deliverable":"Find the public syllabus final deliverable"},
    "ru":{"summary":"Найти выдержки из открытого силлабуса","objective":"Найти цели курса в открытом силлабусе",
          "assessment":"Найти правила оценивания в открытом силлабусе","submission":"Найти сроки в открытом силлабусе",
          "deliverable":"Найти итоговую работу в открытом силлабусе"},
    "kk":{"summary":"Ашық силлабус үзінділерін табу","objective":"Ашық силлабустан курс мақсаттарын табу",
          "assessment":"Ашық силлабустан бағалау ережелерін табу","submission":"Ашық силлабустан мерзімдерді табу",
          "deliverable":"Ашық силлабустан қорытынды жұмысты табу"},
}


def public_pins(path=_PUBLIC_PINS):
    """Bundled immutable public keys only. Cross-purpose raw reuse closes issuance."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from jwt.utils import base64url_decode,base64url_encode
    import json
    doc=json.loads(path.read_text(encoding="ascii"),object_pairs_hook=_unique_pairs)
    if (type(doc) is not dict or doc.keys()!={"schema","keys"} or doc["schema"]!="axforge-public-production-review-v1"
        or type(doc["keys"]) is not list or len(doc["keys"])>4):
        raise ValueError("invalid_public_pins")
    _, other=_public_keys(_PINS)
    prev=load_preview_pins(other_release_pins=other)
    raw={x.public_key.public_bytes_raw() for x in (*other.values(),*prev.values())}
    pins={}
    for item in doc["keys"]:
        if (type(item) is not dict or item.keys()!={"kid","purpose","public_key","valid_from","valid_until"}
            or type(item["kid"]) is not str or not _KID.fullmatch(item["kid"]) or item["kid"] in pins
            or item["purpose"] not in ("issue","revoke") or not item["kid"].startswith("axforge-public-v1-"+item["purpose"]+"-")
            or type(item["valid_from"]) is not int or type(item["valid_until"]) is not int
            or not 0<item["valid_from"]<item["valid_until"]<=item["valid_from"]+31*86400
            or type(item["public_key"]) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{43}",item["public_key"])):
            raise ValueError("invalid_public_pins")
        decoded=base64url_decode(item["public_key"].encode("ascii"))
        if (len(decoded)!=32 or decoded==b"\0"*32 or decoded in raw or
            base64url_encode(decoded).decode("ascii")!=item["public_key"]):
            raise ValueError("invalid_public_pins")
        pins[item["kid"]]=PinnedPublicKey(item["purpose"],Ed25519PublicKey.from_public_bytes(decoded),
                                          item["valid_from"],item["valid_until"])
        raw.add(decoded)
    if pins and {p.purpose for p in pins.values()}!={"issue","revoke"}:
        raise ValueError("invalid_public_pins")
    return pins


@dataclass(frozen=True,slots=True)
class Bound:
    revoke_guard: dict = field(repr=False)
    guard: dict | None = field(repr=False)
    row: Mapping | None = field(repr=False)
    grant: object | None = field(repr=False)
    identity: object = field(repr=False)


def _value(row,field):
    return None if row is None else row.get(field)


class ProductionPublicService:
    def __init__(self,env,pins,*,tx=transaction,resolver=resolve_production,now=time.time,mono=time.monotonic,
                 platform=None):
        self.env,self.pins,self.tx,self.resolver,self.now,self.mono=env,pins,tx,resolver,now,mono
        self.platform=platform if platform is not None else self._verify_platform

    @staticmethod
    def _verify_platform(identity):
        candidates=_TOKENS.get()
        if len(candidates)!=1:
            return False
        keys,_=_public_keys(_PINS)
        return verify_vercel_identity(candidates[0],expected=identity,public_keys=keys) is identity

    def one(self,actor,sql,args,*,consent=True):
        with self.tx(actor,consent=consent) as db:
            db.execute("SET LOCAL statement_timeout='1400ms'")
            return db.execute(sql,args).fetchone()

    def current(self,actor,thread):
        try:
            resolver=self.resolver(self.env,actor,ordinary_only=True)
            if resolver is None or resolver._verified_host() is None:
                return None
            expected=resolver._expected
            revoke=resolver._current(actor,"revoke")
            if revoke is None:
                return None
            rev=dict(dpl=expected.vercel_deployment_id,sha=expected.git_sha,ref=expected.production_supabase_ref,
                     base_revoke=revoke.capsule.sequence)
            row=self.one(actor,"""SELECT * FROM smartcampus_private.read_axforge_public_scope(%s,%s,%s,%s)""",
                         (thread,rev["dpl"],rev["sha"],rev["ref"]),consent=False)
            if not row or not self.pins:
                return Bound(rev,None,row,None,expected)
            base=resolver.personal_marker_pin(actor)
            if base is None or base.revoke_sequence!=rev["base_revoke"]:
                return Bound(rev,None,row,None,expected)
            grant=verify_public_policy(self.env,expected=expected,public_policy_keys=self.pins,
                manifest=_value(row,"manifest"),capsule=_value(row,"issue_capsule"),sequence=_value(row,"ax_issue"),
                revoke_capsule=_value(row,"revoke_capsule"),revoke_sequence=_value(row,"ax_revoke"),now=self.now)
            if (grant is None or grant.funding_mode not in (ONE_SHOT,BOUNDED) or grant.delivery_mode!=DIRECT
                or grant.notice_sha!=DIGEST or grant.wire_model!="qwen3.8-27b"
                or _value(row,"edition_id")!=grant.edition or not _digest(_value(row,"source_fingerprint"))):
                return Bound(rev,None,row,None,expected)
            guard=dict(rev,base_issue=base.issue_sequence,base_expires=base.expires_at,ax_issue=grant.authority_sequence,
                       ax_revoke=grant.revoke_sequence,ax_expires=grant.expires_at,approval_sha=grant.approval_sha,notice_sha=DIGEST)
            if any(type(guard[k]) is not int for k in ("base_issue","base_expires","ax_issue","ax_revoke","ax_expires")):
                return Bound(rev,None,row,None,expected)
            return Bound(rev,guard,row,grant,expected)
        except Exception:
            return None

    async def scope_status(self,actor,thread):
        x=await run_in_threadpool(self.current,actor,thread)
        if x is None or x.row is None:
            return None
        safe_scope=x.grant is not None
        available=await self.positive_available(actor,thread,x.guard) if safe_scope else False
        accepted=safe_scope and type(_value(x.row,"consent_epoch")) is int
        mode=x.grant.funding_mode if safe_scope and x.grant.funding_mode in (ONE_SHOT,BOUNDED) else "closed"
        return available,accepted,_value(x.row,"withdrawable") is True,mode

    async def positive_available(self,actor,thread,guard):
        try:
            result=await run_in_threadpool(self.one,actor,
                "SELECT smartcampus_private.axforge_public_admission_available(%s,%s) AS available",
                (thread,Jsonb(guard)),consent=True)
            return _value(result,"available") is True
        except Exception:
            return False

    async def save_consent(self,actor,thread,key,accepted):
        x=await run_in_threadpool(self.current,actor,thread)
        if (x is None or type(accepted) is not bool
            or (accepted and (not x.guard or not await self.positive_available(actor,thread,x.guard)))):
            return False
        guard=x.guard if accepted else x.revoke_guard
        r=await run_in_threadpool(self.one,actor,"SELECT smartcampus_private.write_axforge_public_consent(%s,%s,%s,%s) AS result",
                                 (thread,key,accepted,Jsonb(guard)),consent=accepted)
        return _value(r,"result")==("accepted" if accepted else "revoked")

    async def public_message(self,actor,thread,key,intent,language):
        if language not in _LABELS or intent not in _LABELS[language]:
            return PublicOutcome("disabled")
        started=self.mono()
        x=await run_in_threadpool(self.current,actor,thread)
        if x is None or x.guard is None or type(_value(x.row,"consent_epoch")) is not int:
            return PublicOutcome("disabled")
        enable_long=(x.grant.long_budget and self.env.get("SMARTCAMPUS_ASSISTANT_AXFORGE_PUBLIC_LONG_GATE")=="reviewed-public-long-v1")
        deadline=started+(63 if enable_long else 26)
        # Provisional operation uses this request key solely to prepare exact
        # bytes. Neither key/actor/IDs enter the public wire or grant. Failures
        # here must not reserve the ordinary Assistant's shared active slot.
        preliminary=ReviewedSource(UUID(actor),_value(x.row,"document_id"),thread,key,_value(x.row,"source_fingerprint"),
            _value(x.row,"edition_id"),_value(x.row,"canonical_sections"),RECIPIENT,VERSION,x.row["consent_epoch"],False,False)
        wire=compile_public_wire(x.grant,preliminary,intent=intent,language=language,long_budget_verified=enable_long)
        if wire is None or deadline-self.mono()<wire.response_seconds+4:
            return PublicOutcome("unavailable_before_mark")
        row=await run_in_threadpool(self.one,actor,
            "SELECT * FROM smartcampus_private.claim_axforge_public_operation(%s,%s,%s,%s,%s)",
            (thread,key,intent,language,Jsonb(x.guard)))
        label=_value(row,"result")
        if label=="saved":
            return await run_in_threadpool(self.replay,actor,thread,key,_value(row,"operation_id"),x.guard)
        if label!="newly_claimed":
            return PublicOutcome(_SAFE_CLAIMS.get(label,"send_pending"))
        operation=_value(row,"operation_id")
        if type(operation) is not UUID or not operation.int:
            return PublicOutcome("send_pending")  # do not close an unproven claim
        if any(_value(row,k)!=_value(x.row,k) for k in
                ("document_id","source_fingerprint","edition_id","canonical_sections","consent_epoch")):
            closed=await self.cancel_before_mark(actor,operation,x.guard)
            return PublicOutcome("unavailable_before_mark" if closed=="cancelled" else "send_pending")
        source=replace(preliminary,operation=operation)
        writer=PGPublicWriter(self,actor,key,source,x,wire,intent,language,deadline)

        def platform_check(*_):
            return (self.platform(x.identity) is True and
                    self.now()<min(x.guard["base_expires"],x.guard["ax_expires"]))
        # The signed grant is immutable; the native live check locks the real
        # latest epoch/source/account immediately before each write. Separately
        # reverify the Vercel OIDC token in-process, not four PG connections.
        return await deliver_public(self.env,source,x.grant,intent=intent,language=language,native=writer,
            platform_current=platform_check,request_deadline=deadline,long_budget_verified=enable_long,
            clock=self.now,mono=self.mono)

    async def cancel_before_mark(self,actor,operation,guard):
        row=await run_in_threadpool(self.one,actor,
             "SELECT smartcampus_private.cancel_axforge_public_unmarked(%s,%s) AS state",
             (operation,Jsonb(guard)),consent=False)
        return _value(row,"state")

    def replay(self,actor,thread,key,operation,guard):
        if type(operation) is not UUID:
            return PublicOutcome("send_pending")
        with self.tx(actor,consent=True) as db:
            db.execute("SET LOCAL statement_timeout='1500ms'")
            r=db.execute("SELECT smartcampus_private.read_axforge_public_result(%s,%s,%s,%s) AS message_id",
                         (thread,key,operation,Jsonb(guard))).fetchone()
            mid=_value(r,"message_id")
            if type(mid) is not UUID:
                return PublicOutcome("send_pending")
            saved=_load_saved(db,actor,thread,mid)
            if saved.provider!="axforge" or saved.model!=MODEL or saved.outcome not in ("grounded","partial"):
                return PublicOutcome("send_pending")
            return PublicOutcome(saved.outcome,saved)


class _ProvenPublicationRollback(Exception):
    """Thrown inside a live DB transaction to ensure all partial writes roll back."""


_NATIVE_PUBLICATION_DENIALS=frozenset(("axforge_public_publication_held","axforge_public_new_own_message_required",
    "axforge_public_citation_witness_failed","axforge_public_finalization_required"))


class PGPublicWriter:
    """Native calls checked and committed individually; each is trusted SQL."""
    def __init__(self,service,actor,key,source,bound,wire,intent,language,deadline):
        self.s,self.actor,self.key,self.source,self.x,self.wire,self.intent,self.language,self.deadline=(
            service,actor,key,source,bound,wire,intent,language,deadline)
        self.params=Jsonb(bound.guard)

    async def cancel_before_mark(self,source):
        if source is not self.source:
            return "route_unverified"
        return await self.s.cancel_before_mark(self.actor,source.operation,self.x.guard)

    async def prior_admission(self,source):
        row=await run_in_threadpool(self.s.one,self.actor,
            "SELECT smartcampus_private.prior_axforge_public_admission(%s,%s) AS state",
            (source.operation,self.params))
        return PriorAdmission(_value(row,"state"),source.operation)

    async def mark_public(self,source,grant,wire):
        if source is not self.source or grant is not self.x.grant or wire!=self.wire:
            return "route_unverified"
        r=await run_in_threadpool(self.s.one,self.actor,
            "SELECT * FROM smartcampus_private.mark_axforge_public(%s,%s,%s,%s,%s)",
            (source.operation,self.params,wire.digest,wire.input_ceiling,wire.output_ceiling))
        if _value(r,"result")!="newly_marked":
            return _value(r,"result")
        return Marked(source.operation,r["receipt"],source.source_fingerprint,source.accept_epoch,wire.digest,
                      grant.approval_sha,r["launch_not_after"])

    async def live_public(self,source,grant,mark):
        row=await run_in_threadpool(self.s.one,self.actor,
            "SELECT smartcampus_private.live_axforge_public(%s,%s,%s,%s) AS ok",
            (source.operation,mark.receipt,self.params,mark.wire_digest))
        return _value(row,"ok") is True

    def _account(self,source,mark,kind,i,o,latency):
        row=self.s.one(self.actor,"SELECT smartcampus_private.settle_axforge_public(%s,%s,%s,%s,%s,%s) AS state",
                       (source.operation,mark.receipt,kind,i,o,latency),consent=False)
        state=_value(row,"state")
        return PublicOutcome(state if state in ("invalid","uncertain","discarded") else "send_pending")

    async def finish_public(self,source,grant,mark,result,latency):
        if not result.citations:
            return await run_in_threadpool(self._account,source,mark,result.outcome,result.input_tokens,result.output_tokens,latency)
        # Only a definitely unpublishable pre-write state can be separately
        # accounted. A DB exception/unknown commit gets no second write.
        try:
            public=await run_in_threadpool(self._publish,source,mark,result,latency)
        except _ProvenPublicationRollback:
            public=None
        if public is not None:
            return public
        return await run_in_threadpool(self._account,source,mark,"discarded",result.input_tokens,result.output_tokens,latency)

    def _publish(self,source,mark,result,latency):
        left=min(4000,int((self.deadline-self.s.mono())*1000))
        if left<=0:
            return None
        with self.s.tx(self.actor,consent=True) as db:
            db.execute("SELECT set_config('statement_timeout',%s,true)",(str(left)+"ms",))
            r=db.execute("SELECT smartcampus_private.public_axforge_publication_scope(%s,%s,%s,%s) AS ok",
                         (source.operation,mark.receipt,self.params,mark.wire_digest)).fetchone()
            if _value(r,"ok") is not True:
                return None
            try:
                # The generic strict RPC is synthetic-only. The already-held
                # native public witness above pins the real PDF extraction
                # proof/edition; this reconstructs the complete manifest and
                # original quoted chunk offsets without changing that scope.
                live=_fresh_source(db,self.actor,source.thread,source.document)
            except AssistantFailure:
                return None
            answer=prepare_public_history(result,source,self.wire,live,self.language)
            if not answer:
                return None
            checked=CheckedDelivery("axforge",MODEL,result.input_tokens,result.output_tokens,live.fingerprint,"",answer)
            payload=AssistantQuestion(question=_LABELS[self.language][self.intent],locale=self.language,document_id=str(source.document))
            meta=_persist_verified(db,actor=self.actor,key=self.key,thread=source.thread,payload=payload,
                                   source=live,checked=checked,witnessed_metadata=True)
            try:
                ack=db.execute("SELECT smartcampus_private.complete_axforge_public(%s,%s,%s,%s,%s,%s,%s,%s,%s) AS result",
                    (source.operation,mark.receipt,UUID(meta["id"]),self.params,mark.wire_digest,result.outcome,
                                        result.input_tokens,result.output_tokens,latency)).fetchone()
            except PgError as exc:
                if exc.sqlstate=="42501" and exc.diag.message_primary in _NATIVE_PUBLICATION_DENIALS:
                    raise _ProvenPublicationRollback() from None
                raise
            if type(ack) is not dict or _value(ack,"result")!=result.outcome:
                raise _ProvenPublicationRollback()
            saved=_load_saved(db,self.actor,source.thread,meta["id"])
            if type(saved) is not AssistantMessage or saved.provider!="axforge" or saved.model!=MODEL or saved.outcome!=result.outcome:
                raise ValueError("public_axforge_canonical_receipt_missing")
            return PublicOutcome(saved.outcome,saved)


def bind_public_axforge(api,env):
    """Optional production mount. Missing provider pins leave issue closed."""
    if env.get(GATE)!=MODE:
        return False
    try:
        picks=public_pins()
    except Exception:
        picks={}
    from ...routes.v2.assistant_public_axforge import install_public_axforge_router
    return install_public_axforge_router(api,env,ProductionPublicService(env,picks))
