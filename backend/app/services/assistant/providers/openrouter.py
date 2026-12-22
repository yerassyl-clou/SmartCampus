"""OpenRouter's pinned, free-only transport for the whole-document assistant."""
from decimal import Decimal, InvalidOperation

from ..contracts import (
    PromptEnvelope,
    ProviderResult,
    RoutePolicy,
    WireReply,
    WireRequest,
    require_policy,
)

from ..diagnostics import diagnostic

PROVIDER = "openrouter"
URL = "https://openrouter.ai/api/v1/chat/completions"
# Policy stores the provider slug, but the response names the serving organization.
_ALLOWED = {
    "z-ai/glm-5.3:free": ("decart/fp4", "Decart"),
    "nvidia/nemotron-3.5-super-vl:free": ("nvidia", "Nvidia"),
}
_FREE_CEILING = dict(prompt=0, completion=0, request=0, image=0)
_MAX_CONTENT = 48_000
# Only exact gateway rejections are eligible for cross-provider fallback.
_MISSING_ROUTE = {
    "No endpoints found that can handle the requested parameters.",
    "No endpoints found matching your data policy.",
    "No endpoints found for the requested model.",
}


def build_request(
    prompt: PromptEnvelope, policy: RoutePolicy, *, secret: str, now: int,
    schema: dict,
) -> WireRequest:
    """Build but never dispatch; the coordinator must reserve capacity first."""
    require_policy(policy, prompt, provider=PROVIDER, models=frozenset(_ALLOWED), now=now)
    if policy.model not in _ALLOWED or policy.operator != _ALLOWED[policy.model][0]:
        raise ValueError("openrouter_endpoint_not_approved")
    if not secret or any(ch.isspace() for ch in secret):
        raise ValueError("openrouter_secret_missing")
    if not isinstance(schema, dict) or not schema or prompt.max_output_tokens > 2_000:
        raise ValueError("openrouter_request_invalid")
    payload = {
        "model": policy.model,
        "messages": [
            {"role": "system", "content": prompt.system},
            {"role": "user", "content": prompt.user},
        ],
        "max_tokens": prompt.max_output_tokens,
        "temperature": 0.1,
        "reasoning": {"effort": "low", "exclude": True},
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "smartcampus_answer", "strict": True, "schema": schema},
        },
        # The exact allowlisted endpoints have 1M context and no implicit
        # short-context compression. Do not send plugins or presets.
        "transforms": [],
        "stream": False,
        "provider": {
            "only": [policy.operator],
            "allow_fallbacks": False,
            "require_parameters": True,
            "data_collection": "deny",
            "zdr": True,
            "max_price": _FREE_CEILING.copy(),
        },
    }
    return WireRequest(
        provider=PROVIDER, model=policy.model, url=URL,
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json",
                 "Accept": "application/json"},
        payload=payload, policy=policy, prompt=prompt,
    )


def _tokens(raw: object) -> int | None:
    return raw if type(raw) is int and 0 <= raw <= 10_000_000 else None


def _zero_cost(raw: object) -> bool:
    if type(raw) not in {int, float, str}:
        return False
    try:
        number = Decimal(str(raw))
        return number.is_finite() and number.is_zero()
    except InvalidOperation:
        return False


def parse_response(reply: WireReply, policy: RoutePolicy) -> ProviderResult:
    """Collapse transport output into safe, bounded, no-fallback-by-default categories."""
    def result(*, error=None, uncertain=False, finish=None, content=None,
               input_tokens=None, output_tokens=None, reasoning=None,
               known=False, retry=None, label=None):
        if label is not None:
            diagnostic(PROVIDER, "adapter", label, status=reply.status_code, usage_known=known)
        return ProviderResult(
            provider=PROVIDER, model=policy.model, finish_reason=finish, content=content,
            input_tokens=input_tokens, output_tokens=output_tokens,
            reasoning_tokens=reasoning, usage_known=known, error_class=error,
            delivery_uncertain=uncertain, retry_after_seconds=retry,
        )

    if reply.delivery_uncertain:
        return result(error="uncertain", uncertain=True, label="wire_uncertain")
    if reply.error_class:
        if reply.error_class == "provider_unavailable":
            return result(error=reply.error_class, retry=reply.retry_after_seconds, label="wire_rejected")
        return result(error="uncertain", uncertain=True, label="wire_rejected")

    status = reply.status_code
    data = reply.body if isinstance(reply.body, dict) else {}
    choices = data.get("choices")
    error = data.get("error")
    if error is not None or status != 200:
        code = error.get("code") if isinstance(error, dict) else None
        message = error.get("message") if isinstance(error, dict) else None
        details = error.get("metadata") if isinstance(error, dict) else None
        # An upstream 429, 5xx, or any error following partial generation does
        # not prove that the provider stopped before processing the document.
        gateway_only = (
            isinstance(error, dict) and not choices and not data.get("provider")
            and not data.get("usage") and (details is None or details == {})
        )
        if status == 403 or code == 403:
            return result(error="provider_blocked", label="gateway_rejected")
        if gateway_only and type(code) is int and code == status:
            if status == 429:
                return result(error="rate_limit", retry=reply.retry_after_seconds, label="gateway_rejected")
            if status == 401:
                return result(error="auth", label="gateway_rejected")
            if status == 402:
                return result(error="skipped_billing", label="gateway_rejected")
            if status in {404, 503} and isinstance(message, str) and message in _MISSING_ROUTE:
                return result(error="provider_unavailable", retry=reply.retry_after_seconds, label="gateway_rejected")
        reason = ("gateway_code_unrecognized" if gateway_only else
                  "upstream_or_usage_shape" if isinstance(error, dict) else "error_shape_unrecognized")
        return result(error="uncertain", uncertain=True, label=reason)

    allowed = _ALLOWED.get(policy.model)
    if allowed is None or policy.operator != allowed[0]:
        return result(error="provider_blocked", label="policy_mismatch")
    operator = data.get("provider")
    if data.get("model") != policy.model or not isinstance(operator, str) or operator.casefold() != allowed[1].casefold():
        return result(error="provider_blocked", label="operator_or_model_mismatch")

    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    in_tokens = _tokens(usage.get("prompt_tokens"))
    out_tokens = _tokens(usage.get("completion_tokens"))
    subusage = usage.get("completion_tokens_details")
    reasoning = _tokens(subusage.get("reasoning_tokens")) if isinstance(subusage, dict) else None
    counts_known = (
        in_tokens is not None and in_tokens > 0 and out_tokens is not None
        and (reasoning is None or reasoning <= out_tokens)
        and (usage.get("total_tokens") is None or (
            _tokens(usage["total_tokens"]) is not None
            and usage["total_tokens"] == in_tokens + out_tokens
        ))
    )
    counts = {
        "input_tokens": in_tokens if counts_known else None,
        "output_tokens": out_tokens if counts_known else None,
        "reasoning": reasoning if counts_known else None,
        "known": counts_known,
    }
    if not _zero_cost(usage.get("cost")):
        return result(error="provider_blocked", label="missing_or_nonzero_cost", **counts)
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return result(error="invalid_output", label="choices_shape_invalid", **counts)
    choice = choices[0]
    finish = choice.get("finish_reason")
    msg = choice.get("message")
    if finish == "content_filter" or (isinstance(msg, dict) and msg.get("refusal")):
        return result(error="provider_blocked", finish="content_filter", label="refused", **counts)
    if (choice.get("error") or finish != "stop" or not isinstance(msg, dict)
            or msg.get("role") != "assistant" or msg.get("tool_calls") or msg.get("function_call")):
        return result(error="invalid_output", label=("finish_not_stop" if finish != "stop"
                                                      else "message_shape_invalid"), **counts)
    content = msg.get("content")
    if not isinstance(content, str) or not content.strip() or len(content) > _MAX_CONTENT:
        return result(error="invalid_output", label="content_shape_invalid", **counts)
    if out_tokens is not None and out_tokens > min(2_000, policy.max_output_tokens):
        return result(error="invalid_output", label="completion_cap_exceeded", **counts)
    return result(finish="stop", content=content, label="parsed_completion", **counts)
