# FINAL-05 verification log

18 December 2026 · Asia/Almaty · Internal, sanitized · FINAL-13 input · v2.5.2

**Latest result.** [EV-FINAL-05-05](CONSENT-RETEST.md) passed on the isolated cloud lab. The failure below is the pre-fix baseline. The historical local probe runs 001–005 and does not exercise the new delivery function.

## Hosted synthetic results

**EV-FINAL-05-04 · FAIL on revocation of previously read bytes.** Supabase Free, Frankfurt, new isolated project with no Vercel connection. macOS HTTP client, Python 3.12, no browser viewport. Application SQL from `80816c6b8e8c8d04954eed3ee798c4ad9d15fabc`. Started with zero users, buckets and objects. Verified registration disabled in the UI and via Auth settings before provisioning. Only 001/002/003 applied. Each stored statement digest matched [Inputs](#inputs). No singleton contract or Google identities here. Two dashboard-created confirmed synthetic users signed in independently with passwords. HTTPS requests used the lab publishable key and ordinary user bearer tokens. Only the setup, aggregate checks and fixture version switch used administrative access.

| Case and required outcome | Observed in order |
| --- | --- |
| Both accounts blocked before consent, then active individually | PASS. Both sign-ins 200, consent false. Create 403 verified_consent_required, v1 acceptance 400 consent_version_not_current, privacy-v2 204, consent true for each. |
| Private bucket, own intents only | PASS. Private, 10,000,000 bytes, PDF/DOCX. Each created one course and document via existing RPCs. 10,000,001 reservation 400, valid reservation and replay 200 with identical result. Documents returned exactly the caller's ID. Both cross-writes before upload returned 400 AccessDenied. |
| Type, size, ordinary and resumable transfers | PASS. text/plain 400 InvalidMimeType, 10,000,001 bytes 400 EntityTooLarge. B sent 1,024 bytes with ordinary POST 200. A used direct Storage TUS POST 201, PATCH 204, new HEAD 200 at 6,291,456 and PATCH 204 to 10,000,000. Both owner reads 200 with exact fixture bytes. |
| No foreign, anonymous or public bytes | PASS for both objects. Other user and key-only request 400 NoSuchKey, public route 400 NoSuchBucket. The local assertion for key-only InvalidRequest **failed** against the hosted response. Checked the hosted denial separately. |
| Switch only fixture policy to privacy-v3. Block both existing sessions until each accepts | **Mixed.** Both consent checks false, document lists empty, create 403 and v2 acceptance 400. **FAIL** on unchanged authenticated object URL. A still read 10,000,000 bytes. Repeating with request Cache-Control no-cache gave both owners HTTP 200, exact bytes, CF-Cache-Status HIT, response Cache-Control private, no-cache. Download-as-attachment requests for both returned 400 NoSuchKey with BYPASS. Cache correlation observed. Cause, scope and lifetime unknown. |
| Accept separately, recover own bytes only, sign out | PASS. B accepted v3 and recovered attachment access while A remained unconsented. A accepted v3. Both acceptances 204, current checks true, attachment reads 200 byte-exact, other user 400 NoSuchKey. Both logout calls 204. At 2026-12-18T21:00:03+05:00 provider counts were two users, zero sessions, two current profiles, two intents, two objects. |

The lab was paused after saving these results. At 2026-12-18T21:01:59+05:00 the provider list showed INACTIVE for the lab and ACTIVE_HEALTHY for the existing Preview. No plan change or deletion. Recheck remaining quota before future work.

At this checkpoint the delivery failure blocked hosted private files. Do not treat a different URL or a client cache directive as a fix. No cross-user disclosure was observed. See [runbook](../../product/DEPLOYMENT_RUNBOOK.md) for retest and containment.

## Inputs

**EV-FINAL-05-01 · Protected workspace.** Operator readback 2026-12-18 20:43–20:50 +05. No real file or identity sampled. Git, Vercel deployment records, dashboard aggregate meters and database counts are summarized in [CLOUD_GATES](../../product/CLOUD_GATES.md). Expected matching protected Preview pair. Both READY on main, three unauthenticated requests redirected (302 at 20:50:07). No access token supplied. [Runbook with deployment IDs and commands](../../product/DEPLOYMENT_RUNBOOK.md). API and terminal measurements have no viewport. The [historical OAuth configuration](../FINAL-05-OAUTH.md) and [#74 merged Chrome result](https://github.com/yerassyl-clou/SmartCampus/pull/74) cover the authorized real-owner case. [Prior CI](https://github.com/yerassyl-clou/SmartCampus/actions/runs/50315659678) ran against `0e30f79c9f99abc0b815058df1f80ad0b95ffe5e`. Browser viewport and exact prior login time unrecorded. No rerun.

Run `shasum -a 256 database/supabase/migrations/00*.sql infra/deploy/verify_final05.py` at `452ada7a0ac776cb03877a2a3f090426cd663d41`. SQL identical to the application baseline. Only 001/002 are common to both hosted projects.

| File or synthetic content | SHA-256 |
| --- | --- |
| 001_workspace.sql | `11cd1b71ec7406db7be6aebcc809ba8b213821bba5f036ae4f86f952b035f887` |
| 002_grants.sql | `5d4164198bcb575143b18a59ee240e423ee77bdbabbbdbe83b40b393d4bf0d19` |
| 003_uploads.sql | `e7308b0987cc3b5ef79a3b9c2f86f6c270bb96dda68d4d2c9188d0649af69e1c` |
| 004_workspace_session.sql | `a339e12667c6cb93d944859ed446bfb17abcb49dd1de3131f6d7c2eb14efcb7e` |
| 005_workspace_session_rls.sql | `b078431c53b549577cb2f2aba862dc414582a0ee153122b688f818a7eb72d96e` |
| verify_final05.py | `53bad60935494da12edef155fd5422d360a36901194d24800db6bd7bf5053d27` |
| A · generated 10,000,000-byte blank PDF | `247b9528b55b7350e424baf250c6e4d1f48f85361da1ab5a94e9702bd23bbd1e` |
| B · generated 1,024-byte blank PDF | `a36ae87e57cffd2cfb29bd1cd7397dfba60e546297e31bb0ae44ad1704835bd0` |

## Local results

**EV-FINAL-05-02 · PASS.** 2026-12-18T20:49:27+05:00, `python -m pytest backend/tests/test_v2_ingestion.py -q --disable-warnings` passed 16 tests. At 20:50:01–20:50:24 +05, `python infra/deploy/verify_final05.py` passed on Docker Desktop 29.1.2 ARM64, Python 3.12, pypdf 6.21.4. PostgreSQL 16.16, PostgREST v12.2.3 and Storage v1.98.7, pinned by digest. Operator, local services only, no viewport. The probe generates all content and temporary sessions. [Replay instructions](../../product/DEPLOYMENT_RUNBOOK.md#disposable-rehearsal).

* Expected the protected schema plus 003 to require consent even for an active owner. Confirmed before/after acceptance, second session access, TUS offset 6,291,456, second owner denial, version lockout and recovery.
* In 001–003 both owners passed the same reservation, MIME, limit, isolation and byte checks as the hosted run. Key-only denial was 400 InvalidRequest. After 004/005 only A retained access. Both A sessions lost private access on v3, recovered after acceptance and only the revoked session lost access on revocation. Local services omit the hosted cache.

**EV-FINAL-05-03 · PASS.** Same run and inputs. Expected fresh restoration with no inherited sessions, files preserved and reversible admission. The synthetic dump was 256,083 bytes, separate object archive 10,035,200 bytes. Restored after source removal, compared the entire file inventory, found zero sessions, two objects, two intents and policy v3. Fresh owner and non-owner checks passed. Withdrawing the grant denied session and file access. Reinstatement restored owner-only access. Three disposable stacks removed. A second replay from 21:01:29 to 21:01:47 +05 passed the same checks and 16 ingestion tests. The dump size varied to 256,069 bytes, with identical object content.

Only synthetic documents generated for this task were used. Repository readers may reproduce the local fixture. Provider inspection requires operator rights. No public viewer access, approved screenshots, raw records, credentials, token-bearing links, dumps or production evidence are included.
