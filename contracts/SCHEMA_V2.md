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
the same `owner_key`. Extracted deadlines additionally bind their source
document to the same course. Insert/update guards reject linked deadlines,
threads, or messages whose course, document, or thread parent is inactive.
Manual deadlines remain supported; threads may intentionally have no course.

Profiles are readable by their owner but cannot be inserted or updated by
authenticated clients. In particular, `is_admin`, `account_status`, and
consent fields are not client-writable. Consent is recorded only through
`accept_current_user_consent(p_version)` when the submitted version matches
the server-controlled current privacy notice. Consent remains valid only
while `consent_version` matches the current `consent_policy` version; rotating
the notice removes access until the user accepts the new version. All owned
data access requires an active profile with current consent.

## Tables and lifecycle

- `auth_profiles`: Auth subject, status, consent state, server-managed admin
  flag, and timestamps.
- `courses`: owner-scoped title and soft-delete timestamp.
- `documents` and `document_chunks`: same-owner course/document relationships,
  source locator, excerpt, and soft deletion. Storage object details and
  upload reservations are owned by FINAL-07 in
  [INGEST_V2.md](INGEST_V2.md) and migration `003_uploads.sql`.
- `deadlines`: owner/course, date, manual or extracted origin, and optional
  same-owner, same-course document source for extracted deadlines.
- `threads` and `messages`: owner/course/thread relationships and persisted
  conversation records. Message/chunk writes are restricted to the trusted
  server role; authenticated users receive read-only access.

`delete_owned_document(id)` tombstones the document, its chunks, and extracted
deadlines sourced from that document.
`delete_owned_course(id)` tombstones the course and all its documents, chunks,
deadlines, threads, and messages in one transaction.
`delete_owned_deadline(id)` tombstones one deadline. Normal reads only expose
non-deleted rows.

## RPC interface

Arguments below are the exact PostgREST RPC parameter names. All functions are
in schema `public`; callers use the `authenticated` role except where noted.
Authorization failures use SQLSTATE `42501`, missing/foreign parents use
`P0002` or `23503`, invalid values use `22023`, and named quota failures use
`23514`.

| RPC | Arguments | Result | Stable error messages |
|---|---|---|---|
| `current_user_has_active_consent` | none | `boolean` | `false` when the profile is inactive, consent is absent, or its version is stale |
| `accept_current_user_consent` | `p_version text` | `void` | `authenticated_user_required`, `invalid_consent_version`, `consent_version_not_current`, `active_profile_required` |
| `create_owned_course` | `p_title text` | `uuid` | `authenticated_user_required`, `invalid_course_title`, `verified_consent_required`, `course_cap_reached` |
| `create_owned_document` | `p_course_id uuid`, `p_title text` | `uuid` | `authenticated_user_required`, `invalid_document_title`, `verified_consent_required`, `course_not_found`, `document_cap_reached` |
| `delete_owned_document` | `p_document_id uuid` | `void` | `verified_consent_required`, `document_not_found` |
| `delete_owned_course` | `p_course_id uuid` | `void` | `verified_consent_required`, `course_not_found` |
| `delete_owned_deadline` | `p_deadline_id uuid` | `void` | `verified_consent_required`, `deadline_not_found` |

Direct authenticated deadline inserts are limited to manual deadlines
(`owner_key`, `course_id`, `title`, `due_on`); authenticated deadline updates
are limited to title, due date, completion status, and timestamp. Service
workers may insert extracted deadlines using source fields; the same-course
foreign key and active-parent trigger still apply. Authenticated users may
insert course-linked or intentionally course-less threads.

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
`service_role` receives column-scoped INSERT only on worker-written chunks and
messages: `document_chunks(owner_key, document_id, chunk_index, locator,
excerpt)` and `messages(owner_key, thread_id, role, content)`. It receives no
SELECT, UPDATE, or DELETE privilege on either table. Extracted-deadline workers
also receive INSERT-only access to
`deadlines(owner_key, course_id, title, due_on, origin, source_document_id,
source_locator)`. User reads are always RLS-scoped.
