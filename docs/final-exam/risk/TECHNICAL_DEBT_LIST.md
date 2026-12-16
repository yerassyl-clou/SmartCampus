# Technical debt

- Hosted transactions must replace the injected SQLite fixture store (`F08-STORE-01`, `503 storage_unavailable`) before enabling workspace mode. Verify an owned operation from two independent sessions on the same deployment.
- Provider admission must reserve per-user and global capacity transactionally before any outbound request, including ambiguous timeouts (`F11-PROVIDER-01`, `503 provider_unavailable`). Keep the real selector disabled until G09 is accepted.
- Review two dependency advisories reported by `npm ci` and the Starlette TestClient deprecation separately from functional regression results. Retest the same PR head after dependency changes.
- FastAPI v2 routes use Python 3.10+ PEP 604 `X | None` type unions; CI executes on Python 3.12 (`.github/workflows/final-ci.yml`), while local macOS default Python 3.9.6 can only run standard-library contract/metrics scripts and `py_compile`.
