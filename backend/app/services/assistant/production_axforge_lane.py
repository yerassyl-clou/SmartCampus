"""Default-off synthetic AxForge production registration, not an ordinary route.

The trusted production owner resolver supplies the verified deployment and a
separate signed AxForge manifest. This staged lane does not replace the
ordinary-v1 controller for actors without an independently reviewed slot.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
from uuid import UUID
import asyncio
import json
import math
import re
import ssl
import time

import certifi
import httpcore
import httpx

from ...data.assistant_release_pg import ReleaseSequencePin, lock_release_pin
from ...data.workspace_pg import transaction
from .contracts import AdmissionError, AxForgeProductionSyntheticPolicy, PromptEnvelope, ProviderResult, WireReply
from .providers import axforge
from .providers._http import MAX_RESPONSE, WITHHELD_CREDENTIAL, strict_json
from .production_binding import ProductionRevocationAuthorization, _ready_host
from .release_capsule import CapsuleNotVerified, verify_release_capsule
from .validate import response_schema

GATE = "SMARTCAMPUS_ASSISTANT_PRODUCTION_AXFORGE_GATE"
PRODUCTION_MODE = "signed-synthetic-v1"
RECIPIENT = "axforge.qwen38.prod.synthetic.v1"
QUESTION = "Please summarize this syllabus."  # Existing production synthetic-question policy.
PURPOSE = "axforge-production-synthetic-v1"
_CAP = 2_700_000
_DIGEST = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_NOTICE = re.compile(r"[A-Za-z0-9._-]{1,48}\Z", re.ASCII)
_FIELDS = frozenset(("schema","actor","document","original_sha","text_sha","chunk_count","notice",
    "account_tag","key_sha256","period_start","period_end","provider_grant_tokens","safe_cap","external_used_bound",
    "reviewed_at","expires_at","max_input","max_output","context","synthetic_only","free_grant_verified",
    "paid_and_bonus_balance_zero","automatic_top_up_off","exclusive_or_fenced_account","ephemeral_ram_disclosed"))
_UNCERTAIN = ProviderResult(axforge.PROVIDER,axforge.MODEL,error_class="uncertain",delivery_uncertain=True)


@dataclass(frozen=True, slots=True)
class _Grant:
    actor: UUID = field(repr=False)
    document: UUID = field(repr=False)
    original_sha: str = field(repr=False)
    text_sha: str = field(repr=False)
    chunk_count: int
    notice: str
    account_tag: str = field(repr=False)
    key_sha256: str = field(repr=False)
    period_start: int
    period_end: int
    reviewed_at: int
    expires_at: int
    external_used_bound: int
    max_input: int
    max_output: int
    context: int
    grant_digest: str = field(repr=False)

    def policy(self):
        return AxForgeProductionSyntheticPolicy(axforge.PROVIDER,axforge.MODEL,axforge.OPERATOR,
                           True,True,True,self.max_input,self.context,self.max_output,self.expires_at)


@dataclass(frozen=True, slots=True)
class _Prepared:
    operation: UUID = field(repr=False)
    source_fingerprint: str = field(repr=False)
    prompt: PromptEnvelope = field(repr=False)
    envelope: bytes = field(repr=False)
    wire_sha: str = field(repr=False)


def _pairs(items):
    result={}
    for k,v in items:
        if k in result:
            raise ValueError("duplicate field")
        result[k]=v
    return result


def _manifest(raw, digest, now):
    if (type(raw) is not str or not 0<len(raw)<=6000 or type(digest) is not str
            or not _DIGEST.fullmatch(digest) or not compare_digest(sha256(raw.encode("utf-8")).hexdigest(),digest)):
        return None
    data=json.loads(raw,object_pairs_hook=_pairs)
    if (type(data) is not dict or data.keys()!=_FIELDS or data["schema"]!=PURPOSE
        or json.dumps(data,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)!=raw):
        return None
    positive=("synthetic_only","free_grant_verified","paid_and_bonus_balance_zero","automatic_top_up_off",
              "exclusive_or_fenced_account","ephemeral_ram_disclosed")
    if any(data[k] is not True for k in positive):
        return None
    for name in ("original_sha","text_sha","account_tag","key_sha256"):
        if type(data[name]) is not str or not _DIGEST.fullmatch(data[name]) or not int(data[name],16):
            return None
    if type(data["notice"]) is not str or not _NOTICE.fullmatch(data["notice"]):
        return None
    integers=("chunk_count","period_start","period_end","reviewed_at","expires_at","provider_grant_tokens",
              "safe_cap","external_used_bound","max_input","max_output","context")
    if any(type(data[k]) is not int for k in integers):
        return None
    if not (1<=data["chunk_count"]<=500 and data["period_end"]-data["period_start"]==30*86400
        and data["period_start"]<=data["reviewed_at"]<=now<data["expires_at"]<=min(data["reviewed_at"]+900,data["period_end"]-30)
        and data["provider_grant_tokens"]==3_000_000 and data["safe_cap"]==_CAP
        and 0<=data["external_used_bound"]<_CAP
        and 1<=data["max_input"]<=80_000 and 1<=data["max_output"]<=2000
        and data["max_input"]+data["max_output"]<=data["context"]<=axforge.CONTEXT_CEILING):
        return None
    actor, doc = UUID(data["actor"]),UUID(data["document"])
    if any(not u.int or str(u)!=data[k] for u,k in ((actor,"actor"),(doc,"document"))):
        return None
    return _Grant(actor,doc,*(data[k] for k in ("original_sha","text_sha","chunk_count","notice","account_tag",
        "key_sha256","period_start","period_end","reviewed_at","expires_at","external_used_bound","max_input","max_output","context")),
        grant_digest=digest)


def register_production_axforge(env, *, expected, synthetic_capsule, capsule_sequence, raw_manifest,
                                release_keys, ordinary_pin, platform_alive, clock=time.time, monotonic=time.monotonic):
    """Construct a route only from independent exact signed proof bytes.

    The existing ordinary issue/revoke pins remain mandatory, but never
    authorize AxForge on their own. This is a private factory; no request
    values, flags alone, provider URLs, keys, or DB credentials are accepted.
    """
    if (not isinstance(env,Mapping) or env.get(GATE)!=PRODUCTION_MODE
            or type(ordinary_pin) is not ReleaseSequencePin or not callable(platform_alive)):
        return None
    try:
        proof=verify_release_capsule(synthetic_capsule,purpose="issue",expected=expected,
                                    sequence=capsule_sequence,public_keys=release_keys)
        grant=_manifest(raw_manifest,proof.attestation_sha256,clock())
        host=ProductionRevocationAuthorization(
            expected.git_sha,expected.git_branch,expected.backend_hostname,"https://smartcampus.live",
            expected.production_supabase_ref,expected.preview_supabase_ref,expected.metrics_workspace_id,
            expected.metrics_release_id)
        if (grant is None or proof.expires_at<grant.expires_at or ordinary_pin.expires_at<grant.expires_at
                or ordinary_pin.deployment_id!=expected.vercel_deployment_id
                or env.get("VERCEL_DEPLOYMENT_ID")!=ordinary_pin.deployment_id):
            return None
        def host_ready():
            return (grant.reviewed_at<=clock()<grant.expires_at
                    and env.get(GATE)==PRODUCTION_MODE and env.get("VERCEL_TARGET_ENV")=="production"
                    and env.get("VERCEL_DEPLOYMENT_ID")==ordinary_pin.deployment_id and _ready_host(env,host))
        def ready():
            return host_ready() and platform_alive() is True and host_ready()
        if not ready():
            return None
        return _AxForgeLane(env,grant,ordinary_pin,expected.git_sha,expected.production_supabase_ref,
                            ready,host_ready,clock,monotonic)
    except (CapsuleNotVerified,ValueError,TypeError,AttributeError,KeyError,UnicodeError,RecursionError):
        return None


class _NoWire(Exception):
    """No eligible newly committed dispatch; leave any unknown outcome held."""


class _FencedBody(httpx.AsyncByteStream):
    def __init__(self,data,valid):
        self._data,self._valid=data,valid
        self._used=False

    async def __aiter__(self):
        # One iteration can yield the canonical body only after live
        # platform/signed approval and actor/consent/charge revalidation.
        if self._used:
            raise _NoWire()
        self._used=True
        if await self._valid() is not True:
            raise _NoWire()
        yield self._data


class _TLSWriteFence(httpcore.AsyncNetworkStream):
    def __init__(self,stream,valid,*,tls=False):
        self._stream,self._valid,self._tls=stream,valid,tls

    async def start_tls(self,ssl_context,server_hostname=None,timeout=None):
        if self._tls or server_hostname != "api.axforge.ai" or not ssl_context.check_hostname \
                or ssl_context.verify_mode != ssl.CERT_REQUIRED:
            raise _NoWire()
        self._stream=await self._stream.start_tls(ssl_context,server_hostname=server_hostname,timeout=timeout)
        self._tls=True
        return self

    async def write(self,buffer,timeout=None):
        # HTTP/1.1 request headers are normally sent before the body stream is
        # consumed. Fence the underlying TLS writes too, including the bearer.
        # Never inspect, retain, or log buffer bytes.
        if buffer:
            if not self._tls or await self._valid() is not True:
                raise _NoWire()
            await self._stream.write(buffer,timeout=timeout)

    async def read(self,max_bytes,timeout=None):
        return await self._stream.read(max_bytes,timeout=timeout)

    async def aclose(self):
        await self._stream.aclose()

    def get_extra_info(self,info):
        return self._stream.get_extra_info(info)


class _AxForgeBackend(httpcore.AsyncNetworkBackend):
    def __init__(self,valid):
        self._valid,self._base=valid,httpcore.AnyIOBackend()
        self._connected=False

    async def connect_tcp(self,host,port,timeout=None,local_address=None,socket_options=None):
        if self._connected or host!="api.axforge.ai" or port!=443 or local_address is not None:
            raise _NoWire()
        self._connected=True
        stream=await self._base.connect_tcp(host,port,timeout=timeout,socket_options=socket_options)
        return _TLSWriteFence(stream,self._valid)

    async def connect_unix_socket(self,*args,**kwargs):
        raise _NoWire()

    async def sleep(self,seconds):
        # This exact direct transport neither retries nor follows redirects.
        raise _NoWire()


class _ResponseBody(httpx.AsyncByteStream):
    def __init__(self,response):
        self._response=response

    async def __aiter__(self):
        async for part in self._response.aiter_stream():
            yield part

    async def aclose(self):
        await self._response.aclose()


class _AxForgeTLS(httpx.AsyncBaseTransport):
    """Scoped HTTPX transport using the public HTTPCore network backend."""
    def __init__(self,valid):
        # The dormant route refuses an unreviewed transport implementation.
        if (httpx.__version__,httpcore.__version__) != ("0.28.1","1.0.9"):
            raise _NoWire()
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.minimum_version=ssl.TLSVersion.TLSv1_2
        tls.load_verify_locations(cafile=certifi.where())
        self._pool=httpcore.AsyncConnectionPool(ssl_context=tls,max_connections=1,max_keepalive_connections=0,
            http1=True,http2=False,retries=0,network_backend=_AxForgeBackend(valid))
        self._used=False

    async def handle_async_request(self,request):
        if self._used or request.method!="POST" or request.url!=httpx.URL(axforge.URL):
            raise _NoWire()
        self._used=True
        url=httpcore.URL(scheme=request.url.raw_scheme,host=request.url.raw_host,
                         port=request.url.port,target=request.url.raw_path)
        response=await self._pool.handle_async_request(httpcore.Request(method=request.method,url=url,
            headers=request.headers.raw,content=request.stream,extensions=request.extensions))
        return httpx.Response(response.status,headers=response.headers,stream=_ResponseBody(response),
                              extensions=response.extensions)

    async def aclose(self):
        await self._pool.aclose()


async def _post(sealed, body, seconds, transport, valid):
    """Dedicated, fixed AxForge destination; generic staged transport stays denied."""
    status=None
    try:
        direct=transport if transport is not None else _AxForgeTLS(valid)
        timeouts=httpx.Timeout(seconds,connect=2.0,pool=1.0,write=2.0)
        async with httpx.AsyncClient(transport=direct,timeout=timeouts,follow_redirects=False,trust_env=False,
                                      http1=True,http2=False) as client:
            async with client.stream("POST",axforge.URL,headers={**sealed.headers,"Accept-Encoding":"identity",
                 "Content-Length":str(len(body))},content=_FencedBody(body,valid)) as response:
                status=response.status_code
                if (status!=200 or response.headers.get("content-encoding","identity").lower()!="identity"):
                    return WireReply(status,delivery_uncertain=True)
                raw=bytearray()
                async for chunk in response.aiter_bytes(chunk_size=8192):
                    if len(raw)+len(chunk)>MAX_RESPONSE:
                        return WireReply(status,delivery_uncertain=True)
                    raw.extend(chunk)
                value=strict_json(raw)
                return WireReply(status,value) if type(value) is dict else WireReply(status,delivery_uncertain=True)
    except (_NoWire,TimeoutError,httpx.HTTPError,httpcore.NetworkError,httpcore.TimeoutException,
            httpcore.ProtocolError,ValueError,TypeError,UnicodeError,RecursionError):
        return WireReply(status,delivery_uncertain=True)


def _parse(reply, prompt, policy):
    if (not isinstance(reply,WireReply) or type(reply.body) is not dict or reply.status_code!=200
            or reply.delivery_uncertain or reply.body.get("model")!=axforge.MODEL or axforge._unexpected_cost(reply.body)):
        return _UNCERTAIN
    body=reply.body
    choices=body.get("choices")
    if type(choices) is list:
        for choice in choices:
            message=choice.get("message") if type(choice) is dict else None
            if type(message) is dict and message.get("reasoning_content") not in (None,""):
                return _UNCERTAIN
    result=axforge.parse_response(reply,policy)
    if (result.usage_known is not True or type(result.input_tokens) is not int
            or type(result.output_tokens) is not int or not 1<=result.input_tokens<=prompt.input_tokens
            or not 1<=result.output_tokens<=prompt.max_output_tokens or result.reasoning_tokens not in (None,0)):
        return _UNCERTAIN
    return result


class _AxForgeLane:
    """Server-owned egress; one DB marker can arm exactly one direct invocation."""
    def __init__(self,env,grant,pin,sha,tenant,ready,host_ready,clock,monotonic):
        self._env,self.grant,self.pin,self.sha,self.tenant=env,grant,pin,sha,tenant
        self._ready,self._host_ready,self._clock,self._monotonic=ready,host_ready,clock,monotonic

    def _notices(self):
        from ...data.assistant_pg import RecipientNotice
        return {RECIPIENT:RecipientNotice(axforge.PROVIDER,axforge.MODEL,axforge.OPERATOR,
            "Synthetic QA syllabuses only. AxForge processes this text in European infrastructure and may reuse it "
            "transiently in account-scoped memory. This route is not approved for student, confidential or personal data.")}

    def _offer(self,db):
        lock_release_pin(db,self.pin)
        row=db.execute("SELECT smartcampus_private.assistant_axforge_prod_offer(%s,%s,%s,%s) AS allowed",
                       (self.grant.grant_digest,self.pin.deployment_id,self.sha,self.tenant)).fetchone()
        return bool(row and row["allowed"] is True)

    def status(self, *, actor):
        from ...data.assistant_pg import _status
        from ...routes.v2.assistant import DisabledAssistant
        if not self._matches(actor,self.grant.document):
            return DisabledAssistant().status(actor=actor)
        try:
            with transaction(actor,consent=False) as db:
                if not self._offer(db):
                    return DisabledAssistant().status(actor=actor)
                reply=_status(db,actor,self._notices(),dispatch_ready=True)
        except Exception:
            return DisabledAssistant().status(actor=actor)
        if not reply.available or reply.notice_version!=self.grant.notice:
            return DisabledAssistant().status(actor=actor)
        return reply.model_copy(update={"follow_up_references":False})

    def consent(self, *, actor, key, payload):
        from ...data.assistant_pg import _write_consent
        from ...routes.v2.assistant import AssistantFailure
        if str(actor)!=str(self.grant.actor):
            raise AssistantFailure("assistant_disabled")
        allow_positive=payload.accepted and self._ready()
        if payload.accepted and (not allow_positive or payload.notice_version!=self.grant.notice
                or payload.include_recent_context or payload.include_tasks):
            raise AssistantFailure("assistant_disabled")
        with transaction(actor,consent=False) as db:
            if payload.accepted and not self._offer(db):
                raise AssistantFailure("assistant_disabled")
            return _write_consent(db,actor=actor,key=key,payload=payload,approved_notices=self._notices(),
                dispatch_ready=allow_positive,production_scope=True,release_pin=self.pin)

    def _approved_prepared(self, prepared, payload):
        return (self._matches(self.grant.actor,payload.document_id) and prepared.production_scope is True
            and prepared.release_pin==self.pin and prepared.rollout=="allowlist" and prepared.declared_syllabus is True
            and prepared.synthetic_approved is True and prepared.notice_version==self.grant.notice
            and prepared.recipient_ids==(RECIPIENT,) and prepared.require_extraction_proof is True
            and not prepared.include_recent_context and not prepared.include_tasks and not payload.include_recent_context
            and payload.locale=="en" and payload.question==QUESTION)

    def _live_publication(self,db,actor,operation,source,latency):
        if (not self._host_ready() or str(actor)!=str(self.grant.actor) or source.document_id!=self.grant.document
            or source.extraction_proof is None
            or source.extraction_proof.source_sha256!=self.grant.original_sha
            or sha256(source.full_text.encode()).hexdigest()!=self.grant.text_sha
            or len(source.spans)!=self.grant.chunk_count or type(latency) is not int or not 0<=latency<=60000):
            return False
        row=db.execute(
            "SELECT smartcampus_private.assistant_axforge_prod_publication_check(%s,%s,%s,%s,%s,%s,%s,%s) AS ok",
            (operation,self.grant.grant_digest,self.pin.deployment_id,self.sha,self.tenant,self.pin.issue_sequence,
             self.pin.revoke_sequence,source.fingerprint)).fetchone()
        return bool(row and row["ok"] is True)

    def ask(self, *, actor, key, thread_id, payload):
        # The resolver must first independently select this exact synthetic subject.
        from ...data.assistant_pg import ExistingOperation,prepare_request
        from ...data.assistant_publish_pg import claim_prepared,publish_external,validate_delivery
        from ...routes.v2.assistant import AssistantFailure
        from .prompt import render
        from .validate import ValidationError
        if (not self._matches(actor,payload.document_id) or payload.locale!="en" or payload.question!=QUESTION
                or payload.include_recent_context):
            raise AssistantFailure("assistant_disabled")
        prepared=prepare_request(actor=actor,key=key,thread_id=thread_id,payload=payload,
                       approved_notices=self._notices(),dispatch_ready=True,require_extraction_proof=True)
        if isinstance(prepared,ExistingOperation):
            if prepared.state=="succeeded":
                return self._replay_saved(actor,key,thread_id,payload)
            raise AssistantFailure("assistant_operation_closed" if prepared.state in ("failed","cancelled") else "send_pending")
        prepared=replace(prepared,production_scope=True,release_pin=self.pin)
        if not self._approved_prepared(prepared,payload):
            raise AssistantFailure("assistant_disabled")
        system,user=render(full_text=prepared.source.full_text,question=QUESTION,locale="en",
                          now=datetime.fromtimestamp(self._clock(),timezone.utc))
        prompt=PromptEnvelope(system,user,len(system.encode())+len(user.encode())+2048,self.grant.max_output)
        if prompt.input_tokens>self.grant.max_input:
            raise AssistantFailure("context_too_large")
        operation,state,created=claim_prepared(actor=actor,key=key,thread=thread_id,payload=payload,prepared=prepared,
                                              approved_notices=self._notices())
        if not created:
            if state=="succeeded":
                return self._replay_saved(actor,key,thread_id,payload)
            raise AssistantFailure("send_pending")
        start=self._monotonic()
        result=self.dispatch(actor=actor,operation=operation,source=prepared.source,prompt=prompt)
        elapsed=round((self._monotonic()-start)*1000)
        if result.delivery_uncertain or result.error_class is not None:
            raise AssistantFailure("assistant_delivery_uncertain" if result.delivery_uncertain else "assistant_invalid_output")
        try:
            checked=validate_delivery(prepared,payload,result,axforge_lane=self)
        except ValidationError:
            # The answer was positively rejected by the local validator; its
            # verified token usage can be settled as a non-publication.
            self._settle_failed(actor,operation,ProviderResult(axforge.PROVIDER,axforge.MODEL,
                input_tokens=result.input_tokens,output_tokens=result.output_tokens,usage_known=True,
                error_class="invalid_output"),elapsed)
            raise AssistantFailure("assistant_invalid_output") from None
        except Exception:
            raise AssistantFailure("send_pending") from None
        try:
            return publish_external(actor=actor,key=key,operation=operation,thread=thread_id,payload=payload,
                 prepared=prepared,checked=checked,approved_notices=self._notices(),latency_ms=elapsed,
                 countdown_timeout_ms=3500,axforge_lane=self)
        except Exception:
            # Publication may already have committed if acknowledgement was
            # lost. No second settlement; same-key canonical readback only.
            raise AssistantFailure("send_pending") from None

    def _replay_saved(self,actor,key,thread,payload):
        from ...data.assistant_pg import _consent_state, _current_consent_epoch, _hash, _notice, _receipt
        from ...data.assistant_publish_pg import _fresh_source, _load_saved
        from ...routes.v2.assistant import AssistantFailure
        fingerprint=_hash(["POST","/api/v2/threads/"+str(thread)+"/assistant/messages",
                           payload.model_dump(mode="json")])
        with transaction(actor,consent=True) as db:
            if (not self._host_ready() or str(actor)!=str(self.grant.actor)
                    or payload.document_id!=self.grant.document or not self._offer(db)):
                raise AssistantFailure("assistant_disabled")
            notice=_notice(db,actor,self._notices())
            if (notice.version!=self.grant.notice or notice.recipient_ids!=(RECIPIENT,)
                    or not _consent_state(db,actor,notice).accepted):
                raise AssistantFailure("assistant_consent_required")
            tip=_receipt(db,actor,key,fingerprint)
            op=db.execute("""
                SELECT o.message_id,o.source_fingerprint,o.consent_epoch
                FROM smartcampus_private.assistant_operations o
                JOIN smartcampus_private.assistant_attempts a ON a.operation_id=o.id
                WHERE o.owner_key=%s AND o.operation_key=%s AND o.thread_id=%s AND o.document_id=%s
                  AND o.state='succeeded' AND o.request_fingerprint=%s AND o.notice_version=%s
                  AND a.provider='axforge' AND a.model='qwen3.8-27b' AND a.status='succeeded'
                  AND a.dispatch_marked_at IS NOT NULL
                """,(actor,key,thread,payload.document_id,fingerprint,notice.version)).fetchone()
            result=tip["result"] if tip else None
            if (not op or type(result) is not dict or result.get("assistant") is not True
                    or result.get("id")!=str(op["message_id"]) or result.get("provider")!=axforge.PROVIDER
                    or result.get("model")!=axforge.MODEL or op["consent_epoch"]!=_current_consent_epoch(db,actor,notice.version)):
                raise AssistantFailure("operation_conflict")
            source=_fresh_source(db,actor,thread,payload.document_id,require_extraction_proof=True)
            if (source.fingerprint!=op["source_fingerprint"] or source.extraction_proof is None
                    or source.extraction_proof.source_sha256!=self.grant.original_sha
                    or sha256(source.full_text.encode()).hexdigest()!=self.grant.text_sha
                    or len(source.spans)!=self.grant.chunk_count):
                raise AssistantFailure("text_incomplete")
            return _load_saved(db,actor,thread,str(op["message_id"]))

    def _matches(self,actor,document):
        return self._ready() and str(self.grant.actor)==str(actor) and self.grant.document==document

    def _prepare(self, *, actor, operation, source, prompt):
        """Consume the common locked source and a server-rendered, exact QA frame."""
        from .context import FullSyllabusContext
        from .prompt import render
        from datetime import datetime,timezone
        g=self.grant
        if (type(source) is not FullSyllabusContext or not self._matches(actor,source.document_id)
                or type(operation) is not UUID or not operation.int or source.coverage!="manifest_verified"
                or source.extraction_proof is None or source.extraction_proof.source_sha256!=g.original_sha
                or sha256(source.full_text.encode()).hexdigest()!=g.text_sha or len(source.spans)!=g.chunk_count
                or type(prompt) is not PromptEnvelope):
            raise AdmissionError("route_unverified")
        system,user=render(full_text=source.full_text,question=QUESTION,locale="en",
                           now=datetime.fromtimestamp(self._clock(),timezone.utc))
        # AxForge serving tokenizer has no independently reviewable exact
        # countTokens API. UTF-8 bytes plus wire framing is a conservative hold;
        # reject unexpectedly larger provider usage rather than rebilling.
        required = len(system.encode())+len(user.encode())+2048
        if ((prompt.system,prompt.user)!=(system,user) or type(prompt.input_tokens) is not int
                or not required<=prompt.input_tokens<=g.max_input or type(prompt.max_output_tokens) is not int
                or not 1<=prompt.max_output_tokens<=g.max_output):
            raise AdmissionError("context_too_large")
        request=axforge.build_request(prompt,g.policy(),secret=WITHHELD_CREDENTIAL,now=int(self._clock()),
                                      schema=response_schema())
        canonical=json.dumps(request.payload,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode("ascii")
        return _Prepared(operation,source.fingerprint,prompt,canonical,sha256(canonical).hexdigest())

    def _bound(self, db, operation):
        lock_release_pin(db,self.pin)
        return (operation,self.grant.grant_digest,self.pin.deployment_id,self.sha,self.tenant,
                self.pin.issue_sequence,self.pin.revoke_sequence)

    def dispatch(self, *, actor, operation, source, prompt, transport=None):
        """Single guarded call after committed mark; no retries or fallback.

        The caller is the trusted future production publisher. Passing staging
        or student traffic is independently forbidden here and in SQL. No
        egress authority or publication is acquired through tests alone.
        """
        marked_here=False
        result=_UNCERTAIN
        start=self._monotonic()
        try:
            plan=self._prepare(actor=actor,operation=operation,source=source,prompt=prompt)
            argv=(*self._base(plan),plan.source_fingerprint,plan.wire_sha)
            before_mark=self._monotonic()
            with transaction(actor,consent=True) as db:
                db.execute("SELECT pg_catalog.set_config('statement_timeout','2000ms',true)")
                self._bound(db,operation)
                holder=db.execute("SELECT smartcampus_private.assistant_axforge_prod_reserve(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) AS outcome",
                                  (*argv,prompt.input_tokens,prompt.max_output_tokens)).fetchone()
                if not holder or holder["outcome"]!="ok" or self._monotonic()-before_mark>=5:
                    raise _NoWire()  # Known denial rolls back the reservation and any local state.
                marked=db.execute("SELECT smartcampus_private.assistant_axforge_prod_mark(%s,%s,%s,%s,%s,%s,%s,%s,%s) AS until",
                                  argv).fetchone()
                if not marked or not isinstance(marked["until"],datetime) or marked["until"].tzinfo is None:
                    raise _NoWire()
            # Set marked_here only after a positive commit acknowledgment. An
            # unknown COMMIT outcome never authorizes an egress or a reversal.
            marked_here=True
            until=marked["until"]
            def fence():
                return (self._host_ready() and 0<=self._monotonic()-before_mark<5
                        and datetime.now(timezone.utc)<until)
            if not self._ready() or not fence():
                return _UNCERTAIN
            with transaction(actor,consent=True) as db:
                db.execute("SELECT pg_catalog.set_config('statement_timeout','1500ms',true)")
                if not self._live_publication(db,actor,operation,source,0):
                    return _UNCERTAIN
            if not fence():
                return _UNCERTAIN
            secret=self._env.get("AXFORGE_API_KEY")
            if (type(secret) is not str or not 16<=len(secret)<=512 or not secret.isascii()
                    or any(not 33<=ord(c)<=126 for c in secret) or secret==WITHHELD_CREDENTIAL
                    or not compare_digest(sha256(secret.encode("ascii")).hexdigest(),self.grant.key_sha256)):
                return _UNCERTAIN
            request=axforge.build_request(plan.prompt,self.grant.policy(),secret=secret,now=int(self._clock()),
                                          schema=response_schema())
            body=json.dumps(request.payload,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode("ascii")
            if (body!=plan.envelope or not compare_digest(sha256(body).hexdigest(),plan.wire_sha)
                    or request.url!=axforge.URL or not fence()):
                return _UNCERTAIN
            def live_after_connect():
                if not fence() or not self._ready():
                    return False
                # This starts outside any actor-locked DB phase. Validate the
                # same committed mark and live signed/consented fixture again
                # before releasing headers or any body bytes.
                with transaction(actor,consent=True) as db:
                    db.execute("SELECT pg_catalog.set_config('statement_timeout','1000ms',true)")
                    if not self._live_publication(db,actor,operation,source,0):
                        return False
                current=self._env.get("AXFORGE_API_KEY")
                return (type(current) is str and current.isascii() and compare_digest(current,secret)
                        and fence())

            async def live_wire():
                if not fence():
                    return False
                try:
                    live=await asyncio.to_thread(live_after_connect)
                except Exception:
                    return False
                return live is True and fence()  # after the potentially slow live proof

            async def one():
                return await asyncio.wait_for(_post(request,body,12.0,transport,live_wire),timeout=12.0)
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                result=_parse(asyncio.run(one()),prompt,self.grant.policy())
                return result
            return _UNCERTAIN
        except Exception:
            # No sensitive error details, missing mark rollback permission, retry,
            # or fallback. The worst-case account hold remains in the database.
            return _UNCERTAIN
        finally:
            if marked_here and (result.error_class is not None or result.delivery_uncertain):
                elapsed=round((self._monotonic()-start)*1000)
                self._settle_failed(actor,operation,result,elapsed)

    def _settle_failed(self,actor,operation,result,elapsed):
        definite=result.usage_known is True and result.delivery_uncertain is False
        state="invalid" if definite else "uncertain"
        try:
            with transaction(actor,consent=False) as db:
                db.execute("SELECT smartcampus_private.assistant_axforge_prod_settle(%s,%s,%s,%s,%s)",
                           (operation,state,result.input_tokens if definite else None,
                            result.output_tokens if definite else None,
                            elapsed if type(elapsed) is int and 0<=elapsed<=60_000 else None))
        except Exception:
            # A still-marked charge is conservative; report and reconcile via
            # operator, never release holds/retry as a transport side effect.
            return

    def _base(self,plan):
        return (plan.operation,self.grant.grant_digest,self.pin.deployment_id,self.sha,self.tenant,
                self.pin.issue_sequence,self.pin.revoke_sequence)

class _SelectedRevocationOnly:
    def __init__(self, resolver):
        self._resolver=resolver

    def status(self, *, actor):
        from ...routes.v2.assistant import DisabledAssistant
        revoke=self._resolver._revoke(actor)
        return revoke.status(actor=actor) if revoke is not None else DisabledAssistant().status(actor=actor)

    def consent(self, *, actor, key, payload):
        from ...routes.v2.assistant import AssistantFailure
        if payload.accepted:
            raise AssistantFailure("assistant_disabled")
        revoke=self._resolver._revoke(actor)
        if revoke is None:
            raise AssistantFailure("assistant_unavailable")
        return revoke.consent(actor=actor,key=key,payload=payload)

    def ask(self, **_):
        from ...routes.v2.assistant import AssistantFailure
        raise AssistantFailure("assistant_disabled")


def select_production_axforge(env, actor, resolver):
    # Keep existing Cloudflare and separately mounted routes entirely unchanged
    # for an absent slot or default disabled feature. Not provider fallback.
    if env.get(GATE)!=PRODUCTION_MODE:
        return resolver
    try:
        expected=resolver._expected
        if not resolver._verified_host():
            return resolver
        with transaction(actor,consent=False) as db:
            installed=db.execute("""
                SELECT pg_catalog.to_regprocedure('smartcampus_private.assistant_axforge_prod_discover(text)')
                   IS NOT NULL AS present
            """).fetchone()
            if not installed or installed["present"] is not True:
                return resolver
            record=db.execute("SELECT * FROM smartcampus_private.assistant_axforge_prod_discover(%s)",
                              (expected.vercel_deployment_id,)).fetchone()
    except Exception:
        # No trusted optional selection was obtained. The signed ordinary
        # resolver still enforces its own exact recipient and consent.
        return resolver
    if record is None:
        return resolver
    refused=_SelectedRevocationOnly(resolver)
    if not isinstance(record,Mapping) or set(record)!={"disabled","capsule","sequence","manifest"} or record["disabled"] is not False:
        return refused
    try:
        issue=resolver._current(actor,"issue")
        revoke=resolver._current(actor,"revoke")
        if issue is None or revoke is None:
            return refused
        pin=ReleaseSequencePin(expected.vercel_deployment_id,issue.capsule.sequence,revoke.capsule.sequence,
                              min(issue.capsule.expires_at,revoke.capsule.expires_at))
        # These separate approval reads happen only outside any actor-locked
        # transaction. Locked settlement/budget checks use the same pin in SQL.
        def alive():
            return (resolver._verified_host() is not None
                    and resolver._current(actor,"revoke")==revoke and resolver._current(actor,"issue")==issue)
        lane=register_production_axforge(env,expected=expected,synthetic_capsule=record["capsule"],
             capsule_sequence=record["sequence"],raw_manifest=record["manifest"],release_keys=resolver._keyring,
             ordinary_pin=pin,platform_alive=alive)
        if lane is None or str(lane.grant.actor)!=str(actor):
            return refused
        return lane
    except Exception:
        return refused
