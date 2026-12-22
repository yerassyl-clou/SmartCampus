"""Non-streaming, zero-cost-only Groq fallback for the isolated assistant."""

from collections.abc import Mapping

from ..contracts import (
    AdmissionError, PromptEnvelope, ProviderResult, RoutePolicy, WireReply, WireRequest,
    require_policy,
)
from ._http import bind_request


PROVIDER = "groq"
MODEL = "openai/gpt-oss-120b"
URL = "https://api.groq.com/openai/v1/chat/completions"
# The existing shared reserve_ai function AND ledger CHECK enforce this bound.
# Never change either restriction here; the caller must commit a real ledger
# reservation before sending the returned request.
SHARED_LEDGER_MAX_RESERVATION = 1500

_POLICY_CODES = {"content_filter", "content_policy_violation", "moderation_blocked",
                 "policy_violation", "safety_violation"}
_AUTH_CODES = {"invalid_api_key", "authentication_error",
               "invalid_authentication", "model_permission_denied"}
_NO_GENERATION = {"model_not_found", "model_decommissioned", "model_unavailable"}
_ERROR_CLASSES = {"rate_limit", "provider_unavailable", "auth", "skipped_billing",
                  "provider_blocked", "invalid_output", "uncertain"}
_TRANSPORT_CLASSES = {
    "quota": "rate_limit", "provider_auth": "auth",
    "provider_forbidden": "provider_blocked", "connect_failed": "provider_unavailable",
    "invalid_response": "invalid_output", "content_refusal": "provider_blocked",
}


def build_request(
    prompt: PromptEnvelope,
    policy: RoutePolicy,
    *,
    secret: str,
    now,
    schema: dict,
) -> WireRequest:
    """Build one request without credentials lookup or any network interaction."""
    require_policy(policy, prompt, provider=PROVIDER, models={MODEL}, now=now)
    if (type(prompt.input_tokens) is not int or prompt.input_tokens <= 0
            or type(prompt.max_output_tokens) is not int or prompt.max_output_tokens <= 0
            or prompt.input_tokens + prompt.max_output_tokens > SHARED_LEDGER_MAX_RESERVATION):
        raise AdmissionError("skipped_limit")
    if not isinstance(secret, str) or not secret or any(ch.isspace() for ch in secret):
        raise AdmissionError("auth")
    return bind_request(
        provider=PROVIDER,
        model=MODEL,
        url=URL,
        headers={"Authorization": "Bearer " + secret, "Content-Type": "application/json"},
        payload={
            "model": MODEL,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
            "max_completion_tokens": prompt.max_output_tokens,
            "reasoning_effort": "low",
            "include_reasoning": False,
            "service_tier": "on_demand",
            "stream": False,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "syllabus_answer", "strict": True, "schema": schema},
            },
        },
        policy=policy,
        prompt=prompt,
        now=now,
    )


def _int_at_least(value, minimum):
    return type(value) is int and minimum <= value <= 100000


def _usage(body):
    if not isinstance(body, Mapping) or not isinstance(body.get("usage"), Mapping):
        return None, None, None, False
    usage = body["usage"]
    incoming = usage.get("prompt_tokens")
    outgoing = usage.get("completion_tokens")
    total = usage.get("total_tokens")
    if not (_int_at_least(incoming, 1) and _int_at_least(outgoing, 0)
            and _int_at_least(total, 1) and total == incoming + outgoing):
        return None, None, None, False
    details = usage.get("completion_tokens_details")
    reasoning = details.get("reasoning_tokens") if isinstance(details, Mapping) else None
    if not _int_at_least(reasoning, 0) or reasoning > outgoing:
        reasoning = None
    # completion_tokens already includes billed reasoning tokens; reasoning
    # is an informational subset and must not be added again by settlement.
    return incoming, outgoing, reasoning, True


def parse_response(reply: WireReply, policy: RoutePolicy) -> ProviderResult:
    """Normalize one reply without storing or exposing provider error bodies."""
    body = reply.body if isinstance(reply.body, Mapping) else {}
    incoming, outgoing, reasoning, usage_known = _usage(body)

    def result(error=None, *, finish=None, content=None, uncertain=False):
        return ProviderResult(
            provider=PROVIDER, model=MODEL, finish_reason=finish, content=content,
            input_tokens=incoming, output_tokens=outgoing, reasoning_tokens=reasoning,
            usage_known=usage_known, error_class=error, delivery_uncertain=uncertain,
            retry_after_seconds=reply.retry_after_seconds,
        )

    if reply.delivery_uncertain:
        return result("uncertain", uncertain=True)
    status = reply.status_code
    error_meta = body.get("error")
    code = error_meta.get("code") if isinstance(error_meta, Mapping) else None
    code = code if isinstance(code, str) else ""
    if code in _POLICY_CODES:
        return result("provider_blocked")
    if reply.error_class:
        error = reply.error_class
        if isinstance(error, str):
            error = _TRANSPORT_CLASSES.get(error, error)
        if not isinstance(error, str) or error not in _ERROR_CLASSES:
            error = "uncertain"
        return result(error, uncertain=error == "uncertain")
    if status == 429:
        if (reply.retry_after_seconds is not None or
                code in ("rate_limit_exceeded", "quota_exceeded", "insufficient_quota")):
            return result("rate_limit")
        return result("uncertain", uncertain=True)
    if status == 401 or (status == 403 and code in _AUTH_CODES):
        return result("auth")
    if status == 403:
        return result("provider_blocked")
    if status == 404 and code in _NO_GENERATION:
        return result("provider_unavailable")
    if status != 200:
        # A timeout, generic 5xx or other unclassified response may be after
        # dispatch. Treat it as unknown delivery, never a reason to resend.
        return result("uncertain", uncertain=True)

    choices = body.get("choices")
    if (policy.model != MODEL or body.get("model") != MODEL
            or body.get("service_tier") not in (None, "on_demand")
            or not isinstance(choices, list) or len(choices) != 1
            or not isinstance(choices[0], Mapping)):
        return result("invalid_output")
    choice = choices[0]
    finish = choice.get("finish_reason")
    message = choice.get("message")
    if finish == "content_filter" or (isinstance(message, Mapping) and message.get("refusal")):
        return result("provider_blocked", finish="content_filter")
    if (finish != "stop" or not isinstance(message, Mapping)
            or message.get("role") != "assistant" or message.get("tool_calls")
            or message.get("function_call")):
        return result("invalid_output", finish=finish if finish in ("length", "tool_calls") else None)
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        return result("invalid_output", finish="stop")
    return result(finish="stop", content=content)
