"""The exact Gemini Developer API free-route wire adapter; no network here."""

from ..contracts import (
    PromptEnvelope,
    ProviderResult,
    RoutePolicy,
    WireReply,
    WireRequest,
    require_policy,
)

PROVIDER = "gemini"
MODEL = "gemini-3.1-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
MAX_CONTENT_BYTES = 64 * 1024
_POLICY_FINISH = frozenset(
    {
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "IMAGE_SAFETY",
        "IMAGE_PROHIBITED_CONTENT",
        "IMAGE_RECITATION",
        "PUP_LIMITED_DISABLED",
    }
)


def build_request(prompt: PromptEnvelope, policy: RoutePolicy, *, secret, now, schema) -> WireRequest:
    require_policy(policy, prompt, provider=PROVIDER, models=frozenset({MODEL}), now=now)
    if not isinstance(secret, str) or not secret or any(ord(c) < 33 or ord(c) > 126 for c in secret):
        raise ValueError("assistant_gemini_secret_invalid")
    if not isinstance(schema, dict) or not schema:
        raise ValueError("assistant_gemini_schema_invalid")
    if type(prompt.max_output_tokens) is not int or not 1 <= prompt.max_output_tokens <= 2000:
        raise ValueError("assistant_gemini_output_limit")
    return WireRequest(
        provider=PROVIDER,
        model=MODEL,
        policy=policy,
        prompt=prompt,
        url=URL,
        headers={"Content-Type": "application/json", "x-goog-api-key": secret},
        payload={
            "systemInstruction": {"parts": [{"text": prompt.system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt.user}]}],
            "generationConfig": {
                "candidateCount": 1,
                "maxOutputTokens": prompt.max_output_tokens,
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
                "thinkingConfig": {"thinkingLevel": "MINIMAL", "includeThoughts": False},
            },
        },
    )


def _nonnegative(value):
    return value if type(value) is int and value >= 0 else None


def _usage(body):
    usage = body.get("usageMetadata")
    if not isinstance(usage, dict):
        return None, None, None, False
    inp = _nonnegative(usage.get("promptTokenCount"))
    out = _nonnegative(usage.get("candidatesTokenCount"))
    thoughts = _nonnegative(usage.get("thoughtsTokenCount"))
    total = _nonnegative(usage.get("totalTokenCount"))
    cached = _nonnegative(usage.get("cachedContentTokenCount", 0))
    tool = _nonnegative(usage.get("toolUsePromptTokenCount", 0))
    if not (inp is not None and out is not None and total is not None):
        return inp, out, thoughts, False
    if "thoughtsTokenCount" not in usage and total == inp + out:
        thoughts = 0
    consistent = (
        thoughts is not None
        and cached is not None
        and cached <= inp
        and tool == 0
        and inp + out + thoughts == total
    )
    return inp, out, thoughts, consistent


def parse_response(reply: WireReply, policy: RoutePolicy) -> ProviderResult:
    body = reply.body if isinstance(reply.body, dict) else {}
    inp, out, thoughts, known = _usage(body)
    combined = out + thoughts if out is not None and thoughts is not None else None

    def result(*, finish=None, content=None, error=None, uncertain=False, retry=False):
        return ProviderResult(
            provider=PROVIDER,
            model=MODEL,
            finish_reason=finish,
            content=content,
            input_tokens=inp,
            output_tokens=combined,
            reasoning_tokens=thoughts,
            usage_known=known and not uncertain,
            error_class=error,
            delivery_uncertain=uncertain,
            retry_after_seconds=reply.retry_after_seconds if retry else None,
        )

    if reply.delivery_uncertain:
        return result(error="uncertain", uncertain=True)
    if reply.error_class:
        return result(error=reply.error_class)
    status = reply.status_code
    if type(status) is not int or status >= 500 or status in (408, 425):
        return result(error="uncertain", uncertain=True)

    if status != 200:
        error = body.get("error") if isinstance(body.get("error"), dict) else {}
        google_status = error.get("status")
        if status == 429 and google_status == "RESOURCE_EXHAUSTED" and not body.get("candidates") and not body.get("promptFeedback") and "usageMetadata" not in body:
            return result(error="rate_limit", retry=True)
        details = error.get("details")
        reasons = {
            d["reason"] for d in details if isinstance(d, dict)
            and d.get("@type") == "type.googleapis.com/google.rpc.ErrorInfo"
            and d.get("domain") == "googleapis.com" and isinstance(d.get("reason"), str)
        } if isinstance(details, list) else set()
        if reasons.intersection({"BILLING_DISABLED", "BILLING_NOT_ACTIVE"}):
            return result(error="skipped_billing")
        if (status, google_status) == (401, "UNAUTHENTICATED") or reasons.intersection(
            {"API_KEY_INVALID", "API_KEY_SERVICE_BLOCKED", "API_KEY_HTTP_REFERRER_BLOCKED", "SERVICE_DISABLED"}
        ):
            return result(error="auth")
        # Unknown denials and redirects never authorize a second receiver.
        return result(error="provider_blocked")

    feedback = body.get("promptFeedback", {})
    if not isinstance(feedback, dict):
        return result(error="invalid_output")
    if feedback.get("blockReason") not in (None, "", "BLOCK_REASON_UNSPECIFIED"):
        return result(error="provider_blocked")
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or len(candidates) != 1 or not isinstance(candidates[0], dict):
        return result(error="invalid_output")
    candidate = candidates[0]
    finish = candidate.get("finishReason")
    if not isinstance(finish, str):
        return result(error="invalid_output")
    if finish in _POLICY_FINISH:
        return result(finish=finish, error="provider_blocked")
    if finish != "STOP":
        return result(finish=finish, error="invalid_output")
    if body.get("modelVersion") != policy.model or policy.model != MODEL:
        return result(finish=finish, error="invalid_output")
    usage = body.get("usageMetadata")
    if usage is not None and not isinstance(usage, dict):
        return result(finish=finish, error="invalid_output")
    if isinstance(usage, dict) and (
        usage.get("serviceTier") not in (None, "standard", "unspecified", "STANDARD", "UNSPECIFIED")
        or usage.get("cachedContentTokenCount", 0) != 0
        or usage.get("toolUsePromptTokenCount", 0) != 0
    ):
        return result(finish=finish, error="provider_blocked")
    if known and combined > min(2000, policy.max_output_tokens):
        return result(finish=finish, error="invalid_output")
    content = candidate.get("content")
    if not isinstance(content, dict) or content.get("role") != "model":
        return result(finish=finish, error="invalid_output")
    parts = content.get("parts")
    if not isinstance(parts, list) or not parts:
        return result(finish=finish, error="invalid_output")
    chunks = []
    size = 0
    for part in parts:
        # An opaque thought signature is not reasoning text. It is ignored;
        # a thought part or any tool/media content is rejected.
        if (
            not isinstance(part, dict)
            or set(part) - {"text", "thought", "thoughtSignature"}
            or part.get("thought") not in (None, False)
            or not isinstance(part.get("text"), str)
        ):
            return result(finish=finish, error="invalid_output")
        try:
            size += len(part["text"].encode())
        except UnicodeEncodeError:
            return result(finish=finish, error="invalid_output")
        if size > MAX_CONTENT_BYTES:
            return result(finish=finish, error="invalid_output")
        chunks.append(part["text"])
    joined = "".join(chunks)
    if not joined.strip():
        return result(finish=finish, error="invalid_output")
    return result(finish=finish, content=joined)
