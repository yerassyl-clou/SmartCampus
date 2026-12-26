"""Pure accounting primitives; atomic reservation stays in PostgreSQL."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ALMATY = ZoneInfo("Asia/Almaty")
UTC = ZoneInfo("UTC")
LOS_ANGELES = ZoneInfo("America/Los_Angeles")
PERSONAL_DAILY = 15
PERSONAL_PER_MINUTE = 5
MAX_COMPLETION = 2_000
CF_FREE_CEILING = 10_000
CF_SAFE_CEILING = 9_000
GROQ_EXISTING_SINGLE_RESERVATION = 1_500


def window(*, provider: str, when: datetime) -> tuple[datetime, datetime]:
    if when.tzinfo is None:
        raise ValueError("time_unavailable")
    if provider == "openrouter":
        # Unknown reset cannot be guessed; enforce a rolling 24-hour envelope.
        end = when.astimezone(UTC)
        return end - timedelta(days=1), end
    if provider not in ("assistant", "groq", "gemini", "cloudflare"):
        raise ValueError("route_unverified")
    zone = LOS_ANGELES if provider == "gemini" else UTC if provider == "cloudflare" else ALMATY
    start = when.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def total_reservation(input_tokens: int, completion_cap: int) -> int:
    if type(input_tokens) is not int or not 0 < input_tokens:
        raise ValueError("capacity_unverified")
    if type(completion_cap) is not int or not 0 < completion_cap <= MAX_COMPLETION:
        raise ValueError("capacity_unverified")
    return input_tokens + completion_cap


def cloudflare_neurons(input_tokens: int, completion_cap: int) -> int:
    total_reservation(input_tokens, completion_cap)
    return (5500 * input_tokens + 36400 * completion_cap + 999_999) // 1_000_000


def groq_short_reservation(input_tokens: int, completion_cap: int) -> int:
    total = total_reservation(input_tokens, completion_cap)
    if total > GROQ_EXISTING_SINGLE_RESERVATION:
        raise ValueError("skipped_limit")
    return total
