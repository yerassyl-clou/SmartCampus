"""Server-only full-document assistant types. No network, I/O or global configuration."""
from dataclasses import dataclass, field
import time
from typing import Mapping

ROUTES = {
    "openrouter": frozenset({"z-ai/glm-5.3:free", "nvidia/nemotron-3.5-super-vl:free"}),
    "gemini": frozenset({"gemini-3.1-flash-lite"}),
    "cloudflare": frozenset({"@cf/zai-org/glm-4.7-flash"}),
    "groq": frozenset({"openai/gpt-oss-120b"}),
}


class AdmissionError(ValueError):
    """Only stable, content-free error codes may be propagated."""


@dataclass(frozen=True)
class PromptEnvelope:
    system: str = field(repr=False)
    user: str = field(repr=False)  # complete canonical structured assistant input
    input_tokens: int
    max_output_tokens: int


@dataclass(frozen=True)
class RoutePolicy:
    """Server-maintained evidence, never deserialized from a student request.

    The caller separately checks live consent for every recipient, limits,
    known account allowances and the operation lease before reserving a send.
    """
    provider: str
    model: str
    operator: str
    verified_free: bool
    privacy_verified: bool
    account_verified: bool
    max_input_tokens: int
    context_tokens: int
    max_output_tokens: int
    valid_until: int


@dataclass(frozen=True)
class AxForgeProductionSyntheticPolicy(RoutePolicy):
    """Exact server-owned staged grammar; it is not dispatch authority."""


@dataclass(frozen=True)
class WireRequest:
    provider: str
    model: str
    url: str = field(repr=False)
    headers: Mapping = field(repr=False)
    payload: Mapping = field(repr=False)
    policy: RoutePolicy | None = field(default=None, repr=False)
    prompt: PromptEnvelope | None = field(default=None, repr=False)


@dataclass(frozen=True)
class WireReply:
    status_code: int | None = None
    body: dict | None = field(default=None, repr=False)
    retry_after_seconds: int | None = None
    error_class: str | None = None
    delivery_uncertain: bool = False


@dataclass(frozen=True)
class ProviderResult:
    provider: str
    model: str
    finish_reason: str | None = None
    content: str | None = field(default=None, repr=False)
    input_tokens: int | None = None
    output_tokens: int | None = None  # inclusive of reasoning when applicable
    reasoning_tokens: int | None = None  # informational subset, do not add again
    usage_known: bool = False
    error_class: str | None = None
    delivery_uncertain: bool = False
    retry_after_seconds: int | None = None


def require_policy(policy, prompt, *, provider, models, now=None):
    """Validate model/operator proof age, entire prompt, and combined output ceiling."""
    if not isinstance(policy, RoutePolicy) or not isinstance(prompt, PromptEnvelope):
        raise AdmissionError("route_unverified")
    registry = {"axforge": frozenset({"qwen3.8-27b"})} if type(policy) is AxForgeProductionSyntheticPolicy else ROUTES
    if (provider not in registry or policy.provider != provider or policy.model not in registry[provider]
            or policy.model not in models or not isinstance(policy.operator, str) or not policy.operator.strip()
            or any(v is not True for v in (policy.verified_free, policy.privacy_verified, policy.account_verified))
            or type(policy.valid_until) is not int or policy.valid_until <= (time.time() if now is None else now)):
        raise AdmissionError("route_unverified")
    values = (prompt.input_tokens, prompt.max_output_tokens, policy.max_input_tokens,
              policy.context_tokens, policy.max_output_tokens)
    if any(type(n) is not int or n <= 0 for n in values):
        raise AdmissionError("capacity_unverified")
    if not isinstance(prompt.system, str) or not prompt.system.strip() or not isinstance(prompt.user, str) or not prompt.user.strip():
        raise AdmissionError("context_missing")
    if (prompt.input_tokens > policy.max_input_tokens
            or prompt.max_output_tokens > min(2000, policy.max_output_tokens)
            or prompt.input_tokens + prompt.max_output_tokens > policy.context_tokens):
        raise AdmissionError("context_too_large")


# Minimum conservative time before committing an external mark. Never
# renew the duration or extend the physical transport authorization.
PERSONAL_MARK_MIN_REMAINING_SECONDS = 3
