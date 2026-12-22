"""Safe ordinary-Groq quota observation; no provider payload or IDs."""
from dataclasses import dataclass
import logging
import re


_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class GroqLimitObservation:
    rpd_limit: int | None
    rpd_remaining: int | None
    tpm_limit: int | None
    tpm_remaining: int | None


def _counter(headers, name, *, maximum):
    value = headers.get(name) if headers is not None else None
    if (not isinstance(value, str) or len(value) > 9
            or re.fullmatch(r"[0-9]+", value) is None):
        return None
    out = int(value)
    return out if out <= maximum else None


def read_groq_limits(headers) -> GroqLimitObservation:
    # Groq documents request headers as RPD, token headers as TPM.
    # Never infer RPM, TPD, Free status or exclusive use from these values.
    request_limit = _counter(headers,"x-ratelimit-limit-requests",maximum=1000000)
    request_left = _counter(headers,"x-ratelimit-remaining-requests",maximum=1000000)
    token_limit = _counter(headers,"x-ratelimit-limit-tokens",maximum=999999999)
    token_left = _counter(headers,"x-ratelimit-remaining-tokens",maximum=999999999)
    if request_limit == 0:
        request_limit = None
    if token_limit == 0:
        token_limit = None
    if request_limit is None or request_left is None or request_left > request_limit:
        request_left = None
    if token_limit is None or token_left is None or token_left > token_limit:
        token_left = None
    return GroqLimitObservation(request_limit,request_left,token_limit,token_left)


def log_groq_limits(headers) -> None:
    observation = read_groq_limits(headers)
    if all(value is None for value in (
        observation.rpd_limit, observation.rpd_remaining,
        observation.tpm_limit, observation.tpm_remaining,
    )):
        return  # No account observation; do not emit fabricated zeros.
    _LOG.warning(
        "ordinary_groq_limits rpd_limit=%s rpd_remaining=%s tpm_limit=%s tpm_remaining=%s",
        observation.rpd_limit, observation.rpd_remaining,
        observation.tpm_limit, observation.tpm_remaining,
    )
