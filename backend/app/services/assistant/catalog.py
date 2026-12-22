"""Assemble only pre-authorized provider candidates. Does not dispatch or enable AI."""
from dataclasses import dataclass, field
from functools import partial
import re
from time import monotonic, time
from typing import Callable, Mapping

from ...data.assistant_pg import _synthetic_allowed
from ...data.workspace_pg import transaction
from .contracts import AdmissionError, PromptEnvelope, RoutePolicy, require_policy
from .orchestrator import ProviderRoute
from .routing_v2 import SyntheticRouteEvidence, SyntheticRoutingPlan
from .providers import cloudflare, openrouter
from .validate import response_schema


_CLOUDFLARE_ACCOUNT_ID = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)


@dataclass(frozen=True)
class VerifiedCapacity:
    """Pinned capability manifest from independently checked account evidence."""
    provider: str
    model: str
    operator: str
    max_input_tokens: int
    context_tokens: int
    max_output_tokens: int
    expires_at: int
    token_bound: Callable[[str, str], int] = field(repr=False)
    allow_ordinary: bool = False
    expected_account_id: str | None = field(default=None, repr=False)


class ServerRouteCatalog:
    def __init__(
        self, *, manifest: Mapping[str, VerifiedCapacity], get_secret: Callable[[str], str | None],
        read_policies=None, clock=time, monotone=monotonic, require_fixture=False,
        synthetic_v2_evidence: Mapping[str, SyntheticRouteEvidence] | None = None,
        synthetic_v2_allow_fallback=False,
    ):
        # Intentionally nothing in an environment variable can add a model to
        # this set. An empty server manifest yields no provider candidates.
        self._manifest = dict(manifest)
        self._get_secret = get_secret
        self._read_policies = read_policies
        self._clock, self._monotone = clock, monotone
        self._v2 = synthetic_v2_evidence is not None
        self._evidence = dict(synthetic_v2_evidence or {})
        self._v2_allow_fallback = synthetic_v2_allow_fallback is True
        self._require_fixture = self._v2 or require_fixture is True

    @staticmethod
    def _policies(actor, prepared, *, v2=False):
        with transaction(actor, consent=True) as db:
            db.execute("SELECT set_config('statement_timeout','3000ms',true)")
            ready = db.execute("""
                SELECT COALESCE(has_table_privilege(to_regclass(
                            'smartcampus_private.assistant_message_metadata'), 'SELECT'),false)
                   AND COALESCE(has_table_privilege(to_regclass(
                            'smartcampus_private.assistant_message_metadata'), 'INSERT'),false)
                   AND COALESCE(has_table_privilege(to_regclass(
                            'smartcampus_private.document_text_manifests'), 'SELECT'),false)
                   AND COALESCE(has_function_privilege(to_regprocedure(
                            'smartcampus_private.assistant_mark_external_dispatch(uuid,text,text,text)'),
                            'EXECUTE'),false) AS ready
                """).fetchone()
            if not ready or ready["ready"] is not True:
                return []  # An older schema may serve ordinary chat only.
            if v2:
                support = db.execute("""
                    SELECT EXISTS(
                      SELECT FROM pg_catalog.pg_attribute
                      WHERE attrelid=to_regclass('smartcampus_private.assistant_operations')
                        AND attname='routing_policy_version' AND attnum>0 AND NOT attisdropped
                    ) AS enabled
                    """).fetchone()
                if not support or support["enabled"] is not True:
                    return []
            can_use_fixture = (prepared.synthetic_approved and
                               _synthetic_allowed(db, prepared.source.document_id))
            return db.execute("""
                SELECT provider,model,operator,recipient_id,verified_free,privacy_verified,
                       account_verified,max_input_tokens,context_tokens,max_output_tokens,valid_until,synthetic_only
                FROM smartcampus_private.assistant_provider_policy
                WHERE approved AND (NOT synthetic_only OR %s) AND verified_free AND privacy_verified
                  AND account_verified AND valid_until>clock_timestamp()
                  AND provider IN ('openrouter','cloudflare')
                """, (bool(can_use_fixture),)).fetchall()

    def __call__(self, *, actor, prepared, system, user, deadline):
        def plan(routes=None, *, oversize_only=False):
            routes = routes or {}
            return SyntheticRoutingPlan(routes, oversize_only, self._v2_allow_fallback) if self._v2 else routes

        if not self._manifest or self._monotone() >= deadline:
            return plan()
        if self._require_fixture and (getattr(prepared,"synthetic_approved",False) is not True
                or getattr(getattr(prepared,"source",None),"coverage",None) != "manifest_verified"):
            return plan()
        if self._v2 and getattr(prepared, "production_scope", False) is not False:
            return plan()
        allowed = frozenset(prepared.recipient_ids)
        if not allowed:
            return plan()
        result = {}
        authorized_sizing = []
        seen = set()
        schema = response_schema()
        if self._read_policies is not None:
            policy_rows = self._read_policies(actor)
        elif self._v2:
            policy_rows = self._policies(actor, prepared, v2=True)
        else:
            policy_rows = self._policies(actor, prepared)
        for row in policy_rows:
            recipient = row["recipient_id"]
            pinned = self._manifest.get(recipient)
            if self._monotone() >= deadline:
                break
            if recipient not in allowed or not isinstance(pinned, VerifiedCapacity):
                continue
            provider, model, operator = (row[x] for x in ("provider", "model", "operator"))
            if (provider not in {"openrouter", "cloudflare"}
                    or (provider, model, operator) != (pinned.provider, pinned.model, pinned.operator)):
                continue
            if ((row.get("synthetic_only") is True or pinned.allow_ordinary is not True)
                    and getattr(prepared, "synthetic_approved", False) is not True):
                continue
            try:
                expiration = min(int(row["valid_until"].timestamp()), pinned.expires_at)
                now = self._clock()
                if self._v2:
                    evidence = self._evidence.get(recipient)
                    if (type(evidence) is not SyntheticRouteEvidence or row.get("synthetic_only") is not True
                            or not evidence.matches(provider=provider, model=model, operator=operator,
                                                    recipient=recipient, now=now)):
                        continue
                    if provider in seen:
                        return plan()  # Ambiguous definition, before any egress.
                    seen.add(provider)
                    expiration = min(expiration, evidence.expires_at)
                policy = RoutePolicy(
                    provider, model, operator,
                    row["verified_free"], row["privacy_verified"], row["account_verified"],
                    min(row["max_input_tokens"], pinned.max_input_tokens),
                    min(row["context_tokens"], pinned.context_tokens),
                    min(row["max_output_tokens"], pinned.max_output_tokens, 2000), expiration,
                )
                # The estimator must cover the exact serialized messages and
                # model framing. Without a verified estimator, no candidate.
                size = pinned.token_bound(system, user)
                prompt = PromptEnvelope(system, user, size, policy.max_output_tokens)
                require_policy(policy, prompt, provider=provider, models=(model,), now=now)
            except AdmissionError as exc:
                if self._v2:
                    authorized_sizing.append(exc.args == ("context_too_large",))
                continue
            except (ValueError, TypeError, AttributeError, OverflowError, KeyError):
                if self._v2:
                    authorized_sizing.append(False)
                continue
            if self._v2:
                authorized_sizing.append(False)
            if provider in result:
                return plan()  # Ambiguous recipient configuration.
            if provider == "openrouter":
                key = self._get_secret("OPENROUTER_API_KEY")
                if not key:
                    continue
                build = partial(openrouter.build_request, prompt, policy, secret=key,
                                now=now, schema=schema)
                parser = openrouter.parse_response
            else:
                expected = pinned.expected_account_id
                if not isinstance(expected, str) or not _CLOUDFLARE_ACCOUNT_ID.fullmatch(expected):
                    continue
                account = self._get_secret("CLOUDFLARE_ACCOUNT_ID")
                if account != expected:
                    continue
                key = self._get_secret("CLOUDFLARE_API_TOKEN")
                if not key:
                    continue
                build = partial(cloudflare.build_request, prompt, policy, secret=key,
                                now=now, schema=schema, account_id=account)
                parser = cloudflare.parse_response
            result[provider] = ProviderRoute(policy, prompt, build, parser)
        return plan(result, oversize_only=bool(authorized_sizing) and all(authorized_sizing))
