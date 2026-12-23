"""Wall-clock budgets; never dispatch or publication authorization."""
REQUEST_SECONDS = 28.0
FINALIZE_RESERVE_SECONDS = 4.0

# Only the signed, canonical, sole Cloudflare production path may use these.
CANONICAL_CF_REQUEST_SECONDS = 55.0
CANONICAL_CF_FINALIZE_RESERVE_SECONDS = 8.0
CANONICAL_CF_READ_SECONDS = 45.0
