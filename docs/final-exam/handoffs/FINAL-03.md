# FINAL-03 handoff

| Item | Value |
|---|---|
| State | targeted lifecycle-concurrency correction committed and locally verified; review and exact-head CI pending |
| Contract | SCHEMA_V2.md v2.1.0 |
| Migrations | `database/supabase/migrations/001_workspace.sql`, `002_grants.sql` |
| Tested code revision | `44b85273aef9987e5ce55f05469ceeee1eee9d52` on `feature/FINAL-03-postgresql-freeze` |
| Migration 001 SHA-256 | `028981919706a47d62fab2ce7a79e07e799771db8ea00c4820d40cec1ec529c9` |
| Migration 002 SHA-256 | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| Baseline CI | [49514084972](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49514084972) passed on reviewed head `5ccb340`; it predates this concurrency correction |
| Current local evidence | `F03-LOCAL-CONSENT-01`, `F03-LOCAL-LIFECYCLE-01`, `F03-LIFECYCLE-CONCURRENCY-01`, `F03-POSTGREST-2ACC-01`, `F03-RESTORE-01` in `quality/SCHEMA_QA.md` |
| Recipients | FINAL-04, FINAL-07, FINAL-08, FINAL-09 |
| Environment | disposable local PostgreSQL and PostgREST; no hosted apply |

The prior schema revision was propagated to FINAL-07
`126ea1a72451661bf1893537d8de19835f3a2e56` and FINAL-09
`94f66e8cdd5adecb8c4029fc0c97d8add9221f68`. This concurrency correction has
not yet been propagated to those branches; downstream schema pins and
consumer tests must be updated before they rely on revision
`44b85273aef9987e5ce55f05469ceeee1eee9d52`.

Consumers must pin the tested revision, verify these checksums and RPC
signatures, and rerun scoped fixtures before hosted writes. The two-account
PostgREST test uses locally generated synthetic JWTs; the recovery test restores
a local `pg_dump` into a separate disposable database. Neither is hosted
acceptance. Local schema and full-backend tests pass on the corrected code;
the exact-head CI run must be rerun because CI `49514084972` covers the prior
reviewed head only. FINAL-07 owns upload reservations and the private Storage
path/size policy. Keep hosted apply and release gated on FINAL-05 authorization.
