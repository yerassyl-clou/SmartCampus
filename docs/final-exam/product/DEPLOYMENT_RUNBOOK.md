# FINAL-05 operator runbook

v2.5.1 · 18 December 2026 · Y owns cloud operations. [Decisions and spend gates](CLOUD_GATES.md) · [Evidence](../evidence/FINAL-05/README.md)

## Verify the active release without changing it

Use Git and provider read access. Compare every value with the following snapshot. Stop the affected check on drift. Never log headers, OAuth parameters, identities, bearer values, signed links or the contents of a real file.

| Input | Expected |
| --- | --- |
| Application | [main at 80816c6](https://github.com/yerassyl-clou/SmartCampus/commit/80816c6b8e8c8d04954eed3ee798c4ad9d15fabc), exactly `80816c6b8e8c8d04954eed3ee798c4ad9d15fabc` |
| Protected branch | `codex/f05-oauth` · Preview · workspace · Vercel Authentication on both projects |
| Frontend | [Sign-in](https://smartcampus-frontend-git-codex-f-1757a3-yerassyl-clous-projects.vercel.app/signin) · `dpl_9aSe8XS582FrqFfMwPRGgJ7Zr4FK` · Vite · iad1 |
| Backend | [Session](https://smartcampus-backend-git-codex-f05-oauth-yerassyl-clous-projects.vercel.app/api/v2/session) · `dpl_FYUG16kHUAnsmEnTBAKqwRMaCCc7` · FastAPI · iad1 · 15 s |
| Database | Existing isolated Preview, eu-central-1. Migration texts 001/002/004/005 must match the [hashes](../evidence/FINAL-05/README.md#inputs). No 003 on this project. |

1. Run `git ls-remote origin refs/heads/main refs/heads/codex/f05-oauth`. For each branch host check Vercel GET `/v4/aliases/<host>`, then GET `/v13/deployments/<id>`. Compare project, alias, target (Preview, null production target), readyState, regions, functions and meta.githubCommitSha. Verify SSO in project settings. Inspect only those fields. Never dump environment objects or build logs.
2. In a clean context use GET without following redirects on the private page and both session URLs. Require platform denial. A Vercel redirect alone proves no app login. Reuse [the #74 receipt](https://github.com/yerassyl-clou/SmartCampus/pull/74) for the identity flow unless its SHA, routing or behavior changes. In the operator browser an unauthenticated application request behind Vercel must produce application JSON. Keep API responses private and uncached.
3. Check plan, database region and health via project and organization details. Inspect aggregate Usage only. For Free slots count active projects across **all** organizations in which the operator is Owner or Administrator, including those outside the connector. Check a fresh project quote for the exact organization. Stop if the inventory, authorization or zero price is uncertain.
4. Run the following read-only inventory on the verified Preview. Compare counts and migration hashes. Do not export any profile, object or session.

```sql
select name, encode(sha256(convert_to(statements[1], 'UTF8')), 'hex') as sha256
from supabase_migrations.schema_migrations
where cardinality(statements) = 1 order by version;

select (select count(*) from storage.buckets) as buckets,
       (select count(*) from storage.objects) as objects,
       (select count(*) from smartcampus_private.workspace_owner) as grants,
       (select count(*) from public.auth_profiles where verified_consent) as accepted,
       (select current_version from public.consent_policy where policy_key=1) as policy,
       pg_database_size(current_database()) as bytes;
```

## Authentication and routing boundaries

The Site URL is the frontend origin above. The application passes exactly that origin plus `/auth/callback`. The prior protected Preview return remained in the allowlist alongside the branch return at #74. Review it separately before any expansion. Google's redirect is the staging provider origin plus `/auth/v1/callback`. Use no wildcard. Keep the two existing Google testers, limited scopes and disabled public signup. The private singleton maps the confirmed owner UUID to a verified Google identity, trusted issuer and live session with audience `authenticated`. App consent is versioned separately.

The branch sets `VITE_APP_MODE=workspace`, `VITE_RELEASE_MODE=workspace`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` and `WORKSPACE_API_ORIGIN`. The build derives `VITE_WORKSPACE_ORIGIN` from the branch URL. Leave `VITE_API_BASE_URL` empty. The backend uses `SMARTCAMPUS_RELEASE_MODE=workspace`, `SMARTCAMPUS_WORKSPACE_AUTH=1`, `SMARTCAMPUS_SUPABASE_URL` and `SMARTCAMPUS_SUPABASE_PUBLISHABLE_KEY`. [Frontend routing](../../../frontend/vercel.ts) forwards only the session path. [FastAPI](../../../backend/app/main.py) keeps local writable routes off Vercel. Log only case labels, HTTP status and elapsed time. Hosted log retention and redaction remain unverified. The existing guest demo stays synthetic.

## Disposable rehearsal

Run the [pinned probe](../../../infra/deploy/verify_final05.py) from this evidence PR on a **local Unix Docker socket** with Python 3.12. Use a clean shell without cloud credentials. It requires no production, Preview, OAuth or database values. Fetch the pinned official images if absent. Docker publishes only random loopback HTTP ports. The lab creates random container and network names and registers its own cleanup. Do not run it against an existing cluster.

```sh
python3.12 -m venv /tmp/sc05-replay-venv
/tmp/sc05-replay-venv/bin/python -m pip install -r backend/requirements.txt pypdf==6.21.4
/tmp/sc05-replay-venv/bin/python infra/deploy/verify_final05.py
/tmp/sc05-replay-venv/bin/python -m pytest backend/tests/test_v2_ingestion.py -q
```

* The first stack models the current order 001 → 002 → 004 → 005, the platform consent-policy RLS setting and **then** candidate 003. The second stack starts at 001 → 002 → 003 to test two distinct authorized synthetic owners. Only after this test does it apply the singleton migrations 004/005. Both use genuine PostgREST and Storage HTTP requests with short-lived local test identities. Supabase Auth is represented by synthetic rows and locally signed fixture claims. No browser session, hosted account or service key is imported.
* Require access denial before accepting the current notice. Reserve through existing RPCs. Try both cross-owner writes before either target exists. Expect AccessDenied. Check both owner downloads, private reads, wrong MIME, the exact byte boundary and a new TUS connection at offset 6,291,456. Compare the full byte digest. The [Storage protocol](https://supabase.com/docs/guides/storage/uploads/resumable-uploads) uses 6 MiB chunks. Successful transfer does not imply parsing or durable finalize.
* Change the **fixture** policy version. Both owner sessions must lose private access. Reject stale consent and re-enable access after one current acceptance. Revoke one fixture session and require the sibling to remain usable. A second owner must be denied by the full contract. Stop on any unexpected success.

## Recovery and rollback boundaries

1. Freeze writers in the synthetic source. Record the migration digests, two object digests, policy version and intent count. Capture a custom PostgreSQL dump excluding session rows. Capture the fixture Storage volume separately with GNU tar and extended attributes. [Database backups omit object bodies](https://supabase.com/docs/guides/platform/backups). Both artifacts stay in memory for this rehearsal.
2. Remove the synthetic source. On a fresh isolated target recreate the local roles and restore with `pg_restore --exit-on-error`. Require zero carried sessions. Restore the separate file archive, compare the complete per-file digest inventory and start PostgREST. Issue fresh synthetic sessions and verify the two intents, current notice, owner bytes and foreign denial. If any assertion fails, discard the disposable target and investigate. Do not weaken RLS or import a real backup.
3. Only on that restored fixture, withdraw the singleton grant, verify session denial and private file denial, reinstate the exact fixture grant and recheck owner and foreign paths. This rehearses an access rollback. It does not rehearse a Vercel promotion, DNS change, hosted service restoration or database downgrade.
4. For a future authorized hosted failure, suspend intake and keep the last verified immutable frontend/backend pair and callback record together. Assess writes since the backup, deletions and migration compatibility. Prefer a reviewed forward fix. Any actual branch switch, hosted restore, access change or promotion requires separate approval. Never apply the fixture dump to a managed project. Keep public signup, recruitment and Production held. Use local synthetic replay for FINAL-13 until its own acceptance checks pass.

## Hosted consent regression for FINAL-13

**Hold uploads.** The isolated managed service returned previously fetched private bytes after consent became stale. Neither the active Preview nor its OAuth flow uses this bucket. Keep the lab paused. A future rerun requires fresh authorization, a confirmed free slot, budget headroom and a separate empty project. Do not apply these steps to a running Preview. Record only status codes, response cache classifications, byte counts and hashes.

1. Verify the organization, region, new unique project reference and empty inventory. Disable signup, anonymous access and manual linking. Require Auth settings to report disabled signup. Apply only 001 → 002 → 003 from [Inputs](../evidence/FINAL-05/README.md#inputs) with the migration tool. Compare stored statement hashes and confirm the bucket is private. Create two confirmed synthetic users without invitations. Sign in separately using the lab's ordinary password flow. Never reuse a real account or a privileged API key for user requests.
2. Follow `two_users` in the local probe as a protocol reference. Use HTTPS and the lab publishable key, the caller's bearer, PostgREST under `/rest/v1`, Storage under `/storage/v1` and the project's direct Storage origin for TUS. Reconnect at the confirmed offset. Use generated PDF bytes and RPC-returned keys only. Check each document ID against the caller's document. Expect key-only denial to differ by gateway. Require no file bytes in every negative response.
3. Read both own objects successfully through their authenticated URLs. Keep the two existing sessions. Change only the synthetic policy row from privacy-v2 to privacy-v3. Confirm both users report false, list no documents and cannot write or accept v2. Repeat each identical authenticated download, then use the normal attachment option. Require **every** read to fail until the matching profile accepts v3. Compare [the observed failure](../evidence/FINAL-05/README.md#hosted-synthetic-results). Confirm B's acceptance cannot release A. Check both own downloads after reacceptance and repeat mutual denial.
4. Sign out both, verify zero sessions, save the sanitized results and pause only the new project. Require independent verification of a reviewed delivery path that checks current consent on each request, including previously served bytes. A local pass cannot establish hosted cache behavior. FINAL-08/13 must also cover UI notice, reload, finalize and failure recovery before integration acceptance.
