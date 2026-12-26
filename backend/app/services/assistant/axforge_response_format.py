"""Closed AxForge response formatting. Never search untrusted prose for JSON."""
import json
import re

_HTTP_JSON_SPACE = " \t\r\n"
_FENCE = re.compile(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", re.DOTALL)


def _unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate_response_key")
        value[key] = item
    return value


def _nonfinite(_value):
    raise ValueError("nonfinite_response_value")


def closed_response_object(raw, *, max_chars):
    """Strict JSON, or exactly one outer Markdown JSON fence.

    Only ASCII JSON whitespace outside the document is ignored. No prefix,
    suffix, nested fence, heuristic JSON extraction, or quote rewriting.
    """
    if (type(raw) is not str or type(max_chars) is not int
            or not 0 < len(raw) <= max_chars):
        raise ValueError("response_content_limit")
    candidate = raw.strip(_HTTP_JSON_SPACE)
    if candidate.startswith("```"):
        fenced = _FENCE.fullmatch(candidate)
        if not fenced or "```" in fenced.group(1):
            raise ValueError("response_fence_invalid")
        candidate = fenced.group(1)
    value = json.loads(candidate, object_pairs_hook=_unique_pairs, parse_constant=_nonfinite)
    if type(value) is not dict:
        raise ValueError("response_object_required")
    return value


def exact_raw_canary_line(raw, approved, *, max_chars):
    """Only a single exact, already independently pinned canary line."""
    return (type(raw) is str and type(approved) is str and type(max_chars) is int
            and 0 < len(raw) <= max_chars and raw.strip(_HTTP_JSON_SPACE) == approved)


def has_side_content(message):
    """Reject any nonempty tool/refusal/reasoning/error channel.

    Empty conventional null, empty string, empty call-list, and an explicit
    boolean thinking=False carry no side content. No truthiness coercion.
    """
    if type(message) is not dict or "error" in message:
        return True
    if message.get("function_call") is not None:
        return True
    calls = message.get("tool_calls")
    if calls is not None and (type(calls) is not list or calls):
        return True
    for name in ("refusal", "reasoning_content"):
        value = message.get(name)
        if value is not None and (type(value) is not str or value != ""):
            return True
    thinking = message.get("thinking")
    return not (thinking is None or thinking is False or type(thinking) is str and thinking == "")
