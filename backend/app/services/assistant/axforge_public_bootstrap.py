"""Exact production public AxForge composer and native transaction adapter.

No override of the Cloudflare resolver, native quota/wakeup, or Groq writer.
Bundled owner-authorized AxForge-public keys are public verification pins only.
A mounted route can read/revoke a prior scope while positive issuance is closed.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import UUID, NAMESPACE_URL, uuid5
from hashlib import sha256
from types import SimpleNamespace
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
from .axforge_standing_base import AxStandingBase, AxStandingRevoke, GATE as STANDING_GATE, GATE_VALUE
from .standing_runtime_v2 import StandingProductionResolver, MODE as STANDING_MODE
from .axforge_public_local_excerpt import KNOWN_CANCELLED, KNOWN_INVALID, LocalPublicSaved, select_public_local_excerpt
from .axforge_public_policy import BOUNDED, ONE_SHOT, DIRECT, RECIPIENT, _digest, _pairs, ready as public_policy_ready, verify_public_policy, standing_gate_current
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
          "assessment":"Find published grading rules, without evaluating a student","submission":"Find public syllabus deadlines","deliverable":"Find the public syllabus final deliverable"},
    "ru":{"summary":"Найти выдержки из открытого силлабуса","objective":"Найти цели курса в открытом силлабусе",
          "assessment":"Найти опубликованные правила выставления оценок, без оценивания студента","submission":"Найти сроки в открытом силлабусе",
          "deliverable":"Найти итоговую работу в открытом силлабусе"},
    "kk":{"summary":"Ашық силлабус үзінділерін табу","objective":"Ашық силлабустан курс мақсаттарын табу",
          "assessment":"Студентті бағаламай, жарияланған бағалау ережелерін табу","submission":"Ашық силлабустан мерзімдерді табу",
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

    def positive_enabled(self):
        return (self.env.get(GATE)==MODE
                and self.env.get("VERCEL")=="1"
                and self.env.get("VERCEL_ENV")==self.env.get("VERCEL_TARGET_ENV")=="production"
                and self.env.get("SMARTCAMPUS_PRODUCTION_SUPABASE_REF")=="xfixvobhhzdvxajjwjlj"
                and self.env.get("SMARTCAMPUS_ASSISTANT_PERSONAL_METER_GATE")=="personal-canonical-v1"
                and (self.env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")!=STANDING_MODE
                     or self.env.get(STANDING_GATE)==GATE_VALUE))

    def revoke_authority(self,actor):
        try:
            resolver=self.resolver(self.env,actor,ordinary_only=True)
            if resolver is None or resolver._verified_host() is None:
                return None
            expected=resolver._expected
            standing=self.env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE")==STANDING_MODE
            if standing:
                if type(resolver) is not StandingProductionResolver:
                    return None
                revocation=resolver.axforge_public_revocation(actor)
                if type(revocation) is not AxStandingRevoke:
                    return None
                rev=revocation.guard()
            else:
                # No standing-to-v1 fallback, and no widening the general resolver.
                if isinstance(resolver,StandingProductionResolver):
                    return None
                revoke=resolver._current(actor,"revoke")
                if revoke is None:
                    return None
                rev=dict(dpl=expected.vercel_deployment_id,sha=expected.git_sha,ref=expected.production_supabase_ref,
                         base_revoke=revoke.capsule.sequence)
            return resolver,expected,rev,standing,revocation if standing else None
        except Exception:
            return None

    async def privacy_status(self,actor,thread):
        current=await run_in_threadpool(self.revoke_authority,actor)
        if current is None:
            return None
        row=await run_in_threadpool(self.one,actor,
            "SELECT * FROM smartcampus_private.axforge_public_privacy_status(%s,%s)",
            (thread,Jsonb(current[2])),consent=False)
        if (type(_value(row,"withdrawable")) is not bool or type(_value(row,"consent_revision")) is not int
                or not 0<=row["consent_revision"]<=9007199254740991):
            return None
        return row["withdrawable"],row["consent_revision"]

    async def privacy_withdraw(self,actor,thread,key,expected_revision):
        if type(expected_revision) is not int or not 0<=expected_revision<=9007199254740991:
            return False
        current=await run_in_threadpool(self.revoke_authority,actor)
        if current is None:
            return False
        row=await run_in_threadpool(self.one,actor,
            "SELECT smartcampus_private.write_axforge_public_consent_revision(%s,%s,false,%s,%s) AS result",
            (thread,key,Jsonb(current[2]),expected_revision),consent=False)
        result=_value(row,"result")
        return result if result=="operation_conflict" else result=="revoked"

    def current(self,actor,thread):
        if not self.positive_enabled():
            return None
        try:
            current=self.revoke_authority(actor)
            if current is None:
                return None
            resolver,expected,rev,standing,revocation=current
            row=self.one(actor,"""SELECT q.*,smartcampus_private.axforge_public_consent_revision(%s) AS consent_revision
                         FROM smartcampus_private.read_axforge_public_scope(%s,%s,%s,%s) q""",
                         (thread,thread,rev["dpl"],rev["sha"],rev["ref"]),consent=False)
            if not row or not self.pins:
                return Bound(rev,None,row,None,expected)
            if standing:
                # Positive-only, separately reviewed mount. Static withdrawal
                # stays available even if this gate or the current day is off.
                if self.env.get(STANDING_GATE)!=GATE_VALUE:
                    return Bound(rev,None,row,None,expected)
                base=resolver.axforge_public_base(actor,revocation)
                if type(base) is not AxStandingBase or base.revocation!=revocation:
                    return Bound(rev,None,row,None,expected)
                base_guard=base.guard()
            else:
                base=resolver.personal_marker_pin(actor)
                if base is None or base.revoke_sequence!=rev["base_revoke"]:
                    return Bound(rev,None,row,None,expected)
                base_guard=dict(rev,base_issue=base.issue_sequence,base_expires=base.expires_at)
            # A current V3 signed manifest never uses the old short-lease
            # path. Its separately verified native proof is current and
            # owner/source/base scoped, not an assertion of live vendor wallet.
            from . import axforge_public_standing_v3 as v3
            import json
            manifest=_value(row,"manifest")
            kwargs=dict(expected=expected,public_policy_keys=self.pins,manifest=manifest,
                capsule=_value(row,"issue_capsule"),sequence=_value(row,"ax_issue"),
                revoke_capsule=_value(row,"revoke_capsule"),revoke_sequence=_value(row,"ax_revoke"),now=self.now)
            try:
                parsed=json.loads(manifest,object_pairs_hook=_pairs) if type(manifest) is str else None
                schema=parsed.get("schema") if type(parsed) is dict else None
            except (ValueError, TypeError, UnicodeError, RecursionError):
                schema=None
            if schema==v3.SCHEMA:
                if not standing or self.env.get(v3.GATE)!=v3.VALUE:
                    return Bound(rev,None,row,None,expected)
                proof=self.one(actor,"SELECT smartcampus_private.read_axp_public_standing_v3(%s,%s) AS proof",
                               (thread,Jsonb(base_guard)),consent=True)
                grant=v3.verify_standing_policy(self.env,native=_value(proof,"proof"),**kwargs)
            else:
                grant=verify_public_policy(self.env,**kwargs)
            if (grant is None or grant.funding_mode not in (ONE_SHOT,BOUNDED) or grant.delivery_mode!=DIRECT
                or grant.notice_sha!=DIGEST or grant.wire_model!="qwen3.8-27b"
                or _value(row,"edition_id")!=grant.edition or not _digest(_value(row,"source_fingerprint"))):
                return Bound(rev,None,row,None,expected)
            if standing:
                base_guard=dict(base_guard,base_expires=grant.expires_at)
            guard=dict(base_guard,ax_issue=grant.authority_sequence,ax_revoke=grant.revoke_sequence,
                       ax_expires=grant.expires_at,approval_sha=grant.approval_sha,notice_sha=DIGEST)
            if any(type(guard[k]) is not int for k in ("base_issue","base_expires","ax_issue","ax_revoke","ax_expires")):
                return Bound(rev,None,row,None,expected)
            return Bound(rev,guard,row,grant,expected)
        except Exception:
            return None

    async def scope_status(self,actor,thread):
        x=await run_in_threadpool(self.current,actor,thread)
        if x is None or x.row is None:
            return None
        doc=_value(x.row,"document_id")
        safe_scope=standing_gate_current(self.env,x.grant) and type(doc) is UUID and bool(doc.int)
        available=await self.positive_available(actor,thread,x.guard) if safe_scope else False
        accepted=(safe_scope and type(_value(x.row,"consent_epoch")) is int
                  and _value(x.row,"consent_notice_sha")==DIGEST)
        mode=x.grant.funding_mode if safe_scope and x.grant.funding_mode in (ONE_SHOT,BOUNDED) else "closed"
        revision=_value(x.row,"consent_revision")
        if type(revision) is not int or not 0<=revision<=9007199254740991:
            return None
        return available,accepted,_value(x.row,"withdrawable") is True,mode,doc if safe_scope else None,revision

    async def positive_available(self,actor,thread,guard):
        if not self.positive_enabled(): return False
        try:
            result=await run_in_threadpool(self.one,actor,
                "SELECT smartcampus_private.axforge_public_admission_available(%s,%s) AS available",
                (thread,Jsonb(guard)),consent=True)
            return _value(result,"available") is True
        except Exception:
            return False

    async def save_consent(self,actor,thread,key,accepted,document_id=None,expected_revision=None):
        if type(accepted) is not bool:
            return False
        if expected_revision is None and accepted is False:
            expected_revision=0  # legacy withdrawal-only request
        if type(expected_revision) is not int or not 0<=expected_revision<=9007199254740991:
            return False
        if not accepted and not self.positive_enabled():
            return await self.privacy_withdraw(actor,thread,key,expected_revision) if document_id is None else False
        if accepted and not self.positive_enabled():
            return False
        x=await run_in_threadpool(self.current,actor,thread)
        # Positive votes bind the document the owner just selected. A changed
        # public edition cannot inherit a stale UI vote. Withdrawal needs no
        # currently selected or live source, even when issuance is closed.
        if (x is None or type(accepted) is not bool or (not accepted and document_id is not None)
            or (accepted and (not x.guard or type(document_id) is not UUID or not document_id.int
                or _value(x.row,"document_id") != document_id
                or not await self.positive_available(actor,thread,x.guard)))):
            return False
        guard=x.guard if accepted else x.revoke_guard
        r=await run_in_threadpool(self.one,actor,"SELECT smartcampus_private.write_axforge_public_consent_revision(%s,%s,%s,%s,%s) AS result",
                                 (thread,key,accepted,Jsonb(guard),expected_revision),consent=accepted)
        native=_value(r,"result")
        return native if native=="operation_conflict" else native==("accepted" if accepted else "revoked")

    async def public_message(self,actor,thread,key,intent,language,document_id=None):
        if (not self.positive_enabled() or language not in _LABELS or intent not in _LABELS[language]
                or type(document_id) is not UUID or not document_id.int):
            return PublicOutcome("disabled")
        started=self.mono()
        x=await run_in_threadpool(self.current,actor,thread)
        if (x is None or x.guard is None or type(_value(x.row,"consent_epoch")) is not int
                or _value(x.row,"consent_notice_sha")!=DIGEST
                or _value(x.row,"document_id")!=document_id):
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
        if not self.positive_enabled() or not standing_gate_current(self.env,x.grant):
            return PublicOutcome("disabled")
        row=await run_in_threadpool(self.one,actor,
            "SELECT * FROM smartcampus_private.claim_axforge_public_operation(%s,%s,%s,%s,%s)",
            (thread,key,intent,language,Jsonb(x.guard)))
        label=_value(row,"result")
        if label=="saved":
            if _value(row,"document_id")!=document_id:
                return PublicOutcome("send_pending")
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
        outcome = await deliver_public(self.env,source,x.grant,intent=intent,language=language,native=writer,
            platform_current=platform_check,request_deadline=deadline,long_budget_verified=enable_long,
            clock=self.now,mono=self.mono)
        # Native ACK is held only on this private, newly claimed writer
        # instance; a string from HTTP, old replay or unknown receipt alone
        # cannot produce a local excerpt or declare "not sent".
        if type(outcome) is PublicOutcome and (
                writer.local_terminal==KNOWN_INVALID and outcome.result=="invalid"
                or writer.local_terminal==KNOWN_CANCELLED and outcome.result in (
                    "assistant_daily_limit","assistant_rate_limit","personal_window_refresh",
                    "capacity_unverified","route_unverified","unavailable_before_mark")):
            try:
                local=await run_in_threadpool(self._temporary_local_excerpt,writer)
                if local is not None:
                    return local
            except Exception:
                if writer.local_save_attempted:
                    # A local transaction may have committed with a lost ACK.
                    # History lookup only; no repeat dispatch or second save.
                    return PublicOutcome("send_pending")
        return outcome

    def _temporary_local_excerpt(self, writer):
        # Same request, no second claim/quota/mark/ledger. Only a positively
        # acknowledged accounted-invalid receipt can save a local turn.
        if type(writer) is not PGPublicWriter or writer.s is not self or writer.local_terminal not in (KNOWN_INVALID,KNOWN_CANCELLED):
            return None
        x,source=writer.x,writer.source
        if (writer.actor!=str(source.actor) or type(writer.key) is not UUID or not writer.key.int
                or any(type(_value(x.row,k)) is not str or not _value(x.row,k)
                       for k in ("manifest","issue_capsule","revoke_capsule"))
                or any(type(_value(x.row,k)) is not int or _value(x.row,k)<=0 for k in ("ax_issue","ax_revoke"))):
            return None
        def still_current():
            return (self.mono()<writer.deadline and self.now()<x.guard["base_expires"]
                and public_policy_ready(self.env,x.identity,x.grant,now=self.now)
                and self.platform(x.identity) is True)
        if not x.guard or not still_current() or writer.deadline-self.mono()<0.25:
            return None
        with self.tx(writer.actor,consent=True) as db:
            limit=min(1400,int((writer.deadline-self.mono())*1000))
            if limit<=0:
                return None
            db.execute("SELECT set_config('statement_timeout',%s,true)",(str(limit)+"ms",))
            # Reuse existing local search lane namespace; no new counter.
            lane=db.execute("SELECT pg_try_advisory_xact_lock(73120,%s) AS ok",(source.thread.int%2,)).fetchone()
            if _value(lane,"ok") is not True:
                return None
            db.execute("SELECT pg_advisory_xact_lock(11706031,1)")
            def lock_base():
                if x.guard.get("base_mode")=="standing-v2-static":
                    return db.execute("SELECT smartcampus_private.axp_public_standing_local_base(%s,%s) AS ok",
                        (source.operation,Jsonb(x.guard))).fetchone()
                return db.execute("SELECT smartcampus_private.assistant_lock_release_approvals(%s,%s,%s) AS ok",
                    (x.guard["dpl"],x.guard["base_issue"],x.guard["base_revoke"])).fetchone()
            base=lock_base()
            if _value(base,"ok") is not True or not still_current():
                return None
            row=db.execute("SELECT * FROM smartcampus_private.read_axforge_public_scope(%s,%s,%s,%s)",
                (source.thread,x.guard["dpl"],x.guard["sha"],x.guard["ref"])).fetchone()
            # Existing native read locks current owned edition, consent,
            # native extraction proof and exact authority heads. Compare the
            # exact signed manifest/capsules previously verified, not a prefix.
            fields=("document_id","source_fingerprint","edition_id","canonical_sections","manifest",
                    "issue_capsule","revoke_capsule","ax_issue","ax_revoke","consent_epoch","consent_notice_sha")
            def matching(current):
                return (bool(current) and _value(current,"consent_notice_sha")==DIGEST
                    and all(_value(current,k)==_value(x.row,k) for k in fields)
                    and (_value(current,"document_id"),_value(current,"source_fingerprint"),_value(current,"edition_id"),
                         _value(current,"canonical_sections"),_value(current,"consent_epoch"))==
                        (source.document,source.source_fingerprint,source.edition,source.canonical_sections,source.accept_epoch))
            if not matching(row) or not still_current():
                return None
            live=_fresh_source(db,writer.actor,source.thread,source.document)
            local=select_public_local_excerpt(source,x.grant,live,writer.intent,writer.local_terminal)
            if local is None or not still_current() or writer.deadline-self.mono()<0.25:
                return None
            # Row locks fence explicit revocation, but expiry can advance
            # while source text is assembled. Re-read the existing native
            # scope and base guard under the same locks before local output.
            remaining=min(1400,int((writer.deadline-self.mono())*1000))
            if remaining<=0:
                return None
            db.execute("SELECT set_config('statement_timeout',%s,true)",(str(remaining)+"ms",))
            final_base=lock_base()
            if _value(final_base,"ok") is not True or not still_current():
                return None
            final_scope=db.execute("SELECT * FROM smartcampus_private.read_axforge_public_scope(%s,%s,%s,%s)",
                (source.thread,x.guard["dpl"],x.guard["sha"],x.guard["ref"])).fetchone()
            if not matching(final_scope) or not still_current():
                return None
            if writer.local_terminal==KNOWN_CANCELLED:
                return local
            return self._save_accounted_local(db,writer,live,local,still_current)

    def _save_accounted_local(self,db,writer,live,local,still_current):
        """Separate local receipt, unchanged failed external op and native charge.

        Caller still holds current same-owner/source/consent/base locks and the
        exact private writer's positive settlement ACK. Original receipt may
        gain only a CAS-linked local history id; its terminal state remains
        invalid and it never acquires provider/model/outcome success fields.
        """
        from ...routes.v2.pg_chat import save_turn,messages,record
        if (writer.local_terminal!=KNOWN_INVALID or local.reason!=KNOWN_INVALID or not still_current()):
            return None
        source=writer.source
        invalid={"assistant":True,"public_axforge":True,"state":"invalid"}
        prior=db.execute("""SELECT fingerprint,result FROM smartcampus_private.workspace_requests
                         WHERE owner_key=%s AND operation_id=%s FOR UPDATE""",
                         (writer.actor,writer.key)).fetchone()
        if not prior or not _digest(prior.get("fingerprint")) or prior.get("result")!=invalid:
            return None
        identity=(f"smartcampus/axforge-public-local-invalid-v1/{writer.actor}/{source.operation}/"
                  f"{writer.key}/{source.thread}/{source.document}/{source.source_fingerprint}/"
                  f"{writer.intent}/{writer.language}")
        key=uuid5(NAMESPACE_URL,identity)
        if key==writer.key or not still_current():
            return None
        fingerprint=sha256(identity.encode("ascii")).hexdigest()
        cites=[c.model_dump(mode="json") for c in local.citations]
        spans={str(span.chunk_id):span for span in live.spans}
        sources=[]
        for citation in cites:
            span=spans.get(citation["chunk_id"])
            if (span is None or citation["document_id"]!=str(source.document)
                    or citation["page_or_section"]!=span.locator or span.excerpt.count(citation["quote"])!=1):
                return None
            sources.append({"chunk_id":str(span.chunk_id),"document_id":str(source.document),
                            "page_or_section":span.locator,"quote":span.excerpt})
        title={"en":"Local excerpts from the reviewed public syllabus. AxForge did not return a verified answer:",
               "ru":"Локальные выдержки из проверенного открытого силлабуса. AxForge не вернул подтверждённый ответ:",
               "kk":"Тексерілген ашық силлабустан жергілікті үзінділер. AxForge расталған жауап бермеді:"}[writer.language]
        note={"en":"These excerpts may cover only part of the requested information.",
              "ru":"Эти выдержки могут содержать лишь часть запрошенной информации.",
              "kk":"Бұл үзінділер сұралған ақпараттың бір бөлігін ғана қамтуы мүмкін."}[writer.language]
        payload=SimpleNamespace(question=_LABELS[writer.language][writer.intent],locale=writer.language)
        result={"kind":"grounded","text":title+"\n\n"+"\n\n".join(c["quote"] for c in cites)+"\n\n"+note,
                "locale":writer.language,"citations":cites}
        origin={"local_axforge_fallback":True,"external_operation":str(source.operation),
                "external_key":str(writer.key),"pending":True}
        writer.local_save_attempted=True
        inserted=db.execute("""INSERT INTO smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
                            VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                            (writer.actor,key,fingerprint,Jsonb(origin)))
        if inserted.rowcount!=1:
            raise RuntimeError("local_public_receipt_conflict")
        saved=save_turn(db,writer.actor,source.thread,payload,result,sources,include_user_id=True)
        receipt={"local_axforge_fallback":True,"external_operation":str(source.operation),
                 "external_key":str(writer.key),"id":saved["id"],"user_id":saved["user_id"]}
        linked=invalid|{"id":saved["id"],"local_fallback":True,"local_receipt_key":str(key)}
        for op,fp,before,after in ((key,fingerprint,origin,receipt),(writer.key,prior["fingerprint"],invalid,linked)):
            updated=db.execute("""UPDATE smartcampus_private.workspace_requests SET result=%s
                         WHERE owner_key=%s AND operation_id=%s AND fingerprint=%s AND result=%s""",
                         (Jsonb(after),writer.actor,op,fp,Jsonb(before)))
            if updated.rowcount!=1:
                raise RuntimeError("local_public_receipt_changed")
        record(db,writer.actor,key,"user_messages")
        record(db,writer.actor,key,"assistant_messages")
        record(db,writer.actor,saved["id"],"grounded_chat")
        rows=messages(db,writer.actor,source.thread,message_id=saved["id"])["items"]
        if (len(rows)!=1 or rows[0].get("id")!=saved["id"] or rows[0].get("kind")!="grounded"
                or rows[0].get("citations")!=cites or rows[0].get("text")!=result["text"]
                or set(rows[0])!={"id","role","text","locale","kind","citations"} or not still_current()):
            raise RuntimeError("local_public_receipt_unverified")
        return LocalPublicSaved(KNOWN_INVALID,key,rows[0])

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
        self.local_terminal=None
        self.local_save_attempted=False

    async def cancel_before_mark(self,source):
        if source is not self.source:
            return "route_unverified"
        state=await self.s.cancel_before_mark(self.actor,source.operation,self.x.guard)
        if state=="cancelled":
            self.local_terminal=KNOWN_CANCELLED
        return state

    def _bound_positive(self):
        return self.s.positive_enabled() and standing_gate_current(self.s.env,self.x.grant)

    async def prior_admission(self,source):
        if not self._bound_positive(): return PriorAdmission("unavailable",source.operation)
        row=await run_in_threadpool(self.s.one,self.actor,
            "SELECT smartcampus_private.prior_axforge_public_admission(%s,%s) AS state",
            (source.operation,self.params))
        return PriorAdmission(_value(row,"state"),source.operation)

    async def mark_public(self,source,grant,wire):
        if not self._bound_positive() or source is not self.source or grant is not self.x.grant or wire!=self.wire:
            return "route_unverified"
        r=await run_in_threadpool(self.s.one,self.actor,
            "SELECT * FROM smartcampus_private.mark_axforge_public(%s,%s,%s,%s,%s)",
            (source.operation,self.params,wire.digest,wire.input_ceiling,wire.output_ceiling))
        if _value(r,"result")!="newly_marked":
            return _value(r,"result")
        return Marked(source.operation,r["receipt"],source.source_fingerprint,source.accept_epoch,wire.digest,
                      grant.approval_sha,r["launch_not_after"])

    async def live_public(self,source,grant,mark):
        if not self._bound_positive(): return False
        row=await run_in_threadpool(self.s.one,self.actor,
            "SELECT smartcampus_private.live_axforge_public(%s,%s,%s,%s) AS ok",
            (source.operation,mark.receipt,self.params,mark.wire_digest))
        return _value(row,"ok") is True

    def _account(self,source,mark,kind,i,o,latency):
        row=self.s.one(self.actor,"SELECT smartcampus_private.settle_axforge_public(%s,%s,%s,%s,%s,%s) AS state",
                       (source.operation,mark.receipt,kind,i,o,latency),consent=False)
        state=_value(row,"state")
        # self.s.one has returned only after the native ledger/operation/
        # workspace receipt settlement transaction committed successfully.
        if (source is self.source and mark.operation==source.operation and kind=="invalid" and state=="invalid"
                and type(i) is int and type(o) is int and i>0 and o>0):
            self.local_terminal=KNOWN_INVALID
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

    def _parent_current(self,db):
        # Explicit public API is unchanged. A separately constructed private
        # Auto writer overrides this with the exact committed parent fence.
        return True

    def _persist_checked(self,db,source,live,result,answer):
        checked=CheckedDelivery("axforge",MODEL,result.input_tokens,result.output_tokens,live.fingerprint,"",answer)
        payload=AssistantQuestion(question=_LABELS[self.language][self.intent],locale=self.language,document_id=str(source.document))
        return _persist_verified(db,actor=self.actor,key=self.key,thread=source.thread,payload=payload,
                                 source=live,checked=checked,witnessed_metadata=True)

    def _publish(self,source,mark,result,latency):
        if not self._bound_positive(): return None
        left=min(4000,int((self.deadline-self.s.mono())*1000))
        if left<=0:
            return None
        with self.s.tx(self.actor,consent=True) as db:
            db.execute("SELECT set_config('statement_timeout',%s,true)",(str(left)+"ms",))
            if self._parent_current(db) is not True:
                return None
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
            meta=self._persist_checked(db,source,live,result,answer)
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
    # No provider public pins or credentials are needed for privacy-only
    # mounting. Never open a positive route just because privacy is available.
    picks={}
    if env.get(GATE)==MODE:
        try:
            picks=public_pins()
        except Exception:
            picks={}
    from ...routes.v2.assistant_public_axforge import install_public_axforge_router
    return install_public_axforge_router(api,env,ProductionPublicService(env,picks))
