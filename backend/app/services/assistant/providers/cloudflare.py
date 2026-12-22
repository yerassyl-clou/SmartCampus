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

    GLM's advertised JSON-Schema compatibility is not equally documented across
    Cloudflare's model and JSON-mode pages. Until proven in Preview, the common
    system prompt requests structured JSON and the shared validator enforces it.
    There is no inference retry to negotiate optional parameters.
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
    ) -> ProviderResult:
        retry = reply.retry_after_seconds if error_class == "rate_limit" else None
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
        return normalized(error_class="invalid_output", uncertain=True)
    if reply.delivery_uncertain:
        return normalized(error_class="uncertain", uncertain=True)
    if reply.error_class is not None:
        # Wire-level failures are preclassified by the common transport.
        # A network failure not explicitly proved before sending is uncertain.
        if reply.error_class in ("connect_failed", "pre_send_unavailable", "provider_unavailable") and reply.status_code is None:
            return normalized(error_class="provider_unavailable")
        return normalized(error_class="uncertain", uncertain=True)
    body = reply.body
    status = reply.status_code
    if not isinstance(status, int) or not 200 <= status < 300:
        kind, uncertain = _failure(status, _codes(body))
        return normalized(error_class=kind, uncertain=uncertain)
    if not isinstance(body, dict) or body.get("success") is not True or body.get("errors"):
        return normalized(error_class="uncertain", uncertain=True)
    result = body.get("result")
    if not isinstance(result, dict):
        return normalized(error_class="invalid_output")
    inp, out, reasoning = _usage(result)
    usage = dict(input_tokens=inp, output_tokens=out, reasoning_tokens=reasoning)
    if result.get("model") != MODEL or (out is not None and out > min(MAX_OUTPUT_TOKENS, policy.max_output_tokens)):
        return normalized(error_class="invalid_output", **usage)

    choices = result.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return normalized(error_class="invalid_output", **usage)
    choice = choices[0]
    finish_reason = choice.get("finish_reason")
    if finish_reason in ("content_filter", "safety"):
        return normalized(finish_reason="content_filter", error_class="provider_blocked", **usage)
    if finish_reason != "stop":
        return normalized(
            finish_reason=finish_reason if finish_reason in ("length", "tool_calls") else None,
            error_class="invalid_output",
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
        return normalized(finish_reason="stop", error_class=error, **usage)
    content = message.get("content")
    if (
        not isinstance(content, str)
        or not content.strip()
        or len(content) > _MAX_CONTENT_BYTES
        or len(content.encode("utf-8", errors="replace")) > _MAX_CONTENT_BYTES
    ):
        return normalized(finish_reason="stop", error_class="invalid_output", **usage)
    return normalized(finish_reason="stop", content=content, **usage)
