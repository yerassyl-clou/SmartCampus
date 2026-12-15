# FINAL-03 handoff

| Item | Value |
|---|---|
| State | lifecycle lock-order and chunk-guard corrections committed and locally verified; exact-head CI and review pending |
| Contract | SCHEMA_V2.md v2.1.0 |
| Migrations | `database/supabase/migrations/001_workspace.sql`, `002_grants.sql` |
| Tested code revision | `6093f8084f1e4aa6689ac8770a33cea9b10c1bd0` on `feature/FINAL-03-postgresql-freeze` |
| QA record revision | `362b5c72f7f75016afcd8c23bb78eec6f99f2af3` |
| Migration 001 SHA-256 | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| Migration 002 SHA-256 | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| Latest completed PR CI | [49539190448](https://github.com/yerassyl-clou/SmartCampus/actions/runs/49539190448) passed on `a426e12073cee433cf205f05371a9febc913add0`: 135 backend passed, 1 opt-in skip, 7 PostgreSQL/PostgREST/recovery checks, frontend build and 85 browser tests. It predates the tested code revision above. |
| Current local evidence | `F03-LOCAL-CONSENT-01`, `F03-LOCAL-LIFECYCLE-01`, `F03-LIFECYCLE-CONCURRENCY-01`, `F03-POSTGREST-2ACC-01`, `F03-RESTORE-01` in `quality/SCHEMA_QA.md` |
| Consumer receipts | FINAL-07 tested code `222f049dd249c3d43291ff741f14f957b7723661`, handoff `2f8d08ed0107b571f1668d4a3bb6b4c4992608a9`, QA `236f1bec24a3914bb37a82d43bd742e2c3377102`; FINAL-09 tested code `7aae268fb342a28d14a9cf04f18497b37b522ec2`, handoff `bd41af51b7a6f71f1a76b2a8ab4e029be14a1e5a`, QA `4b75f0b44ea424590cc9cfd227be4744b1809148`. Both have matching migration 001 SHA-256 `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887`; local scoped tests passed, exact-head CI/review and hosted receipts remain pending. |
| Other recipients | FINAL-04 receipt: not verified. FINAL-08 receipt: not verified. |
| Environment | disposable local PostgreSQL and PostgREST; no hosted apply |

The tested implementation and QA record pins above include deterministic
writer-first and delete-first coverage for linked deadline/thread/message and
extracted-deadline/chunk inserts, ordinary deadline edits and thread renames,
and deadline deletion. No active child remains after parent deletion. The
commit-qualified consumer snapshots are
[FINAL-07 handoff](https://github.com/yerassyl-clou/SmartCampus/blob/2f8d08ed0107b571f1668d4a3bb6b4c4992608a9/docs/final-exam/handoffs/FINAL-07.md),
[FINAL-07 QA](https://github.com/yerassyl-clou/SmartCampus/blob/236f1bec24a3914bb37a82d43bd742e2c3377102/docs/final-exam/quality/INGESTION_QA.md),
[FINAL-09 handoff](https://github.com/yerassyl-clou/SmartCampus/blob/bd41af51b7a6f71f1a76b2a8ab4e029be14a1e5a/docs/final-exam/handoffs/FINAL-09.md),
and [FINAL-09 QA](https://github.com/yerassyl-clou/SmartCampus/blob/4b75f0b44ea424590cc9cfd227be4744b1809148/docs/final-exam/quality/DATA_OPS_QA.md).
These commits are local until pushed; their CI/review and hosted acceptance
remain pending.

Consumers must pin the tested revision, verify these checksums and RPC
signatures, and rerun scoped fixtures before hosted writes. The two-account
PostgREST test uses locally generated synthetic JWTs; the recovery test restores
a local `pg_dump` into a separate disposable database. Neither is hosted
acceptance. Local schema and full-backend tests pass on code revision
`6093f8084f1e4aa6689ac8770a33cea9b10c1bd0`; CI `49539190448` passed on the
prior head `a426e12` and does not verify this revision. Exact-head CI and
independent review remain pending. FINAL-07 owns upload reservations and the
private Storage path/size policy. Keep hosted apply, release, and recruitment
on HOLD, gated on FINAL-05 authorization.
