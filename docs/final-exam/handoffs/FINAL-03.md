# FINAL-03 handoff

| Item | Value |
|---|---|
| State | implemented locally; pending exact commit and reviewer acceptance |
| Contract | SCHEMA_V2.md v2.1.0 |
| Migrations | `database/supabase/migrations/001_workspace.sql`, `002_grants.sql` |
| Working revision | uncommitted changes on `feature/FINAL-03-postgresql-freeze`; no commit SHA yet |
| Recipients | FINAL-04, FINAL-07, FINAL-08, FINAL-09 |
| Environment | disposable local PostgreSQL only; no hosted apply |

Consumers must pin the accepted revision, inspect the migration checksums,
verify API/RPC signatures and rerun their scoped fixtures before hosted writes.
FINAL-07 owns upload reservations and the private Storage path/size policy.
If the hosted FINAL-05 gate is unavailable, continue only with synthetic local
fixtures and retain the hosted hold.
