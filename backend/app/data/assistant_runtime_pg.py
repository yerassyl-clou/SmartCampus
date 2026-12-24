"""Short DB phases for an already claimed full-syllabus operation.

Only OpenRouter and Cloudflare are enabled in this module. Nothing here opens
an HTTP client, accesses credentials, or registers/enables the hosted route.
"""
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
import json
from uuid import UUID
from time import monotonic

from .assistant_audience_pg import check_production_audience
from .assistant_follow_up_pg import check_references
from .assistant_pg import (ExistingOperation, PreparedRequest, _consent_state, _current_consent_epoch,
                           _hash, _notice, _receipt, _synthetic_allowed, matches_prepared_source,
                           require_pinned_preview_fixture)
from .assistant_publish_pg import _fresh_source, _load_saved
from .assistant_release_pg import lock_production_release, bind_standing_pin
from .workspace_pg import transaction
from ..routes.v2.assistant import AssistantFailure, AssistantQuestion
from ..services.assistant.contracts import PERSONAL_MARK_MIN_REMAINING_SECONDS, ProviderResult, WireRequest, require_policy
from ..services.assistant.orchestrator import RoutingSkip, RoutingStop
from ..services.assistant.prompt import SYSTEM, source_reference_payload
from ..services.assistant.providers._http import _validate_binding

_EXTERNAL = frozenset(("openrouter", "cloudflare"))
_SKIP = frozenset((
    "skipped_policy", "skipped_limit", "skipped_context_limit", "skipped_minute_limit",
    "skipped_daily_limit", "capacity_unverified", "route_unverified",
))
_REPLAY_RECEIPT_CODES = frozenset((
    "provider_limit", "provider_context_limit", "provider_minute_limit", "provider_daily_limit",
    "invalid_output", "assistant_personal_budget_limit",
))
_SETTLED = frozenset(("invalid", "blocked", "rejected", "uncertain"))
_DEFINITE = frozenset(("rate_limit", "provider_unavailable", "auth", "skipped_billing"))
_TERMINAL_CODES = frozenset((
    "access_denied", "resource_missing", "source_missing", "text_incomplete",
    "assistant_consent_required", "assistant_notice_changed", "assistant_disabled", "assistant_follow_up_changed",
    "assistant_daily_limit", "assistant_rate_limit", "operation_conflict",
    "adapter_invalid", "provider_blocked", "provider_unavailable",
    "auth", "rate_limit", "skipped_billing", "deadline", "uncertain",
)) | _REPLAY_RECEIPT_CODES


def _stop(code):
    if code in {"resource_missing", "text_incomplete"}:
        raise RoutingStop("source_missing" if code == "resource_missing" else "source_changed")
    if code in {"assistant_consent_required", "assistant_disabled", "assistant_daily_limit",
                "assistant_rate_limit", "assistant_personal_budget_limit", "operation_conflict",
                "assistant_notice_changed", "assistant_follow_up_changed"}:
        if code == "assistant_notice_changed":
            raise RoutingStop("assistant_consent_required")
        raise RoutingStop(code)
    if code in {"session_required", "workspace_denied", "consent_required"}:
        raise RoutingStop("access_denied")
    raise RoutingStop("operation_pending")


def _known_fair_share_pre_wire_denial(code):
    return code in _SKIP or code in {
        "assistant_personal_budget_limit", "assistant_daily_limit", "assistant_disabled",
        "assistant_notice_changed", "assistant_consent_required", "operation_conflict", "resource_missing",
    }


def _explicit_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate")
        result[key] = value
    return result


@dataclass(frozen=True)
class ExternalAttempt:
    operation: UUID
    provider: str
    model: str
    _request: WireRequest = field(repr=False, compare=False)


class ExternalRuntime:
    def _accept_provider(self, provider):
        return provider in _EXTERNAL

    @staticmethod
    def _validate_wire_binding(request):
        _validate_binding(request)

    def __init__(self, *, actor, key, operation, thread, payload,
                 prepared: PreparedRequest, approved_notices: Mapping,
                 countdown_timeout_ms: Callable[[], int] | None = None):
        self.actor, self.key = UUID(str(actor)), UUID(str(key))
        self.operation, self.thread = (UUID(str(operation)) if operation is not None else None), UUID(str(thread))
        self.payload, self.prepared = payload, prepared
        self.approved_notices = dict(approved_notices)
        self._countdown = countdown_timeout_ms or (lambda: 3500)
        if not isinstance(payload, AssistantQuestion):
            _stop("operation_conflict")
        self._fingerprint = _hash(["POST", "/api/v2/threads/" + str(self.thread) + "/assistant/messages",
                                  payload.model_dump(mode="json")])
        # An Already-existing operation may open a canonical readback only.
        if prepared is None and operation is None:
            return
        if (not isinstance(prepared, PreparedRequest) or self.operation is None
                or prepared.consent_epoch is None or prepared.source.document_id != payload.document_id
                or self._fingerprint != prepared.request_fingerprint):
            _stop("operation_conflict")

    def _configure_timeout(self, db):
        ms = self._countdown()
        if type(ms) is not int or ms <= 0:
            _stop("operation_pending")
        db.execute("SELECT set_config('statement_timeout',%s,true)", (f"{min(ms, 3500)}ms",))
        db.execute("SELECT set_config('lock_timeout',%s,true)", (f"{min(ms, 1200)}ms",))

    @staticmethod
    def _lock(db):
        db.execute("SELECT pg_advisory_xact_lock(11706031,1)")

    def _check_current(self, db, *, provider=None, model=None, operator=None, replay=False):
        p, q = self.prepared, self.payload
        if p is None or self.operation is None:
            _stop("operation_conflict")
        op = db.execute("""
            SELECT state,message_id,consent_epoch,lease_until>clock_timestamp() AS leased
            FROM smartcampus_private.assistant_operations
            WHERE id=%s AND owner_key=%s AND operation_key=%s AND thread_id=%s AND document_id=%s
              AND request_fingerprint=%s AND source_fingerprint=%s AND notice_version=%s
            """, (self.operation, self.actor, self.key, self.thread, q.document_id,
                    p.request_fingerprint, p.source.fingerprint, p.notice_version)).fetchone()
        if not op or op["consent_epoch"] != p.consent_epoch:
            _stop("operation_conflict")
        if replay:
            if op["state"] != "succeeded" or op["message_id"] is None:
                _stop("operation_conflict")
        elif op["state"] not in ("pending", "sending") or not op["leased"]:
            _stop("operation_pending")
        notice = _notice(db, self.actor, self.approved_notices)
        if notice.rollout == "off" or not notice.recipient_ids:
            _stop("assistant_disabled")
        if notice.version != p.notice_version or notice.recipient_ids != p.recipient_ids:
            _stop("assistant_notice_changed")
        if p.synthetic_approved and not _synthetic_allowed(db, q.document_id):
            _stop("assistant_disabled")
        consent = _consent_state(db, self.actor, notice)
        if (not consent.accepted
                or p.include_recent_context and not consent.include_recent_context
                or p.include_tasks and not consent.include_tasks
                or _current_consent_epoch(db, self.actor, notice.version) != p.consent_epoch):
            _stop("assistant_consent_required")
        if provider is not None:
            if provider not in _EXTERNAL:
                raise RoutingSkip("skipped_policy")
            if not any(r.provider == provider and (model is None or r.model == model)
                       and (operator is None or operator == r.operator) for r in notice.recipients):
                raise RoutingSkip("route_unverified")
            guard = db.execute("""
                SELECT smartcampus_private.assistant_external_backoff_state(%s,%s) AS outcome
                """, (self.operation, provider)).fetchone()
            if not guard or guard["outcome"] not in ("ok", "cooldown"):
                _stop("operation_pending")
            if guard["outcome"] == "cooldown":
                raise RoutingSkip("cooldown")
        proof = {"require_extraction_proof": True} if p.require_extraction_proof else {}
        live = _fresh_source(db, self.actor, self.thread, q.document_id, **proof)
        if not matches_prepared_source(live, p):
            _stop("text_incomplete")
        require_pinned_preview_fixture(self.actor, q, p, live=live)
        check_production_audience(db, q, p, notice.rollout)
        check_references(db, self.actor, self.thread, live, p)
        saved = _receipt(db, self.actor, self.key, p.request_fingerprint)
        if (not saved or not isinstance(saved["result"], dict)
                or saved["result"].get("assistant") is not True):
            _stop("operation_conflict")
        if replay:
            if saved["result"].get("id") != str(op["message_id"]):
                _stop("operation_conflict")
        elif saved["result"].get("pending") is not True:
            _stop("operation_conflict")
        return op, saved["result"]

    def _expected_system(self, request):
        # Default, legacy and protected synthetic callers retain the exact
        # original prompt. Only the reviewed signed canonical CF composition
        # may override this to its one fixed compact template.
        return SYSTEM

    def _check_wire(self, request):
        if self.prepared is None or self.operation is None:
            _stop("operation_conflict")
        if not isinstance(request, WireRequest) or not self._accept_provider(request.provider):
            raise RoutingSkip("skipped_policy")
        try:
            require_policy(request.policy, request.prompt, provider=request.provider, models=(request.model,))
            self._validate_wire_binding(request)
            obj = json.loads(request.prompt.user, object_pairs_hook=_explicit_pairs)
            refs = self.prepared.follow_up_refs
            keys = {"locale", "today_almaty", "syllabus_text", "question"}
            if refs is not None:
                if not self.payload.include_recent_context or not self.prepared.include_recent_context:
                    _stop("assistant_follow_up_changed")
                expected = source_reference_payload(refs.lines, self.prepared.source.full_text)
                keys.add("syllabus_reference_lines")
                got = obj.get("syllabus_reference_lines") if isinstance(obj, dict) else None
                if not expected or not isinstance(got, list) or any(not isinstance(pair, list)
                        or any(type(n) is not int for n in pair) for pair in got) or got != expected:
                    _stop("assistant_follow_up_changed")
            if (request.prompt.system != self._expected_system(request) or not isinstance(obj, dict)
                    or set(obj) != keys
                    or obj["locale"] != self.payload.locale
                    or obj["syllabus_text"] != self.prepared.source.full_text
                    or obj["question"] != self.payload.question
                    or date.fromisoformat(obj["today_almaty"]).isoformat() != obj["today_almaty"]):
                _stop("text_incomplete")
            return obj["today_almaty"]
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            if isinstance(exc, RoutingStop):
                raise
            # Never expose a provider/body parse exception to a student.
            _stop("operation_conflict")

    def _wire_day(self, db, prompt_day):
        row = db.execute("SELECT to_char(clock_timestamp() AT TIME ZONE 'Asia/Almaty','YYYY-MM-DD') AS day").fetchone()
        if not row or row["day"] != prompt_day:
            _stop("operation_conflict")

    def revalidate(self, provider=None):
        try:
            with transaction(self.actor, consent=True) as db:
                self._configure_timeout(db)
                self._check_current(db, provider=provider)
        except AssistantFailure as exc:
            _stop(exc.code)

    def begin(self, request):
        prompt_day = self._check_wire(request)
        observed_denial = None
        try:
            with transaction(self.actor, consent=True) as db:
                self._configure_timeout(db)
                self._lock(db)
                self._wire_day(db, prompt_day)
                self._check_current(db, provider=request.provider, model=request.model,
                                    operator=request.policy.operator)
                pin = self.prepared.release_pin
                if pin is not None and pin.standing_generation is not None:
                    bind_standing_pin(db,pin)
                result = db.execute("""
                    WITH quota_reasons AS MATERIALIZED (
                        SELECT set_config('smartcampus.assistant_quota_result_version','2',true) AS version,
                               set_config('smartcampus.cf_fair_share_v1_observed','0',true) AS reset_meter
                    ), admission AS MATERIALIZED (
                        SELECT smartcampus_private.assistant_reserve_external(%s,%s,%s,%s,%s,%s,%s) AS outcome
                        FROM quota_reasons WHERE version='2' AND reset_meter='0'
                    )
                    SELECT outcome,
                      current_setting('smartcampus.cf_fair_share_v1_observed',true)='1' AS fair_share_observed
                    FROM admission
                    """, (self.operation, request.provider, request.model,
                            self.prepared.notice_version, self.prepared.source.fingerprint,
                            request.prompt.input_tokens, request.prompt.max_output_tokens)).fetchone()
                code = result["outcome"] if result else None
                if code != "ok":
                    if (self.prepared.production_scope is True and request.provider == "cloudflare"
                            and result and result.get("fair_share_observed") is True
                            and _known_fair_share_pre_wire_denial(code)):
                        # The revised native function has already rolled back
                        # the provisional attempt and all quota buckets. Commit
                        # ONLY its monotonic observation before a typed denial;
                        # legacy or unknown results still roll back the tx.
                        observed_denial = code
                    elif code in _SKIP:
                        raise RoutingSkip(code)
                    else:
                        _stop(code)
            if observed_denial in _SKIP:
                raise RoutingSkip(observed_denial)
            if observed_denial is not None:
                _stop(observed_denial)
            # This receipt is emitted only after the transaction committed.
            return ExternalAttempt(self.operation, request.provider, request.model, request)
        except AssistantFailure as exc:
            _stop(exc.code)

    def _check_attempt(self, attempt, request=None):
        if (not isinstance(attempt, ExternalAttempt) or attempt.operation != self.operation
                or not self._accept_provider(attempt.provider)
                or request is not None and (attempt._request is not request or
                    (attempt.provider, attempt.model) != (request.provider, request.model))):
            _stop("operation_conflict")

    def mark(self, attempt, request):
        return self._mark(attempt, request, personal_binding=None)

    def _mark(self, attempt, request, *, personal_binding):
        self._check_attempt(attempt, request)
        prompt_day = self._check_wire(request)
        started = monotonic()
        deadline = None
        try:
            with transaction(self.actor, consent=True) as db:
                self._configure_timeout(db)
                self._lock(db)
                self._wire_day(db, prompt_day)
                self._check_current(db, provider=request.provider, model=request.model,
                                    operator=request.policy.operator)
                lock_production_release(db, self.prepared)
                fields = (self.operation, request.provider, self.prepared.notice_version,
                          self.prepared.source.fingerprint)
                if personal_binding is None:
                    result = db.execute("""
                        SELECT smartcampus_private.assistant_mark_external_dispatch(%s,%s,%s,%s) AS outcome
                        """, fields).fetchone()
                    code = result["outcome"] if result else None
                    if code != "ok":
                        _stop("operation_conflict" if code == "hold_expired" else code)
                else:
                    result = db.execute("""
                        SELECT result AS outcome, floor(extract(epoch FROM
                          (launch_not_after-clock_timestamp()))*1000)::integer AS remaining_ms
                        FROM smartcampus_private.assistant_mark_with_personal(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        """, (*fields, *personal_binding)).fetchone()
                    code = result["outcome"] if result else None
                    if code != "newly_marked":
                        _stop("assistant_rate_limit" if code == "personal_window_refresh" else
                              "operation_conflict" if code == "hold_expired" else code)
                    remaining = result["remaining_ms"]
                    if type(remaining) is not int or not 0 < remaining <= 5000:
                        _stop("operation_conflict")  # This transaction has not committed.
                    deadline = started + remaining/1000
                    if deadline - monotonic() < PERSONAL_MARK_MIN_REMAINING_SECONDS:
                        # Still inside the marker transaction, so a typed
                        # stop rolls both native marks back before abandon.
                        _stop("assistant_rate_limit")
            return deadline   # only after successful commit
        except (AssistantFailure, RoutingSkip) as exc:
            _stop(exc.code if isinstance(exc, AssistantFailure) else "operation_conflict")

    def _personal_launch_ok(self, attempt, request, personal_binding):
        self._check_attempt(attempt,request)
        try:
            with transaction(self.actor, consent=True) as db:
                self._configure_timeout(db)
                self._wire_day(db, self._check_wire(request))
                self._check_current(db, provider=request.provider, model=request.model,
                                    operator=request.policy.operator)
                pin = self.prepared.release_pin
                if pin is not None and pin.standing_generation is not None:
                    bind_standing_pin(db,pin)
                result = db.execute("""
                    SELECT smartcampus_private.assistant_check_personal_launch(
                      %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) AS permitted
                    """, (self.operation,request.provider,request.model,self.prepared.notice_version,
                            self.prepared.source.fingerprint,*personal_binding)).fetchone()
                return bool(result and result["permitted"] is True)
        except Exception:
            return False

    def abandon_before_send(self, attempt):
        self._check_attempt(attempt)
        with transaction(self.actor, consent=False) as db:
            self._configure_timeout(db)
            result = db.execute("""
                SELECT smartcampus_private.assistant_abandon_external(%s,%s) AS outcome
                """, (self.operation, attempt.provider)).fetchone()
            if not result or result["outcome"] != "abandoned":
                # A marked dispatch may already have reached the provider.
                _stop("operation_pending")

    def settle_failed(self, attempt, result, *, definite_rejection=False, latency_ms=None):
        self._check_attempt(attempt)
        if not isinstance(result, ProviderResult) or (result.provider, result.model) != (
                attempt.provider, attempt.model):
            _stop("operation_conflict")
        error = result.error_class
        declared = (result.input_tokens, result.output_tokens)
        usage = (declared if result.usage_known is True and
                 all(type(x) is int and 0 <= x <= 4_000_000 for x in declared)
                 else (None, None))
        if result.delivery_uncertain or error == "uncertain":
            state, code, usage = "uncertain", "uncertain", (None, None)
        elif (definite_rejection is True and error in _DEFINITE and result.usage_known is False
                and result.finish_reason is None and result.content is None):
            state, code = "rejected", error
        elif error == "provider_blocked":
            state, code = "blocked", "provider_blocked"
        else:
            # Do not turn a generic provider error, failed post-generation
            # validation or missing transport evidence into a retry permit.
            state, code = "invalid", "invalid_output"
        ms = latency_ms if type(latency_ms) is int and 0 <= latency_ms <= 600_000 else None
        with transaction(self.actor, consent=False) as db:
            self._configure_timeout(db)
            settled = db.execute("""
                SELECT smartcampus_private.assistant_settle_external(%s,%s,%s,%s,%s,%s,%s) AS outcome
                """, (self.operation, attempt.provider, state, usage[0], usage[1], code, ms)).fetchone()
            if not settled or settled["outcome"] != state or settled["outcome"] not in _SETTLED:
                _stop("operation_pending")

    # Name matches the generic RoutingHooks callback as well.
    settle = settle_failed

    def _backoff(self, provider, kind, seconds):
        if self.operation is None or provider not in _EXTERNAL:
            _stop("operation_conflict")
        with transaction(self.actor, consent=False) as db:
            self._configure_timeout(db)
            saved = db.execute("""
                SELECT smartcampus_private.assistant_note_external_backoff(%s,%s,%s,%s) AS outcome
                """, (self.operation, provider, kind, seconds)).fetchone()
            if not saved or saved["outcome"] not in ("ok", "ignored"):
                _stop("operation_pending")

    def cooldown(self, provider, seconds):
        if type(seconds) is int and 1 <= seconds <= 86400:
            self._backoff(provider, "retry_after", seconds)

    def disable(self, provider):
        self._backoff(provider, "auth", None)

    def terminal(self, code):
        if self.prepared is None or self.operation is None:
            _stop("operation_conflict")
        if code == "operation_pending":
            return  # Outcome is deliberately unresolved. Preserve receipt and any hold.
        safe = code if code in _TERMINAL_CODES else "provider_unavailable"
        state = "uncertain" if safe == "uncertain" else "failed"
        # The checked application role cannot inspect/overwrite a different user's
        # row. If main consent/session was revoked, the expired-operation sweeper
        # is the only permitted path; this transaction fails closed.
        with transaction(self.actor, consent=False) as db:
            self._configure_timeout(db)
            self._lock(db)
            saved = _receipt(db, self.actor, self.key, self.prepared.request_fingerprint)
            if (not saved or not isinstance(saved["result"], dict)
                    or saved["result"].get("assistant") is not True):
                _stop("operation_conflict")
            if saved["result"].get("pending") is not True:
                return  # Never overwrite a committed success or terminal receipt.
            op = db.execute("""
                SELECT state FROM smartcampus_private.assistant_operations
                WHERE id=%s AND owner_key=%s AND operation_key=%s
                    AND request_fingerprint=%s FOR UPDATE
                """, (self.operation, self.actor, self.key, self.prepared.request_fingerprint)).fetchone()
            if not op or op["state"] == "succeeded":
                _stop("operation_pending")
            if op["state"] in ("failed", "cancelled", "uncertain"):
                return  # A sweep already made the operation non-retryable.
            if db.execute("""
                SELECT 1 FROM smartcampus_private.assistant_attempts
                WHERE operation_id=%s AND status='sending' LIMIT 1
                """, (self.operation,)).fetchone():
                _stop("operation_pending")
            if db.execute("""
                UPDATE smartcampus_private.assistant_operations SET state=%s,error_class=%s
                WHERE id=%s AND owner_key=%s AND state IN ('pending','sending')
                """, (state, safe, self.operation, self.actor)).rowcount != 1:
                _stop("operation_pending")
            receipt = {"assistant": True, "pending": False, "state": state, "error": safe}
            if db.execute("""
                UPDATE smartcampus_private.workspace_requests SET result=%s::jsonb
                WHERE owner_key=%s AND operation_id=%s AND fingerprint=%s
                """, (json.dumps(receipt), self.actor, self.key, self.prepared.request_fingerprint)).rowcount != 1:
                _stop("operation_pending")

    finish_failure = terminal

    def replay(self, existing: ExistingOperation):
        if not isinstance(existing, ExistingOperation):
            _stop("operation_conflict")
        if existing.state == "uncertain":
            raise RoutingStop("assistant_delivery_uncertain")
        if (existing.state == "cancelled" or existing.state == "failed"
                and existing.terminal_error not in _REPLAY_RECEIPT_CODES and self.operation is None):
            # Legacy/simple readback stays closed. A duplicate claim may
            # instead only know the operation ID and read its exact receipt.
            raise RoutingStop("assistant_operation_closed")
        if existing.state not in ("failed", "succeeded"):
            _stop("operation_pending")
        try:
            with transaction(self.actor, consent=True) as db:
                self._configure_timeout(db)
                op = db.execute("""
                    SELECT state,message_id,source_fingerprint,error_class FROM smartcampus_private.assistant_operations
                    WHERE owner_key=%s AND operation_key=%s AND thread_id=%s AND document_id=%s
                      AND request_fingerprint=%s AND (%s::uuid IS NULL OR id=%s::uuid)
                    """, (self.actor, self.key, self.thread, self.payload.document_id,
                            self._fingerprint, self.operation, self.operation)).fetchone()
                if not op or op["state"] != existing.state:
                    _stop("operation_conflict")
                saved = _receipt(db, self.actor, self.key, self._fingerprint)
                receipt = saved["result"] if saved else None
                if existing.state == "failed":
                    error = op["error_class"]
                    if (error in _REPLAY_RECEIPT_CODES and existing.terminal_error in (None, error)
                            and isinstance(receipt, dict)
                            and receipt.get("assistant") is True and receipt.get("pending") is False
                            and receipt.get("state") == "failed" and receipt.get("error") == error):
                        # An exact original denial, not another quota check or
                        # a suggestion to send again. Never reuse Retry-After.
                        raise RoutingStop(error)
                    raise RoutingStop("assistant_operation_closed")
                if (not op["message_id"]
                        or existing.message_id is not None and str(existing.message_id) != str(op["message_id"])
                        or not isinstance(receipt, dict) or receipt.get("assistant") is not True
                        or receipt.get("id") != str(op["message_id"])):
                    _stop("operation_conflict")
                live = _fresh_source(db, self.actor, self.thread, self.payload.document_id)
                if live.fingerprint != op["source_fingerprint"]:
                    _stop("text_incomplete")
                return _load_saved(db, self.actor, self.thread, str(op["message_id"]))
        except AssistantFailure as exc:
            _stop(exc.code)


OperationHooks = ExternalRuntime
