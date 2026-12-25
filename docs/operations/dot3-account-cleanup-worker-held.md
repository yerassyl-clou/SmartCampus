# Held project-bound account cleanup worker (#140 continuation)

**Status: mock-executable candidate, not deployable or authorized for live
cleanup.** Standalone branch `integration/dot3-account-worker-held` from
`f603d40c48af8d5a81dfdbd0651a71b1c2a41cb6` (#140). Nothing here changes the
#140 application admission, existing `CleanupRepository`, account/privacy
UI, API, provider budget, hosted project or scheduler. No service credential
is read, installed, created or printed. The only runner requires a concrete
`httpx.MockTransport`; its credential header is deliberately synthetic and
cannot authorize Supabase. There is no real transport constructor, CLI,
route, scheduler, deployment/secret configuration, or automatic invocation.

## What is actually implemented

- `backend/app/data/account_cleanup_worker.py`: default-off, one-iteration
  mock runner. No caller-supplied owner/job/URL/bucket. The exact known
  production project ref is pinned in source; one fixed HTTPS origin serves
  native RPC, Storage and Auth. Request paths and bodies are checked;
  direct mock dispatch has no redirect, proxy, mutable base URL, cookies,
  implicit retries or HTTP-client URL logs. An arbitrary/non-mock HTTP
  transport is rejected. The simulated 5-second timeout extension is **not**
  a demonstrated physical-wire deadline.
- `database/supabase/operations/account_cleanup_worker_held.sql`: manual,
  separately reviewed held installer, NOT a migration. Checks `postgres`,
  explicit install intent/project, exact production-admission issuer, native
  retention/Preview exclusions and the exact #140 function bodies/owners/
  search paths. Checks these native preimages again on every worker proof.
  Installs a private authority table with **no row** (disabled by default),
  and private job-salted irreversible-attempt pins; no new app role, table
  access, service key or admission change. Only two new RPCs are executable
  by `service_role`: `account_cleanup_worker_next` and `_probe`. RLS and
  private-table ACLs remain restrictive. The owner-mounted authority needs
  the same exact project ref, full release SHA, worker artifact/identity pin,
  approval evidence pin, enabled state and valid time (no more than 24 h;
  at least 20 seconds remaining). A caller-supplied value alone is not proof.
  The witness is **not** independent evidence that the supplied SHA or
  artifact is the currently deployed executable, or that a future credential
  belongs to the project. Those attestations remain separate release gates.
- One due account `cleanup_jobs` row, AND its actual #140
  `account_lifecycle_jobs` marker, AND own target/owner equality, `not_before`,
  dynamic personal-window cutoff, no unresolved spending and eligible state
  (`pending`/`failed` or expired claimed) are needed. Course/document jobs,
  old account jobs without marker, other accounts, missing/expired/substituted
  leases and non-deleting active identities are not this worker's queue.
  Selection itself is not a lease; reuse existing atomic `claim_cleanup`.
  A two-claimer race permits one lease only. A `claimed` receipt must match
  the exact job/account, native-probed owner, new lease, canonical registered
  object list and private bucket. Never accept a forged completed receipt.
- Adapters reuse `CleanupRepository.process` and the existing native
  scope, Storage-absence, readiness, completion and failure RPCs. The worker
  proves current native authority/lease before each call, and exact account,
  object registration/provenance and at least 20 s native lease slack before
  a destructive mark. Native storage and Auth probes return only `held`,
  positively `absent`, or a positively acknowledged new `marked` attempt tied
  to the generated attempt token. Owner UUID is used **in memory** to match
  the native claim, not supplied by an app user or logged.
- For a positively present registered object, the held HTTP shape is
  `DELETE /storage/v1/object/smartcampus-documents` with `{"prefixes":[<exact
  canonical key>]}` (one exact key, no wildcard, empty prefix, batch or
  arbitrary path). A prior verified absent object is skipped even if another
  object in the same cleanup job remains. The fake `DELETE` response is not
  proof of absence. The existing native Storage verification must succeed
  for **all** recorded objects and the account-ready guard must prove no
  further objects or unresolved holds before Auth. Then native same-project
  `auth.users` absence skips Auth; positively present identity can mark
  one `DELETE /auth/v1/admin/users/<exact leased owner UUID>`, hard delete
  `{"should_soft_delete":false}`. No Auth admin list/get, soft-delete, owner
  from request, or raw response processing. ACK or 404 is not absence.
  Native current lease + ready + positive Auth absence is required before
  `complete_cleanup`, which verifies absence again and scrubs the existing
  receipt. Only then can the mock runner return `completed`.
- A mark is inserted atomically with the exact native held scope and lease
  before any irreversible mock request. The retained slot is salted by job
  UUID and stored as a digest, with stage/attempt token/time only, no raw
  object path/owner/credential. A positively pre-mark rejection can be
  re-evaluated once conditions are met. A lost marker ACK sends nothing,
  but a committed mark stays. After a lost DELETE ACK, **positive native
  absence** permits continuation without another DELETE. If the exact target
  remains present after a prior mark, HOLD for independent operator
  reconciliation; no automatic retry, mark refund or reset, including when
  the first request may never have reached Supabase. Failure leaves the
  existing job retryable for status/absence checks. Lease expiry does not
  erase attempts. Native completion scrubs the attempt pins; existing job
  receipt pruning handles its own retention. No new personal/gross provider
  debit, mutation of usage caps, or release of unknown accounting.

Threat boundary: the candidate confines *its own* service-role RPCs and
wire shape. A genuine Supabase secret/service-role credential is broad; it
can bypass RLS and may independently call existing legacy administrative
operations. This is not a least-privilege credential claim or protection
against someone possessing that credential. The narrow gate/ACLs and worker
artifact are necessary, not sufficient, for a live release.

## Official semantics checked 2026-12-25

- [Storage deletion guide](https://supabase.com/docs/guides/storage/management/delete-objects)
  requires the Storage API to remove objects, not direct database row
  deletion, which can orphan physical bytes. [Storage REST reference](https://supabase.com/docs/reference/self-hosting-storage/delete-a-bucket#delete-multiple-objects)
  documents the DELETE and `prefixes` body. Versioning may preserve prior
  versions after a delete; native metadata absence alone cannot certify
  physical bytes, backups, version history or unregistered/orphaned content.
- [Auth admin deletion](https://supabase.com/docs/reference/python/auth-admin-deleteuser)
  is server-only and supports hard deletion, not a browser service-role key.
  [Auth REST reference](https://supabase.com/docs/reference/self-hosting-auth#deletes-a-user)
  specifies DELETE by user UUID; the public [official SDK implementation](https://github.com/supabase/supabase-js/blob/master/packages/core/auth-js/src/GoTrueAdminApi.ts)
  confirms request body `should_soft_delete`. The exact managed gateway
  status/body semantics still require future synthetic validation.
- [Auth user management](https://supabase.com/docs/guides/auth/managing-user-data#removing-account-access)
  requires eliminating owned Storage objects before Auth removal. Hard
  deletion removes the user and refresh/session authority, but already
  issued access JWTs remain stateless until expiry. #140's session and
  tombstone checks must remain in force; check all managed entry points.
- [Signed upload URLs and account deletion](https://supabase.com/kb/troubleshooting/storage-uploads-continue-via-signed-urls-after-account-deletion-6be764)
  identifies pre-issued independent upload URLs/multipart sessions as an
  outstanding upload risk after an account is fenced. Prove the actual
  project's path, URL issuance/maximum lifetime, stale capability drain,
  S3 multipart status and object-version configuration. Do not assume text
  uploads or a native 48-hour personal-window cutoff alone proves this.
  No global key rotation, live Storage deletion or multipart action is
  authorized by this draft.

## Future owner-controlled activation gates (not executed)

1. Keep #140 new-account deletion disabled, with logout independent. Review
   exact combined SHA/CI and actual production operation/ACL/catalogue
   preimages. Independently verify the actual intended Supabase project ref,
   managed endpoint identity, issuer and no Preview/legacy crossover.
   Approve exact full application/native release and exact worker artifact,
   identity, isolated runtime and limited privileges. The witness digest
   must describe those immutable bindings plus owner authorization and
   privacy/retention decisions, not a guessed deployment or mutable env
   string. Establish independently authenticated deployed identity and
   credential-to-project binding before any real transport is built. No
   service credential should enter frontend, application route, log or
   public artifact. A separate explicit owner approval is required for
   any genuine secret handling or broad managed privilege. Review whether a
   tighter dedicated service gateway/role is feasible; never claim RLS
   confines a managed service secret. Prove this worker is the only writer
   for these account jobs; no legacy/admin/other worker may claim or erase
   targets outside this attempt fence. The two new RPCs do not revoke the
   existing broad legacy service-role grants. Failing to establish that
   boundary is a blocker, not a reason to relax the marker.
2. Prove all accepted jobs match reviewed #140 admission and project target,
   actual managed Auth/session/refresh cascade, all reachable storage/account
   paths, no late writes from signed upload URLs or S3 multipart sessions,
   object versioning/retention/backup handling and conservation of both
   personal-window and global gross/unknown receipts. Test actual
   same-identity re-enrollment only in an independently authorized disposable
   project, never on a real person. Establish managed physical-absence
   evidence (not merely metadata deletion), exact supported API responses
   and complete data/receipt scrub; audit existing logs and redaction of
   object/owner paths, request bodies, responses and secrets.
3. Separate later code review: implement a live server-only transport after
   approvals, proving fixed TLS/SNI/DNS/origin, no redirect or proxy,
   credential pinning and absolute/monotonic stage deadline (including DNS,
   connect, write, read, response and shutdown), substantially inside the
   native lease/authority margin. Recheck authority/proof immediately before
   physical dispatch; retain ambiguity if a pause/lease race crosses the
   wire. Do not describe the mock timeout as real. Prove managed Storage
   deletion and Auth hard-delete ordering and no duplicate dispatch/ACK
   races on synthetic isolated data. If exact physical proof cannot be
   obtained, remain held. No real transport or key in this candidate.
4. Only after independent owner review may a separate installer/activation
   apply the reviewed SQL to its verified project (no migration replay).
   Initially leave worker authority absent/disabled and app deletion gate
   closed. Owner enrollment/activation must present the exact release,
   worker and approval pins plus short validity; do not rebinding by merely
   changing a string. Require worker availability/readiness before exposing
   account-cleanup admission. The #140 app gate does not currently consult
   this new worker authority; a separately reviewed activation handshake
   or readiness gate is still required. Do not open new requests while the
   worker cannot process. Any scheduling/polling, hosted test, release or
   actual account deletion is a separate instruction, no scheduler here.
5. Unknown/marked-but-present dependency: hold exact job/attempt, retain
   accounting and investigate with separately approved managed evidence. Do
   not clear an attempt to make a retry appear new. A positively absent target
   can continue through existing native verification. If evidence establishes
   definite pre-dispatch failure and owner requests another irreversible
   attempt, design a separate audited, narrowly scoped reconciliation
   procedure; this candidate has no reset or operator bypass.

Rollback: close #140 new admission and disable/expire the worker authority;
no new markers. In-flight wire already admitted cannot be undone. Leave
accepted-account tombstones, sessions revoked, leases, job/attempt receipts
and usage records intact. A pending/uncertain job remains pending until
positive evidence and separately authorized drain/reconciliation. Do not
reactivate a deleting account, erase attempt fences, restore deleted content,
undo accounting, remove native guards or claim completion by API status.
A schema rollback would need an independently reviewed plan preserving all
pending/ambiguous proof; it is not automatic DROP/DELETE.

## Local evidence and reproducibility

`backend/tests/test_account_cleanup_worker.py`: actual mock request method,
path/body and response-shape assertions, disabled and wrong project/release/
worker/approval/issuer/role/lease/cutoff/Preview/preimage rejection, course/
document/legacy/foreign-storage rejection, non-200/redirect/404/unknown
handling, a real native #140 queue/claim race, mark and dependency lost ACK,
known absence, Storage-before-Auth ordering, unchanged other account and
provider gross, and terminal identifier/attempt pin scrub. Native SQL is
executed in the existing disposable PostgreSQL lab; the positive project
issuer row is **synthetic**, actual managed production-admission installation
and HTTP gateway are not tested. SQL Storage/Auth changes in the lab emulate
only the successful mock API side effects, not physical object erasure or
managed Auth behavior. No hosted request or real key is necessary.

Observed local result on the disposable PG17.12 cluster: **19/19 worker
cases passed**. Combined with existing #140 account/data-operations tests:
**33 passed, 1 skipped** (existing profile test requires the unavailable
Unix-socket fixture; the new worker and account lifecycle native tests ran
on the fresh loopback lab). The observed gross sample remains 1396 reserved /
92 actual; the previously settled synthetic 100/80 personal ledger entry
remains charged and anonymized after cleanup. No inference or hosted action.

Run the focused tests with normal local PostgreSQL binaries and project
Python environment:

```sh
python -m pytest -q backend/tests/test_account_cleanup_worker.py
```

The test suite's existing `account_lab` supports a fresh private loopback
cluster when Unix sockets are unavailable (`SMARTCAMPUS_ACCOUNT_TCP_TEST=1`,
random disposable SCRAM password; no external database DSN). This is a test
fixture only and must never be pointed at a hosted project.
