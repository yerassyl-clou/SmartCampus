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

from ...data.assistant_pg import RecipientNotice
from ...data.assistant_runtime_pg import ExternalRuntime
from .catalog import ServerRouteCatalog, VerifiedCapacity
from .contracts import ROUTES
from .service import SynchronousAssistant

_BRANCH = "feature/full-syllabus-assistant"
_SUPPORTED = frozenset(("openrouter", "cloudflare"))
_FIELDS = frozenset((
    "recipient_id", "provider", "model", "operator", "privacy_summary",
    "max_input_tokens", "context_tokens", "max_output_tokens", "expires_at",
    "account_free_verified", "synthetic_data_allowed", "token_bound_verified",
))
_FIXTURE_QUESTIONS = frozenset((
    "Please summarize this syllabus.", "What is the final exam weight?",
    "What does the final line say about the capstone?",
    "О чём этот курс?", "Какой вес у финального экзамена?",
    "Пәннің мақсаты қандай?", "Қорытынды емтиханның үлесі қанша?",
))
_PREVIEW_REF = re.compile(r"[a-z0-9]{20}\Z", re.ASCII)
_TAG = re.compile(r"[a-z0-9][a-z0-9._/-]{0,95}\Z", re.ASCII)


def _json_pairs(items):
    row = {}
    for key, value in items:
        if key in row:
            raise ValueError("duplicate")
        row[key] = value
    return row


def _preview_bound(system, user):
    # Preview only, and only for routes whose byte-level bound was separately
    # checked. Include conservative wrapper/framing headroom; never trim any text.
    return (3 * (len(system.encode("utf-8")) + len(user.encode("utf-8"))) + 1) // 2 + 512


def preview_assistant(env: Mapping[str, str], *, clock=time.time):
    if (env.get("VERCEL") != "1" or env.get("VERCEL_ENV") != "preview"
            or env.get("VERCEL_GIT_COMMIT_REF") != _BRANCH
            or env.get("SMARTCAMPUS_RELEASE_MODE") != "workspace"
            or env.get("SMARTCAMPUS_WORKSPACE_SERVICE") != "1"
            or env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_GATE") != "protected-synthetic-v1"
            or env.get("SMARTCAMPUS_PRODUCTION_SUPABASE_REF")
            or env.get("SMARTCAMPUS_PRODUCTION_WORKSPACE")):
        return None
    ref = env.get("SMARTCAMPUS_PREVIEW_SUPABASE_REF", "")
    if not _PREVIEW_REF.fullmatch(ref) or env.get("SMARTCAMPUS_SUPABASE_URL") != f"https://{ref}.supabase.co":
        return None
    raw = env.get("SMARTCAMPUS_ASSISTANT_PREVIEW_VERIFIED_ROUTES", "")
    if not 0 < len(raw.encode("utf-8")) <= 10_000:
        return None
    try:
        rows = json.loads(raw, object_pairs_hook=_json_pairs)
    except (ValueError, RecursionError):
        return None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 2:
        return None
    notices, proof, providers = {}, {}, set()
    now = clock()
    for row in rows:
        if not isinstance(row, dict) or set(row) != _FIELDS:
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
                                            output, expiry, _preview_bound, allow_ordinary=False)
    catalog = ServerRouteCatalog(manifest=proof, get_secret=env.get, require_fixture=True)

    def fixture_routes(**request):
        # No arbitrary or previously stored question text is eligible for
        # hosted verification. Leave ordinary chat available on other prompts.
        envelope = json.loads(request["user"])
        if envelope.get("question") not in _FIXTURE_QUESTIONS:
            return {}
        return catalog(**request)

    return SynchronousAssistant(notices, fixture_routes, hooks_factory=ExternalRuntime, enabled=True)
