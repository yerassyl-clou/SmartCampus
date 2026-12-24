"""Fail-closed synchronous routing for the full-syllabus assistant.

This module owns provider ordering, not SQL, consent, billing proof, or message
storage. Every RoutingHooks call must release its DB connection before returning.
It is safe to pass synthetic wires for tests; the default transport sends once.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
import time
from typing import Any

from .contracts import (
    PromptEnvelope, ProviderResult, RoutePolicy, WireReply, WireRequest, require_policy,
)
from .diagnostics import diagnostic
from .providers._http import send_once
from .routing_v2 import MAX_V2_DISPATCHES, SyntheticRoutingPlan
from .timing import (
    REQUEST_SECONDS, FINALIZE_RESERVE_SECONDS, CANONICAL_CF_REQUEST_SECONDS,
    CANONICAL_CF_FINALIZE_RESERVE_SECONDS, CANONICAL_CF_READ_SECONDS,
)


PROVIDER_ORDER = ("openrouter", "gemini", "cloudflare", "groq")
# Full-document production ranking applies only after the authenticated
# catalogue has admitted that exact recipient and document. Groq short-query
# routing is separate and cannot receive a full syllabus from this loop.
PRODUCTION_PROVIDER_ORDER = ("gemini", "cloudflare", "axforge", "openrouter")
MAX_PRODUCTION_DISPATCHES = 2
_MIN_V2_ATTEMPT_SECONDS = 5.0

_GLOBAL_STOPS = {
    "access_denied", "auth_required", "consent_required", "consent_revoked",
    "assistant_consent_required", "assistant_consent_revoked", "assistant_disabled",
    "operation_conflict", "operation_pending", "assistant_daily_limit", "assistant_personal_budget_limit",
    "assistant_rate_limit", "assistant_quota", "rollout_off", "source_missing",
    "source_changed", "document_missing", "document_not_ready", "context_missing",
    "resource_missing", "assistant_notice_changed", "assistant_follow_up_changed", "text_incomplete", "send_pending", "deadline", "provider_cooldown_unavailable",
}
_LOCAL_SKIPS = {
    "skipped_disabled", "skipped_policy", "skipped_limit", "skipped_billing",
    "skipped_context_limit", "skipped_minute_limit", "skipped_daily_limit",
    "no_key", "cooldown", "rate_limit", "context_too_large",
    "capacity_unverified", "route_unverified", "auth",
    "openrouter_endpoint_not_approved", "openrouter_secret_missing",
    "assistant_gemini_secret_invalid", "cloudflare_secret_invalid",
    "cloudflare_account_unavailable", "cloudflare_key_unavailable",
}
_ROUTE_LIMITS = {
    "skipped_limit": "provider_limit",  # legacy SQL, exact window unknown
    "rate_limit": "provider_limit",     # definitive, but upstream window unknown
    "skipped_context_limit": "provider_context_limit",
    "skipped_minute_limit": "provider_minute_limit",
    "skipped_daily_limit": "provider_daily_limit",
}
_PUBLIC_ERRORS = {
    "rate_limit", "provider_unavailable", "auth", "skipped_billing",
    "provider_blocked", "invalid_output", "uncertain",
}


class RoutingStop(ValueError):
    """An authoritative global block; the operation must not use another route."""


class RoutingSkip(ValueError):
    """An authoritative route-only pre-send skip that created no attempt."""


class RoutingInvalidOutput(ValueError):
    """Validation rejected the result before writing any messages."""


@dataclass(frozen=True)
class ProviderRoute:
    policy: RoutePolicy
    prompt: PromptEnvelope = field(repr=False)
    build: Callable[[], WireRequest] = field(repr=False)
    parse: Callable[[WireReply, RoutePolicy], ProviderResult] = field(repr=False)


@dataclass(frozen=True)
class RoutingHooks:
    # revalidate(None) checks the global gate; revalidate(provider) checks
    # the global gate and consent/policy for the selected exact recipient.
    revalidate: Callable[[str | None], None]
    # Atomically repeat all authoritative checks, enforce the operation's
    # unique lease, reserve quota, and commit a sending receipt. Return its
    # opaque ID. RoutingSkip from begin guarantees that no receipt was created.
    begin: Callable[[WireRequest], Any]
    # Release a pre-dispatch hold on deadline if the network sender was never
    # called. Otherwise keep its ledger record and use settle exactly once.
    abandon_before_send: Callable[[Any], None]
    # Settle failed/unpublishable outcomes only. A publishable success must
    # settle in validate_and_commit together with the pair and durable receipt.
    # Store only sanitized counters and state, never result.content.
    settle: Callable[[Any, ProviderResult], None]
    skip: Callable[[str, str], None]
    cooldown: Callable[[str, int | None], None]
    disable: Callable[[str], None]
    # Verify grounding/citations, then atomically recheck access and the exact
    # source and active lease before publishing a single pair. Do not put the
    # raw provider result in the returned client receipt. Hooks should apply
    # bounded SQL statement/lock timeouts within the 28s request budget.
    validate_and_commit: Callable[[Any, ProviderResult], Any]
    # The explicit runtime must commit a unique dispatch marker before any HTTP.
    # None supports pure legacy mock callers; do not use it in a wired service.
    mark: Callable[[Any, WireRequest], None] | None = None
    # Supply the same authoritative classifier outcome that gates fallback,
    # rather than re-inferring it from sanitized result data in the service.
    settle_classified: Callable[[Any, ProviderResult, bool], None] | None = None


@dataclass(frozen=True)
class RoutingOutcome:
    code: str
    value: Any = field(default=None, repr=False)
    attempted: tuple[str, ...] = ()
    skipped: tuple[tuple[str, str], ...] = ()


def _code(exc, allowed, default):
    return (exc.args[0] if len(exc.args) == 1 and isinstance(exc.args[0], str)
            and exc.args[0] in allowed else default)


def _reply_is_pre_generation(reply, result):
    """Fallback requires both a positively classified rejection and no generation."""
    if (reply.delivery_uncertain or result.delivery_uncertain or result.usage_known
            or result.content is not None or result.finish_reason is not None):
        return False
    body = reply.body if isinstance(reply.body, Mapping) else {}
    if (body.get("choices") or body.get("candidates") or body.get("provider")
            or body.get("usage") is not None or body.get("usageMetadata") is not None
            or body.get("promptFeedback") is not None or body.get("result") is not None):
        return False
    status = reply.status_code
    if result.error_class == "rate_limit":
        return status == 429
    if result.error_class == "auth":
        return type(status) is int and status in (400, 401, 403)
    if result.error_class == "provider_unavailable":
        return ((status is None and reply.error_class in ("connect_failed", "provider_unavailable"))
                or (type(status) is int and status in (404, 503)))
    return False


def _production_quota_rejection(reply, result):
    """Recognized terminal quota denial, not merely HTTP 429 or 5xx.

    Existing adapter normalization remains required. This additional boundary
    refuses mixed generation/usage envelopes, unknown status, and unsupported
    shapes: no second recipient after an ambiguous first dispatch.
    """
    if (result.error_class != "rate_limit" or type(reply.status_code) is not int or reply.status_code != 429
            or reply.delivery_uncertain is not False or result.delivery_uncertain is not False
            or result.usage_known is not False or reply.error_class is not None or not _reply_is_pre_generation(reply, result)
            or type(reply.body) is not dict
            or any(value is not None for value in (result.input_tokens, result.output_tokens, result.reasoning_tokens))):
        return False
    body = reply.body
    def bounded(value):
        return type(value) is str and len(value) <= 4096
    if result.provider == "cloudflare":
        if set(body) - {"success", "errors", "messages", "result"} or body.get("success") is not False or body.get("result") is not None or body.get("messages", []) != []:
            return False
        errors = body.get("errors")
        return (type(errors) is list and 0 < len(errors) <= 16 and all(
            type(row) is dict and set(row) <= {"code", "message"} and type(row.get("code")) is int
            and row["code"] in (3036, 3040)
            and ("message" not in row or bounded(row["message"])) for row in errors))
    if result.provider == "gemini":
        error = body.get("error")
        return (set(body) == {"error"} and type(error) is dict
                and set(error) <= {"code", "message", "status", "details"}
                and type(error.get("code")) is int and error["code"] == 429
                and error.get("status") == "RESOURCE_EXHAUSTED"
                and ("message" not in error or bounded(error["message"]))
                and error.get("details", []) == [])
    if result.provider == "axforge":
        error = body.get("error")
        return (set(body) == {"error"} and type(error) is dict
                and set(error) <= {"code", "type", "message", "param"}
                and error.get("code") == "rate_limit_error"
                and all(k not in error or bounded(error[k]) for k in ("type", "message"))
                and (error.get("param") is None or bounded(error["param"])))
    # No reviewed terminal rejection contract for the other recipients here.
    return False


def _unknown(request):
    return ProviderResult(
        provider=request.provider, model=request.model,
        error_class="uncertain", delivery_uncertain=True,
    )


def _normalize(reply, route, request):
    if not isinstance(reply, WireReply) or reply.delivery_uncertain:
        diagnostic(request.provider, "routing",
                   "ambiguous_wire_reply" if isinstance(reply, WireReply) else "invalid_wire_reply",
                   status=reply.status_code if isinstance(reply, WireReply) else None, usage_known=False)
        return _unknown(request)
    result = route.parse(reply, route.policy)
    if (not isinstance(result, ProviderResult) or result.provider != request.provider
            or result.model != request.model or result.delivery_uncertain):
        # Delivery uncertainty returned by a real adapter has its own label.
        if not isinstance(result, ProviderResult) or result.provider != request.provider or result.model != request.model:
            diagnostic(request.provider, "routing", "invalid_adapter_result", status=reply.status_code)
        return _unknown(request)
    return result


def run_assistant(
    routes: Mapping[str, ProviderRoute] | SyntheticRoutingPlan,
    hooks: RoutingHooks,
    *,
    send: Callable[..., WireReply] = send_once,
    monotonic: Callable[[], float] = time.monotonic,
    started_at: float | None = None,
    production: bool = False,
    canonical_cf_long_read: bool = False,
) -> RoutingOutcome:
    """Run strictly ordered, nonparallel attempts for one durable operation.

    Budget starts at HTTP entry. Normal sends end by 24s; the sole canonical
    production Cloudflare path can wait longer without extending launch authority.
    DB statements remain separately bounded.
    """
    v2 = routes if type(routes) is SyntheticRoutingPlan else None
    if type(production) is not bool or production and (v2 is not None or not isinstance(routes, Mapping)
            or set(routes) - set(PRODUCTION_PROVIDER_ORDER)):
        return RoutingOutcome("adapter_invalid")
    if (type(canonical_cf_long_read) is not bool or canonical_cf_long_read and (
            not production or set(routes) != {"cloudflare"})):
        return RoutingOutcome("adapter_invalid")
    if v2 is not None:
        routes = v2.routes
    now = monotonic()
    total = CANONICAL_CF_REQUEST_SECONDS if canonical_cf_long_read else REQUEST_SECONDS
    reserve = CANONICAL_CF_FINALIZE_RESERVE_SECONDS if canonical_cf_long_read else FINALIZE_RESERVE_SECONDS
    deadline = (min(now, started_at) if started_at is not None else now) + total
    dispatch_deadline = deadline - reserve
    attempted: list[str] = []
    skipped: list[tuple[str, str]] = []
    provider_limited: dict[str, str] = {}

    def outcome(code, value=None):
        return RoutingOutcome(code, value, tuple(attempted), tuple(skipped))

    def record_skip(provider, reason):
        hooks.skip(provider, reason)
        skipped.append((provider, reason))
        if reason in _ROUTE_LIMITS and provider in routes:
            provider_limited[provider] = _ROUTE_LIMITS[reason]

    def settle_result(attempt, result, definite=False):
        if hooks.settle_classified is not None:
            acknowledged = hooks.settle_classified(attempt, result, definite)
            if production and acknowledged is not None:
                raise RoutingStop("operation_pending")
        else:
            hooks.settle(attempt, result)

    def checked_revalidate(provider):
        # A validator's false value is not an authorization. None is the
        # hook's explicit success convention; denials raise typed exceptions.
        if hooks.revalidate(provider) is not None:
            raise RoutingStop("access_denied")

    try:
        checked_revalidate(None)
        if (v2 is not None or production) and (hooks.mark is None or hooks.settle_classified is None):
            return outcome("operation_pending")  # No v2 dispatch without both durable phases.
        order = tuple(routes) if v2 is not None else PRODUCTION_PROVIDER_ORDER if production else PROVIDER_ORDER
        for provider in order:
            if production and len(attempted) >= MAX_PRODUCTION_DISPATCHES:
                break
            if v2 is not None and len(attempted) >= (MAX_V2_DISPATCHES if v2.allow_fallback else 1):
                break
            if monotonic() >= dispatch_deadline or (
                v2 is not None and dispatch_deadline - monotonic() < _MIN_V2_ATTEMPT_SECONDS
            ):
                return outcome("deadline")
            route = routes.get(provider)
            if route is None:
                record_skip(provider, "skipped_disabled")
                continue
            if production and provider=="axforge" and attempted:
                # The separately disclosed public-edition recipient may be
                # selected only as the first physical dispatch. A recognized
                # post-wire primary reject is not AxForge consent/authority.
                record_skip(provider,"skipped_policy")
                continue
            try:
                checked_revalidate(provider)
                require_policy(route.policy, route.prompt, provider=provider, models=(route.policy.model,))
                request = route.build()
                if (not isinstance(request, WireRequest) or request.provider != provider
                        or request.model != route.policy.model
                        or request.policy != route.policy or request.prompt != route.prompt):
                    return outcome("adapter_invalid")
                if monotonic() >= dispatch_deadline:
                    return outcome("deadline")
            except RoutingSkip as exc:
                record_skip(provider, _code(exc, _LOCAL_SKIPS, "skipped_policy"))
                continue
            except RoutingStop:
                raise
            except ValueError as exc:
                # Only known pre-send error classes may skip. Never expose
                # arbitrary exception text, which may contain request content.
                skip = _code(exc, _LOCAL_SKIPS, None)
                if skip is None:
                    return outcome("adapter_invalid")
                record_skip(provider, skip)
                continue
            try:
                attempt = hooks.begin(request)
            except RoutingSkip as exc:
                record_skip(provider, _code(exc, _LOCAL_SKIPS, "skipped_policy"))
                continue
            # A generic begin exception may have followed commit; only the
            # typed RoutingSkip certifies that no receipt was created.
            if attempt is None:
                return outcome("operation_pending")
            remaining = dispatch_deadline - monotonic()
            if remaining <= 0 or v2 is not None and remaining < _MIN_V2_ATTEMPT_SECONDS:
                hooks.abandon_before_send(attempt)
                return outcome("deadline")

            if hooks.mark is not None:
                try:
                    if hooks.mark(attempt, request) is not None:
                        # A lost/malformed acknowledgement cannot authorize HTTP.
                        return outcome("operation_pending")
                except RoutingSkip as exc:
                    # The runtime proved this hold had not been marked.
                    hooks.abandon_before_send(attempt)
                    record_skip(provider, _code(exc, _LOCAL_SKIPS, "skipped_policy"))
                    continue
                except RoutingStop:
                    # Only the SQL barrier can reverse an unmarked reservation;
                    # a replayed/ambiguous commit is never refunded by this path.
                    hooks.abandon_before_send(attempt)
                    raise
                except Exception:
                    return outcome("operation_pending")
                remaining = dispatch_deadline - monotonic()
                if remaining <= 0 or v2 is not None and remaining < _MIN_V2_ATTEMPT_SECONDS:
                    # A committed marker cannot be rescinded, even if this
                    # process didn't reach the transport after that commit.
                    settle_result(attempt, _unknown(request))
                    return outcome("deadline")

            attempted.append(provider)
            reply = None
            try:
                if canonical_cf_long_read:
                    remaining = min(remaining, CANONICAL_CF_READ_SECONDS)
                reply = send(request, timeout_seconds=remaining)
                result = _normalize(reply, route, request)
            except Exception:
                # The network call may have been accepted. Keep the original
                # hold and never fall back after this ambiguous boundary.
                diagnostic(provider, "routing", "adapter_exception" if reply is not None else "transport_exception",
                           status=reply.status_code if type(reply) is WireReply else None)
                reply, result = None, _unknown(request)
            error = result.error_class
            pre_generation = isinstance(reply, WireReply) and _reply_is_pre_generation(reply, result)
            if production:
                pre_generation = (provider!="axforge" and isinstance(reply, WireReply)
                                  and _production_quota_rejection(reply, result))
            if v2 is not None and error == "rate_limit" and not isinstance(reply.body, Mapping):
                # A status-only transport return is not a v2 fallback certificate.
                pre_generation = False
            valid_success_shape = (error is None and isinstance(reply, WireReply)
                                   and reply.status_code == 200 and result.finish_reason in ("stop", "STOP")
                                   and isinstance(result.content, str) and bool(result.content.strip()))
            if not valid_success_shape:
                if error is None:
                    error = "invalid_output"
                try:
                    settle_result(attempt, replace(result, content=None, error_class=error), pre_generation)
                except Exception:
                    # In doubt leave the durable hold and never forward.
                    return outcome("operation_pending")
            if result.delivery_uncertain or error == "uncertain":
                return outcome("uncertain")
            if not isinstance(reply, WireReply):
                return outcome("uncertain")
            if error == "auth":
                hooks.disable(provider)
            if error is not None:
                if not pre_generation:
                    return outcome(error if isinstance(error, str) and error in _PUBLIC_ERRORS
                                   else "invalid_output")
                if error == "rate_limit":
                    # Only the prior definitive pre-generation branch reaches
                    # here. Ambiguous/provider-used 429s stay terminal.
                    provider_limited[provider] = _ROUTE_LIMITS["rate_limit"]
                if error in ("rate_limit", "provider_unavailable"):
                    retry = result.retry_after_seconds
                    hooks.cooldown(provider, retry if type(retry) is int and retry >= 0 else None)
                if v2 is not None:
                    # Only existing reviewed adapters' documented quota
                    # rejection can authorize v2 fallback after a send. A
                    # 5xx, auth or generic availability error never forwards
                    # the source, including if its settlement was definitive.
                    if error != "rate_limit":
                        return outcome(error)
                    if not v2.allow_fallback:
                        return outcome("provider_limit")
                continue

            # These fixed production-only enums distinguish post-adapter
            # publication failures from invalid provider content. Never log
            # exception text, exact time, request identifier or answer.
            def publication_label(label):
                diagnostic(provider, "routing", label, status=reply.status_code,
                           usage_known=result.usage_known)
            if monotonic() >= deadline:
                publication_label("publication_deadline_before_revalidate")
                settle_result(attempt, replace(result, content=None, error_class="publication_deadline"))
                return outcome("deadline")
            try:
                checked_revalidate(provider)
            except RoutingSkip:
                publication_label("publication_revalidate_skip")
                settle_result(attempt, replace(result, content=None, error_class="publication_denied"))
                return outcome("publication_denied")
            except RoutingStop:
                publication_label("publication_revalidate_stop")
                settle_result(attempt, replace(result, content=None, error_class="publication_denied"))
                raise
            if monotonic() >= deadline:
                publication_label("publication_deadline_after_revalidate")
                settle_result(attempt, replace(result, content=None, error_class="publication_deadline"))
                return outcome("deadline")
            try:
                value = hooks.validate_and_commit(attempt, result)
            except RoutingStop:
                publication_label("publication_commit_denied")
                settle_result(attempt, replace(result, content=None, error_class="publication_denied"))
                raise
            except RoutingInvalidOutput:
                publication_label("publication_validation_invalid")
                settle_result(attempt, replace(result, content=None, error_class="invalid_output"))
                return outcome("invalid_output")
            publication_label("publication_completed")
            return outcome("completed", value)
    except RoutingStop as exc:
        return outcome(_code(exc, _GLOBAL_STOPS, "access_denied"))
    except Exception:
        return outcome("operation_pending")

    if routes and set(routes) <= provider_limited.keys():
        reasons = set(provider_limited.values())
        if len(reasons) == 1:
            return outcome(reasons.pop())
        if "provider_context_limit" not in reasons:
            return outcome("provider_limit")
        # Mixed sizing and exhaustion do not have a single truthful reset or
        # shared budget diagnosis. Keep the existing unavailable state.
    return outcome("provider_unavailable")
