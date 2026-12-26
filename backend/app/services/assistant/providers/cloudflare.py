"""Single-dispatch, offline-build adapter for one Cloudflare Workers AI model."""

from __future__ import annotations

import re
from typing import Any

from ..contracts import (
    PromptEnvelope,
    ProviderResult,
    RoutePolicy,
    WireReply,
    WireRequest,
    AdmissionError,
)
from ..diagnostics import diagnostic, extended_cloudflare_diagnostics_enabled
from ._http import bind_request

PROVIDER = "cloudflare"
MODEL = "@cf/zai-org/glm-4.7-flash"
MAX_CONTEXT_TOKENS = 131_072
MAX_OUTPUT_TOKENS = 2_000
INPUT_NEURONS_PER_M = 5_500
OUTPUT_NEURONS_PER_M = 36_400
_API = "https://api.cloudflare.com/client/v4/accounts"
_ACCOUNT_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
_MAX_CONTENT_BYTES = 48_000


def utf8_token_bound(system: str, user: str) -> int:
    """Conservative whole-request estimate; includes extra framing headroom."""
    return (3 * (len(system.encode("utf-8")) + len(user.encode("utf-8"))) + 1) // 2 + 512


def neuron_reservation(input_tokens: int, output_tokens: int) -> int:
    """Upper-bound the published unit conversion, separately from actual usage."""
    if any(type(value) is not int or value < 0 for value in (input_tokens, output_tokens)):
        raise ValueError("invalid_cloudflare_token_count")
    scaled = input_tokens * INPUT_NEURONS_PER_M + output_tokens * OUTPUT_NEURONS_PER_M
    return (scaled + 999_999) // 1_000_000


def build_request(
    prompt: PromptEnvelope,
    policy: RoutePolicy,
    *,
    secret: str,
    now: float | None = None,
    schema: dict[str, Any] | None = None,
    account_id: str,
) -> WireRequest:
    """Build but never send an untruncated direct REST message to the pinned model.

    Request the exact model's documented JSON-object mode and disable its
    default thinking template. The existing application schema, claim and
    citation validator remain authoritative; no second inference negotiates
    options or retries rejected output.
    """
    if not isinstance(account_id, str) or _ACCOUNT_ID.fullmatch(account_id) is None:
        raise AdmissionError("cloudflare_account_unavailable")
    if not isinstance(secret, str) or not secret or not secret.isascii() or any(
        not 33 <= ord(char) <= 126 for char in secret
    ):
        raise AdmissionError("cloudflare_key_unavailable")
    if (
        prompt.max_output_tokens > MAX_OUTPUT_TOKENS
        or prompt.input_tokens + prompt.max_output_tokens > MAX_CONTEXT_TOKENS
    ):
        raise AdmissionError("context_too_large")
    return bind_request(
        provider=PROVIDER,
        model=MODEL,
        url=f"{_API}/{account_id}/ai/run/{MODEL}",
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        payload={
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
            "temperature": 0.1,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_object"},
            "max_completion_tokens": prompt.max_output_tokens,
            "n": 1,
            "stream": False,
            "store": False,
        },
        policy=policy,
        prompt=prompt,
        now=now,
    )


def _count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= MAX_CONTEXT_TOKENS else None


def _usage(result: dict[str, Any]) -> tuple[int | None, int | None, int | None]:
    usage = result.get("usage")
    if not isinstance(usage, dict):
        return None, None, None
    input_tokens = _count(usage.get("prompt_tokens"))
    output_tokens = _count(usage.get("completion_tokens"))
    detail = usage.get("completion_tokens_details")
    reasoning_tokens = _count(detail.get("reasoning_tokens")) if isinstance(detail, dict) else None
    if reasoning_tokens is not None and (
        output_tokens is None or reasoning_tokens > output_tokens
    ):
        return None, None, None
    return input_tokens, output_tokens, reasoning_tokens


def _reasoning_label(result: dict[str, Any], output: int | None, reasoning: int | None) -> str:
    """Report only a usage category, not reasoning text or an exact token count."""
    usage = result.get("usage")
    detail = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
    if detail is None or isinstance(detail, dict) and "reasoning_tokens" not in detail:
        return "reasoning_unreported"
    if output is None or reasoning is None:
        return "reasoning_usage_invalid"
    if reasoning == 0:
        return "reasoning_zero"
    return "reasoning_all" if reasoning == output else "reasoning_some"

def _observe_cf_completion(result, output, *, cap, status, usage_known):
    """Emit only closed categories before shape/finish rejection; diagnostic only."""
    if not extended_cloudflare_diagnostics_enabled():
        return
    try:
        completion = ("completion_unknown" if output is None else
                      "completion_over_cap" if output > cap else
                      "completion_at_cap" if output == cap else "completion_below_cap")
        diagnostic(PROVIDER, "completion", completion, status=status, usage_known=usage_known)
        choices = result.get("choices")
        choice = choices[0] if type(choices) is list and len(choices) == 1 and type(choices[0]) is dict else {}
        finish = choice.get("finish_reason")
        if finish is None:
            finish_label = "finish_missing"
        elif type(finish) is not str:
            finish_label = "finish_other"
        else:
            finish_label = {"stop": "finish_stop", "length": "finish_length",
                            "content_filter": "finish_safety", "safety": "finish_safety",
                            "tool_calls": "finish_tools", "function_call": "finish_tools"}.get(finish, "finish_other")
        diagnostic(PROVIDER, "finish", finish_label, status=status, usage_known=usage_known)
        message = choice.get("message")
        if type(message) is not dict or "content" not in message:
            size = "content_size_missing"
        else:
            content = message["content"]
            if content is None:
                size = "content_size_null"
            elif type(content) is not str:
                size = "content_size_nontext"
            elif len(content) > _MAX_CONTENT_BYTES:
                size = "content_size_over_limit"
            elif not content.strip():
                size = "content_size_empty"
            else:
                # Bound even diagnostic work: do not encode over-limit raw text.
                byte_count = len(content.encode("utf-8", errors="replace"))
                size = next((label for limit, label in (
                    (1024, "content_size_le_1k"), (4096, "content_size_le_4k"),
                    (8192, "content_size_le_8k"), (16384, "content_size_le_16k"),
                    (_MAX_CONTENT_BYTES, "content_size_le_48k")) if byte_count <= limit),
                    "content_size_over_limit")
        diagnostic(PROVIDER, "content_size", size, status=status, usage_known=usage_known)
    except Exception:
        # Diagnostic-only observation is never a reason to change settlement.
        pass


def _codes(body: object) -> set[int]:
    errors = body.get("errors") if isinstance(body, dict) else None
    if not isinstance(errors, list):
        return set()
    return {
        item["code"]
        for item in errors[:16]
        if isinstance(item, dict) and type(item.get("code")) is int
    }


def _failure(status: int | None, codes: set[int]) -> tuple[str, bool]:
    # Unknown provider errors, especially after sending, cannot prove there
    # was no generation. Permit fallback only on documented technical codes.
    if status == 429 and codes and codes <= {3036, 3040}:
        return "rate_limit", False
    if status == 403 and codes == {5035}:
        return "skipped_billing", False
    if status == 401:
        return "auth", False
    if status == 403 and codes and codes <= {5018, 3041}:
        return "auth", False
    if (status == 400 and codes == {5007}) or (status == 404 and codes == {3042}) or (
        status == 410 and codes == {5028}
    ):
        return "provider_unavailable", False
    if status == 413 and codes == {3006}:
        return "provider_unavailable", False
    return "uncertain", True


def parse_response(reply: WireReply, policy: RoutePolicy) -> ProviderResult:
    """Never pass raw provider errors or hidden reasoning to caller or logs."""
    def normalized(
        *,
        finish_reason: str | None = None,
        content: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        reasoning_tokens: int | None = None,
        error_class: str | None = None,
        uncertain: bool = False,
        label: str | None = None,
    ) -> ProviderResult:
        retry = reply.retry_after_seconds if error_class == "rate_limit" else None
        if label is not None:
            diagnostic(PROVIDER, "adapter", label, status=reply.status_code,
                       usage_known=input_tokens is not None and output_tokens is not None)
        return ProviderResult(
            provider=PROVIDER,
            model=MODEL,
            finish_reason=finish_reason,
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            reasoning_tokens=reasoning_tokens,
            usage_known=input_tokens is not None and output_tokens is not None,
            error_class=error_class,
            delivery_uncertain=uncertain,
            retry_after_seconds=retry,
        )

    if policy.provider != PROVIDER or policy.model != MODEL:
        return normalized(error_class="invalid_output", uncertain=True, label="policy_mismatch")
    if reply.delivery_uncertain:
        return normalized(error_class="uncertain", uncertain=True, label="wire_uncertain")
    if reply.error_class is not None:
        # Wire-level failures are preclassified by the common transport.
        # A network failure not explicitly proved before sending is uncertain.
        if reply.error_class in ("connect_failed", "pre_send_unavailable", "provider_unavailable") and reply.status_code is None:
            return normalized(error_class="provider_unavailable", label="wire_rejected")
        return normalized(error_class="uncertain", uncertain=True, label="wire_rejected")
    body = reply.body
    status = reply.status_code
    if not isinstance(status, int) or not 200 <= status < 300:
        kind, uncertain = _failure(status, _codes(body))
        return normalized(error_class=kind, uncertain=uncertain,
                          label="error_shape_unrecognized" if uncertain else "gateway_rejected")
    if not isinstance(body, dict) or body.get("success") is not True or body.get("errors"):
        return normalized(error_class="uncertain", uncertain=True, label="provider_envelope_invalid")
    result = body.get("result")
    if not isinstance(result, dict):
        return normalized(error_class="invalid_output", label="result_shape_invalid")
    inp, out, reasoning = _usage(result)
    usage = dict(input_tokens=inp, output_tokens=out, reasoning_tokens=reasoning)
    _observe_cf_completion(result, out, cap=min(MAX_OUTPUT_TOKENS, policy.max_output_tokens),
                                   status=status, usage_known=inp is not None and out is not None)
    diagnostic(PROVIDER, "reasoning", _reasoning_label(result, out, reasoning),
               status=status, usage_known=inp is not None and out is not None)
    if result.get("model") != MODEL or (out is not None and out > min(MAX_OUTPUT_TOKENS, policy.max_output_tokens)):
        label = ("model_missing" if "model" not in result else
                 "model_mismatch" if result.get("model") != MODEL else "completion_cap_exceeded")
        return normalized(error_class="invalid_output", label=label, **usage)

    choices = result.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        alternate = result.get("response")
        label = ("alternate_json_object_without_choices" if isinstance(alternate, dict) else
                 "alternate_response_without_choices" if isinstance(alternate, str) else "choices_shape_invalid")
        return normalized(error_class="invalid_output", label=label, **usage)
    choice = choices[0]
    finish_reason = choice.get("finish_reason")
    if finish_reason in ("content_filter", "safety"):
        return normalized(finish_reason="content_filter", error_class="provider_blocked", label="refused", **usage)
    if finish_reason != "stop":
        return normalized(
            finish_reason=finish_reason if finish_reason in ("length", "tool_calls") else None,
            error_class="invalid_output",
            label=("finish_length" if finish_reason == "length" else
                   "finish_tools" if finish_reason == "tool_calls" else "finish_not_stop"),
            **usage,
        )
    message = choice.get("message")
    if (
        not isinstance(message, dict)
        or message.get("role") != "assistant"
        or message.get("tool_calls")
        or message.get("function_call")
        or message.get("refusal")
    ):
        error = "provider_blocked" if isinstance(message, dict) and message.get("refusal") else "invalid_output"
        return normalized(finish_reason="stop", error_class=error,
                          label="refused" if error == "provider_blocked" else "message_shape_invalid", **usage)
    content = message.get("content")
    if "content" not in message:
        label = "content_field_missing"
    elif content is None:
        label = "content_null"
    elif not isinstance(content, str):
        label = "content_non_text"
    elif not content.strip():
        label = "content_empty"
    elif len(content) > _MAX_CONTENT_BYTES or len(content.encode("utf-8", errors="replace")) > _MAX_CONTENT_BYTES:
        label = "content_too_large"
    else:
        label = None
    if label:
        return normalized(finish_reason="stop", error_class="invalid_output", label=label, **usage)
    return normalized(finish_reason="stop", content=content, label="parsed_completion", **usage)
