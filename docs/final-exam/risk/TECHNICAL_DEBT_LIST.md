# Technical debt

- Hosted transactions must replace the injected SQLite fixture store before enabling workspace mode. Verify an owned operation from two independent sessions on the same deployment.
- Provider admission must reserve per-user and global capacity transactionally before any outbound request, including ambiguous timeouts. Keep the real selector disabled until G09 is accepted.
- Review two dependency advisories reported by npm ci and the Starlette TestClient deprecation separately from functional regression results. Retest the same PR head after dependency changes.
