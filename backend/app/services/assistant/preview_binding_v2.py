"""Optional, exact Cloudflare-only synthetic Preview composition.

No default callsite. An explicit Preview boot flow must refuse v1 issuance
when the v2 flag is present, even if this factory returns None. Missing
review, mismatched/expired configuration or two enabled gates means
revoke-only through the existing independent Preview revoke binding.
"""
from collections.abc import Mapping
from contextvars import ContextVar
from hashlib import sha256
from inspect import Parameter, signature
import json
import re
import time

from ...data.assistant_pg import RecipientNotice, _notice
from ...data.assistant_runtime_pg import ExternalRuntime
from .catalog import ServerRouteCatalog, VerifiedCapacity
from .diagnostics import capture_preview_diagnostics
from .preview_binding import _json_pairs, _preview_bound, preview_revocation_assistant
from .preview_fixture_v2 import QUESTION, HeldPreviewV2Assistant, held_preview_v2_fixture_guard
from .providers import cloudflare
from .providers._http import send_once
from .routing_v2 import CANDIDATES, SyntheticRouteEvidence, SyntheticRoutingPlan
from .service import SynchronousAssistant

PROOF_ENV = "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_CLOUDFLARE_PROOF"
QA_RECIPIENT = "cloudflare.glm47.flash.v2qa"
PRIVACY_SUMMARY = (
    "In this protected Preview test, Cloudflare Workers AI receives the full extracted text "
    "of the selected synthetic QA syllabus and this fixed question: "
    + QUESTION + " No student documents, personal data, chat history, or tasks are sent."
)
_V1_KEY = "SMARTCAMPUS_ASSISTANT_PREVIEW_GATE"
_REVOKE_KEY = "SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE"
_REVOKE_VALUE = "protected-synthetic-revocation-v1"
_PIN = CANDIDATES["cloudflare"]
_MAX_PREVIEW_INPUT = 80_000
_TTL_LIMIT = 3 * 60 * 60
_FIELDS = frozenset((
    "recipient_id", "provider", "model", "operator", "privacy_summary",
    "expected_account_id", "max_input_tokens", "context_tokens", "max_output_tokens",
    "verified_at", "expires_at", "evidence_digest",
    "account_free_verified", "synthetic_data_allowed", "token_bound_verified",
))
_ACCOUNT = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)


_sent_fingerprint = ContextVar("preview_route_receipt", default=None)


def _preview_send(request, *, timeout_seconds):
    reply = send_once(request, timeout_seconds=timeout_seconds)
    if request.provider == "cloudflare" and reply.status_code == 200:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer ") and len(auth) >= 23 and auth.isascii():
            _sent_fingerprint.set(sha256(auth[7:].encode("ascii")).hexdigest())
    return reply


class _DiagnosedFixtureAssistant(HeldPreviewV2Assistant):
    # The synthetic gate accepts neither task context nor follow-up hints.
    def status(self, *, actor):
        if not self._guard.ready(actor):
            return self._revoke.status(actor=actor)
        return self._assistant.status(actor=actor).model_copy(update={"follow_up_references": False})

    def consent(self, *, actor, key, payload):
        result = super().consent(actor=actor, key=key, payload=payload)
        return result.model_copy(update={"follow_up_references": False}) if payload.accepted else result

    def ask(self, *, actor, key, thread_id, payload):
        import os
        token = _sent_fingerprint.set(None)
        try:
            with capture_preview_diagnostics():
                result = super().ask(actor=actor, key=key, thread_id=thread_id, payload=payload)
            # Bind the exact successful synthetic transport to a private deployment
            # receipt. Never expose credentials or alter generation/replay semantics.
            digest = _sent_fingerprint.get()
            if digest and os.getenv("VERCEL_ENV") == "preview":
                try:
                    from ...data.workspace_pg import transaction
                    with transaction(actor, consent=True) as db:
                        db.execute("select smartcampus_private.record_preview_route(%s,%s)",
                                   (os.environ["VERCEL_DEPLOYMENT_ID"], digest))
                except Exception:
                    pass  # Missing evidence prevents signing, never repeat a send.
            return result
        finally:
            _sent_fingerprint.reset(token)


def _profile(raw, now, fixture_deadline):
    """Read one independently reviewed non-secret route, not v1 routes."""
    try:
        if type(raw) is not str or not 0 < len(raw.encode("utf-8")) <= 8_192:
            return None
        row = json.loads(raw, object_pairs_hook=_json_pairs)
    except (ValueError, UnicodeError, RecursionError):
        return None
    if type(row) is not dict or row.keys() != _FIELDS:
        return None
    provider, model, operator = (row[k] for k in ("provider", "model", "operator"))
    account, summary = row["expected_account_id"], row["privacy_summary"]
    if ((provider, model, operator) != (_PIN.provider, _PIN.model, _PIN.operator)
            or type(account) is not str or not _ACCOUNT.fullmatch(account)
            or type(summary) is not str or summary != PRIVACY_SUMMARY
            or row["recipient_id"] != QA_RECIPIENT
            or any(row[k] is not True for k in (
                "account_free_verified", "synthetic_data_allowed", "token_bound_verified"))):
        return None
    verified, expiry, maximum, context, output = (
        row[k] for k in ("verified_at", "expires_at", "max_input_tokens", "context_tokens", "max_output_tokens")
    )
    if (any(type(n) is not int for n in (verified, expiry, maximum, context, output))
            or not verified <= now < expiry <= fixture_deadline or expiry - verified > _TTL_LIMIT
            or not 1 <= maximum <= _MAX_PREVIEW_INPUT
            or not 1 <= output <= cloudflare.MAX_OUTPUT_TOKENS
            or not maximum + output <= context <= cloudflare.MAX_CONTEXT_TOKENS):
        return None
    evidence = SyntheticRouteEvidence(_PIN, row["recipient_id"], row["evidence_digest"],
                                      verified, expiry, True, True, True)
    if not evidence.matches(provider=provider, model=model, operator=operator,
                            recipient=row["recipient_id"], now=now):
        return None
    notice = RecipientNotice(provider, model, operator, summary)
    capacity = VerifiedCapacity(provider, model, operator, maximum, context, output, expiry,
                                _preview_bound, allow_ordinary=False, expected_account_id=account)
    return evidence, notice, capacity


def preview_assistant_v2(env: Mapping[str, str], *, clock=time.time, combined_guard=None):
    """Compose only the held, single-fixture-cohort Cloudflare Preview.

    The fixture guard follows the original/extracted hashes and live owner,
    scope, exact deployment and short deadlines. It does not waive source
    checks for any other mode. Keys/account equality are checked lazily by
    ServerRouteCatalog after the fixture and recipient-policy gates.
    """
    if not isinstance(env, Mapping) or _V1_KEY in env:
        return None
    # An old app cannot mount this held mode. Returning None instructs
    # the v2 branch of the top-level boot to leave only revocation active.
    try:
        seam = signature(SynchronousAssistant.__init__).parameters.get("preview_fixture_guard")
    except (ValueError, TypeError):
        return None
    if seam is None or seam.kind != Parameter.KEYWORD_ONLY:
        return None
    gate = held_preview_v2_fixture_guard(env, clock=clock)
    revoke = preview_revocation_assistant(env)
    if gate is None or revoke is None:
        return None
    raw = env.get(PROOF_ENV)
    try:
        deadline = int(env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL", ""))
    except (TypeError, ValueError):
        return None
    selected = _profile(raw, clock(), deadline)
    if selected is None:
        return None
    evidence, notice, capacity = selected

    def pinned_clock():
        # Changing manifest, toggling revoke or reaching either deadline
        # invalidates the original trusted closure; no hot re-authorization.
        ts = clock()
        if (type(ts) not in (int, float) or not evidence.verified_at <= ts < evidence.expires_at
                or _V1_KEY in env or env.get(PROOF_ENV) != raw or env.get(_REVOKE_KEY) != _REVOKE_VALUE):
            return float("inf")
        return ts

    # The same composed gate wraps status/consent/asks, pre-candidate and the
    # normal runtime's begin, mark and pre-publication revalidation.
    gate = held_preview_v2_fixture_guard(env, clock=pinned_clock)
    if gate is None:
        return None
    recipient = evidence.recipient_id
    catalog = ServerRouteCatalog(
        manifest={recipient: capacity}, get_secret=env.get, clock=pinned_clock,
        require_fixture=True, synthetic_v2_evidence={recipient: evidence},
        synthetic_v2_allow_fallback=False,
    )

    def single_cloudflare(**kwargs):
        plan = catalog(**kwargs)
        if (type(plan) is not SyntheticRoutingPlan or plan.allow_fallback
                or set(plan.routes) - {_PIN.provider}):
            return SyntheticRoutingPlan({})
        return plan

    runtime_factory = ExternalRuntime
    consent_guard = None
    if combined_guard is not None:
        # The isolated multiple-provider QA composition alone installs this
        # exclusion hook. The Cloudflare-only and ordinary flow stay unchanged.
        class _CombinedCloudflareRuntime(ExternalRuntime):
            def _check_current(self, db, *, provider=None, model=None, operator=None, replay=False):
                if not replay:
                    combined_guard(db, self.actor)
                return super()._check_current(db, provider=provider, model=model, operator=operator, replay=replay)

            def _replay_notice(self, db, operation_notice):
                from ...data.assistant_runtime_pg import _stop
                combined_guard(db, self.actor)
                if _notice(db, self.actor, self.approved_notices).version != operation_notice:
                    _stop("assistant_notice_changed")

        runtime_factory = _CombinedCloudflareRuntime

        def consent_guard(db, actor, _notice):
            combined_guard(db, actor)

    extra = {"preview_consent_guard": consent_guard} if consent_guard is not None else {}
    service = SynchronousAssistant(
        {recipient: notice}, gate.wrap_catalog(single_cloudflare, outline_cloudflare=True),
        hooks_factory=gate.wrap_runtime(runtime_factory), enabled=True,
        send=_preview_send, production_scope=False, synthetic_routing_v2=True, preview_fixture_guard=gate,
        **extra,
    )
    return _DiagnosedFixtureAssistant(gate, service, revoke)
