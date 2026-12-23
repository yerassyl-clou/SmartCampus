"""Default-off protected Preview egress for independently reviewed synthetic routes."""
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
from types import MappingProxyType
from uuid import UUID
import asyncio
import json
import math
import re
import time

import httpx
from starlette.exceptions import HTTPException

from ...data.assistant_pg import RecipientNotice
from ...data.assistant_runtime_pg import ExternalAttempt, ExternalRuntime, _SKIP, _stop
from ...data.workspace_pg import transaction
from ...routes.v2.assistant import AssistantFailure
from .contracts import AdmissionError, OptionalPreviewRoutePolicy, PromptEnvelope, ProviderResult, WireReply
from .orchestrator import ProviderRoute, RoutingSkip
from .preview_binding import preview_revocation_assistant
from .preview_fixture_v2 import QUESTION, HeldPreviewV2Assistant, held_preview_v2_fixture_guard
from .providers import axforge, cloudflare, zai
from .providers._http import (
    MAX_RESPONSE, WITHHELD_CREDENTIAL, StagedV2WireRequest, bind_staged_v2_request, strict_json,
)
from .routing_v2 import CANDIDATES, SyntheticRoutingPlan
from .service import SynchronousAssistant
from .validate import response_schema

GATE_ENV = "SMARTCAMPUS_ASSISTANT_OPTIONAL_PREVIEW_GATE"
GATE = "protected-reviewed-optional-v2"
_DEPLOYMENT = re.compile(r"dpl_[A-Za-z0-9]{8,64}\Z", re.ASCII)
_SHA = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)
_SCOPE = re.compile(r"optional-v2-[a-z0-9._-]{1,52}\Z", re.ASCII)
_PERMIT = _SHA
_NOTICE = re.compile(r'[A-Za-z0-9_.-]{1,64}\Z', re.ASCII)
_NO_SELECTION, _REVOKED = object(), object()
_ACTIVE = MappingProxyType({
    "zai": (zai, "zai.glm47.flash.v2qa", "ZAI_API_KEY", zai.MAX_CONTEXT_TOKENS),
    "axforge": (axforge, "axforge.qwen38.27b.v2qa", "AXFORGE_API_KEY", axforge.CONTEXT_CEILING),
})
# Prepared identities only; this module will not read their secrets or send.
PREPARED_RECIPIENTS = MappingProxyType({
    "gemini": "gemini.flash-lite.v2qa",
    "openrouter": "openrouter.glm53.decart.v2qa",
})
_FIELDS = frozenset({
    "provider", "model", "operator", "recipient", "document_id", "notice_version",
    "quota_scope", "evidence_digest", "key_sha256", "verified_at", "expires_at",
    "max_input_tokens", "max_output_tokens", "context_tokens",
})
_SELECT_SIGNATURE = "smartcampus_private.assistant_optional_preview_select(text,text,text)"
_SELECT = "SELECT * FROM smartcampus_private.assistant_optional_preview_select(%s,%s,%s)"
_PREVIEW_REVOCATION = "SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE"


@dataclass(frozen=True, slots=True)
class _Profile:
    provider: str
    model: str
    operator: str
    recipient: str
    document_id: UUID = field(repr=False)
    notice_version: str
    quota_scope: str = field(repr=False)
    evidence_digest: str = field(repr=False)
    key_sha256: str = field(repr=False)
    verified_at: int
    expires_at: int
    max_input_tokens: int
    max_output_tokens: int
    context_tokens: int

    def policy(self):
        return OptionalPreviewRoutePolicy(self.provider, self.model, self.operator, True, True, True,
                           self.max_input_tokens, self.context_tokens, self.max_output_tokens, self.expires_at)


def _profile(row, now, deadline):
    """Validate the exact capability returned by the private DB, never an env manifest."""
    try:
        if type(row) is not dict or row.keys() != _FIELDS:
            return None
        profile = _Profile(**row)
        if type(profile.provider) is not str or profile.provider not in _ACTIVE:
            return None
        _, recipient, _, max_context = _ACTIVE[profile.provider]
        pin = CANDIDATES[profile.provider]
        if ((profile.model, profile.operator, profile.recipient) != (pin.model, pin.operator, recipient)
                or type(profile.document_id) is not UUID or not profile.document_id.int
                or any(type(value) is not str or not pattern.fullmatch(value) for value, pattern in (
                    (profile.notice_version, _NOTICE), (profile.quota_scope, _SCOPE),
                    (profile.evidence_digest, _SHA), (profile.key_sha256, _SHA)))):
            return None
        if (any(type(n) is not int for n in (profile.verified_at, profile.expires_at, profile.max_input_tokens,
                                              profile.max_output_tokens, profile.context_tokens))
                or not profile.verified_at <= now < profile.expires_at <= deadline
                or profile.expires_at - profile.verified_at > 900
                or not 1 <= profile.max_input_tokens <= 80_000
                or not 1 <= profile.max_output_tokens <= 2_000
                or not profile.max_input_tokens + profile.max_output_tokens <= profile.context_tokens <= max_context):
            return None
        return profile
    except (AttributeError, KeyError, TypeError, UnicodeError, ValueError, RecursionError):
        return None


def _seal(request):
    if type(request) is not StagedV2WireRequest or request.provider not in _ACTIVE:
        raise AdmissionError("route_unverified")
    return bind_staged_v2_request(provider=request.provider, model=request.model, url=request.url,
                                  headers=request.headers, payload=request.payload,
                                  policy=request.policy, prompt=request.prompt)


def _fingerprint(request):
    sealed = _seal(request)
    if sealed.headers.get("Authorization") != f"Bearer {WITHHELD_CREDENTIAL}":
        raise AdmissionError("route_unverified")
    canon = json.dumps(sealed.payload, ensure_ascii=False, sort_keys=True, allow_nan=False,
                       separators=(",", ":")).encode("utf-8")
    return sha256(canon).hexdigest()


async def _post_exact(request, seconds, transport):
    """Never follows redirects, retries, or sends any extra context."""
    status = None
    try:
        direct = transport if transport is not None else httpx.AsyncHTTPTransport(retries=0, trust_env=False)
        async with httpx.AsyncClient(transport=direct, timeout=seconds, follow_redirects=False,
                                     trust_env=False) as session:
            async with session.stream("POST", request.url,
                                      headers={**request.headers, "Accept-Encoding": "identity"},
                                      json=request.payload) as response:
                status = response.status_code
                if status >= 500 or 300 <= status < 400 or status in (408, 425):
                    return WireReply(status, delivery_uncertain=True)
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    return WireReply(status, delivery_uncertain=True)
                data = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=8192):
                    if len(data) + len(chunk) > MAX_RESPONSE:
                        return WireReply(status, delivery_uncertain=True)
                    data.extend(chunk)
                body = strict_json(data)
                if type(body) is not dict:
                    return WireReply(status, delivery_uncertain=True)
                return WireReply(status, body)
    except (TimeoutError, httpx.HTTPError, ValueError, TypeError, UnicodeError, RecursionError):
        return WireReply(status, delivery_uncertain=True)


class _CommittedLane:
    def __init__(self, *, profile, ready, env):
        self.profile, self.ready, self._env = profile, ready, env
        self._marked = ContextVar("optional_preview_marked_once", default=None)

    def clear(self):
        self._marked.set(None)

    def committed(self, request, fingerprint):
        # Caller: optional SQL mark returned exactly ok and transaction exited.
        self._marked.set((request, fingerprint))

    def send(self, request, *, timeout_seconds, transport=None):
        old = self._marked.get()
        # Drop authority even if proof/key/deadline can no longer be verified.
        self._marked.set(None)
        uncertain = WireReply(error_class="uncertain", delivery_uncertain=True)
        if old is None or old[0] is not request:
            return uncertain
        try:
            if (not self.ready() or request.provider != self.profile.provider
                    or request.policy != self.profile.policy() or _fingerprint(request) != old[1]
                    or type(timeout_seconds) not in (int, float) or not math.isfinite(timeout_seconds)
                    or not 0 < timeout_seconds <= 24):
                return uncertain
            name = _ACTIVE[self.profile.provider][2]
            key = self._env.get(name)
            if (type(key) is not str or not 1 <= len(key) <= 4096 or key == WITHHELD_CREDENTIAL
                    or not key.isascii() or any(not 33 <= ord(c) <= 126 for c in key)
                    or not compare_digest(sha256(key.encode("ascii")).hexdigest(), self.profile.key_sha256)):
                return uncertain
            sealed = bind_staged_v2_request(provider=request.provider, model=request.model, url=request.url,
                                            headers={**request.headers, "Authorization": "Bearer " + key},
                                            payload=request.payload, policy=request.policy, prompt=request.prompt)
            if not self.ready():
                return uncertain
            async def one():
                return await asyncio.wait_for(_post_exact(sealed, timeout_seconds, transport), timeout_seconds)
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run(one())
            return uncertain  # Must run from the synchronous request worker.
        except (TimeoutError, AttributeError, KeyError, TypeError, UnicodeError, ValueError, RecursionError):
            return uncertain


def _routes(profile, ready, **kwargs):
    p = kwargs["prepared"]
    if (not ready() or p.production_scope is not False or p.synthetic_approved is not True
            or p.recipient_ids != (profile.recipient,) or p.notice_version != profile.notice_version
            or p.source.document_id != profile.document_id):
        return SyntheticRoutingPlan({})
    adapter = _ACTIVE[profile.provider][0]
    policy = profile.policy()
    schema = response_schema()
    input_bound = cloudflare.utf8_token_bound(kwargs["system"], kwargs["user"])
    if profile.provider == "axforge":
        # This request carries a generation schema outside the two messages.
        # Also reserve for its entire serialized grammar and extra framing if
        # the exact account's tokenizer/pricing counts it in input.
        schema_wire = json.dumps(schema, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        input_bound += cloudflare.utf8_token_bound("smartcampus_answer", schema_wire)
    prompt = PromptEnvelope(kwargs["system"], kwargs["user"], input_bound, profile.max_output_tokens)
    if prompt.input_tokens > policy.max_input_tokens or prompt.input_tokens + prompt.max_output_tokens > policy.context_tokens:
        return SyntheticRoutingPlan({}, has_oversize_only=True)

    def build():
        return adapter.build_request(prompt, policy, secret=WITHHELD_CREDENTIAL, now=int(time.time()), schema=schema)

    def parse(reply, route_policy):
        if not _response_consistent_with_free_route(reply, profile):
            # Contradictory cost or identity is an account-safety incident,
            # not a normal blocked content result that permits another hold.
            return ProviderResult(profile.provider, profile.model, error_class="uncertain",
                                  delivery_uncertain=True)
        result = adapter.parse_response(reply, route_policy)
        return _check_usage(result, prompt)

    return SyntheticRoutingPlan({profile.provider: ProviderRoute(policy, prompt, build, parse)}, allow_fallback=False)


def _response_consistent_with_free_route(reply, profile):
    # A missing cost field is not proof of zero pricing. Before dispatch the
    # current DB review must independently ensure no paid fallback. Reject any
    # received body that contradicts that review or the exact model identity.
    if not isinstance(reply, WireReply) or type(reply.body) is not dict:
        return True  # Adapter classifies unknown/suppressed bodies.
    body = reply.body
    if reply.status_code == 200 and "error" not in body and body.get("model") != profile.model:
        return False
    if axforge._unexpected_cost(body):
        return False
    usage = body.get("usage")
    details = usage.get("completion_tokens_details") if type(usage) is dict else None
    if type(details) is dict and details.get("reasoning_tokens") not in (None, 0):
        return False   # Optional requests explicitly disable thinking.
    choices = body.get("choices")
    if type(choices) is list:
        for choice in choices:
            message = choice.get("message") if type(choice) is dict else None
            if type(message) is dict and message.get("reasoning_content") not in (None, ""):
                return False
    return True



def _check_usage(result, prompt):
    valid = (result.usage_known is True
             and all(type(n) is int for n in (result.input_tokens, result.output_tokens))
             and 1 <= result.input_tokens <= prompt.input_tokens
             and 1 <= result.output_tokens <= prompt.max_output_tokens)
    if not valid:
        # Do not attempt a success transaction that could roll back a protective
        # settlement; independently settle the exact marked attempt as uncertain.
        return ProviderResult(result.provider, result.model, error_class="uncertain", delivery_uncertain=True)
    return result


class _OptionalRuntime(ExternalRuntime):
    _settle_sql = (
        "SELECT smartcampus_private.assistant_optional_preview_settle(%s,%s,%s,%s,%s,%s,%s) AS outcome"
    )
    _abandon_sql = "SELECT smartcampus_private.assistant_optional_preview_abandon(%s,%s) AS outcome"

    def __init__(self, *, profile, lane, binding, selected_guard, **kwargs):
        super().__init__(**kwargs)
        self._profile, self._lane, self._binding = profile, lane, binding
        self._selected_guard = selected_guard
        self._reserved_fingerprint = None

    def _accept_provider(self, provider):
        return provider == self._profile.provider

    def _validate_wire_binding(self, request):
        if request.policy != self._profile.policy() or request.model != self._profile.model:
            raise AdmissionError("route_unverified")
        _fingerprint(request)

    def _check_current(self, db, *, provider=None, model=None, operator=None, replay=False):
        if (self.prepared is None or self.prepared.production_scope is not False
                or self.prepared.synthetic_approved is not True
                or self.prepared.recipient_ids != (self._profile.recipient,)
                or self.prepared.notice_version != self._profile.notice_version
                or self.prepared.source.document_id != self._profile.document_id or not self._lane.ready()):
            _stop("assistant_disabled")
        if (provider is not None and not self._accept_provider(provider)
                or model is not None and model != self._profile.model
                or operator is not None and operator != self._profile.operator):
            raise RoutingSkip("route_unverified")
        # Dedicated SQL gate below verifies exact recipient and current route
        # advice under the lock; never use the old provider/backoff path.
        return super()._check_current(db, replay=replay)

    def _args(self):
        p = self._profile
        return (self.operation, p.provider, p.model, p.operator, p.recipient,
                self.prepared.notice_version, self.prepared.source.fingerprint)

    def begin(self, request):
        self._lane.clear()
        day = self._check_wire(request)
        wire_fingerprint = _fingerprint(request)
        try:
            with transaction(self.actor, consent=True) as db:
                self._configure_timeout(db)
                self._lock(db)
                self._wire_day(db, day)
                self._check_current(db, provider=request.provider, model=request.model,
                                    operator=request.policy.operator)
                row = db.execute("""
                    SELECT smartcampus_private.assistant_optional_preview_reserve(
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) AS outcome
                    """, (*self._args(), request.prompt.input_tokens, request.prompt.max_output_tokens,
                          *self._binding)).fetchone()
                code = row["outcome"] if row else None
                if code in _SKIP:
                    raise RoutingSkip(code)
                if code != "ok":
                    _stop(code)
            self._reserved_fingerprint = wire_fingerprint
            return ExternalAttempt(self.operation, request.provider, request.model, request)
        except AssistantFailure as exc:
            _stop(exc.code)

    def mark(self, attempt, request):
        self._check_attempt(attempt, request)
        day = self._check_wire(request)
        wire_fingerprint = _fingerprint(request)
        if self._reserved_fingerprint != wire_fingerprint:
            _stop("operation_conflict")
        self._reserved_fingerprint = None
        try:
            with transaction(self.actor, consent=True) as db:
                self._configure_timeout(db)
                self._lock(db)
                self._wire_day(db, day)
                self._check_current(db, provider=request.provider, model=request.model,
                                    operator=request.policy.operator)
                row = db.execute("""
                    SELECT smartcampus_private.assistant_optional_preview_mark(
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) AS outcome
                    """, (*self._args(), *self._binding)).fetchone()
                if not row or row["outcome"] != "ok":
                    _stop("operation_pending")  # Never arm an existing or uncertain mark.
            self._lane.committed(request, wire_fingerprint)
        except (AssistantFailure, RoutingSkip) as exc:
            _stop(exc.code if isinstance(exc, AssistantFailure) else "operation_conflict")

    def _replay_notice(self, db, operation_notice):
        # An old Cloudflare/other-provider idempotency key is not evidence of
        # completing the currently selected provider's route.
        if operation_notice != self._profile.notice_version:
            _stop("assistant_notice_changed")
        self._selected_guard(db, self.actor, operation_notice)

    def settle_failed(self, attempt, result, *, definite_rejection=False, latency_ms=None):
        # This lane keeps the gross reservation even on an apparent rejection.
        return super().settle_failed(attempt, result, definite_rejection=False, latency_ms=latency_ms)

    def cooldown(self, provider, seconds):
        return None

    def disable(self, provider):
        return None


class _OptionalAssistant(HeldPreviewV2Assistant):
    def __init__(self, guard, assistant, revoke, profile):
        super().__init__(guard, assistant, revoke)
        self._profile = profile

    def status(self, *, actor):
        reply = super().status(actor=actor)
        if reply.notice_version != self._profile.notice_version:
            return self._revoke.status(actor=actor)
        return reply.model_copy(update={"follow_up_references": False})

    def consent(self, *, actor, key, payload):
        if payload.accepted and payload.notice_version != self._profile.notice_version:
            raise AssistantFailure("assistant_notice_changed")
        reply = super().consent(actor=actor, key=key, payload=payload)
        return reply.model_copy(update={"follow_up_references": False}) if payload.accepted else reply

    def ask(self, *, actor, key, thread_id, payload):
        if payload.document_id != self._profile.document_id:
            raise AssistantFailure("assistant_disabled")
        return super().ask(actor=actor, key=key, thread_id=thread_id, payload=payload)


def _permit_env(provider):
    return "SMARTCAMPUS_ASSISTANT_OPTIONAL_PREVIEW_" + provider.upper() + "_PERMIT"


class _CombinedPreviewAssistant:
    """One trusted service per request. Never falls through after selection."""
    def __init__(self, *, choose, cloudflare, revoke):
        self._choose, self._cloudflare, self._revoke = choose, cloudflare, revoke

    def _service(self, actor):
        slot = self._choose(actor)
        if slot is _NO_SELECTION:
            return self._cloudflare
        return slot if type(slot) is _OptionalAssistant else self._revoke

    def status(self, *, actor):
        return self._service(actor).status(actor=actor)

    def consent(self, *, actor, key, payload):
        target = self._service(actor) if payload.accepted else self._revoke
        return target.consent(actor=actor, key=key, payload=payload)

    def ask(self, *, actor, key, thread_id, payload):
        return self._service(actor).ask(actor=actor, key=key, thread_id=thread_id, payload=payload)


def optional_preview_assistant(env: Mapping[str, str], *, clock=time.time):
    """Composition for one protected deployment; slots are immutable, evidence is not.

    There is no provider name, preference, URL, account, permit or evidence
    digest in HTTP input. An allowlisted actor has at most one independently
    reviewed DB pointer. An absent pointer is not a failed optional attempt.
    """
    if (not isinstance(env, Mapping) or env.get(GATE_ENV) != GATE
            or "SMARTCAMPUS_ASSISTANT_PREVIEW_GATE" in env):
        return None
    try:
        deadline = int(env["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL"])
        deployment = env["VERCEL_DEPLOYMENT_ID"]
        if not _DEPLOYMENT.fullmatch(deployment):
            return None
        sha = env["VERCEL_GIT_COMMIT_SHA"]
        tenant = env["SMARTCAMPUS_PREVIEW_SUPABASE_REF"]
        permits = MappingProxyType({
            provider: permit for provider in _ACTIVE
            if type(permit := env.get(_permit_env(provider))) is str and _PERMIT.fullmatch(permit)
        })
        if not permits or len(set(permits.values())) != len(permits):
            return None
    except (KeyError, TypeError, ValueError):
        return None

    guard = held_preview_v2_fixture_guard(env, clock=clock)
    revoke = preview_revocation_assistant(env)
    if guard is None or revoke is None:
        return None

    def host_ready(actor):
        return (guard.ready(str(actor)) and env.get(GATE_ENV) == GATE
                and env.get("VERCEL_DEPLOYMENT_ID") == deployment and env.get("VERCEL_GIT_COMMIT_SHA") == sha
                and env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF") == tenant
                and env.get(_PREVIEW_REVOCATION) == "protected-synthetic-revocation-v1")

    def lookup(db, actor):
        # No read of an optional secret, even for status. A deployment missing
        # the additive DB feature stays on its unchanged Cloudflare lane.
        if not host_ready(actor):
            return _REVOKED
        supported = db.execute("SELECT to_regprocedure(%s) IS NOT NULL AS installed",
                               (_SELECT_SIGNATURE,)).fetchone()
        if not supported or supported.get("installed") is not True:
            return _NO_SELECTION if supported and supported.get("installed") is False else _REVOKED
        rows = db.execute(_SELECT, (deployment, sha, tenant)).fetchall()
        if not rows:
            return _NO_SELECTION
        if len(rows) != 1 or type(rows[0]) is not dict or rows[0].get("route_state") != "active":
            return _REVOKED
        payload = {key: value for key, value in rows[0].items() if key != "route_state"}
        profile = _profile(payload, clock(), deadline)
        if profile is None or profile.provider not in permits or env.get(_permit_env(profile.provider)) != permits[profile.provider]:
            return _REVOKED
        return profile

    def require_cloudflare(db, actor):
        # In the combined installation, check again under the same DB lock
        # as the Cloudflare commit marker and consent write. On selection
        # change do not switch the request; the next status may show a notice.
        if guard.ready(str(actor)) and lookup(db, actor) is not _NO_SELECTION:
            raise AssistantFailure("assistant_notice_changed")

    from .preview_binding_v2 import preview_assistant_v2
    base = preview_assistant_v2(env, clock=clock, combined_guard=require_cloudflare) or revoke

    def choose(actor):
        if not guard.ready(str(actor)):
            return _NO_SELECTION  # Cloudflare's own guard remains authoritative.
        try:
            with transaction(actor, consent=False) as db:
                selected = lookup(db, actor)
        except HTTPException:
            return _REVOKED
        if type(selected) is not _Profile:
            return selected

        permit = permits[selected.provider]

        def ready():
            return (host_ready(actor) and selected.verified_at <= clock() < selected.expires_at
                    and env.get(_permit_env(selected.provider)) == permit)

        # Re-read and lock the exact current capability before accepting
        # consent. The same durable protection is independently applied by
        # SQL reserve and mark to guard actor, fixture, recipient and expiry.
        def require_selected(db, current_actor, notice):
            if str(current_actor) != str(actor) or notice != selected.notice_version or lookup(db, actor) != selected:
                raise AssistantFailure("assistant_notice_changed")

        guarded = held_preview_v2_fixture_guard(env, clock=lambda: clock() if ready() else float("inf"))
        if guarded is None:
            return _REVOKED
        lane = _CommittedLane(profile=selected, ready=ready, env=env)
        binding = (deployment, sha, tenant, selected.quota_scope, selected.evidence_digest, permit)
        disclosure = (f"In this protected Preview test, {selected.operator} receives the full extracted text "
                      f"of the selected synthetic QA syllabus and this fixed question: {QUESTION} "
                      "No student documents, personal data, chat history, or tasks are sent.")
        assistant = SynchronousAssistant(
            {selected.recipient: RecipientNotice(selected.provider, selected.model, selected.operator, disclosure)},
            guarded.wrap_catalog(lambda **kw: _routes(selected, ready, **kw)),
            hooks_factory=guarded.wrap_runtime(lambda **kw:
                                               _OptionalRuntime(profile=selected, lane=lane, binding=binding,
                                                                selected_guard=require_selected, **kw)),
            enabled=True, send=lane.send, production_scope=False, synthetic_routing_v2=True,
            preview_fixture_guard=guarded, optional_preview=True, preview_consent_guard=require_selected,
        )
        return _OptionalAssistant(guarded, assistant, revoke, selected)

    return _CombinedPreviewAssistant(choose=choose, cloudflare=base, revoke=revoke)
