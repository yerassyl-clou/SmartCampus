"""Synchronous assistant service assembled only from explicit server bindings.

Application default remains DisabledAssistant. There is no default route
catalog, secret lookup, or environment-only enablement in this module.
"""
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime, timezone
import math
import time
from typing import Protocol

from fastapi import HTTPException

from ...data.assistant_pg import (
    ExistingOperation, PreparedRequest, RecipientNotice, _status, _write_consent, prepare_request,
    require_pinned_preview_fixture,
)
from ...data.assistant_publish_pg import claim_prepared, publish_external, validate_delivery
from ...data.assistant_release_pg import ReleaseSequencePin
from ...data.workspace_pg import transaction
from ...routes.v2.assistant import AssistantFailure, AssistantMessage, request_start_monotonic
from .contracts import PromptEnvelope, ProviderResult, RoutePolicy, WireReply, WireRequest
from .diagnostics import capture_production_cloudflare_diagnostics, capture_compact_preview_cloudflare_diagnostics, diagnostic
from .orchestrator import (
    ProviderRoute, REQUEST_SECONDS, RoutingHooks, RoutingInvalidOutput, RoutingStop,
    run_assistant,
)
from .prompt import render, resolve_effective_locale
from .providers._http import send_once
from .routing_v2 import V2, SyntheticRoutingPlan
from .timing import CANONICAL_CF_REQUEST_SECONDS
from .validate import ValidationError

_SUPPORTED = frozenset({"openrouter", "gemini", "cloudflare"})  # no parallel Groq ledger
_PREPARE_ERRORS = {"context_too_large", "text_incomplete"}
_PUBLIC = {
    "send_pending": "send_pending",
    "operation_pending": "send_pending",
    "operation_conflict": "operation_conflict",
    "source_changed": "text_incomplete",
    "text_incomplete": "text_incomplete",
    "source_missing": "resource_missing",
    "document_missing": "resource_missing",
    "resource_missing": "resource_missing",
    "document_not_ready": "processing",
    "assistant_disabled": "assistant_disabled",
    "rollout_off": "assistant_disabled",
    "assistant_notice_changed": "assistant_notice_changed",
    "assistant_follow_up_changed": "assistant_follow_up_changed",
    "assistant_consent_required": "assistant_consent_required",
    "assistant_consent_revoked": "assistant_consent_required",
    "consent_required": "consent_required",
    "assistant_rate_limit": "assistant_rate_limit",
    "assistant_daily_limit": "assistant_daily_limit",
    "assistant_personal_budget_limit": "assistant_personal_budget_limit",
    "provider_limit": "assistant_provider_limit",
    "provider_context_limit": "context_too_large",
    "provider_minute_limit": "assistant_provider_minute_limit",
    "provider_daily_limit": "assistant_provider_daily_limit",
    "assistant_delivery_uncertain": "assistant_delivery_uncertain",
    "uncertain": "assistant_delivery_uncertain",
    "invalid_output": "assistant_invalid_output",
    "assistant_operation_closed": "assistant_operation_closed",
    "workspace_denied": "workspace_denied",
    "access_denied": "workspace_denied",
    "auth_required": "session_required",
    "deadline": "assistant_timeout",
    "context_too_large": "context_too_large",
}


class ExternalHooks(Protocol):
    """Request-scoped implementation; each database call returns after commit."""
    def revalidate(self, provider: str | None = None) -> None: ...
    def begin(self, request: WireRequest): ...
    def mark(self, attempt, request: WireRequest) -> None: ...
    def abandon_before_send(self, attempt) -> None: ...
    def settle_failed(self, attempt, result: ProviderResult, *,
                      definite_rejection: bool, latency_ms: int) -> None: ...
    def terminal(self, code: str): ...
    def replay(self, existing: ExistingOperation) -> AssistantMessage: ...
    def cooldown(self, provider: str, retry_after_seconds: int | None) -> None: ...
    def disable(self, provider: str) -> None: ...


class RouteFactory(Protocol):
    def __call__(self, *, actor: str, prepared: PreparedRequest, system: str, user: str,
                 deadline: float) -> Mapping[str, ProviderRoute] | SyntheticRoutingPlan: ...


def _utc_now():
    return datetime.now(timezone.utc)


def _checked_catalog(routes, *, system, user):
    if not isinstance(routes, Mapping) or set(routes) - _SUPPORTED:
        raise AssistantFailure("assistant_unavailable")
    if any(not isinstance(route, ProviderRoute) or not isinstance(route.policy, RoutePolicy)
           or not isinstance(route.prompt, PromptEnvelope) or route.policy.provider != key
           or route.prompt.system != system or route.prompt.user != user
           for key, route in routes.items()):
        raise AssistantFailure("assistant_unavailable")
    return dict(routes)


def _replay_checked(runtime, existing):
    try:
        value = runtime.replay(existing)
    except RoutingStop as exc:
        code = exc.args[0] if len(exc.args) == 1 and isinstance(exc.args[0], str) else None
        raise AssistantFailure(_PUBLIC.get(code, "send_pending")) from None
    if not isinstance(value, AssistantMessage):
        raise AssistantFailure("send_pending")
    return value


class SynchronousAssistant:
    """Explicitly enabled only by a server composition verified separately.

    The trusted factory must verify the recipient catalog/cost/evidence; the
    runtime rechecks durable permission, full source, scope and budget at claim,
    hold and dispatch. Implementations that cannot persist cooldown or
    credential disable do not authorize a replacement send on those errors.
    """
    def __init__(self, approved_notices: Mapping[str, RecipientNotice], routes_factory: RouteFactory,
                 *, hooks_factory: Callable[..., ExternalHooks], enabled: bool = False,
                 send: Callable[..., WireReply] = send_once, monotonic: Callable[[], float] = time.monotonic,
                 utc_now: Callable[[], datetime] = _utc_now, production_scope: bool = False,
                 release_pin: ReleaseSequencePin | None = None, synthetic_routing_v2: bool = False,
                 preview_fixture_guard=None, canonical_cf_long_read: bool = False):
        self._approved_notices = dict(approved_notices)
        self._routes_factory = routes_factory
        self._hooks_factory = hooks_factory
        self._enabled = enabled is True and bool(self._approved_notices)
        self._send = send
        self._monotonic = monotonic
        self._utc_now = utc_now
        self._production_scope = production_scope is True
        self._release_pin = release_pin if self._production_scope else None
        self._v2 = synthetic_routing_v2 is True
        self._fixture_guard = preview_fixture_guard
        self._canonical_cf_long_read = canonical_cf_long_read is True
        if self._canonical_cf_long_read and (not self._production_scope or self._v2
                or self._fixture_guard is not None or len(self._approved_notices) != 1
                or next(iter(self._approved_notices.values())).provider != "cloudflare"):
            self._enabled = False
        if self._production_scope and (self._v2 or type(self._release_pin) is not ReleaseSequencePin):
            self._enabled = False
        self._preview_cf_compact = False
        if self._fixture_guard is not None:
            from .preview_fixture_v2 import PreviewV2FixtureGuard

            if (type(self._fixture_guard) is not PreviewV2FixtureGuard or not self._v2 or self._production_scope):
                self._enabled = False  # Never silently fall back to a different lane.
            elif self._fixture_guard.compact_cloudflare:
                self._preview_cf_compact = True
                from .providers.cloudflare import MODEL
                if (len(self._approved_notices) != 1
                        or next(iter(self._approved_notices.values())).provider != "cloudflare"
                        or next(iter(self._approved_notices.values())).model != MODEL):
                    self._enabled = False

    def status(self, *, actor: str):
        with transaction(actor, consent=False) as db:
            return _status(db, actor, self._approved_notices, dispatch_ready=self._enabled)

    def consent(self, *, actor: str, key, payload):
        with transaction(actor, consent=False) as db:
            return _write_consent(db, actor=actor, key=key, payload=payload,
                                  approved_notices=self._approved_notices, dispatch_ready=self._enabled,
                                  production_scope=self._production_scope, release_pin=self._release_pin)

    def ask(self, *, actor: str, key, thread_id, payload) -> AssistantMessage:
        if not self._enabled:
            raise AssistantFailure("assistant_disabled")
        # Canonicalize once before fingerprinting in prepare/claim, rendering,
        # validation and storage. A retry follows the exact same rule.
        locale = resolve_effective_locale(payload.question, payload.locale)
        if locale != payload.locale:
            payload = payload.model_copy(update={"locale": locale})
        now = self._monotonic()
        entry = request_start_monotonic.get()
        # Host monotonic clock is used only in normal runtime; tests using a
        # different monotonic domain leave the request context unset.
        started = min(now, entry) if self._monotonic is time.monotonic and entry is not None else now
        deadline = started + (CANONICAL_CF_REQUEST_SECONDS if self._canonical_cf_long_read else REQUEST_SECONDS)
        if now >= deadline:
            raise AssistantFailure("assistant_timeout")

        def remaining_ms(max_ms=4_000):
            remaining = math.floor((deadline - self._monotonic()) * 1000)
            if remaining <= 0:
                raise RoutingStop("deadline")
            return min(remaining, max_ms)

        def get_hooks(operation=None, prepared=None):
            return self._hooks_factory(
                actor=actor, key=key, operation=operation, thread=thread_id, payload=payload,
                prepared=prepared, approved_notices=self._approved_notices, countdown_timeout_ms=remaining_ms,
            )

        proof = {}
        if self._fixture_guard is not None:
            proof = {"preview_fixture_guard": self._fixture_guard}
        elif self._v2:
            proof = {"require_extraction_proof": True}
        prepared = prepare_request(actor=actor, key=key, thread_id=thread_id, payload=payload,
                                   approved_notices=self._approved_notices, dispatch_ready=True, **proof)
        if isinstance(prepared, ExistingOperation):
            return _replay_checked(get_hooks(), prepared)
        if not isinstance(prepared, PreparedRequest) or prepared.consent_epoch is None:
            raise AssistantFailure("assistant_unavailable")
        if self._production_scope:
            prepared = replace(prepared, production_scope=True, release_pin=self._release_pin)
        if self._monotonic() >= deadline:
            raise AssistantFailure("assistant_timeout")
        try:
            # Outside the current question and full syllabus the only optional
            # continuity data is a bounded list of verified source line numbers.
            references = prepared.follow_up_refs.lines if prepared.follow_up_refs is not None else ()
            system, user = render(full_text=prepared.source.full_text, question=payload.question,
                                  locale=payload.locale, now=self._utc_now(), source_references=references,
                                  compact_cloudflare=self._canonical_cf_long_read or self._preview_cf_compact)
            if self._v2 and (prepared.synthetic_approved is not True
                             or prepared.source.coverage != "manifest_verified"):
                raise AssistantFailure("text_incomplete")
            if self._fixture_guard is not None:
                if prepared.preview_fixture_guard is not self._fixture_guard:
                    raise AssistantFailure("assistant_disabled")
                require_pinned_preview_fixture(actor, payload, prepared)
            elif self._v2 and (prepared.require_extraction_proof is not True or prepared.source.extraction_proof is None
                               or prepared.preview_fixture_guard is not None):
                raise AssistantFailure("text_incomplete")
            chosen = self._routes_factory(actor=actor, prepared=prepared, system=system,
                                          user=user, deadline=deadline)
            if self._v2:
                if type(chosen) is not SyntheticRoutingPlan:
                    raise AssistantFailure("assistant_unavailable")
                routes = _checked_catalog(chosen.routes, system=system, user=user)
                if chosen.has_oversize_only:
                    raise AssistantFailure("context_too_large")
            else:
                routes = _checked_catalog(chosen, system=system, user=user)
        except ValueError as exc:
            code = exc.args[0] if len(exc.args) == 1 and isinstance(exc.args[0], str) else None
            raise AssistantFailure(code if code in _PREPARE_ERRORS else "assistant_unavailable") from None
        except (TypeError, AttributeError, KeyError, OverflowError):
            raise AssistantFailure("assistant_unavailable") from None
        if self._monotonic() >= deadline:
            raise AssistantFailure("assistant_timeout")
        if (not routes or self._canonical_cf_long_read and set(routes) != {"cloudflare"}
                or self._preview_cf_compact and (set(routes) != {"cloudflare"} or chosen.allow_fallback)):
            # No operation, counters or quota admission when all models were
            # ruled out before attempting a hold.
            raise AssistantFailure("assistant_unavailable")

        version = ({"routing_policy_version": V2, "routing_fallback_permitted": chosen.allow_fallback}
                   if self._v2 else {})
        operation, state, created = claim_prepared(actor=actor, key=key, thread=thread_id, payload=payload,
                                                   prepared=prepared, approved_notices=self._approved_notices,
                                                   **version)
        runtime = get_hooks(operation, prepared)
        if not created:
            return _replay_checked(runtime, ExistingOperation(state, None))

        # Keep only elapsed transport measurements. The orchestrator's raw
        # response is not retained in callbacks, DB, logging, or receipts.
        observed: dict[str, int] = {}
        sent_at: dict[str, float] = {}
        known_retry: list[int] = []

        def send(request, *, timeout_seconds):
            if self._fixture_guard is not None:
                try:
                    require_pinned_preview_fixture(actor, payload, prepared)
                except AssistantFailure:
                    # The marker is already committed. Never send or refund
                    # against an expired authorization at this boundary.
                    return WireReply(error_class="uncertain", delivery_uncertain=True)
            begin = self._monotonic()
            sent_at[request.provider] = begin
            response = self._send(request, timeout_seconds=timeout_seconds)
            if isinstance(response, WireReply):
                elapsed = max(0, min(round((self._monotonic() - begin) * 1000), 600_000))
                observed[request.provider] = elapsed
            return response

        def settle(attempt, result, definite_rejection=False):
            elapsed = observed.pop(result.provider, None)
            elapsed = elapsed if elapsed is not None else max(
                0, min(round((self._monotonic() - sent_at.get(result.provider, self._monotonic())) * 1000), 600_000))
            runtime.settle_failed(attempt, result, definite_rejection=definite_rejection, latency_ms=elapsed)

        def cooldown(provider, seconds):
            if type(seconds) is int and 0 < seconds <= 86400:
                known_retry.append(seconds)
            cooldown_hook = getattr(runtime, "cooldown", None)
            if not callable(cooldown_hook):
                raise RoutingStop("provider_cooldown_unavailable")
            cooldown_hook(provider, seconds)

        def disable(provider):
            disable_hook = getattr(runtime, "disable", None)
            if not callable(disable_hook):
                raise RoutingStop("provider_cooldown_unavailable")
            disable_hook(provider)

        def publish(_attempt, result):
            entry = observed.pop(result.provider, None)
            if entry is None:
                raise RoutingStop("operation_pending")
            try:
                compact = (result.provider == "cloudflare" and set(routes) == {"cloudflare"}
                           and (self._canonical_cf_long_read or self._preview_cf_compact))
                delivery_opts = {"allow_compact_quote_overflow": True} if compact else {}
                # Only the server-selected canonical CF lane may attempt a
                # bounded local supplement after a metered complete reply.
                # The countdown is evaluated at that point, not before parsing.
                if compact and self._canonical_cf_long_read:
                    delivery_opts["general_source_budget"] = remaining_ms
                checked = validate_delivery(prepared, payload, result, **delivery_opts)
            except ValidationError as exc:
                diagnostic(result.provider, "validation", exc.reason.value, usage_known=result.usage_known)
                if exc.quote_detail is not None:
                    diagnostic(result.provider, "validation_quote", exc.quote_detail.value,
                               usage_known=result.usage_known)
                if exc.schema_detail is not None:
                    diagnostic(result.provider, "validation_schema", exc.schema_detail.value,
                               usage_known=result.usage_known)
                raise RoutingInvalidOutput() from None
            except AssistantFailure:
                diagnostic(result.provider, "validation", "delivery_contract_rejected", usage_known=result.usage_known)
                raise RoutingInvalidOutput() from None
            try:
                return publish_external(actor=actor, key=key, operation=operation, thread=thread_id,
                                        payload=payload, prepared=prepared, checked=checked,
                                        approved_notices=self._approved_notices, latency_ms=entry,
                                        countdown_timeout_ms=remaining_ms())
            except AssistantFailure as exc:
                raise RoutingStop(exc.code) from None
            except HTTPException as exc:
                if exc.status_code in (401, 403):
                    raise RoutingStop("access_denied") from None
                raise

        callbacks = RoutingHooks(
            revalidate=runtime.revalidate, begin=runtime.begin, mark=runtime.mark,
            abandon_before_send=runtime.abandon_before_send, settle=settle, settle_classified=settle,
            skip=lambda _provider, _reason: None, cooldown=cooldown, disable=disable,
            validate_and_commit=publish,
        )
        dispatch_plan = (SyntheticRoutingPlan(routes, allow_fallback=chosen.allow_fallback) if self._v2 else routes)
        # Only after authenticated prepare/consent, exact checked route and
        # fresh durable operation claim. Production composition also verifies
        # the live signed host/proofs and canonical shared meter before here.
        capture = (capture_production_cloudflare_diagnostics() if self._canonical_cf_long_read
                   and self._production_scope and set(routes) == {"cloudflare"} else nullcontext())
        if self._preview_cf_compact and self._v2 and not self._production_scope and set(routes) == {"cloudflare"}:
            capture = capture_compact_preview_cloudflare_diagnostics()
        with capture:
            outcome = run_assistant(dispatch_plan, callbacks, send=send, monotonic=self._monotonic,
                                    started_at=started, production=self._production_scope,
                                    canonical_cf_long_read=self._canonical_cf_long_read)
        observed.clear()
        if outcome.code == "completed":
            if isinstance(outcome.value, AssistantMessage):
                return outcome.value
            raise AssistantFailure("send_pending")

        # An unknown commit cannot be converted into a fresh operation.
        # Runtime must decline terminalization while a hold or marked attempt
        # remains unresolved; same-key readback is the only permissible retry.
        if outcome.code == "operation_pending":
            return _replay_checked(runtime, ExistingOperation("pending", None))
        try:
            runtime.terminal(outcome.code)
        except (RoutingStop, AssistantFailure):
            # Reconciliation owns unresolved durable state; do not retry with
            # a new operation key after a terminal-write denial or timeout.
            raise AssistantFailure("send_pending") from None
        retry = min(known_retry) if known_retry and outcome.code in ("provider_unavailable", "provider_limit") else None
        raise AssistantFailure(_PUBLIC.get(outcome.code, "assistant_unavailable"), retry_after_seconds=retry)
