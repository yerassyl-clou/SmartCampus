# Technical debt

- Hosted transactions must replace the injected SQLite fixture store (`F08-STORE-01`, `503 storage_unavailable`) before enabling workspace mode. Verify an owned operation from two independent sessions on the same deployment.
- Provider admission must reserve per-user and global capacity transactionally before any outbound request, including ambiguous timeouts (`F11-PROVIDER-01`, `503 provider_unavailable`). Keep the real selector disabled until G09 is accepted.
- Review two dependency advisories reported by `npm ci` and the Starlette TestClient deprecation (`httpx` vs `httpx2`, observed in Python 3.12 `pytest` warning) separately from functional regression results. Retest the same PR head after dependency changes.
- FastAPI v2 routes use Python 3.10+ PEP 604 `X | None` type unions (`from python-version: 3.12` in `.github/workflows/final-ci.yml`), so backend `pytest` requires Python 3.10+ (verified on Python 3.12.16) rather than system Python 3.9.6.
