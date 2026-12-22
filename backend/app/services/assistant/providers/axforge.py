"""Staged AxForge Serverless adapter; never registers, enables or dispatches a route.

AxForge meters its shared free grant and then prepaid funds. Token usage is
not a receipt of zero cash spend. Admission must check a live, exact-account,
non-billable allowance and reserve the complete wire request before sending.
A key alone is not evidence. The current DPA permits per-account RAM reuse
of content: keep ordinary documents off this route until independently approved.
"""
from decimal import Decimal, InvalidOperation

from ..contracts import AdmissionError, PromptEnvelope, ProviderResult, RoutePolicy, WireReply, WireRequest, require_policy
from ..validate import response_schema
from ._http import bind_staged_v2_request, count_tokens, strict_json

PROVIDER = "axforge"
OPERATOR = "AxForge"
MODEL = "qwen3.8-27b"
URL = "https://api.axforge.ai/v1/chat/completions"
CONTEXT_CEILING = 262_144  # Published model ceiling, not an account-capacity grant.
OUTPUT_CEILING = 2_000
_CONTENT_BYTES = 48_000


def _payload(prompt: PromptEnvelope, schema: dict) -> dict:
    return {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": prompt.system},
            {"role": "user", "content": prompt.user},
        ],
        "max_tokens": prompt.max_output_tokens,
        "temperature": 0.1,
        # Qwen3.8 answers without thinking when not requested; make the
        # server-owned intention explicit. Never send tools or remote assets.
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "smartcampus_answer", "strict": True, "schema": schema},
        },
        "stream": False,
    }


def _canonical_wire(value) -> str:
    import json
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError, RecursionError):
        raise AdmissionError("invalid_payload") from None


def validate_payload(payload, policy: RoutePolicy, prompt: PromptEnvelope) -> None:
    """Use again at the shared HTTP boundary when the route is integrated."""
    if (not isinstance(policy, RoutePolicy) or not isinstance(prompt, PromptEnvelope)
            or (policy.provider, policy.model, policy.operator) != (PROVIDER, MODEL, OPERATOR)):
        raise AdmissionError("route_unverified")
    if (type(prompt.input_tokens) is not int or type(prompt.max_output_tokens) is not int
            or min(prompt.input_tokens, prompt.max_output_tokens) < 1
            or prompt.max_output_tokens > OUTPUT_CEILING
            or prompt.input_tokens + prompt.max_output_tokens > CONTEXT_CEILING
            or type(policy.context_tokens) is not int
            or not 0 < policy.context_tokens <= CONTEXT_CEILING):
        raise AdmissionError("context_too_large")
    # JSON comparison distinguishes True from 1 and stops extra parameters
    # or instructions from being smuggled through the schema or wire options.
    if _canonical_wire(payload) != _canonical_wire(_payload(prompt, response_schema())):
        raise AdmissionError("invalid_payload")


def build_request(
    prompt: PromptEnvelope, policy: RoutePolicy, *, secret: str, now: int, schema: dict,
) -> WireRequest:
    """Compile only; the shared transport must separately admit this exact route."""
    require_policy(policy, prompt, provider=PROVIDER, models=(MODEL,), now=now)
    if not isinstance(secret, str) or not secret or not secret.isascii() or not secret.isprintable() or any(ch.isspace() for ch in secret):
        raise AdmissionError("axforge_secret_missing")
    return bind_staged_v2_request(
        provider=PROVIDER, model=MODEL, url=URL,
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json", "Accept": "application/json"},
        payload=_payload(prompt, schema), policy=policy, prompt=prompt, now=now,
    )


def _usage(body: dict) -> tuple[int | None, int | None, int | None]:
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return None, None, None
    inp = count_tokens(usage.get("prompt_tokens"))
    out = count_tokens(usage.get("completion_tokens"))
    total = count_tokens(usage.get("total_tokens"))
    reasoning = None
    if "completion_tokens_details" in usage:
        details = usage["completion_tokens_details"]
        if not isinstance(details, dict):
            return None, None, None
        if "reasoning_tokens" in details:
            reasoning = count_tokens(details["reasoning_tokens"])
            if reasoning is None or out is None or reasoning > out:
                return None, None, None
    if inp is None or inp == 0 or out is None or total != inp + out:
        return None, None, None
    return inp, out, reasoning


def _unexpected_cost(body: dict) -> bool:
    # The documented completion does not include cash cost. Do not assume
    # missing cost means zero; fail on any contradictory cost assertion.
    usage = body.get("usage")
    for bag in (body, usage if isinstance(usage, dict) else {}):
        for key in ("cost", "total_cost"):
            if key in bag:
                value = bag[key]
                if type(value) not in (int, float, str) or len(str(value)) > 64:
                    return True
                try:
                    number = Decimal(str(value))
                    if not number.is_finite() or not number.is_zero():
                        return True
                except InvalidOperation:
                    return True
    return False


def _rejected_code(data: dict) -> str | None:
    # Never infer pre-generation from an HTTP status alone or mix an error
    # with usage/choices. Narrow documented envelope; retain reserve otherwise.
    if set(data) != {"error"} or not isinstance(data["error"], dict):
        return None
    error = data["error"]
    if set(error) - {"code", "type", "message", "param"}:
        return None
    code = error.get("code")
    return code if type(code) is str else None


def parse_response(reply: WireReply, policy: RoutePolicy) -> ProviderResult:
    """Return only normalized assistant content, usage and bounded categories."""
    if (not isinstance(policy, RoutePolicy)
            or (policy.provider, policy.model, policy.operator) != (PROVIDER, MODEL, OPERATOR)
            or type(policy.max_output_tokens) is not int or policy.max_output_tokens < 1):
        return ProviderResult(PROVIDER, MODEL, error_class="provider_blocked")

    def result(*, error=None, uncertain=False, finish=None, content=None, usage=(None, None, None), retry=None):
        inp, out, reasoning = usage
        return ProviderResult(
            PROVIDER, MODEL, finish_reason=finish, content=content,
            input_tokens=inp, output_tokens=out, reasoning_tokens=reasoning,
            usage_known=inp is not None and out is not None,
            error_class=error, delivery_uncertain=uncertain, retry_after_seconds=retry,
        )

    if not isinstance(reply, WireReply) or reply.delivery_uncertain:
        return result(error="uncertain", uncertain=True)
    if reply.error_class is not None:
        if reply.error_class in ("connect_failed", "provider_unavailable") and reply.status_code is None:
            return result(error="provider_unavailable")
        return result(error="uncertain", uncertain=True)

    body = reply.body if isinstance(reply.body, dict) else {}
    status = reply.status_code
    if status != 200 or "error" in body:
        code = _rejected_code(body)
        if status == 429 and code == "rate_limit_error":
            retry = reply.retry_after_seconds
            return result(error="rate_limit", retry=retry if type(retry) is int and 0 <= retry <= 86_400 else None)
        if status == 401 and code in ("invalid_api_key", "missing_api_key"):
            return result(error="auth")
        if status == 403 and code == "scope_denied":
            return result(error="provider_blocked")
        if status == 402 and code == "insufficient_quota":
            return result(error="skipped_billing")
        # In particular, no retry/fallback on an unrecognised 429, a 5xx,
        # malformed data or a response containing both an error and usage.
        return result(error="uncertain", uncertain=True)

    usage = _usage(body)
    if body.get("model") != MODEL or _unexpected_cost(body):
        return result(error="provider_blocked", usage=usage)
    if usage[0] is None or usage[1] is None:
        return result(error="uncertain", uncertain=True)
    choices = body.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return result(error="invalid_output", usage=usage)
    choice = choices[0]
    message = choice.get("message")
    finish = choice.get("finish_reason")
    if not isinstance(message, dict):
        return result(error="invalid_output", usage=usage)
    if finish in ("content_filter", "safety") or message.get("refusal"):
        return result(error="provider_blocked", finish="refusal", usage=usage)
    if (finish != "stop" or "error" in choice or message.get("role") != "assistant"
            or message.get("tool_calls") or message.get("function_call")
            or usage[1] < 1 or usage[1] > min(OUTPUT_CEILING, policy.max_output_tokens)):
        return result(error="invalid_output", usage=usage)
    content = message.get("content")
    try:
        if not isinstance(content, str) or len(content.encode("utf-8")) > _CONTENT_BYTES:
            return result(error="invalid_output", usage=usage)
        strict_json(content)
    except (ValueError, UnicodeError, RecursionError):
        return result(error="invalid_output", usage=usage)
    # Grounding, quote existence, consent and versioned publication remain
    # the common validator's job. Never return or log reasoning_content.
    return result(finish="stop", content=content, usage=usage)
