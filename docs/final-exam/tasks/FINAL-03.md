# FINAL-03 task record

## Scope and implementation

Implemented schema contract v2.1.0 for Auth profiles, courses, documents,
document chunks, deadlines, chat threads, and messages. `owner_key` is the
verified Supabase Auth subject (`auth.uid()`); composite foreign keys prevent
cross-owner parent references. RLS requires an active profile and accepted
versioned consent for personal data. Profile/admin/consent fields are not
client-writable.

Course and document creation use transactional, owner-scoped RPCs with limits
of 10 active courses per owner and 5 active documents per course. Course and
document deletion tombstones their owned descendants. Table and function
grants are object-scoped; no schema-wide privilege changes are made.

## Verification

See [SCHEMA_QA.md](../quality/SCHEMA_QA.md) for exact environment, commands,
role matrix, test outcomes, and remaining hosted gates. Do not treat synthetic
PostgreSQL proof as hosted Supabase acceptance.

## Handoff

See [FINAL-03 handoff](../handoffs/FINAL-03.md). A consumer must pin the exact
reviewed commit and verify it before integrating. FINAL-07 owns upload intent,
private Storage policies, and the 10,000,000-byte enforcement.

## Limitations

Hosted Supabase migration, PostgREST verification, and hosted backup/restore
were not run. The accepted FINAL-05 infrastructure revision and authorized
isolated project remain prerequisites for hosted application.

## English slide summary

The V2 PostgreSQL model binds every row to the verified account, blocks
cross-owner links, requires consent, and enforces 10-course and 5-document
quotas transactionally.

## Speaking notes

Describe the two-account denial tests and explain that local disposable
PostgreSQL evidence does not establish hosted release readiness. The service
role is not used for normal user reads.

## AI disclosure

This implementation and its tests were prepared with AI assistance. Human
owner and reviewer acceptance remains separate.
