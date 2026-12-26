"""Explicit opt-in composition for isolated, synthetic-only protected Preview.

No production binding is offered here. An operator must confirm the real
Preview protection and signed-in fixture before setting the deployment gate,
then install the same reviewed recipient evidence in PostgreSQL. Nothing here
copies credentials, creates a provider account or initiates a request.
"""
from collections.abc import Mapping
import json
import re
import time

from ...data.assistant_pg import PostgresAssistant, RecipientNotice
from ...data.assistant_runtime_pg import ExternalRuntime
from ...routes.v2.assistant import AssistantFailure, DisabledAssistant
from .audience import SYNTHETIC_CANARY_QUESTIONS
from .catalog import ServerRouteCatalog, VerifiedCapacity
from .contracts import ROUTES
from .providers.cloudflare import utf8_token_bound as _preview_bound
from .diagnostics import capture_preview_diagnostics
from .service import SynchronousAssistant

_BRANCH = "feature/full-syllabus-assistant"
_INTEGRATION_BRANCH = "integration/smartcampus-course-ai-v2"
_COMBINED_BRANCH = "integration/smartcampus-assistant-multi-v1"
_RELIABILITY_BRANCH = "integration/smartcampus-assistant-reliability"
_SUPPORTED = frozenset(("openrouter", "cloudflare"))
_FIELDS = frozenset((
    "recipient_id", "provider", "model", "operator", "privacy_summary",
    "max_input_tokens", "context_tokens", "max_output_tokens", "expires_at",
    "account_free_verified", "synthetic_data_allowed", "token_bound_verified",
))
_FIXTURE_QUESTIONS = SYNTHETIC_CANARY_QUESTIONS
_PREVIEW_REF = re.compile(r"[a-z0-9]{20}\Z", re.ASCII)
_TAG = re.compile(r"[a-z0-9][a-z0-9._/-]{0,95}\Z", re.ASCII)
_CLOUDFLARE_ACCOUNT_ID = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)


def _json_pairs(items):
    row = {}
    for key, value in items:
        if key in row:
            raise ValueError("duplicate")
        row[key] = value
    return row


def _protected_preview(env, *, combined_revocation=False):
    branch = env.get("VERCEL_GIT_COMMIT_REF")
    branch_allowed = branch in (_BRANCH, _INTEGRATION_BRANCH) or (
        combined_revocation and branch in (_COMBINED_BRANCH, _RELIABILITY_BRANCH)
        and env.get("VERCEL_TARGET_ENV") == "preview"
    )
    if (env.get("VERCEL") != "1" or env.get("VERCEL_ENV") != "preview"
            or not branch_allowed
            or env.get("SMARTCAMPUS_RELEASE_MODE") != "workspace"
            or env.get("SMARTCAMPUS_WORKSPACE_SERVICE") != "1"
            or env.get("SMARTCAMPUS_PRODUCTION_SUPABASE_REF")
            or env.get("SMARTCAMPUS_PRODUCTION_WORKSPACE")):
        return False
    ref = env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "")
    return bool(type(ref) is str and _PREVIEW_REF.fullmatch(ref)
                and env.get("SMARTCAMPUS_SUPABASE_URL") == f"https://{ref}.supabase.co")


class PreviewRevocationAssistant:
    """Stop accepting consent or dispatching; leave existing QA consent revocable."""
    def __init__(self, live_host):
        self._live_host = live_host

    def status(self, *, actor):
        serve = PostgresAssistant() if self._live_host() else DisabledAssistant()
        return serve.status(actor=actor)

    def consent(self, *, actor, key, payload):
        if payload.accepted:
            raise AssistantFailure("assistant_disabled")
        serve = PostgresAssistant() if self._live_host() else DisabledAssistant()
        return serve.consent(actor=actor, key=key, payload=payload)

    def ask(self, *, actor, key, thread_id, payload):
        raise AssistantFailure("assistant_disabled")


def preview_revocation_assistant(env: Mapping[str, str]):
    def live_host():
        return (_protected_preview(env, combined_revocation=True) and env.get("SMARTCAMPUS_WORKSPACE_AUTH") == "1"
                and env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_REVOKE_GATE") == "protected-synthetic-revocation-v1")
    return PreviewRevocationAssistant(live_host) if live_host() else None


class _TimedPreviewAssistant(SynchronousAssistant):
    def __init__(self, *args, ready, revocation, **kwargs):
        super().__init__(*args, **kwargs)
        self._ready, self._revocation = ready, revocation

    def status(self, *, actor):
        if not self._ready():
            return self._revocation.status(actor=actor)
        return super().status(actor=actor)

    def consent(self, *, actor, key, payload):
        if not self._ready():
            return self._revocation.consent(actor=actor, key=key, payload=payload)
        return super().consent(actor=actor, key=key, payload=payload)

    def ask(self, *, actor, key, thread_id, payload):
        if not self._ready():
            raise AssistantFailure("assistant_disabled")
        with capture_preview_diagnostics():
            return super().ask(actor=actor, key=key, thread_id=thread_id, payload=payload)


def preview_assistant(env: Mapping[str, str], *, clock=time.time):
    def issue_host():
        return (_protected_preview(env) and env.get("VERCEL_GIT_COMMIT_REF") == _BRANCH
                and env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_GATE") == "protected-synthetic-v1")

    if not issue_host():
        return None
    raw = env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_VERIFIED_ROUTES", "")
    try:
        if type(raw) is not str or not 0 < len(raw.encode("utf-8")) <= 10_000:
            return None
        rows = json.loads(raw, object_pairs_hook=_json_pairs)
    except (ValueError, UnicodeError, RecursionError):
        return None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 2:
        return None
    notices, proof, providers = {}, {}, set()
    now = clock()
    for row in rows:
        if not isinstance(row, dict) or set(row) not in (_FIELDS, _FIELDS | {"expected_account_id"}):
            return None
        recipient, provider, model, operator, notice = (
            row[k] for k in ("recipient_id", "provider", "model", "operator", "privacy_summary")
        )
        if (any(type(s) is not str for s in (recipient, provider, model, operator, notice))
                or not _TAG.fullmatch(recipient) or recipient in notices or provider in providers
                or provider not in _SUPPORTED or model not in ROUTES[provider]
                or not 0 < len(operator) <= 120 or not 0 < len(notice) <= 1500
                or any(row[k] is not True for k in (
                    "account_free_verified", "synthetic_data_allowed", "token_bound_verified"))):
            return None
        account = row.get("expected_account_id")
        if provider == "cloudflare":
            if type(account) is not str or not _CLOUDFLARE_ACCOUNT_ID.fullmatch(account):
                return None
        elif account is not None:
            return None
        maximum_input, context, output, expiry = (
            row[k] for k in ("max_input_tokens", "context_tokens", "max_output_tokens", "expires_at")
        )
        if (any(type(n) is not int for n in (maximum_input, context, output, expiry))
                or not 1 <= maximum_input < context <= 1_048_576
                or not 1 <= output <= 2_000 or not now < expiry <= now + 86_400):
            return None
        providers.add(provider)
        notices[recipient] = RecipientNotice(provider, model, operator, notice)
        proof[recipient] = VerifiedCapacity(provider, model, operator, maximum_input, context,
                                            output, expiry, _preview_bound, allow_ordinary=False,
                                            expected_account_id=account)
    catalog = ServerRouteCatalog(manifest=proof, get_secret=env.get, require_fixture=True)

    def fixture_routes(**request):
        # No arbitrary or previously stored question text is eligible for
        # hosted verification. Leave ordinary chat available on other prompts.
        if not ready():
            return {}
        envelope = json.loads(request["user"])
        if envelope.get("question") not in _FIXTURE_QUESTIONS:
            return {}
        return catalog(**request)

    def ready():
        ts = clock()
        return issue_host() and all(ts < entry.expires_at for entry in proof.values())

    return _TimedPreviewAssistant(notices, fixture_routes, hooks_factory=ExternalRuntime, enabled=True,
                                  ready=ready, revocation=preview_revocation_assistant(env) or DisabledAssistant())
