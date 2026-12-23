"""Server-only routing policy for synthetic Preview; no credentials or I/O.

A candidate definition is not a deployment authorisation. Z.AI and AxForge
require the separate exact synthetic Preview authorisation and transport.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
import re
from types import MappingProxyType

from .contracts import OptionalPreviewRoutePolicy, RoutePolicy

V2 = 2
MAX_V2_DISPATCHES = 2
V2_PROVIDER_ORDER = ("cloudflare", "zai", "axforge", "openrouter")
V2_REGISTERED = frozenset({"cloudflare", "openrouter"})
_OPTIONAL_PREVIEW = frozenset({"zai", "axforge"})
V2_DEFAULT_ORDER = tuple(p for p in V2_PROVIDER_ORDER if p in V2_REGISTERED)
_TAG = re.compile(r"[a-z0-9][a-z0-9._/-]{0,95}\Z", re.ASCII)
_EVIDENCE_DIGEST = re.compile(r"[a-f0-9]{64}\Z", re.ASCII)


@dataclass(frozen=True)
class SyntheticRouteIdentity:
    provider: str
    model: str
    operator: str


CANDIDATES = MappingProxyType({
    "cloudflare": SyntheticRouteIdentity("cloudflare", "@cf/zai-org/glm-4.7-flash", "Cloudflare"),
    "zai": SyntheticRouteIdentity("zai", "glm-4.7-flash", "Z.AI"),
    # The research candidate is not an accepted catalogue or contract.
    "axforge": SyntheticRouteIdentity("axforge", "qwen3.8-27b", "AxForge"),
    "openrouter": SyntheticRouteIdentity("openrouter", "z-ai/glm-5.3:free", "decart/fp4"),
})


@dataclass(frozen=True)
class SyntheticRouteEvidence:
    """Reviewed secret-free evidence from a trusted server composition.

    The evidence reference binds a reviewed account/cost/privacy/limits record;
    it is neither a credential name nor the external provider account ID.
    The time-bound flags are inputs of that review, not assertions by the UI.
    Account/window admission still belongs to PostgreSQL.
    """
    identity: SyntheticRouteIdentity
    recipient_id: str
    evidence_digest: str = field(repr=False)
    verified_at: int
    expires_at: int
    free_only: bool
    synthetic_data_allowed: bool
    entitlement_and_bounds_verified: bool

    def matches(self, *, provider, model, operator, recipient, now):
        return (
            provider in V2_REGISTERED
            and CANDIDATES.get(provider) == self.identity
            and self.identity == SyntheticRouteIdentity(provider, model, operator)
            and type(recipient) is str and _TAG.fullmatch(recipient) is not None
            and recipient == self.recipient_id
            and type(self.evidence_digest) is str and _EVIDENCE_DIGEST.fullmatch(self.evidence_digest) is not None
            and type(self.verified_at) is int and type(self.expires_at) is int
            and self.verified_at <= now < self.expires_at <= self.verified_at + 86_400
            and self.free_only is True and self.synthetic_data_allowed is True
            and self.entitlement_and_bounds_verified is True
        )


@dataclass(frozen=True)
class SyntheticRoutingPlan:
    """An explicit, immutable v2 plan; normal mapping results stay v1."""

    routes: Mapping = field(repr=False)
    has_oversize_only: bool = False
    allow_fallback: bool = False

    def __post_init__(self):
        if (not isinstance(self.routes, Mapping) or set(self.routes) - (V2_REGISTERED | _OPTIONAL_PREVIEW)
                or type(self.has_oversize_only) is not bool or type(self.allow_fallback) is not bool
                or self.routes and self.has_oversize_only):
            raise ValueError("route_unverified")
        optional = bool(set(self.routes) & _OPTIONAL_PREVIEW)
        if optional and (self.allow_fallback or len(self.routes) != 1):
            raise ValueError("route_unverified")
        ordered = {provider: self.routes[provider] for provider in V2_PROVIDER_ORDER if provider in self.routes}
        for provider, route in ordered.items():
            policy = getattr(route, "policy", None)
            expected = OptionalPreviewRoutePolicy if optional else RoutePolicy
            if (type(policy) is not expected or CANDIDATES[provider] !=
                    SyntheticRouteIdentity(policy.provider, policy.model, policy.operator)):
                raise ValueError("route_unverified")
        object.__setattr__(self, "routes", MappingProxyType(ordered))
