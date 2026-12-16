# FINAL-03 handoff

| Item | Value |
|---|---|
| State | Standalone lifecycle/chunk corrections accepted on `c4df5cc`; consumer code and QA pins refreshed locally. Publishing consumer branches and exact-head consumer CI are still pending. |
| Contract | SCHEMA_V2.md v2.1.0 |
| Migrations | `database/supabase/migrations/001_workspace.sql`, `002_grants.sql` |
| Tested code revision | `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` on `feature/FINAL-03-postgresql-freeze` |
| QA record revision | `c2a0de452e0fac7582d0788cfc8b52e2460a5b7e` |
| Migration 001 SHA-256 | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| Migration 002 SHA-256 | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| Accepted standalone correction CI | [49543122254](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49543122254) passed on producer head `c4df5cce9629b1fdef1e621eba3254998eccdfbb`: 135 backend passed, 1 expected opt-in skip, 7 disposable PostgreSQL/PostgREST/recovery checks, frontend build and 85 browser tests. This is local/disposable evidence, not hosted acceptance; no already-accepted schema suite was rerun for the consumer handoff. |
| Current local evidence | `F03-LOCAL-CONSENT-01`, `F03-LOCAL-LIFECYCLE-01`, `F03-LIFECYCLE-CONCURRENCY-01`, `F03-POSTGREST-2ACC-01`, `F03-RESTORE-01` in `quality/SCHEMA_QA.md` |
| Consumer receipts | FINAL-07 code `d3368fa573ce217c5fa2636f41197a8978d464ba`, handoff `70a7cf2cc9c10de789b3eb80d3766599e05c993e`, QA `66bcc9cafa26f19285c7e22f2635edb99d2f0c2e`; FINAL-09 code `40dffc4477b16354ec0fcc8c5f91bf7db13feb14`, handoff `17b63905a2cd865f5ba612214a34e677a010495e`, QA `fdf5209643e47aafd523b01ecc978571769c3a14`. Both use migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`. FINAL-07 local checks: 151 backend passed + 1 expected skip, 7 PostgreSQL checks; FINAL-09: 161 backend passed + 1 expected skip, 7 PostgreSQL/PostgREST/recovery checks. Both include actual upload finalization lock-order coverage. These are local-only receipts; consumer branch publication and exact-head CI/review remain pending. |
| Other recipients | FINAL-04 receipt: not verified. FINAL-08 receipt: not verified. |
| Environment | disposable local PostgreSQL and PostgREST; no hosted apply |

The tested implementation and QA record pins above include deterministic
writer-first and delete-first coverage for linked deadline/thread/message and
extracted-deadline/chunk inserts, ordinary deadline edits and thread renames,
and deadline deletion. No active child remains after parent deletion. The
commit-qualified consumer snapshots are
[FINAL-07 handoff](https://github.com/yerassyl-clou/SmartCampus/blob/70a7cf2cc9c10de789b3eb80d3766599e05c993e/docs/final-exam/handoffs/FINAL-07.md),
[FINAL-07 QA](https://github.com/yerassyl-clou/SmartCampus/blob/66bcc9cafa26f19285c7e22f2635edb99d2f0c2e/docs/final-exam/quality/INGESTION_QA.md),
[FINAL-09 handoff](https://github.com/yerassyl-clou/SmartCampus/blob/17b63905a2cd865f5ba612214a34e677a010495e/docs/final-exam/handoffs/FINAL-09.md),
and [FINAL-09 QA](https://github.com/yerassyl-clou/SmartCampus/blob/fdf5209643e47aafd523b01ecc978571769c3a14/docs/final-exam/quality/DATA_OPS_QA.md).
These consumer commits are currently local branch refs, not yet reachable from
GitHub. Their scoped tests passed locally; exact-head CI/review and hosted
acceptance remain pending.

Consumers must pin the tested revision, verify these checksums and RPC
signatures, and rerun scoped fixtures before hosted writes. The two-account
PostgREST test uses locally generated synthetic JWTs; the recovery test restores
a local `pg_dump` into a separate disposable database. Neither is hosted
acceptance. The corrected producer schema pin and standalone lifecycle
corrections were accepted with CI `49543122254` on `c4df5cc`. Consumer commits
are recorded above and verified only in local disposable fixtures; they are
not yet published or covered by exact-head CI. FINAL-07 owns upload
reservations and the private Storage path/size policy. Keep hosted apply,
release, and recruitment on HOLD, gated on FINAL-05 authorization.
