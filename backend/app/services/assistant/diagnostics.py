"""Closed, request-local diagnostic labels for approved synthetic Preview only."""
from contextlib import contextmanager
from contextvars import ContextVar
import logging

_CAPTURE = ContextVar("assistant_preview_diagnostics", default=False)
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
    if not _CAPTURE.get():
        return
    if (type(provider) is not str or provider not in _PROVIDERS
            or type(stage) is not str or stage not in _LABELS
            or type(label) is not str or label not in _LABELS[stage]):
        return
    # Zero means there was no observed, valid HTTP status.
    status = status if type(status) is int and 100 <= status <= 599 else 0
    usage = "known" if usage_known is True else "unknown" if usage_known is False else "n/a"
    try:
        _LOG.warning("assistant_preview_diagnostic provider=%s stage=%s reason=%s status=%d usage=%s",
                     provider, stage, label, status, usage, exc_info=None, stack_info=False)
    except Exception:
        # A diagnostics handler failure cannot affect provider use or settlement.
        pass
