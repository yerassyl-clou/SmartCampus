# FINAL-03 handoff

| Item | Value |
|---|---|
| State | implemented and locally verified; pending independent review and CI |
| Contract | SCHEMA_V2.md v2.1.0 |
| Migrations | `database/supabase/migrations/001_workspace.sql`, `002_grants.sql` |
| Tested revision | `d8470f933718588afe0097be3dcdac0985f2fb80` on `feature/FINAL-03-postgresql-freeze` |
| Migration 001 SHA-256 | `baf97e5b47ea852097856c60a1ab547e2ad99356df437533097b8d88f95638a5` |
| Migration 002 SHA-256 | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| Evidence | `F03-LOCAL-CONSENT-01`, `F03-LOCAL-LIFECYCLE-01`, `F03-POSTGREST-2ACC-01`, `F03-RESTORE-01` in `quality/SCHEMA_QA.md` |
| Recipients | FINAL-04, FINAL-07, FINAL-08, FINAL-09 |
| Environment | disposable local PostgreSQL and PostgREST; no hosted apply |

Consumers must pin the tested revision, verify these checksums and RPC
signatures, and rerun scoped fixtures before hosted writes. The two-account
PostgREST test uses locally generated synthetic JWTs; the recovery test restores
a local `pg_dump` into a separate disposable database. Neither is hosted
acceptance. FINAL-07 owns upload reservations and the private Storage
path/size policy. Keep hosted apply and release gated on FINAL-05 authorization.
