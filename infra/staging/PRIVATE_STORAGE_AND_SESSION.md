# FINAL-05 protected workspace · Storage and session contract

Prepared 8 December 2026 for the isolated synthetic-data workspace. The settings below are an operator checklist. Hosted Storage policy, migrations and Google admission remain held until the producer revisions and protected candidate are approved.

## Candidate inputs

| Revision | Observed implementation | Required acceptance |
| --- | --- | --- |
| main 6c328b24f77e54f4e4efc0d520d1ce973510ac78 | The merged FINAL-06 shell implements browser PKCE, exact callback handling and server eligibility. The main tree and history have no V2 Supabase migrations under `database/supabase/migrations`. | Pin the protected frontend and matching backend before assigning the callback. |
| PR #43 at 90d412440b31710298aa1e2bb22361007c4825cb | Migrations 001–004 are additions pending acceptance. `upload_reservations` stores `owner_key`, exact `object_path`, `byte_count`, `status` and `expires_at`. The producer requires the owner UUID prefix and returns a 30-minute lease. This revision lacks a bucket policy on `storage.objects` and an accepted persistent mapping from the reservation to the bucket, course and document. | Gleb supplies accepted migrations, explicit scoped grants and the exact reservation mapping. Reconcile the observed 10,485,760-byte upper bound with the 10,000,000-byte product contract before hosted apply. |
| PR #56 at abb18bf20f2072d2e1005ae20660b3b2f87dfd50 | The backend checks the request bearer with the configured project's Supabase Auth. `GET /api/v2/session` depends on a fixture store and returns `503 storage_unavailable` without it. | Ratislav supplies the durable adapter, the accepted session shape and per-operation authorization. Verify the accepted dependency revisions and the stage result before enabling workspace sign-in. |

[FINAL-05 infrastructure boundary](../../docs/final-exam/product/INFRA_PRELIMINARY.md) · [PR #43 upload migration](https://github.com/yerassyl-clou/SmartCampus/blob/90d412440b31710298aa1e2bb22361007c4825cb/database/supabase/migrations/003_uploads.sql) · [PR #56](https://github.com/yerassyl-clou/SmartCampus/pull/56)

## Private originals

1. Assign one private originals bucket in the isolated Supabase project. `course-originals` is the proposed name. Confirm the final name with FINAL-07 before any client configuration. Use PDF and DOCX MIME allowlists and a 10,000,000-byte object limit. Verify the effective bucket limit in bytes with the exact boundary and one byte above. FINAL-07 validates stored size, type and bytes before marking a document ready.
2. Reserve an exact server-generated key under the verified owner's UUID. The proposed shape is `<owner UUID>/<course UUID>/<document UUID>`. Check the verified actor's active consent and course ownership before reserving. The accepted schema or authorization adapter must persist the exact bucket, key, actor, course, document, capacity, reservation status and expiry. Give the browser a scoped upload descriptor. Send bytes directly to Storage over TUS in 6 MiB chunks using the same project's user bearer. Keep API reserve, finalize and retry requests metadata-only. [Supabase resumable uploads](https://supabase.com/docs/guides/storage/uploads/resumable-uploads)
3. Scope `storage.objects` insert permission to the authenticated role, exact bucket and exact live reservation. Require the authenticated actor UUID, active eligibility and ownership to match the durable reservation. Admission depends on the reservation even for keys under the actor's prefix. Have the producer review the narrow policy lookup and its grants, including the effective table and function privileges in this project. Avoid broad browser access to reservation rows. Permit only the provider operations required for creating and resuming the reserved upload. Leave overwrite, update, move, copy, listing and direct delete closed. Check the final policy against each permitted TUS operation before rollout. [Supabase Storage access control](https://supabase.com/docs/guides/storage/security/access-control)
4. Route original reads and deletions through the supported application operations and verify the owner on each request. If the accepted design serves originals by link, issue an expiring link only after verifying the current actor and exact ready object. Application deletion closes access and queues or executes removal via the approved worker, with capacity retained while cleanup is pending. Scope worker operations to accepted reserve/finalize/delete work and store any privileged credentials only in the approved server secret store. Validate storage removal independently of the disappearance of the document row.

## PKCE and server verification

- Keep Vercel Preview protection active and Supabase signup disabled. Use two operator-approved existing test identities with verified Google linkage and approved workspace profiles. Confirm provider enrollment in the isolated project. Google basic sign-in scopes can be exempt from the external testing list restriction, so confirm the Supabase admission and application eligibility gates independently. [Google audience rules](https://support.google.com/cloud/answer/15549945?hl=en) · [Supabase Auth settings](https://supabase.com/docs/guides/auth/general-configuration)
- Configure Google's redirect to the exact isolated Supabase origin plus `/auth/v1/callback`. Set the Supabase Site URL to the protected frontend origin and allow the exact frontend URL plus `/auth/callback`. Scope Google credentials to the approved test client. The browser exchanges the PKCE code once, clears callback parameters and returns only to an allowed same-origin application route after server eligibility. Require no-store and no-referrer on the callback. [Supabase Google OAuth](https://supabase.com/docs/guides/auth/social-sign-in/auth-google) · [Supabase redirects](https://supabase.com/docs/guides/auth/redirect-urls)
- For the approved workspace build, set frontend `VITE_APP_MODE=workspace`, the isolated `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY`. Clear a prior `VITE_RELEASE_MODE=synthetic` setting for that workspace build. Leave `VITE_API_BASE_URL` blank for the verified same-origin API rewrite. In the paired backend set `SMARTCAMPUS_RELEASE_MODE=workspace`, `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` from the same isolated project. Use the guest/held defaults until the workspace build is approved.
- The reviewed backend calls the fixed project `/auth/v1/user` with the request bearer and project publishable key. It requires an authenticated audience, confirmed Google identity and UUID actor. The accepted adapter must use that verified UUID for `auth.uid()` and `owner_key` mapping and resolve active workspace eligibility, consent and role from authoritative state. Protected API requests enforce their own ownership checks. Verify no-store on the session response and fail-closed behavior for unavailable auth or eligibility.

## Two-account acceptance

Run on the authorized protected candidate with two separate browser contexts and approved synthetic records. Record candidate and dependency SHAs, schema and policy versions, observation time, result and sanitized evidence pointer.

| Case | Expected observation |
| --- | --- |
| Account A and account B use Google sign-in | Each returns through the exact protected callback and receives eligibility for its own workspace. Reload and new tab preserve the signed-in session. Local logout returns the browser to the held or sign-in state and protected views require sign-in. |
| Account A uploads its approved synthetic PDF or DOCX | The reserved object resumes after interruption within the lease, finalizes under the same key and becomes ready once. A 10,000,000-byte file qualifies and 10,000,001 bytes is rejected. The supported application read and delete affect only A's document. |
| Account B uses the same supported workflow for its own document | B sees its own content. A's synthetic document is absent from B's normal view and an access request for the controlled foreign fixture through the supported app route is denied without revealing private data. Repeat in the other direction. |
| Signed-out browser and storage cleanup | A protected session request without an active sign-in is denied. Bucket listing and public access remain unavailable. After the approved cleanup completes, the deleted test object is absent and the other account's valid object remains available to its owner. |

Record status, timing and stable case IDs. Keep bearer tokens, authorization codes, signed links, passwords, personal records, email addresses and private object keys out of evidence. Current proof covers local migration order and restore mechanics. Hosted settings and two-account checks require an approved workspace candidate. [Local restore rehearsal](README.md)

## Local course ownership result

Observed at 2026-12-08T12:35:20+05:00 in a disposable PostgreSQL 16.13 cluster reached over a private Unix socket. Applied the unmodified #43 migrations 001–004 and inserted one course for each synthetic actor. The fixture supplied a local `auth.uid()` value per actor. Both normal course listings used the migration's existing `authenticated` SELECT grant and reported active row security on `public.courses`.

| Actor | Expected | Observed |
| --- | --- | --- |
| Synthetic A | Only Synthetic Course A | Only Synthetic Course A |
| Synthetic B | Only Synthetic Course B | Only Synthetic Course B |

The result covers the local SELECT policy on courses. Hosted Supabase Auth, Storage policies, account eligibility and the two-account application workflow remain pending.
