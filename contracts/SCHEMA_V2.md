# SCHEMA_V2

Version: v2.1.0

## Identity and ownership

`owner_key` is the canonical database name for the verified Supabase Auth
subject (`auth.uid()` / `auth.users.id`). It is never accepted from an
untrusted API field. The API forwards the caller's verified Supabase access
token to PostgREST; RLS derives the actor from that token.

Each Auth user receives an `auth_profiles` row from the Auth-user insert
trigger. User-owned rows reference that profile. Composite foreign keys bind
each document, chunk, deadline, thread, and message to a parent row owned by
the same `owner_key`.

Profiles are readable by their owner but cannot be inserted or updated by
authenticated clients. In particular, `is_admin`, `account_status`, and
consent fields are not client-writable. Consent is recorded only through
`accept_current_user_consent(version)` when the submitted version matches the
server-controlled current privacy notice. All owned data access requires an
active profile with accepted, versioned consent.

## Tables and lifecycle

- `auth_profiles`: Auth subject, status, consent state, server-managed admin
  flag, and timestamps.
- `courses`: owner-scoped title and soft-delete timestamp.
- `documents` and `document_chunks`: same-owner course/document relationships,
  source locator, excerpt, and soft deletion. Storage object details and
  upload reservations are owned by FINAL-07 in
  [INGEST_V2.md](INGEST_V2.md) and migration `003_uploads.sql`.
- `deadlines`: owner/course, date, manual or extracted origin, and optional
  same-owner document source.
- `threads` and `messages`: owner/course/thread relationships and persisted
  conversation records. Message/chunk writes are restricted to the trusted
  server role; authenticated users receive read-only access.

`delete_owned_document(id)` tombstones the document and its chunks.
`delete_owned_course(id)` tombstones the course and all its documents, chunks,
deadlines, threads, and messages in one transaction.
`delete_owned_deadline(id)` tombstones one deadline. Normal reads only expose
non-deleted rows.

## Limits and mutation interface

- At most 10 non-deleted courses per owner.
- At most 5 non-deleted documents per course.
- `create_owned_course(title)` serializes creates on the owner profile row.
- `create_owned_document(course_id, title)` serializes creates on the course
  row. Both operations check consent and quota in the same transaction as the
  insert; clients cannot bypass the limits with direct table inserts.
- FINAL-07 reserves and verifies private Storage objects with an exact
  10,000,000-byte ceiling; see the ingestion contract. Its upload state is not
  created by migrations 001 or 002.

Repository error codes: `cross_owner_denied`,
`verified_consent_required`, `course_cap_reached`,
`document_cap_reached`, `invalid_course_count`, and
`invalid_document_count`.

## Migrations and grants

Apply `001_workspace.sql`, `002_grants.sql`, then
`003_uploads.sql` to an isolated Supabase/Postgres project. The migrations
grant only on these named tables/functions; they do
not revoke privileges across the `public` schema. Anonymous access is denied.
The service role receives only INSERT/UPDATE on worker-written chunks and
messages, and no table reads. User reads are always RLS-scoped.
