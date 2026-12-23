"""Dormant wire adapter for the exact direct Z.AI Standard API candidate.

This module registers no routes, reads no environment variables and sends no
requests. Separate synthetic-only admission, account and billing/usage proof
are required before enabling the transport in protected Preview.
"""

from decimal import Decimal, InvalidOperation

from ..contracts import (
    AdmissionError, OptionalPreviewRoutePolicy, PromptEnvelope, ProviderResult, RoutePolicy, WireReply,
    WireRequest, require_policy,
)
from ..diagnostics import diagnostic
from ._http import bind_staged_v2_request, strict_json

PROVIDER = "zai"
MODEL = "glm-4.7-flash"
OPERATOR = "Z.AI"
URL = "https://api.z.ai/api/paas/v4/chat/completions"
MAX_CONTEXT_TOKENS = 200_000
MAX_OUTPUT_TOKENS = 2_000
_MAX_CONTENT_BYTES = 48_000
_AUTH_CODES = frozenset({"1000", "1001", "1003", "1005"})
_PRICE_KEYS = ("cost", "total_cost")


def _payload(prompt: PromptEnvelope) -> dict:
    return {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": prompt.system},
            {"role": "user", "content": prompt.user},
        ],
        "max_tokens": prompt.max_output_tokens,
        "stream": False,
        "do_sample": False,
        "thinking": {"type": "disabled"},
        # Direct API support for response_format is unverified on this Flash
        # model. The shared existing prompt demands one JSON object.
    }


def validate_payload(payload, policy: RoutePolicy, prompt: PromptEnvelope) -> None:
    """Exact provider grammar, also applied by the staged shared boundary."""
    if (type(policy) not in (RoutePolicy, OptionalPreviewRoutePolicy) or type(prompt) is not PromptEnvelope
            or (policy.provider, policy.model, policy.operator) != (PROVIDER, MODEL, OPERATOR)):
        raise AdmissionError("route_unverified")
    if (type(prompt.input_tokens) is not int or type(prompt.max_output_tokens) is not int
            or min(prompt.input_tokens, prompt.max_output_tokens) < 1
            or prompt.max_output_tokens > MAX_OUTPUT_TOKENS
            or prompt.input_tokens + prompt.max_output_tokens > MAX_CONTEXT_TOKENS):
        raise AdmissionError("context_too_large")
    if (type(payload) is not dict or type(payload.get("max_tokens")) is not int
            or payload.get("do_sample") is not False or payload.get("stream") is not False
            or payload != _payload(prompt)):
        raise AdmissionError("invalid_payload")


def build_request(
    prompt: PromptEnvelope, policy: RoutePolicy, *, secret: str,
    now: float | None = None, schema: dict,
) -> WireRequest:
    # The stricter active account policy caps this model's published context.
    require_policy(policy, prompt, provider=PROVIDER, models=(MODEL,), now=now)
    if policy.operator != OPERATOR:
        raise AdmissionError("route_unverified")
    if not isinstance(secret, str) or not secret or any(not 33 <= ord(c) <= 126 for c in secret):
        raise AdmissionError("zai_secret_invalid")
    if not isinstance(schema, dict) or not schema:
        raise AdmissionError("invalid_payload")
    return bind_staged_v2_request(
        provider=PROVIDER, model=MODEL, url=URL,
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        payload=_payload(prompt), policy=policy, prompt=prompt, now=now,
    )


def _token(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 10_000_000 else None


def _zero(value: object) -> bool:
    if type(value) not in (int, float, str):
        return False
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return False
    return amount.is_finite() and amount.is_zero()


def _usage(body: dict) -> tuple[int | None, int | None, int | None]:
    values = body.get("usage")
    if not isinstance(values, dict):
        return None, None, None
    inp = _token(values.get("prompt_tokens"))
    out = _token(values.get("completion_tokens"))
    total = _token(values.get("total_tokens"))
    if inp is None or inp == 0 or out is None or total is None or inp + out != total:
        return None, None, None
    details = values.get("prompt_tokens_details")
    if details is not None:
        cached = _token(details.get("cached_tokens", 0)) if isinstance(details, dict) else None
        if cached is None or cached > inp:
            return None, None, None
    detail = values.get("completion_tokens_details")
    thoughts = None
    if detail is not None:
        if not isinstance(detail, dict):
            return None, None, None
        if "reasoning_tokens" in detail:
            thoughts = _token(detail["reasoning_tokens"])
            if thoughts is None or thoughts > out:
                return None, None, None
    return inp, out, thoughts


def _error(body: dict) -> str | None:
    # Docs show both an error object with a decimal string and a flat example.
    detail = body.get("error", body)
    code = detail.get("code") if isinstance(detail, dict) else None
    if type(code) is int and 1000 <= code <= 9999:
        return str(code)
    if type(code) is str and len(code) == 4 and code.isascii() and code.isdigit():
        return code
    return None


def parse_response(reply: WireReply, policy: RoutePolicy) -> ProviderResult:
    status = reply.status_code
    body = reply.body if isinstance(reply.body, dict) else {}
    inp, out, thoughts = _usage(body)

    def result(label, *, error=None, uncertain=False, finish=None, content=None, metered=False):
        known = metered and inp is not None and out is not None
        diagnostic(PROVIDER, "adapter", label, status=status, usage_known=known)
        return ProviderResult(
            provider=PROVIDER, model=MODEL, finish_reason=finish, content=content,
            input_tokens=inp if known else None, output_tokens=out if known else None,
            reasoning_tokens=thoughts if known else None, usage_known=known,
            error_class=error, delivery_uncertain=uncertain,
            # Do not promote any unverified 429 or arbitrary Retry-After to a
            # proof of rejection before generation.
        )

    if not isinstance(policy, RoutePolicy) or (policy.provider, policy.model, policy.operator) != (
        PROVIDER, MODEL, OPERATOR,
    ):
        return result("policy_mismatch", error="uncertain", uncertain=True)
    if reply.delivery_uncertain:
        return result("wire_uncertain", error="uncertain", uncertain=True)
    if reply.error_class is not None:
        if status is None and reply.error_class == "provider_unavailable":
            return result("wire_rejected", error="provider_unavailable")
        return result("wire_rejected", error="uncertain", uncertain=True)

    if status != 200 or "error" in body or "code" in body:
        code = _error(body)
        if body and not any(key in body for key in ("choices", "usage", "web_search")):
            if status == 401 and code in _AUTH_CODES:
                return result("gateway_rejected", error="auth")
            if status == 403 and code == "1220":
                return result("gateway_rejected", error="auth")
            if status == 429 and code == "1113":
                return result("gateway_rejected", error="skipped_billing")
            if status == 400 and code == "1301":
                return result("refused", error="provider_blocked", finish="content_filter")
        return result("error_shape_unrecognized", error="uncertain", uncertain=True)

    if body.get("model") != MODEL:
        # A different model receipt cannot settle this account/route reservation.
        return result("operator_or_model_mismatch", error="provider_blocked")
    metering = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    if any(key in source and not _zero(source[key]) for source in (body, metering) for key in _PRICE_KEYS):
        return result("missing_or_nonzero_cost", error="provider_blocked", metered=True)
    if body.get("web_search") not in (None, []):
        return result("provider_envelope_invalid", error="provider_blocked", metered=True)
    if inp is None or out is None:
        return result("provider_envelope_invalid", error="invalid_output")
    if out > min(MAX_OUTPUT_TOKENS, policy.max_output_tokens):
        return result("completion_cap_exceeded", error="invalid_output", metered=True)
    if inp > policy.max_input_tokens or inp + out > min(MAX_CONTEXT_TOKENS, policy.context_tokens):
        return result("provider_envelope_invalid", error="invalid_output", metered=True)
    choices = body.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return result("choices_shape_invalid", error="invalid_output", metered=True)
    choice = choices[0]
    finish = choice.get("finish_reason")
    msg = choice.get("message")
    if finish == "sensitive" or (isinstance(msg, dict) and msg.get("refusal")):
        return result("refused", error="provider_blocked", finish="content_filter", metered=True)
    if finish == "network_error":
        return result("wire_uncertain", error="uncertain", uncertain=True)
    if finish != "stop":
        return result("finish_not_stop", error="invalid_output", metered=True)
    if (
        out == 0 or choice.get("error") or not isinstance(msg, dict) or msg.get("role") != "assistant"
        or msg.get("tool_calls") not in (None, []) or msg.get("function_call") is not None
        or msg.get("reasoning_content") not in (None, "") or thoughts not in (None, 0)
    ):
        return result("message_shape_invalid", error="invalid_output", metered=True)
    content = msg.get("content")
    if not isinstance(content, str) or not content.strip():
        return result("content_shape_invalid", error="invalid_output", metered=True)
    try:
        size = len(content.encode("utf-8", "strict"))
        if size > _MAX_CONTENT_BYTES:
            return result("content_too_large", error="invalid_output", metered=True)
        strict_json(content)
    except (ValueError, UnicodeError, RecursionError):
        return result("content_shape_invalid", error="invalid_output", metered=True)
    # The grounded schema/quote/fact validator still runs before publication.
    return result("parsed_completion", finish="stop", content=content, metered=True)
