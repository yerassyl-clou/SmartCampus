"""Closed request-local enums for approved synthetic Preview or canonical CF."""
from contextlib import contextmanager
from contextvars import ContextVar
import logging

_CAPTURE = ContextVar("assistant_preview_diagnostics", default=False)
_PRODUCTION_CLOUDFLARE = object()
_COMPACT_PREVIEW_CLOUDFLARE = object()
_LOG = logging.getLogger(__name__)
_PROVIDERS = frozenset({"openrouter", "cloudflare", "axforge"})
_LABELS = {
    "transport": frozenset({
        "request_rejected", "invalid_timeout", "sync_worker_required",
        "redirect", "unsupported_encoding", "response_limit", "invalid_json", "http_status",
        "connect_timeout", "connect_error", "pool_timeout", "request_timeout",
        "write_timeout", "write_error", "read_timeout", "read_error", "protocol_error", "http_error",
    }),
    "adapter": frozenset({
        "wire_uncertain", "wire_rejected", "gateway_rejected", "gateway_code_unrecognized",
        "upstream_or_usage_shape", "error_shape_unrecognized", "policy_mismatch",
        "operator_or_model_mismatch", "missing_or_nonzero_cost", "provider_envelope_invalid",
        "result_shape_invalid", "model_missing", "model_mismatch", "completion_cap_exceeded",
        "choices_shape_invalid", "alternate_response_without_choices", "alternate_json_object_without_choices",
        "refused", "finish_not_stop", "finish_length", "finish_tools",
        "message_shape_invalid", "content_field_missing", "content_null", "content_empty",
        "content_non_text", "content_too_large", "parsed_completion",
    }),
    "reasoning": frozenset({"reasoning_unreported", "reasoning_usage_invalid", "reasoning_zero",
                            "reasoning_some", "reasoning_all"}),
    "validation": frozenset({
        "answer_rejected", "delivery_contract_rejected", "answer_json_invalid",
        "answer_schema_invalid", "quote_location_rejected", "numeric_date_evidence_rejected",
        "semantic_evidence_rejected",
    }),
    "validation_schema": frozenset({
        "schema_root_type", "schema_status_missing", "schema_claims_missing",
        "schema_note_missing", "schema_status", "schema_claims_shape", "schema_claim_shape",
        "schema_quotes_shape", "schema_note_shape", "schema_extra_field", "schema_field_limit",
        "schema_claims_too_many", "schema_claim_text_empty", "schema_claim_text_too_long",
        "schema_quotes_empty", "schema_quotes_too_many", "schema_quote_empty",
        "schema_quote_too_long", "schema_note_too_long", "schema_other",
    }),
    "routing": frozenset({"transport_exception", "adapter_exception", "invalid_wire_reply",
                          "ambiguous_wire_reply", "invalid_adapter_result"}),
}


# Additional exact Cloudflare enum categories. Never emit token counts,
# byte lengths, raw finish values, source text, IDs, or provider error data.
_CF_PRODUCTION_LABELS = {
    "verified_wrapper": frozenset({"json_string", "json_fence", "json_bom"}),
    "quote_delivery": frozenset({"verified_subset", "unverified_overview", "local_source_excerpt"}),
    "validation_quote": frozenset({"quote_unsafe", "quote_absent", "quote_ambiguous",
                                   "quote_token_boundary", "quote_unmapped", "quote_unsafe_merged_range",
                                   "quote_unsupported_layout"}),
    "completion": frozenset({"completion_unknown", "completion_below_cap",
                             "completion_at_cap", "completion_over_cap"}),
    "finish": frozenset({"finish_stop", "finish_length", "finish_safety",
                         "finish_tools", "finish_missing", "finish_other"}),
    "content_size": frozenset({"content_size_missing", "content_size_null",
                               "content_size_nontext", "content_size_empty",
                               "content_size_le_1k", "content_size_le_4k",
                               "content_size_le_8k", "content_size_le_16k",
                               "content_size_le_48k", "content_size_over_limit"}),
    "routing": frozenset({"publication_deadline_before_revalidate",
                          "publication_revalidate_skip", "publication_revalidate_stop",
                          "publication_deadline_after_revalidate", "publication_commit_denied",
                          "publication_validation_invalid", "publication_completed"}),
}


@contextmanager
def capture_production_cloudflare_diagnostics():
    """Only the exact admitted canonical CF request enters this scope."""
    token = _CAPTURE.set(_PRODUCTION_CLOUDFLARE)
    try:
        yield
    finally:
        _CAPTURE.reset(token)


def production_cloudflare_diagnostics_enabled():
    return _CAPTURE.get() is _PRODUCTION_CLOUDFLARE


def extended_cloudflare_diagnostics_enabled():
    mode = _CAPTURE.get()
    return mode is _PRODUCTION_CLOUDFLARE or mode is _COMPACT_PREVIEW_CLOUDFLARE


@contextmanager
def capture_compact_preview_cloudflare_diagnostics():
    """Only an exact reviewed held compact Preview request after operation claim."""
    token = _CAPTURE.set(_COMPACT_PREVIEW_CLOUDFLARE)
    try:
        yield
    finally:
        _CAPTURE.reset(token)


@contextmanager
def capture_preview_diagnostics():
    """Activate only around a request admitted by the protected Preview binding."""
    token = _CAPTURE.set(True)
    try:
        yield
    finally:
        _CAPTURE.reset(token)


def diagnostic(provider, stage, label, *, status=None, usage_known=None):
    """Emit strictly enums plus a bounded HTTP status. Never format arbitrary objects."""
    mode = _CAPTURE.get()
    production = mode is _PRODUCTION_CLOUDFLARE
    extended = production or mode is _COMPACT_PREVIEW_CLOUDFLARE
    if mode is not True and not extended:
        return
    if (type(provider) is not str or provider not in _PROVIDERS
            or extended and provider != "cloudflare"
            or type(stage) is not str or type(label) is not str):
        return
    allowed = label in _LABELS.get(stage, ())
    if extended:
        allowed = allowed or label in _CF_PRODUCTION_LABELS.get(stage, ())
    if not allowed:
        return
    # Zero means there was no observed, valid HTTP status.
    status = status if type(status) is int and 100 <= status <= 599 else 0
    usage = "known" if usage_known is True else "unknown" if usage_known is False else "n/a"
    try:
        if production:
            _LOG.warning("assistant_production_cloudflare_diagnostic provider=%s stage=%s reason=%s status=%d usage=%s",
                         provider, stage, label, status, usage, exc_info=None, stack_info=False)
        else:
            _LOG.warning("assistant_preview_diagnostic provider=%s stage=%s reason=%s status=%d usage=%s",
                         provider, stage, label, status, usage, exc_info=None, stack_info=False)
    except Exception:
        # A diagnostics handler failure cannot affect provider use or settlement.
        pass
