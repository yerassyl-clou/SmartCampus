"""Explicit request-scoped boot seam; never discover or install a runtime here."""
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from .production_binding import TokenBound
from .release_capsule import DeploymentIdentity, PinnedPublicKey, _expected_identity
from .release_resolver import ProductionApprovalResolver
from .vercel_identity import verify_vercel_identity


class _RequestApprovalResolver(ProductionApprovalResolver):
    def __init__(self, *args, identity_alive, **kwargs):
        super().__init__(*args, **kwargs)
        self._identity_alive = identity_alive

    def _verified_host(self):
        # Keep the captured platform proof current when the resolver rechecks
        # approvals on the same request, including before provider egress.
        return super()._verified_host() if self._identity_alive() else None


@dataclass(frozen=True, slots=True)
class ProductionRuntimeAdapter:
    """Trusted host bootstrap supplies an externally reviewed deployment record.

    ``platform_tokens`` must read only the hosting boundary's trusted,
    request-local token source, preserving multiplicity. The app does not
    discover that source, pass this adapter HTTP headers, or install it from
    environment settings. If hosting provenance is unknown, do not install it.
    ``platform_keys`` are pre-reviewed keys from the fixed Vercel issuer;
    ``release_keys`` are independently managed release-authority public keys.
    """
    expected: DeploymentIdentity
    platform_keys: Mapping[str, object] = field(repr=False)
    release_keys: Mapping[str, PinnedPublicKey] = field(repr=False)
    token_bounds: Mapping[str, TokenBound] = field(repr=False)
    platform_tokens: Callable[[], tuple[str, ...]] = field(repr=False)
    approved_attestation: str = field(default="", repr=False)

    def __post_init__(self):
        if (not _expected_identity(self.expected) or not callable(self.platform_tokens)
                or type(self.approved_attestation) is not str or len(self.approved_attestation) > 12_000):
            raise ValueError("invalid production runtime configuration")
        for name in ("platform_keys", "release_keys", "token_bounds"):
            pins = getattr(self, name)
            if not isinstance(pins, Mapping):
                raise ValueError("invalid production runtime configuration")
            object.__setattr__(self, name, MappingProxyType(dict(pins)))

    def resolve(self, env, *, read_attestation=None):
        if env.get("VERCEL_ENV") != "production" or env.get("VERCEL_TARGET_ENV") != "production":
            return None
        try:
            tokens = self.platform_tokens()
        except Exception:
            return None  # No token, headers, or provider data in diagnostics.
        if type(tokens) is not tuple or len(tokens) != 1:
            return None
        token, = tokens

        def identity_alive():
            return verify_vercel_identity(token, expected=self.expected, public_keys=self.platform_keys) is self.expected

        if not identity_alive():
            return None
        return _RequestApprovalResolver(
            env, verified_deployment=self.expected, public_keys=self.release_keys,
            token_bounds=self.token_bounds, approved_attestation=self.approved_attestation,
            identity_alive=identity_alive, read_attestation=read_attestation,
        )
