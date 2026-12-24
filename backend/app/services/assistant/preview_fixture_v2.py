"""Held factory for an exact synthetic Preview experiment; no default callers.

Only the protected Preview boot code may compose it after exact deployment,
tenant, QA enrollment, budget and provider approval. No credentials or private
identifiers are supplied by this module. v1 and ordinary chat never call it.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
import json
import math
import re
import time
from types import MappingProxyType
from typing import Callable
from uuid import UUID

from ...data.assistant_pg import PreparedRequest
from ...routes.v2.assistant import AssistantFailure, AssistantQuestion
from .context import ContextError, FullSyllabusContext, assemble_context
from .orchestrator import RoutingStop
from .prompt import SYSTEM, SYSTEM_VERSION, CLOUDFLARE_COMPACT_SYSTEM, CLOUDFLARE_COMPACT_SYSTEM_VERSION
from .routing_v2 import SyntheticRoutingPlan


QUESTION = ("Please summarize the syllabus: course objective, grading breakdown, "
            "submission cutoff, and closing deliverable.")
_BRANCH = "integration/smartcampus-course-ai-v2"
_COMBINED_BRANCH = "integration/smartcampus-assistant-multi-v1"
_RELIABILITY_BRANCH = "integration/smartcampus-assistant-reliability"
_GATE = "protected-synthetic-v2"
PROOF_ENV = "SMARTCAMPUS_ASSISTANT_PREVIEW_V2_CLOUDFLARE_PROOF"
_EXPIRE_SECONDS = 3 * 60 * 60
_SHA = re.compile(r"[a-f0-9]{40}\Z", re.ASCII)
_REF = re.compile(r"[a-z0-9]{20}\Z", re.ASCII)
_EPOCH = re.compile(r"[0-9]{10}\Z", re.ASCII)
_REQUIRED_PROMPT_FIELDS = frozenset(("locale", "today_almaty", "syllabus_text", "question"))


@dataclass(frozen=True, slots=True)
class FixturePin:
    original_sha256: str = field(repr=False)
    text_sha256: str = field(repr=False)
    chunk_count: int


# Verified deterministic synthetic pack b01e215d9902284918c1123271171a30c3cd
# 535fd3cc626907cb3d3537826154. Recognized-text hash binds the exact tested
# decoder output; do not add alternate hashes from an unreviewed hosted OCR run.
_FIXTURES = MappingProxyType({
    item.text_sha256: item for item in (
        FixturePin("e838ac7c80d2b3c15a7ee91a053c8b6918ab1ba16018bdb9f140f2fce2668261",
                   "1129a5d1d552291d65ad304658aa2544602ae0e270e6335c8b9cdba98cc35ec2", 222),
        FixturePin("fbf76aff2426fd587e82d9c0a26f801ad983e1fb42f20d600449e1edd0abd2c1",
                   "969d87fa1f04afbf524f55fd35583d9802f93fc372a6a377ae47be7fe82d7de3", 26),
    )
})


@dataclass(frozen=True, slots=True)
class _GatePin:
    owner: str = field(repr=False)
    supabase_ref: str = field(repr=False)
    git_sha: str
    branch: str
    until: int


def _canonical_owner(value):
    if type(value) is not str:
        return None
    try:
        actor = UUID(value)
        return value if actor.int and str(actor) == value else None
    except (ValueError, TypeError):
        return None


def _read_gate(env, now):
    if not isinstance(env, Mapping):
        return None
    branch = env.get("VERCEL_GIT_COMMIT_REF")
    if (type(now) not in (int, float) or not math.isfinite(now)
            or env.get("VERCEL") != "1" or env.get("VERCEL_ENV") != "preview"
            or env.get("VERCEL_TARGET_ENV") != "preview"
            or branch not in (_BRANCH, _COMBINED_BRANCH, _RELIABILITY_BRANCH)
            or env.get("SMARTCAMPUS_RELEASE_MODE") != "workspace"
            or env.get("SMARTCAMPUS_WORKSPACE_SERVICE") != "1"
            or env.get("SMARTCAMPUS_WORKSPACE_AUTH") != "1"
            or env.get("SMARTCAMPUS_PRODUCTION_SUPABASE_REF")
            or env.get("SMARTCAMPUS_PRODUCTION_WORKSPACE")
            # Never compete with an active v1 issuance binding in one deployment.
            or env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_GATE")
            or env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE") != _GATE):
        return None
    owner = _canonical_owner(env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_OWNER"))
    sha = env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_SHA")
    ref = env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF")
    until = env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_V2_UNTIL")
    if (not owner or type(sha) is not str or not _SHA.fullmatch(sha)
            or env.get("VERCEL_GIT_COMMIT_SHA") != sha
            or type(ref) is not str or not _REF.fullmatch(ref)
            or env.get("SMARTCAMPUS_SUPABASE_URL") != f"https://{ref}.supabase.co"
            or type(until) is not str or not _EPOCH.fullmatch(until)):
        return None
    expires_at = int(until)
    if not now < expires_at <= now + _EXPIRE_SECONDS:
        return None
    return _GatePin(owner, ref, sha, branch, expires_at)


def _unique_json_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate")
        result[key] = value
    return result


def _pinned_source(prepared):
    if (type(prepared) is not PreparedRequest or prepared.production_scope is not False
            or prepared.rollout != "allowlist" or prepared.synthetic_approved is not True
            or prepared.declared_syllabus is not True or prepared.consent_epoch is None
            or prepared.include_recent_context is not False or prepared.include_tasks is not False
            or prepared.follow_up_refs is not None or not prepared.recipient_ids):
        return False
    source = prepared.source
    if type(source) is not FullSyllabusContext or source.coverage != "manifest_verified":
        return False
    try:
        raw = source.full_text.encode("utf-8")
        pin = _FIXTURES.get(sha256(raw).hexdigest())
        if pin is None or source.utf8_bytes != len(raw) or len(source.spans) != pin.chunk_count:
            return False
        # The trusted prepared fingerprint binds source original + exact ordered
        # locators/chunks. Rebuild it with the independently reviewed original
        # and extracted manifest. No second repository query or wider grant.
        rebuilt = assemble_context(
            source.document_id,
            ({"chunk_id": s.chunk_id, "chunk_index": s.chunk_index, "locator": s.locator, "excerpt": s.excerpt}
             for s in source.spans),
            source_sha256=pin.original_sha256, expected_text_sha256=pin.text_sha256,
            expected_chunk_count=pin.chunk_count,
        )
        return (rebuilt.fingerprint == source.fingerprint and rebuilt.full_text == source.full_text
                and rebuilt.spans == source.spans)
    except (AttributeError, ContextError, TypeError, UnicodeError, ValueError):
        return False


@dataclass(frozen=True, slots=True)
class PreviewV2FixtureGuard:
    _env: Mapping = field(repr=False)
    _pin: _GatePin = field(repr=False)
    _clock: Callable[[], float] = field(repr=False)
    _prompt_version: str = SYSTEM_VERSION
    _prompt_proof: str | None = field(default=None, repr=False)
    _prompt_expiry: int | None = field(default=None, repr=False)

    @property
    def compact_cloudflare(self) -> bool:
        return self._prompt_version == CLOUDFLARE_COMPACT_SYSTEM_VERSION

    @property
    def system(self) -> str:
        return CLOUDFLARE_COMPACT_SYSTEM if self.compact_cloudflare else SYSTEM

    def ready(self, actor) -> bool:
        # The authenticated workspace actor is provided by the server, never
        # by the payload. On change/expiry, no implicit new authorization.
        now = self._clock()
        return (_canonical_owner(actor) == self._pin.owner
                and _read_gate(self._env, now) == self._pin
                and (not self.compact_cloudflare or self._prompt_proof is not None
                     and type(self._prompt_expiry) is int and now < self._prompt_expiry
                     and self._env.get(PROOF_ENV) == self._prompt_proof))

    def allows_question(self, actor, payload) -> bool:
        return (self.ready(actor) and type(payload) is AssistantQuestion
                and payload.question == QUESTION and payload.include_recent_context is False)

    def allows_prepared(self, actor, payload, prepared) -> bool:
        return (self.allows_question(actor, payload) and _pinned_source(prepared)
                and payload.document_id == prepared.source.document_id)

    def allows_prompt(self, actor, prepared, system, user):
        """Same exact draft check at candidate and compact physical-send boundaries."""
        if (not self.ready(actor) or not _pinned_source(prepared) or system != self.system
                or self.compact_cloudflare and prepared.preview_fixture_guard is not self):
            return False
        try:
            if type(user) is not str or not 0 < len(user) <= prepared.source.utf8_bytes + 4_096:
                return False
            envelope = json.loads(user, object_pairs_hook=_unique_json_pairs)
            return (type(envelope) is dict and envelope.keys() == _REQUIRED_PROMPT_FIELDS
                    and envelope["question"] == QUESTION and envelope["locale"] == "en"
                    and envelope["syllabus_text"] == prepared.source.full_text
                    and type(envelope["today_almaty"]) is str
                    and date.fromisoformat(envelope["today_almaty"]).isoformat() == envelope["today_almaty"])
        except (KeyError, RecursionError, TypeError, ValueError):
            return False

    def wrap_catalog(self, catalog):
        """Check the pinned draft before calling provider policy or key lookup."""
        def routes(*, actor, prepared, system, user, deadline):
            if not self.allows_prompt(actor, prepared, system, user):
                return SyntheticRoutingPlan({})
            picked = catalog(actor=actor, prepared=prepared, system=system, user=user, deadline=deadline)
            # Do not use a legacy route mapping or silent policy fallback.
            return picked if type(picked) is SyntheticRoutingPlan else SyntheticRoutingPlan({})
        return routes

    def wrap_runtime(self, runtime_factory):
        """Recheck exact source/scope at begin and immediately before the mark."""
        def bind(**kwargs):
            return _FixtureRuntime(self, runtime_factory(**kwargs),
                                   kwargs["actor"], kwargs["payload"], kwargs.get("prepared"))
        return bind


class _FixtureRuntime:
    def __init__(self, guard, runtime, actor, payload, prepared):
        self._guard, self._runtime = guard, runtime
        self._actor, self._payload, self._prepared = actor, payload, prepared

    def _egress_guard(self):
        if not self._guard.allows_prepared(self._actor, self._payload, self._prepared):
            raise RoutingStop("assistant_disabled")

    def revalidate(self, provider=None):
        self._egress_guard()
        return self._runtime.revalidate(provider)

    def begin(self, request):
        self._egress_guard()
        return self._runtime.begin(request)

    def mark(self, attempt, request):
        self._egress_guard()
        return self._runtime.mark(attempt, request)

    def __getattr__(self, attr):
        # Follow the base runtime's settlement, abandon, history and revocation
        # behavior. If a gate expires, never abandon an already committed mark.
        return getattr(self._runtime, attr)


class HeldPreviewV2Assistant:
    """Call the existing v2 engine only in the pinned, held Preview scope."""
    def __init__(self, guard, assistant, disable_or_revoke):
        self._guard, self._assistant, self._revoke = guard, assistant, disable_or_revoke

    def status(self, *, actor):
        service = self._assistant if self._guard.ready(actor) else self._revoke
        return service.status(actor=actor)

    def consent(self, *, actor, key, payload):
        if not payload.accepted:
            return self._revoke.consent(actor=actor, key=key, payload=payload)
        if not self._guard.ready(actor) or payload.include_recent_context or payload.include_tasks:
            raise AssistantFailure("assistant_disabled")
        return self._assistant.consent(actor=actor, key=key, payload=payload)

    def ask(self, *, actor, key, thread_id, payload):
        if not self._guard.allows_question(actor, payload):
            raise AssistantFailure("assistant_disabled")
        return self._assistant.ask(actor=actor, key=key, thread_id=thread_id, payload=payload)


def held_preview_v2_fixture_guard(env: Mapping, *, clock=time.time, prompt_version=SYSTEM_VERSION, prompt_proof=None):
    """One fixed prompt, chosen only by the independently reviewed proof composition."""
    if type(prompt_version) is not str or prompt_version not in (SYSTEM_VERSION, CLOUDFLARE_COMPACT_SYSTEM_VERSION):
        return None
    now = clock()
    pin = _read_gate(env, now)
    if pin is None:
        return None
    expiry = None
    if prompt_version == CLOUDFLARE_COMPACT_SYSTEM_VERSION:
        # No standalone flag or incomplete proof can select compact. Reuse
        # the same strict profile reader even at this inner construction seam;
        # the actual binding additionally pins all proof bytes in its clock.
        from .preview_binding_v2 import _profile
        if type(prompt_proof) is not str or env.get(PROOF_ENV) != prompt_proof:
            return None
        selected = _profile(prompt_proof, now, pin.until)
        if selected is None or selected[3] != prompt_version:
            return None
        expiry = selected[0].expires_at
    elif prompt_proof is not None:
        return None
    return PreviewV2FixtureGuard(env, pin, clock, prompt_version, prompt_proof, expiry)
