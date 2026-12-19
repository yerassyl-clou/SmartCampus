# FINAL-09 task record

## Scope and implementation

Implemented the data-operation foundation for retrieval, durable AI usage
accounting, signup admission, privacy-limited events and leased deletion. The
new migration adds owner-scoped `read_context`, send-once AI reservations and
settlement, signup quotas, aggregate operator metrics, and cleanup RPCs that
verify exact Storage object absence before completion. It also enforces upload
start/storage capacity and document-processing quotas against FINAL-07's
reservation tables.

Python adapters for RPC calls, search, usage accounting and cleanup are under
`backend/app/data/`. PostgreSQL integration and adapter tests exercise
ownership, idempotency, concurrency, quota boundaries and cleanup failure.
See [DATA_OPS_V2.md](../../../contracts/DATA_OPS_V2.md) for the contract and
[DATA_OPS_QA.md](../quality/DATA_OPS_QA.md) for verification details and gates.

## Integration limits

This work supplies data contracts and adapters only. V2 HTTP routes, concrete
Supabase/PostgREST, Auth Admin and Storage clients, AI provider dispatch and
hosted configuration are not included. Hosted verification requires the
authorized FINAL-05 environment. FINAL-07 owns direct upload/TUS behavior.

## AI disclosure

This implementation, tests and documentation were prepared with AI
assistance. Human owner and reviewer acceptance remains separate.
