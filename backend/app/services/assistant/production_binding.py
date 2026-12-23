"""Unmounted, fail-closed hosted composition for an approved production release.

A separate trusted deploy controller may supply an immutable, reviewed
ProductionAuthorization after the exact deployment SHA is known. Never
hard-code that SHA into its own tracked source or synthesize this authorization
from request/env fields. Importing this module neither enables nor sends AI.
"""
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from hashlib import sha256
import json
import math
import re
import time
from uuid import UUID

from ...data.assistant_audience_pg import production_catalog_allowed
from ...data.assistant_pg import PostgresAssistant, RecipientNotice
from ...data.assistant_runtime_pg import ExternalRuntime
from ...data.assistant_release_pg import ReleaseSequencePin
from ...routes.v2.assistant import AssistantFailure, DisabledAssistant
from .catalog import ServerRouteCatalog, VerifiedCapacity
from .contracts import ROUTES, WireReply, WireRequest
from .prompt import source_reference_payload, system_for_outline
from .outline_hints import OUTLINE_FIELD, cloudflare_only_recipient, outline_field_matches, outline_lines
from .providers import openrouter, cloudflare
from .providers._http import WITHHELD_CREDENTIAL, _validate_binding, send_once
from .orchestrator import RoutingStop
from .service import SynchronousAssistant

_CANONICAL_SITE = "https://smartcampus.live"
_ALLOWED_BRANCHES = frozenset(("main", "chore/cloud-deployment"))
_SHA = re.compile(r"[0-9a-f]{40}\Z", re.ASCII)
_DIGEST = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
_SUPABASE_REF = re.compile(r"[a-z0-9]{20}\Z", re.ASCII)
_BACKEND = re.compile(r"smartcampus-backend-[a-z0-9]{9}-yerassyl-clous-projects\.vercel\.app\Z", re.ASCII)
_IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._/-]{0,95}\Z", re.ASCII)
_ACCOUNT = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)
_MAX_TTL = 86_400
_ORDINARY_PROVIDERS = ("openrouter", "cloudflare")
_ZERO_CHARGES = {"input": 0, "output": 0, "request": 0, "other": 0}
_PROVIDER_KEYS = {"openrouter": "OPENROUTER_API_KEY", "cloudflare": "CLOUDFLARE_API_TOKEN"}
_COMMON_PROOF = frozenset((
    "recipient_id", "provider", "model", "operator", "privacy_summary", "evidence_id",
    "checked_at", "expires_at", "max_input_tokens", "max_context_tokens", "max_output_tokens",
    "ordinary_student_data_allowed", "free_account_verified", "provider_policy_verified",
    "no_paid_fallback", "zero_charge", "profile_totals_verified", "token_bound_id", "credential_fingerprint",
))


@dataclass(frozen=True)
class _ProductionHostPin:
    """Exact out-of-tree production hosting approval; contains no credentials."""
    deployment_sha: str
    branch: str
    backend_hostname: str
    origin: str
    production_ref: str
    isolated_preview_ref: str
    metrics_workspace_id: str
    metrics_release_id: str


@dataclass(frozen=True)
class ProductionAuthorization(_ProductionHostPin):
    """Ordinary inference approval requires separately reviewed evidence bytes."""
    attestation_sha256: str


@dataclass(frozen=True)
class ProductionRevocationAuthorization(_ProductionHostPin):
    """Separate host-only approval; cannot authorize acceptance or inference."""


@dataclass(frozen=True)
class TokenBound:
    """Reviewed upper-bound implementation for exact framing/model/operator."""
    provider: str
    model: str
    operator: str
    estimate: Callable[[str, str], int] = field(repr=False)


@dataclass(frozen=True)
class _RouteAuthorization:
    credential_fingerprint: str = field(repr=False)
    cap: VerifiedCapacity
    notice: RecipientNotice


def _visible_text(value, maximum):
    return (
        type(value) is str and 0 < len(value) <= maximum and bool(value.strip())
        and all(ord(ch) >= 32 and ord(ch) != 127 for ch in value)
    )


def _matches(regex, value):
    return type(value) is str and regex.fullmatch(value) is not None


def _pairs(items):
    result = {}
    for k, v in items:
        if not k or k in result:
            raise ValueError("invalid attestation")
        result[k] = v
    return result


def _ready_host(env, grant):
    if (not _matches(_SHA, grant.deployment_sha) or type(grant.branch) is not str or grant.branch not in _ALLOWED_BRANCHES
            or not _matches(_BACKEND, grant.backend_hostname) or grant.origin != _CANONICAL_SITE
            or not _matches(_SUPABASE_REF, grant.production_ref) or not _matches(_SUPABASE_REF, grant.isolated_preview_ref)
            or grant.production_ref == grant.isolated_preview_ref
            or not _visible_text(grant.metrics_release_id, 120)
            or grant.metrics_release_id.strip() != grant.metrics_release_id):
        return False
    try:
        if str(UUID(grant.metrics_workspace_id)) != grant.metrics_workspace_id or not UUID(grant.metrics_workspace_id).int:
            return False
    except (ValueError, TypeError, AttributeError):
        return False
    # The real session verifier and workspace transaction independently enforce
    # the fixed Auth origin, production database tenant login and TLS. Do not
    # read the tenant DSN, app key or any provider key at startup here.
    expected = {
        "VERCEL": "1", "VERCEL_ENV": "production", "VERCEL_URL": grant.backend_hostname,
        "VERCEL_GIT_COMMIT_REF": grant.branch, "VERCEL_GIT_COMMIT_SHA": grant.deployment_sha,
        "SMARTCAMPUS_PRODUCTION_REF": grant.branch, "SMARTCAMPUS_PRODUCTION_WORKSPACE": "1",
        "SMARTCAMPUS_WORKSPACE_SERVICE": "1", "SMARTCAMPUS_WORKSPACE_AUTH": "1",
        "SMARTCAMPUS_RELEASE_MODE": "workspace", "SMARTCAMPUS_CAPTURE_FROM_INSTALL": "1",
        "SMARTCAMPUS_PRODUCTION_SUPABASE_REF": grant.production_ref,
        "SMARTCAMPUS_PREVIEW_SUPABASE_REF": grant.isolated_preview_ref,
        "SMARTCAMPUS_SUPABASE_URL": f"https://{grant.production_ref}.supabase.co",
        "SMARTCAMPUS_METRICS_WORKSPACE_ID": grant.metrics_workspace_id,
        "SMARTCAMPUS_METRICS_RELEASE_ID": grant.metrics_release_id,
        "SMARTCAMPUS_ASSISTANT_PRODUCTION_ORIGIN": _CANONICAL_SITE,
    }
    return all(env.get(k) == value for k, value in expected.items())


def _ready_ordinary(env, authorization):
    return (
        type(authorization) is ProductionAuthorization
        and _matches(_DIGEST, authorization.attestation_sha256)
        and env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_GATE") == "reviewed-ordinary-v1"
        and _ready_host(env, authorization)
    )


def _ready_revocation(env, authorization):
    return (
        type(authorization) is ProductionRevocationAuthorization
        and env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_REVOCATION_GATE") == "host-pinned-revocation-v1"
        and _ready_host(env, authorization)
    )


class ProductionRevocationAssistant:
    """Permit only actor-scoped status and durable consent revocation.

    The separate approval and live host are checked again before every DB
    operation. Stale notices remain usable for revocation; the existing idempotency receipt
    prevents a replay from overriding a later choice. No provider client,
    attestation, credential getter, or positive consent path is called.
    """
    def __init__(self, env, authorization):
        self._env = env
        self._authorization = authorization

    def status(self, *, actor):
        if not _ready_revocation(self._env, self._authorization):
            return DisabledAssistant().status(actor=actor)
        return PostgresAssistant().status(actor=actor)

    def consent(self, *, actor, key, payload):
        if payload.accepted is not False:
            raise AssistantFailure("assistant_disabled")
        if not _ready_revocation(self._env, self._authorization):
            raise AssistantFailure("assistant_unavailable")
        return PostgresAssistant().consent(actor=actor, key=key, payload=payload)

    def ask(self, *, actor, key, thread_id, payload):
        raise AssistantFailure("assistant_disabled")


def production_revoke_only_assistant(env: Mapping[str, str], *,
                                      authorization: ProductionRevocationAuthorization | None = None):
    """An explicit trusted cold-start option, never an implicit startup fallback."""
    if not _ready_revocation(env, authorization):
        return None
    return ProductionRevocationAssistant(env, authorization)


def _exact_proof(raw, grant, bounds, now):
    if type(raw) is not str or not 0 < len(raw) <= 12_000:
        return None
    try:
        encoded = raw.encode("utf-8")
        if len(encoded) > 12_000 or sha256(encoded).hexdigest() != grant.attestation_sha256:
            return None
        rows = json.loads(raw, object_pairs_hook=_pairs, parse_constant=lambda _: None)
        # A single canonical encoding avoids whitespace/number ambiguities
        # and requires the independently authorized bytes exactly.
        canonical = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if raw != canonical:
            return None
    except (ValueError, UnicodeError, RecursionError):
        return None
    if not isinstance(rows, dict) or set(rows) != {"schema", "routes"} or rows["schema"] != "ordinary-v1":
        return None
    entries = rows["routes"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= len(_ORDINARY_PROVIDERS):
        return None
    if any(not isinstance(row, dict) or type(row.get("provider")) is not str for row in entries):
        return None
    order = tuple(row["provider"] for row in entries)
    if order != tuple(provider for provider in _ORDINARY_PROVIDERS if provider in order):
        return None  # No foreign, duplicate, reordered or inferred recipient.
    routes, provider_rows, account = {}, {}, None
    for provider, row in zip(order, entries, strict=True):
        expected_fields = _COMMON_PROOF | ({"account_id"} if provider == "cloudflare" else frozenset())
        if not isinstance(row, dict) or set(row) != expected_fields or row["provider"] != provider:
            return None
        recipient, model, operator, summary = (row[k] for k in ("recipient_id", "model", "operator", "privacy_summary"))
        if (not _matches(_IDENTIFIER, recipient) or recipient in routes
                or type(model) is not str or model not in ROUTES[provider]
                or not _visible_text(operator, 120) or not _visible_text(summary, 1500)
                or not _matches(_IDENTIFIER, row["evidence_id"])
                or not _matches(_IDENTIFIER, row["token_bound_id"])
                or not _matches(_DIGEST, row["credential_fingerprint"])
                or any(row[k] is not True for k in (
                    "ordinary_student_data_allowed", "free_account_verified", "provider_policy_verified", "no_paid_fallback"))):
            return None
        if provider == "openrouter":
            if operator != openrouter._ALLOWED[model][0]:
                return None
        else:
            account = row["account_id"]
            if not _matches(_ACCOUNT, account) or operator != "cloudflare" or model != cloudflare.MODEL:
                return None

        cost = row["zero_charge"]
        if (type(cost) is not dict or set(cost) != set(_ZERO_CHARGES)
                or any(type(v) is not int or v != 0 for v in cost.values())
                or type(row["profile_totals_verified"]) is not list
                or any(type(n) is not int for n in row["profile_totals_verified"])
                or row["profile_totals_verified"] != [12_000, 23_000]):
            return None
        checked, until, cap, context, output = (row[k] for k in (
            "checked_at", "expires_at", "max_input_tokens", "max_context_tokens", "max_output_tokens"))
        context_limit = cloudflare.MAX_CONTEXT_TOKENS if provider == "cloudflare" else 1_048_576
        if (any(type(n) is not int for n in (checked, until, cap, context, output))
                or not checked <= now < until <= checked + _MAX_TTL
                or not 23_000 <= cap or not cap + output <= context <= context_limit or output != 2_000):
            return None
        bound = bounds.get(row["token_bound_id"])
        if (not isinstance(bound, TokenBound) or not callable(bound.estimate)
                or (bound.provider, bound.model, bound.operator) != (provider, model, operator)):
            return None

        approved = _RouteAuthorization(
            row["credential_fingerprint"],
            VerifiedCapacity(provider, model, operator, cap, context, output, until,
                             bound.estimate, allow_ordinary=True,
                             expected_account_id=account if provider == "cloudflare" else None),
            RecipientNotice(provider, model, operator, summary),
        )
        routes[recipient] = approved
        provider_rows[provider] = approved
    return routes, provider_rows, account


class _ProductionService(SynchronousAssistant):
    def __init__(self, *args, live_host, live_proofs, **kwargs):
        super().__init__(*args, **kwargs)
        self._live_host, self._live_proofs = live_host, live_proofs

    def status(self, *, actor):
        if not self._live_host():
            return DisabledAssistant().status(actor=actor)
        if not self._live_proofs():
            return PostgresAssistant().status(actor=actor)
        return super().status(actor=actor)

    def consent(self, *, actor, key, payload):
        if not self._live_host():
            return DisabledAssistant().consent(actor=actor, key=key, payload=payload)
        if not self._live_proofs():
            # The verified existing tenant may still record revocation. Never
            # renew acceptance or disclose stale provider approvals.
            return PostgresAssistant().consent(actor=actor, key=key, payload=payload)
        return super().consent(actor=actor, key=key, payload=payload)

    def ask(self, *, actor, key, thread_id, payload):
        if not self._live_proofs():
            raise AssistantFailure("assistant_disabled")
        return super().ask(actor=actor, key=key, thread_id=thread_id, payload=payload)


def production_assistant(env: Mapping[str, str], *,
                         authorization: ProductionAuthorization | None = None,
                         token_bounds: Mapping[str, TokenBound] | None = None,
                         approved_attestation: str | None = None,
                         approval_alive: Callable[[], bool] | None = None,
                         release_pin: ReleaseSequencePin | None = None,
                         clock=time.time, monotone=time.monotonic):
    """Return None unless hosted approvals prove every condition. Never mount itself."""
    if (not _ready_ordinary(env, authorization) or not isinstance(token_bounds, Mapping)
            or type(release_pin) is not ReleaseSequencePin or not callable(approval_alive)
            or env.get("VERCEL_DEPLOYMENT_ID") != release_pin.deployment_id):
        return None
    now = clock()
    if type(now) not in (float, int) or not 0 < now < 10**12:
        return None
    def proof_bytes():
        if approved_attestation is not None:
            return approved_attestation
        return env.get("SMARTCAMPUS_ASSISTANT_PRODUCTION_ATTESTATION", "")

    checked = _exact_proof(proof_bytes(), authorization, token_bounds, now)
    if checked is None:
        return None
    routes, providers, account = checked
    deadline = min(release_pin.expires_at, *(value.cap.expires_at for value in providers.values()))
    if not now < deadline:
        return None
    release_pin = replace(release_pin, expires_at=deadline)

    def verified_host():
        return (_ready_ordinary(env, authorization)
                and env.get("VERCEL_DEPLOYMENT_ID") == release_pin.deployment_id)

    def checked_host():
        current = clock()
        raw = proof_bytes()
        try:
            evidence_intact = (
                type(raw) is str and 0 < len(raw) <= 12_000
                and sha256(raw.encode("utf-8")).hexdigest() == authorization.attestation_sha256
            )
        except UnicodeError:
            evidence_intact = False
        return (
            verified_host() and evidence_intact
            and type(current) in (int, float) and now <= current
            and current < release_pin.expires_at
            and (approval_alive is None or approval_alive() is True)
        )

    def placeholder_or_account(name):
        # never call env.get for bearer credentials here. Cloudflare account ID
        # is the immutable noncredential identifier from the reviewed evidence.
        if name == "CLOUDFLARE_ACCOUNT_ID":
            return account
        return WITHHELD_CREDENTIAL if name in _PROVIDER_KEYS.values() else None

    catalog = ServerRouteCatalog(manifest={k: v.cap for k, v in routes.items()},
                                 get_secret=placeholder_or_account, clock=clock, monotone=monotone)

    approved_notices = {recipient: value.notice for recipient, value in routes.items()}

    def verified_catalog(**request):
        prepared = request["prepared"]
        source = getattr(prepared, "source", None)
        if not checked_host() or getattr(source, "coverage", None) != "manifest_verified":
            return {}
        try:
            envelope = json.loads(request["user"], object_pairs_hook=_pairs)
            references = getattr(prepared, "follow_up_refs", None)
            if references is not None and getattr(prepared, "include_recent_context", False) is not True:
                return {}
            lines = source_reference_payload(references.lines if references is not None else (), source.full_text)
        except (ValueError, TypeError, AttributeError, RecursionError):
            return {}
        fields = {"locale", "today_almaty", "syllabus_text", "question"}
        if lines:
            fields.add("syllabus_reference_lines")
        outline = None
        if (type(envelope) is dict and getattr(prepared, "production_scope", None) is True
                and getattr(prepared, "release_pin", None) == release_pin
                and cloudflare_only_recipient(prepared, approved_notices)):
            outline = outline_lines(source, question=envelope.get("question"), locale=envelope.get("locale"))
        if outline is not None:
            fields.add(OUTLINE_FIELD)
            if request["system"] != system_for_outline(outline):
                return {}
        if (not isinstance(envelope, dict) or set(envelope) != fields
                or not outline_field_matches(envelope, outline)
                or envelope.get("syllabus_reference_lines", []) != lines
                or envelope["syllabus_text"] != source.full_text
                or not production_catalog_allowed(prepared, envelope.get("question"))):
            return {}
        return catalog(**request)

    def authorized_send(request, *, timeout_seconds):
        # SynchronousAssistant invokes this only after the DB marks and
        # commits this exact candidate's dispatch. No alternate call target.
        started = monotone()
        if (not isinstance(request, WireRequest) or type(timeout_seconds) not in (float, int)
                or not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 28 or not checked_host()):
            return WireReply(error_class="uncertain", delivery_uncertain=True)
        approved = providers.get(request.provider)
        if approved is None or request.model != approved.cap.model:
            return WireReply(error_class="uncertain", delivery_uncertain=True)
        try:
            _validate_binding(request, now=clock())
            if (request.headers.get("Authorization") != f"Bearer {WITHHELD_CREDENTIAL}"
                    or request.policy.operator != approved.cap.operator):
                return WireReply(error_class="uncertain", delivery_uncertain=True)
            if (request.provider == "cloudflare"
                    and request.url != f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{cloudflare.MODEL}"):
                return WireReply(error_class="uncertain", delivery_uncertain=True)
            if monotone() - started >= timeout_seconds:
                return WireReply(error_class="uncertain", delivery_uncertain=True)
            secret = env.get(_PROVIDER_KEYS[request.provider])
            if (type(secret) is not str or not 16 <= len(secret) <= 512 or not secret.isascii()
                    or any(not 33 <= ord(ch) <= 126 for ch in secret) or secret == WITHHELD_CREDENTIAL
                    or sha256(secret.encode("ascii")).hexdigest() != approved.credential_fingerprint):
                return WireReply(error_class="uncertain", delivery_uncertain=True)
            headers = {**request.headers, "Authorization": f"Bearer {secret}"}
            # The transport rechecks the exact locked shape before sending.
            remaining = timeout_seconds - (monotone() - started)
            if not 0 < remaining <= timeout_seconds:
                return WireReply(error_class="uncertain", delivery_uncertain=True)
            return send_once(replace(request, headers=headers), timeout_seconds=remaining)
        except (ValueError, TypeError, AttributeError):
            return WireReply(error_class="uncertain", delivery_uncertain=True)

    hooks = ExternalRuntime
    if approval_alive is not None:
        class _FreshApprovalRuntime(ExternalRuntime):
            def revalidate(self, provider=None):
                # Includes the pre-publication phase. None of these checks
                # replaces the authoritative owner/consent/source DB locks.
                if not checked_host():
                    raise RoutingStop("assistant_disabled")
                return super().revalidate(provider)

            def mark(self, attempt, request):
                if not checked_host():
                    raise RoutingStop("assistant_disabled")
                return super().mark(attempt, request)

        hooks = _FreshApprovalRuntime
    return _ProductionService(approved_notices, verified_catalog,
                              hooks_factory=hooks, enabled=True, send=authorized_send, monotonic=monotone,
                              live_host=verified_host, live_proofs=checked_host, production_scope=True,
                              release_pin=release_pin)
