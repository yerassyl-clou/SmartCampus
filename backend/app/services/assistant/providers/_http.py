"""Shared bounded one-shot server transport and normalizers. No provider discovery or retries."""
import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, replace
import json
import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from time import monotonic
from types import MappingProxyType
from urllib.parse import urlsplit
import httpx
import httpcore

from ._canonical_tls import CanonicalCloudflareTransport, NoCanonicalWire

from ..contracts import (
    AdmissionError, AxForgeProductionSyntheticPolicy, PromptEnvelope, ProviderResult, RoutePolicy, WireReply, WireRequest, require_policy,
)
from ..diagnostics import diagnostic
from ..timing import CANONICAL_CF_READ_SECONDS, REQUEST_SECONDS

MAX_RESPONSE = 131072
# An inert plan marker, never a provider credential. Materialize only after
# the production DB dispatch barrier; this transport always refuses it.
WITHHELD_CREDENTIAL = "__smartcampus_withheld_bearer_v1__"
_PATHS = {
    "openrouter": ("openrouter.ai", "/api/v1/chat/completions"),
    "gemini": ("generativelanguage.googleapis.com", "/v1beta/models/gemini-3.1-flash-lite:generateContent"),
    "groq": ("api.groq.com", "/openai/v1/chat/completions"),
}
_CF = re.compile(r"/client/v4/accounts/[0-9a-f]{32}/ai/run/@cf/zai-org/glm-4\.7-flash\Z", re.ASCII)
_PAYLOAD_FIELDS = {
    "openrouter": {"model", "messages", "max_tokens", "temperature", "reasoning",
                   "response_format", "transforms", "stream", "provider"},
    "gemini": {"systemInstruction", "contents", "generationConfig"},
    "cloudflare": {"messages", "temperature", "max_completion_tokens", "n", "stream", "store",
                   "chat_template_kwargs", "response_format"},
    "groq": {"model", "messages", "max_completion_tokens", "reasoning_effort",
             "include_reasoning", "service_tier", "stream", "response_format"},
}
_FREE_PRICE = {"prompt": 0, "completion": 0, "request": 0, "image": 0}

# Independent, exact compiler pins, not entries in the egress allowlist.
_STAGED_V2_PINS = MappingProxyType({
    "zai": ("glm-4.7-flash", "Z.AI", "https://api.z.ai/api/paas/v4/chat/completions"),
    "axforge": ("qwen3.8-27b", "AxForge", "https://api.axforge.ai/v1/chat/completions"),
})


@dataclass(frozen=True)
class StagedV2WireRequest(WireRequest):
    """A validated transport specimen which must never leave this process."""


def _is_staged_v2(request):
    return isinstance(request, StagedV2WireRequest) or (
        isinstance(request, WireRequest)
        and type(request.provider) is str
        and request.provider in _STAGED_V2_PINS
    )


def bind_staged_v2_request(*, provider, model, url, headers, payload, policy, prompt, now=None):
    """Validate the exact reviewed candidate envelope, not authority to dispatch.

    This only stages the existing adapters for offline review. The current
    durable mark has no exact-account/window proof bound to the held request;
    a RoutePolicy and a key alone are not that receipt. Both send entry points
    reject this type and these provider IDs even if a catalogue adds them.
    """
    pin = _STAGED_V2_PINS.get(provider) if type(provider) is str else None
    if (pin is None or type(policy) not in (RoutePolicy, AxForgeProductionSyntheticPolicy) or type(prompt) is not PromptEnvelope
            or type(model) is not str or model != pin[0] or policy.operator != pin[1]):
        raise AdmissionError("route_unverified")
    require_policy(policy, prompt, provider=provider, models=(pin[0],), now=now)
    if type(url) is not str or url != pin[2]:
        raise AdmissionError("invalid_destination")

    if not isinstance(headers, Mapping):
        raise AdmissionError("invalid_headers")
    copied_headers = dict(headers)
    if any(type(k) is not str or type(v) is not str for k, v in copied_headers.items()):
        raise AdmissionError("invalid_headers")
    hdr = {k.lower(): v for k, v in copied_headers.items()}
    authorization = hdr.get("authorization", "")
    if (len(hdr) != len(copied_headers)
            or set(hdr) - {"authorization", "content-type", "accept"}
            or hdr.get("content-type") != "application/json"
            or hdr.get("accept", "application/json") != "application/json"
            or not authorization.startswith("Bearer ") or not authorization[7:]
            or any(not 33 <= ord(c) <= 126 for c in authorization[7:])):
        raise AdmissionError("invalid_headers")

    # Lazy imports avoid a cycle; each provider owns its exact wire grammar.
    if provider == "zai":
        from .zai import validate_payload
    else:
        from .axforge import validate_payload
    validate_payload(payload, policy, prompt)
    try:
        serial = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        if len(serial.encode("utf-8", "strict")) > 4_194_304:
            raise AdmissionError("invalid_payload")
        sealed = json.loads(serial)
    except (TypeError, ValueError, RecursionError):
        raise AdmissionError("invalid_payload") from None
    # The isolated validation is not a future dispatch permit. Any approved
    # live path must independently check the durable proof against the sealed
    # request rather than treating this class, flags or headers as authority.
    return StagedV2WireRequest(provider, model, url, copied_headers, sealed, policy, prompt)


def _destination(provider, url):
    if not isinstance(url, str) or len(url) > 512:
        raise AdmissionError("invalid_destination")
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.query or parts.fragment or "?" in url or "#" in url
            or re.search(r"[\x00-\x20\x7f]", url)):
        raise AdmissionError("invalid_destination")
    if provider == "cloudflare":
        if parts.netloc != "api.cloudflare.com" or not _CF.fullmatch(parts.path):
            raise AdmissionError("invalid_destination")
    elif _PATHS.get(provider) != (parts.netloc, parts.path):
        raise AdmissionError("invalid_destination")


def _validate_binding(r, now=None):
    if _is_staged_v2(r):
        raise AdmissionError("route_unverified")
    require_policy(r.policy, r.prompt, provider=r.provider, models=(r.model,), now=now)
    _destination(r.provider, r.url)
    hdr = {str(k).lower(): v for k, v in r.headers.items()}
    key = "x-goog-api-key" if r.provider == "gemini" else "authorization"
    if (len(hdr) != len(r.headers) or set(hdr) - {key, "content-type", "accept"}
            or key not in hdr or not isinstance(hdr[key], str)
            or not hdr[key].strip() or any(not isinstance(v, str) or re.search(r"[\r\n]", v) for v in hdr.values())
            or (key == "authorization" and (not hdr[key].startswith("Bearer ") or not hdr[key][7:].strip()))):
        raise AdmissionError("invalid_headers")
    p = r.payload
    if (not isinstance(p, dict) or set(p) != _PAYLOAD_FIELDS[r.provider]
            or (r.provider in {"openrouter", "groq"} and p.get("model") != r.model)):
        raise AdmissionError("invalid_payload")
    if r.provider == "gemini":
        config = p["generationConfig"]
        if (p["systemInstruction"] != {"parts": [{"text": r.prompt.system}]}
                or p["contents"] != [{"role": "user", "parts": [{"text": r.prompt.user}]}]
                or not isinstance(config, dict) or set(config) != {
                    "candidateCount", "maxOutputTokens", "temperature", "responseMimeType",
                    "responseJsonSchema", "thinkingConfig"}
                or config["candidateCount"] != 1 or config["responseMimeType"] != "application/json"
                or config["thinkingConfig"] != {"thinkingLevel": "MINIMAL", "includeThoughts": False}
                or config["maxOutputTokens"] != r.prompt.max_output_tokens):
            raise AdmissionError("invalid_payload")
    else:
        if (p["messages"] != [{"role": "system", "content": r.prompt.system},
                              {"role": "user", "content": r.prompt.user}]
                or p["stream"] is not False
                or p["max_tokens" if r.provider == "openrouter" else "max_completion_tokens"]
                != r.prompt.max_output_tokens):
            raise AdmissionError("invalid_payload")
    if r.provider == "cloudflare" and (
            p["store"] is not False or type(p["n"]) is not int or p["n"] != 1
            or p["chat_template_kwargs"] != {"enable_thinking": False}
            or p["chat_template_kwargs"]["enable_thinking"] is not False
            or p["response_format"] != {"type": "json_object"}):
        raise AdmissionError("invalid_payload")
    if r.provider == "groq" and (p["service_tier"] != "on_demand" or p["include_reasoning"] is not False
            or p["reasoning_effort"] != "low" or r.prompt.input_tokens + r.prompt.max_output_tokens > 1500):
        raise AdmissionError("invalid_payload")
    if r.provider == "openrouter":
        routing = {"only": [r.policy.operator], "allow_fallbacks": False, "require_parameters": True,
                   "data_collection": "deny", "zdr": True, "max_price": _FREE_PRICE}
        sent_routing = p["provider"]
        if (sent_routing != routing or sent_routing["allow_fallbacks"] is not False
                or sent_routing["require_parameters"] is not True or sent_routing["zdr"] is not True
                or any(type(v) is not int for v in sent_routing["max_price"].values())
                or p["transforms"] != [] or p["reasoning"] != {"effort": "low", "exclude": True}):
            raise AdmissionError("route_unverified")


def bind_request(*, provider, model, url, headers, payload, policy, prompt, now=None):
    r = WireRequest(provider, model, url, dict(headers), payload, policy, prompt)
    _validate_binding(r, now)
    return r


def _pairs(items):
    out = {}
    for key, value in items:
        if not key.strip() or key in out:
            raise ValueError("invalid json key")
        out[key] = value
    return out


def strict_json(body):
    """Parse one UTF-8 JSON object; reject duplicate/blank keys and nonfinite values."""
    def bad(_):
        raise ValueError("invalid number")
    if isinstance(body, (bytes, bytearray)):
        if len(body) > MAX_RESPONSE:
            raise ValueError("response too large")
        body = body.decode("utf-8", "strict")
    if not isinstance(body, str) or len(body.encode("utf-8")) > MAX_RESPONSE:
        raise ValueError("invalid response size")
    obj = json.loads(body, object_pairs_hook=_pairs, parse_constant=bad)
    if not isinstance(obj, dict):
        raise ValueError("not an object")
    return obj


def _retry_after(s, now=None):
    if not s:
        return None
    if re.fullmatch("[0-9]{1,10}", s):
        return int(s)
    try:
        date = parsedate_to_datetime(s)
        if date.tzinfo is None:
            return None
        return max(0, math.ceil((date - (now or datetime.now(timezone.utc))).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


def _is_quota(provider, body):
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return False
    # Only explicit provider machine codes. A retry header alone does not prove
    # that the content was rejected before generation.
    if provider == "openrouter":
        return error.get("code") == 429
    if provider == "gemini":
        return error.get("status") == "RESOURCE_EXHAUSTED"
    if provider == "groq":
        return error.get("code") == "rate_limit_exceeded" or error.get("type") in ("tokens", "rate_limit_exceeded")
    # Unknown Cloudflare envelope: be conservative rather than send twice.
    return False


class _DispatchLeaseExpired(Exception):
    pass


async def _send(r, seconds, transport, body_admission=None, deadline_alive=None, *, canonical_cf_long_read=False):
    if _is_staged_v2(r):
        return WireReply(error_class="skipped_policy")
    status = None

    def observe(reason):
        diagnostic(r.provider, "transport", reason, status=status)

    async def go():
        nonlocal status
        active_transport = transport
        if body_admission is not None and transport is None:
            if r.provider != "cloudflare" or not callable(deadline_alive):
                raise NoCanonicalWire()
            active_transport = CanonicalCloudflareTransport(r.url, body_admission, deadline_alive)
        timeout = seconds
        if canonical_cf_long_read:
            # Allow time for an already-sent response, not for connecting or writing.
            phase = min(seconds, 5.0)
            timeout = httpx.Timeout(seconds, connect=phase, write=phase, pool=phase)
        async with httpx.AsyncClient(transport=active_transport, timeout=timeout, follow_redirects=False,
                                     trust_env=False) as client:
            headers = {**r.headers, "Accept-Encoding": "identity"}
            body_args = {"json": r.payload}
            if body_admission is not None:
                # The real transport repeats the live check on header and
                # body TLS writes; injected offline transports still fence
                # the body. Check a cheap absolute deadline before connect.
                body_gate = deadline_alive if transport is None else body_admission
                if not body_gate():
                    raise _DispatchLeaseExpired()
                serialized = httpx.Request("POST", r.url, json=r.payload).content
                consumed = False

                async def guarded_body():
                    nonlocal consumed
                    if consumed or not body_gate():
                        raise _DispatchLeaseExpired()
                    consumed = True
                    yield serialized

                headers["Content-Length"] = str(len(serialized))
                body_args = {"content": guarded_body()}
            async with client.stream("POST", r.url, headers=headers, **body_args) as res:
                status = res.status_code
                retry = _retry_after(res.headers.get("retry-after"))
                if 300 <= status < 400:
                    observe("redirect")
                    return WireReply(status, error_class="uncertain", delivery_uncertain=True)
                if res.headers.get("content-encoding", "identity").lower() != "identity":
                    observe("unsupported_encoding")
                    return WireReply(status, error_class="uncertain", delivery_uncertain=True)
                data = bytearray()
                async for part in res.aiter_bytes(chunk_size=8192):
                    if len(data) + len(part) > MAX_RESPONSE:
                        observe("response_limit")
                        return WireReply(status, error_class="invalid_output", delivery_uncertain=status >= 500)
                    data.extend(part)
                try:
                    body = strict_json(data)
                except (ValueError, UnicodeError, RecursionError):
                    observe("invalid_json")
                    body = None
                if status != 200:
                    observe("http_status")
                # The provider adapters know their own error envelopes. A bounded,
                # parsed reply is not itself proof that no inference occurred.
                if r.provider in ("openrouter", "gemini", "cloudflare") and isinstance(body, dict) and status < 500:
                    return WireReply(status, body, retry_after_seconds=retry)
                if status == 429 and _is_quota(r.provider, body):
                    return WireReply(status, retry_after_seconds=retry, error_class="rate_limit")
                if status == 401:
                    return WireReply(status, error_class="auth")
                if status == 403:
                    return WireReply(status, error_class="provider_blocked")
                if status >= 500 or status in (408, 425, 429):
                    return WireReply(status, error_class="uncertain", delivery_uncertain=True)
                if status != 200 or body is None:
                    return WireReply(status, error_class="invalid_output")
                return WireReply(status, body)
    try:
        return await asyncio.wait_for(go(), timeout=seconds)
    except (_DispatchLeaseExpired, NoCanonicalWire):
        observe("dispatch_lease_expired")
        return WireReply(error_class="uncertain", delivery_uncertain=True)
    except (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout) as exc:
        observe("connect_timeout" if isinstance(exc, httpx.ConnectTimeout) else
                "connect_error" if isinstance(exc, httpx.ConnectError) else "pool_timeout")
        return WireReply(error_class="provider_unavailable")  # before a request body was delivered
    except (TimeoutError, httpx.HTTPError, httpcore.NetworkError, httpcore.TimeoutException,
            httpcore.ProtocolError) as exc:
        observe("request_timeout" if isinstance(exc, TimeoutError) else
                "read_timeout" if isinstance(exc, httpx.ReadTimeout) else
                "write_timeout" if isinstance(exc, httpx.WriteTimeout) else
                "read_error" if isinstance(exc, httpx.ReadError) else
                "write_error" if isinstance(exc, httpx.WriteError) else
                "protocol_error" if isinstance(exc, httpx.ProtocolError) else "http_error")
        return WireReply(error_class="uncertain", delivery_uncertain=True)


def send_once(request, *, timeout_seconds, transport=None, body_admission=None, deadline_alive=None,
              canonical_cf_long_read=False):
    """Call once from a synchronous worker. No I/O on invalid/expired policy."""
    started = monotonic() if canonical_cf_long_read is True else None
    if _is_staged_v2(request):
        return WireReply(error_class="skipped_policy")
    try:
        # Seal the compiler's outgoing shape before the last policy evaluation.
        # The HTTP worker receives its own copy, not the caller's mutable dicts.
        serial = json.dumps(request.payload, ensure_ascii=False, allow_nan=False)
        if len(serial.encode("utf-8")) > 4_194_304:
            raise AdmissionError("invalid_payload")
        request = replace(request, headers=dict(request.headers), payload=json.loads(serial))
        _validate_binding(request)
        if any(name.lower() == "authorization" and value == f"Bearer {WITHHELD_CREDENTIAL}"
               for name, value in request.headers.items()):
            raise AdmissionError("unmaterialized_credential")
    except (ValueError, TypeError, AttributeError):
        if type(request) is WireRequest:
            diagnostic(request.provider, "transport", "request_rejected")
        return WireReply(error_class="skipped_policy")
    if type(canonical_cf_long_read) is not bool or canonical_cf_long_read and (
            request.provider != "cloudflare" or request.policy.operator != "cloudflare"
            or not callable(body_admission) or not callable(deadline_alive)):
        return WireReply(error_class="skipped_policy")
    max_wait = CANONICAL_CF_READ_SECONDS if canonical_cf_long_read else REQUEST_SECONDS
    if (isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= max_wait):
        diagnostic(request.provider, "transport", "invalid_timeout")
        return WireReply(error_class="deadline")
    async def send_budgeted():
        # Charge request serialization, revalidation and event-loop setup
        # against this already admissible send's original deadline.
        remaining = timeout_seconds - (monotonic() - started)
        if not 0 < remaining <= timeout_seconds or not deadline_alive():
            return WireReply(error_class="uncertain", delivery_uncertain=True)
        return await _send(request, remaining, transport, body_admission, deadline_alive,
                           canonical_cf_long_read=True)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        if canonical_cf_long_read:
            return asyncio.run(send_budgeted())
        if body_admission is None:
            return asyncio.run(_send(request, timeout_seconds, transport))
        return asyncio.run(_send(request, timeout_seconds, transport, body_admission, deadline_alive))
    diagnostic(request.provider, "transport", "sync_worker_required")
    return WireReply(error_class="sync_worker_required")


def failed(reply, *, provider, model):
    return ProviderResult(provider, model, error_class=reply.error_class or "invalid_output",
                          delivery_uncertain=reply.delivery_uncertain, retry_after_seconds=reply.retry_after_seconds)


def count_tokens(n):
    return n if type(n) is int and 0 <= n <= 2**31-1 else None


def parse_openai(reply, *, provider, model):
    """Parse exactly one OpenAI-style text generation; never disclose raw response/errors."""
    if reply.error_class or reply.status_code != 200 or not isinstance(reply.body, dict):
        return failed(reply, provider=provider, model=model)
    body = reply.body
    usage = body.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("completion_tokens_details")
    inp, out = count_tokens(usage.get("prompt_tokens")), count_tokens(usage.get("completion_tokens"))
    reasoning = count_tokens(details.get("reasoning_tokens")) if isinstance(details, dict) else None
    if reasoning is not None and (out is None or reasoning > out):
        inp = out = reasoning = None
    def result(**kwargs):
        return ProviderResult(provider, model, input_tokens=inp, output_tokens=out,
                              reasoning_tokens=reasoning, usage_known=inp is not None and out is not None, **kwargs)
    if body.get("model") != model or body.get("error"):
        return result(error_class="invalid_output")
    choices = body.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return result(error_class="invalid_output")
    choice = choices[0]
    reason = choice.get("finish_reason")
    message = choice.get("message")
    if not isinstance(message, dict):
        return result(error_class="invalid_output")
    if reason in ("content_filter", "safety") or message.get("refusal"):
        return result(finish_reason="refusal", error_class="provider_blocked")
    if (reason != "stop" or message.get("role") != "assistant" or message.get("tool_calls")
            or message.get("function_call") or not isinstance(message.get("content"), str)
            or not message["content"].strip() or len(message["content"].encode("utf-8")) > MAX_RESPONSE):
        return result(error_class="invalid_output")
    return result(finish_reason="stop", content=message["content"])
