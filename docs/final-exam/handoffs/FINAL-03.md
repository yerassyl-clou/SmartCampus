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
| Latest CI | [49538213681](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49538213681) failed in PostgreSQL test startup before schema assertions; the readiness probe could mistake PostgreSQL's temporary initialization server for the final server. The probe now waits on TCP; exact-head CI rerun is pending. |
| Current local evidence | `F03-LOCAL-CONSENT-01`, `F03-LOCAL-LIFECYCLE-01`, `F03-LIFECYCLE-CONCURRENCY-01`, `F03-POSTGREST-2ACC-01`, `F03-RESTORE-01` in `quality/SCHEMA_QA.md` |
| Consumer receipts | FINAL-07 local candidate `babcde4cecd42e4ea7a96509392c2da6f59b143f` (pin/evidence update `466fd01603404934e4d5eb04f736f7232dd83f38`); FINAL-09 local candidate `bd20e996d1ee79a6e0eaf70ba9effeb07f61957e` (pin/evidence update `577bcd92a2fef2c5d67fa6940bfafd5523fe8ae6`). Local results are recorded in each consumer QA handoff; hosted receipts/acceptance remain outstanding. |
| Other recipients | FINAL-04 and FINAL-08 consumer receipts have not been verified in this work |
| Environment | disposable local PostgreSQL and PostgREST; no hosted apply |

The lifecycle-concurrency correction and migration 001 checksum have been
propagated to the local FINAL-07 and FINAL-09 branches. FINAL-07 records 151
backend tests and 7 disposable PostgreSQL checks; FINAL-09 records 161 backend
tests, 1 expected opt-in skip, and 7 disposable PostgreSQL checks. See the
[FINAL-07 handoff](../handoffs/FINAL-07.md), [FINAL-07 QA](../quality/INGESTION_QA.md),
[FINAL-09 handoff](../handoffs/FINAL-09.md), and
[FINAL-09 QA](../quality/DATA_OPS_QA.md) for their tested pins and evidence.
These are local consumer receipts only, not hosted acceptance.

Consumers must pin the tested revision, verify these checksums and RPC
signatures, and rerun scoped fixtures before hosted writes. The two-account
PostgREST test uses locally generated synthetic JWTs; the recovery test restores
a local `pg_dump` into a separate disposable database. Neither is hosted
acceptance. Local schema and full-backend tests pass on the corrected code;
the linked baseline CI run `49514084972` covers reviewed head `5ccb340` only,
not corrected revision `44b85273aef9987e5ce55f05469ceeee1eee9d52`. The later
run `49538213681` used the corrected code pin but failed before schema
assertions due to the disposable PostgreSQL startup probe; its TCP readiness
fix passes locally, while hosted exact-head CI and independent review remain
pending. FINAL-07 owns upload reservations and the private Storage path/size
policy. Keep hosted apply and release gated on FINAL-05 authorization.
