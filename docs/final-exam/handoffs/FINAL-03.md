# FINAL-03 handoff

| Item | Value |
|---|---|
| State | Standalone schema/lifecycle/chunk correction is accepted on producer head `c4df5cce9629b1fdef1e621eba3254998eccdfbb`; its verified scope and evidence are retained below. This is not a release authorization: FINAL-03 production release and recruitment remain **HOLD** pending FINAL-05 authorization and hosted evidence. |
| Contract | SCHEMA_V2.md v2.1.0 |
| Migrations | `database/supabase/migrations/001_workspace.sql`, `002_grants.sql` |
| Tested code revision | `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` on `feature/FINAL-03-postgresql-freeze` |
| QA record revision | `c2a0de452e0fac7582d0788cfc8b52e2460a5b7e` |
| Migration 001 SHA-256 | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| Migration 002 SHA-256 | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| Accepted standalone correction CI | [49543122254](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49543122254) passed on producer head `c4df5cce9629b1fdef1e621eba3254998eccdfbb`: 135 backend passed, 1 expected opt-in skip, 7 disposable PostgreSQL/PostgREST/recovery checks, frontend build and 85 browser tests. This verifies the accepted standalone producer scope, not hosted acceptance. |
| Current local evidence | `F03-LOCAL-CONSENT-01`, `F03-LOCAL-LIFECYCLE-01`, `F03-LIFECYCLE-CONCURRENCY-01`, `F03-POSTGREST-2ACC-01`, `F03-RESTORE-01` in `quality/SCHEMA_QA.md` |
| Recipient handoffs | Current FINAL-09 local test receipt and separate PR-revision Actions are recorded in [the FINAL-09 handoff](./FINAL-09.md) and [DATA_OPS_QA.md](../quality/DATA_OPS_QA.md). They do not change this accepted standalone schema pin. |
| Other recipients | FINAL-04 receipt: not verified. FINAL-08 receipt: not verified. |
| Environment | disposable local PostgreSQL and PostgREST; no hosted apply |
The accepted standalone scope is the lifecycle/chunk correction in migrations
001–002: consent-gated ownership, safe deletion and lifecycle locking, plus
the verified producer and recovery evidence listed above. The two-account
PostgREST test uses locally generated synthetic JWTs; the recovery test restores
a local `pg_dump` into a separate disposable database. Neither is hosted
acceptance. FINAL-07 owns upload reservations and the private Storage
path/size policy. Keep production release and recruitment on **HOLD** until
FINAL-05 authorization and hosted acceptance evidence exist.
