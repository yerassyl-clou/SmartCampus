"""Exact synthetic Gemini 3.1 Interactions v1 wire compiler and validator."""
import asyncio
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from hmac import compare_digest
import json
import math
import re
import ssl

import certifi
import httpcore
import httpx

from ..contracts import AdmissionError, PromptEnvelope, ProviderResult, WireReply, WireRequest, require_policy
from ._http import MAX_RESPONSE, WITHHELD_CREDENTIAL, strict_json

MODEL = "gemini-3.1-flash-lite"
PROVIDER = "gemini"
OPERATOR = "Google"
SURFACE = "interactions"
URL = "https://generativelanguage.googleapis.com/v1/interactions"
_KEY = re.compile(r"(?:AIza|AQ\.)[A-Za-z0-9_.-]{20,216}\Z", re.ASCII)
_COST_KEYS = ("cost", "total_cost", "billed_amount", "amount_charged")


def _seal(system, user, output_cap):
    # API v1 documented combined output+thought cap; this JSON subset is
    # identical to the offline/lived synthetic probe's output schema.
    schema = {"type":"object", "properties":{
        "status":{"type":"string","enum":["clarify","conflict","grounded","missing","partial","social"]},
        "note":{"type":"string"},
        "claims":{"type":"array","maxItems":12,"items":{"type":"object","properties":{
            "text":{"type":"string"}, "quotes":{"type":"array","minItems":1,"maxItems":3,
                                             "items":{"type":"string"}}},
            "required":["text","quotes"],"additionalProperties":False}}},
        "required":["status","claims","note"],"additionalProperties":False}
    body = {"model":MODEL,"input":user,"system_instruction":system,
            "store":False,"background":False,"stream":False,"service_tier":"standard",
            "cache_control":{"mode":"off"},
            "generation_config":{"tool_choice":"none","thinking_level":"minimal",
                                 "thinking_summaries":"none","max_output_tokens":output_cap},
            "response_format":{"type":"text","mime_type":"application/json","schema":schema}}
    return json.dumps(body, ensure_ascii=True, separators=(",",":"), sort_keys=True,
                      allow_nan=False).encode("ascii")


def _token(x):
    return type(x) is int and 0 <= x <= 4_000_000


def _costs_clear(*bags):
    for bag in bags:
        for k in _COST_KEYS:
            if k in bag:
                v = bag[k]
                if type(v) not in (str,int,float) or len(str(v)) > 48:
                    return False
                try:
                    if Decimal(str(v)) != 0:
                        return False
                except InvalidOperation:
                    return False
    return True


def _classify(response, raw, input_bound, output_cap):
    """Normalized adapter result plus closed native-meter state, no raw logs."""
    unknown = ProviderResult(PROVIDER, MODEL, error_class="uncertain", delivery_uncertain=True)
    if response.status_code != 200:
        return "unknown", unknown
    try:
        body = strict_json(raw)
        usage = body.get("usage")
        if type(usage) is not dict:
            return "unknown", unknown
        a,b,t,s,cache,tool = (usage.get(n) for n in ("total_input_tokens","total_output_tokens",
            "total_thought_tokens","total_tokens","total_cached_tokens","total_tool_use_tokens"))
        if not all(_token(x) for x in (a,b,t,s,cache,tool)) or not 0 < a or s != a+b+t:
            return "unknown", unknown
        # Numeric usage can be recorded even on a policy violation, never shown.
        known = ProviderResult(PROVIDER, MODEL, input_tokens=a, output_tokens=b+t,
                               reasoning_tokens=t, usage_known=True, error_class="invalid_output")
        if (body.get("model") != MODEL or body.get("object") != "interaction" or body.get("agent")
                or body.get("previous_interaction_id") or body.get("continuation_token")
                or body.get("store") is not None and body.get("store") is not False
                or body.get("service_tier") not in (None,"standard") or cache or tool
                or usage.get("grounding_tool_count") or not _costs_clear(body,usage) or a > input_bound
                or b+t > output_cap):
            return "unknown", replace(known, error_class="provider_blocked")
        if body.get("status") != "completed" or body.get("errors"):
            # Incomplete with positive confirmed spend is terminal, no continuation.
            return ("known", known) if body.get("status") == "incomplete" and not body.get("errors") else ("unknown", known)
        steps, chunks = body.get("steps"), []
        if type(steps) is not list or not 1 <= len(steps) <= 5:
            return "known", known
        for step in steps:
            if type(step) is not dict:
                return "unknown", known
            if step.get("type") == "thought":
                if set(step)-{"type","signature","summary"} or step.get("summary"):
                    return "unknown", known
            elif step.get("type") == "model_output":
                parts = step.get("content")
                if set(step) != {"type","content"} or type(parts) is not list or not 1 <= len(parts) <= 8:
                    return "known", known
                for part in parts:
                    if (type(part) is not dict or part.get("type") != "text" or type(part.get("text")) is not str
                            or set(part)-{"type","text","annotations"} or part.get("annotations")):
                        return "unknown", known
                    chunks.append(part["text"])
            else:
                return "unknown", known
        content = "".join(chunks)
        if not b or not content.strip() or len(content.encode("utf-8")) > 48_000:
            return "known", known
        return "known", replace(known, finish_reason="stop", content=content, error_class=None)
    except (ValueError, TypeError, UnicodeError, RecursionError, ArithmeticError):
        return "unknown", unknown




@dataclass(frozen=True)
class InteractionsWire(WireRequest):
    sealed: bytes = field(default=b"", repr=False)


@dataclass(frozen=True)
class MeteredReply(WireReply):
    result: ProviderResult | None = field(default=None, repr=False)


def build(prompt, policy, now=None):
    require_policy(policy,prompt,provider=PROVIDER,models=(MODEL,),now=now)
    if policy.operator != OPERATOR:
        raise AdmissionError("route_unverified")
    sealed = _seal(prompt.system,prompt.user,prompt.max_output_tokens)
    if len(sealed)>=64_000 or prompt.input_tokens != 2*len(sealed)+4_096:
        raise AdmissionError("context_too_large")
    return InteractionsWire(PROVIDER,MODEL,URL,{"x-goog-api-key":WITHHELD_CREDENTIAL},
                            {},policy,prompt,sealed)


def reviewed_prompt(system,user,output=2000):
    sealed = _seal(system,user,output)
    return PromptEnvelope(system,user,2*len(sealed)+4_096,output)


def verify(request, now=None):
    if type(request) is not InteractionsWire or request != build(request.prompt,request.policy,now):
        raise AdmissionError("route_unverified")


class _Lease:
    def __init__(self, authorize, remaining):
        self.authorize,self.remaining=authorize,remaining

    def seconds(self, cap=5.0):
        if self.authorize() is not True:
            raise AdmissionError("not_sent")
        left=self.remaining()
        if type(left) not in (int,float) or not math.isfinite(left) or not 0 < left <= 5:
            raise AdmissionError("not_sent")
        return min(cap,left)


class _Body(httpx.AsyncByteStream):
    def __init__(self, sealed, lease):
        self.sealed,self.lease=sealed,lease
        self.used=False

    async def __aiter__(self):
        if self.used:
            raise AdmissionError("not_sent")
        self.lease.seconds()
        self.used=True
        yield self.sealed


_HOST="generativelanguage.googleapis.com"


class _Socket(httpcore.AsyncNetworkStream):
    """Fence credential headers as well as body at the actual TLS-write boundary."""
    def __init__(self, raw, lease, tls=False):
        self.raw,self.lease,self.tls=raw,lease,tls

    async def start_tls(self,ssl_context,server_hostname=None,timeout=None):
        if self.tls or server_hostname!=_HOST:
            raise AdmissionError("not_sent")
        cap=self.lease.seconds(timeout if timeout is not None else 5.0)
        async with asyncio.timeout(cap):
            stream=await self.raw.start_tls(ssl_context,server_hostname,timeout=cap)
        return _Socket(stream,self.lease,tls=True)

    async def write(self,buffer,timeout=None):
        if not self.tls:
            raise AdmissionError("not_sent")
        cap=self.lease.seconds(timeout if timeout is not None else 5.0)
        async with asyncio.timeout(cap):
            await self.raw.write(buffer,timeout=cap)

    async def read(self,max_bytes,timeout=None):
        # A committed call may complete after the write lease; reading is
        # separately bounded and never permits another write.
        return await self.raw.read(max_bytes,timeout=timeout)

    async def aclose(self):
        await self.raw.aclose()

    def get_extra_info(self,info):
        return self.raw.get_extra_info(info)


class _Network(httpcore.AsyncNetworkBackend):
    def __init__(self,lease,native):
        self.lease,self.native=lease,native

    async def connect_tcp(self,host,port,timeout=None,local_address=None,socket_options=None):
        if host!=_HOST or port!=443 or local_address is not None or socket_options:
            raise AdmissionError("not_sent")
        cap=self.lease.seconds(timeout if timeout is not None else 5.0)
        async with asyncio.timeout(cap):
            stream=await self.native.connect_tcp(host,port,timeout=cap)
        return _Socket(stream,self.lease)

    async def connect_unix_socket(self,*args,**kwargs):
        raise AdmissionError("not_sent")


class _ResponseStream(httpx.AsyncByteStream):
    def __init__(self,stream):
        self.stream=stream

    async def __aiter__(self):
        async for chunk in self.stream:
            yield chunk

    async def aclose(self):
        await self.stream.aclose()


class _DirectTransport(httpx.AsyncBaseTransport):
    """Public httpcore pool with a dedicated, non-proxy, one-use TLS backend."""
    def __init__(self,lease,native=None):
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.minimum_version=ssl.TLSVersion.TLSv1_2
        tls.load_verify_locations(cafile=certifi.where())
        self.pool=httpcore.AsyncConnectionPool(
            ssl_context=tls,http1=True,http2=False,retries=0,max_connections=1,
            max_keepalive_connections=0,network_backend=_Network(lease,native if native is not None else httpcore.AnyIOBackend()))

    async def handle_async_request(self,req):
        native=httpcore.Request(
            method=req.method,url=str(req.url),headers=req.headers.raw,
            content=req.stream,extensions=req.extensions)
        reply=await self.pool.handle_async_request(native)
        return httpx.Response(reply.status,headers=reply.headers,stream=_ResponseStream(reply.stream))

    async def aclose(self):
        await self.pool.aclose()


class _OneWire(httpx.AsyncBaseTransport):
    def __init__(self,backend,request,key_hash,lease):
        self.backend,self.request,self.key_hash,self.lease=backend,request,key_hash,lease
        self.entered=False

    async def handle_async_request(self,req):
        key=req.headers.get("x-goog-api-key","")
        if (self.entered or req.method!="POST" or str(req.url)!=URL
                or type(req.stream) is not _Body or req.stream.lease is not self.lease
                or req.stream.sealed is not self.request.sealed
                or not compare_digest(sha256(key.encode("ascii","strict")).hexdigest(),self.key_hash)):
            raise AdmissionError("not_sent")
        left=self.lease.seconds()
        limits=req.extensions["timeout"]
        for name in ("connect","pool","write"):
            limits[name]=min(limits[name],left)
        self.entered=True
        return await self.backend.handle_async_request(req)

    async def aclose(self):
        await self.backend.aclose()


def send_interactions(request, *, key, key_hash, authorize, lease_remaining, timeout, transport=None):
    uncertain=ProviderResult(PROVIDER,MODEL,error_class="uncertain",delivery_uncertain=True)
    if (type(key) is not str or not _KEY.fullmatch(key)
            or not compare_digest(sha256(key.encode("ascii")).hexdigest(),key_hash)
            or type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0 < timeout <= 24):
        return "not_sent",MeteredReply(delivery_uncertain=True,result=uncertain)
    guard=None
    lease=_Lease(authorize,lease_remaining)
    async def once():
        nonlocal guard
        start=lease.seconds(timeout)
        backend=transport if transport is not None else _DirectTransport(lease)
        guard=_OneWire(backend,request,key_hash,lease)
        limits=httpx.Timeout(timeout,connect=start,pool=start,write=start)
        body=_Body(request.sealed,lease)
        async with httpx.AsyncClient(transport=guard,trust_env=False,follow_redirects=False,
                                     timeout=limits) as c:
            # Explicit stream preserves the identity of the single sealed body.
            outbound=httpx.Request("POST",URL,stream=body,headers={
                "Host":_HOST,"x-goog-api-key":key,"Content-Type":"application/json",
                "Accept":"application/json","Content-Length":str(len(request.sealed)),
                "Accept-Encoding":"identity"})
            response=await c.send(outbound,stream=True)
            try:
                if response.headers.get("content-encoding","identity").lower()!="identity":
                    return "unknown",MeteredReply(response.status_code,delivery_uncertain=True,result=uncertain)
                data=bytearray()
                async for chunk in response.aiter_raw(chunk_size=8192):
                    if len(data)+len(chunk)>MAX_RESPONSE:
                        return "unknown",MeteredReply(response.status_code,delivery_uncertain=True,result=uncertain)
                    data.extend(chunk)
                phase,result=_classify(response,bytes(data),request.prompt.input_tokens,request.prompt.max_output_tokens)
                if not guard.entered or not body.used:  # no accepted receipt without a consumed body
                    phase,result="unknown",uncertain
                return phase,MeteredReply(response.status_code,delivery_uncertain=phase!="known",result=result)
            finally:
                await response.aclose()
    try:
        verify(request)
        async def timeboxed():
            return await asyncio.wait_for(once(),timeout)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(timeboxed())
    except (OSError,httpx.HTTPError,httpcore.TimeoutException,httpcore.NetworkError,
            httpcore.ProtocolError,ValueError,TypeError,UnicodeError,OverflowError):
        pass
    # Once an admitted transport begins, an exception cannot prove no provider
    # consumption. Lose the grant and freeze rather than retry/fallback.
    return ("unknown" if guard and guard.entered else "not_sent"),MeteredReply(delivery_uncertain=True,result=uncertain)


def parse(reply, policy):
    if type(reply) is MeteredReply and policy.model == MODEL and reply.result is not None:
        return reply.result
    return ProviderResult(PROVIDER,MODEL,error_class="uncertain",delivery_uncertain=True)
