# EV-FINAL-05-05 · Cloud consent retest

**PASS for mediated delivery on the isolated Supabase Free project.** Operator Y · 18 Dec 2026 · UTC+05 · synthetic, internal · Python 3.12 HTTPS, no browser viewport. [Observed failure before this change](README.md#hosted-synthetic-results) · [Reproduction](../../product/DEPLOYMENT_RUNBOOK.md#hosted-consent-regression-for-final-13) · [Tested commit](https://github.com/yerassyl-clou/SmartCampus/commit/2738f5a5060a9527a715a1f204007aa7536a95a5)

Restored only the prior Frankfurt lab. Verified closed signup, exactly two confirmed synthetic profiles on privacy-v3, zero sessions, a private bucket, two objects and 001/002/003. Rotated only the synthetic passwords. No new account, plan, Google identity, Vercel route or shared environment change. Checked the same Free organization and $0/month project quote. Shared allowances consumed, invoice unknown.

## Deployment receipt

| Artifact at `2738f5a5060a9527a715a1f204007aa7536a95a5` | SHA-256 |
| --- | --- |
| 20261218161659_private_document_delivery.sql, local and stored statement | `30ada6b00046efa6c4b52b044770dcf0857648e5b4b68faa73750b807b420884` |
| private-document/index.ts | `436c3986ec9e309ba68bab29d96fbd6b4a14a5bd4970817e0965f726f07c3855` |
| private-document/handler.ts | `2de4025e8b9609952a7d6c881483ac75b445b42ec10673f037f45b4d857823c4` |
| Hosted private-document v1, ACTIVE, verify_jwt true, provider ezbr_sha256 | `6ea376ca9c793477c3bddc90d57ac843b315c3089b789fc9aa68e628649d34ad` |
| infra/deploy/check_private_delivery.py | `5986dc90751c4ae8cadc3e47f22d33be8080bafa61d9b0c5f49a28226cdc203e` |

Database 001–003 matched [the original hashes](README.md#inputs). No 004/005 on this lab. Each user signed in once using a separate ordinary password session. Kept the same bearer, endpoint and body per file across the switch. No refresh, cache-busting parameter, forced expiry, purge or object replacement. Each pair consists of A's 10,000,000-byte PDF and B's 1,024-byte PDF, byte-compared against the [same fixtures](README.md#inputs). The previous pair survived pause and restore. The new pair used TUS resume at 6,291,456 and ordinary POST 200 respectively.

## Sanitized observations

| Time +05 | Condition | Owner A | Owner B |
| --- | --- | --- | --- |
| 21:23:09–21:23:16 | Previous objects, v3 current | 200 exact | 200 exact |
| 21:23:16–21:23:30 | New objects, two successive passes | 200 exact twice | 200 exact twice |
| 21:23:39.967567 | Updated only the policy row to privacy-v4, two sessions still live | stale | stale |
| 21:23:40–21:23:47 | Same new requests, then previous pair, then new again | 403, 0 bytes ×3 | 403, 0 bytes ×3 |
| Before 21:23:54 | Current consent false, attempts to accept v3 | 400 stale | 400 stale |
| 21:23:54–21:23:59 | Only B accepted v4 (204), both pairs | 403, 0 bytes ×2 | 200 exact ×2 |
| 21:23:59–21:24:10 | A accepted v4 (204), both pairs | 200 exact ×2 | 200 exact ×2 |
| By 21:24:24 | Logout 204 for both, same tokens and new objects | 403, 0 bytes | 403, 0 bytes |

All ten pair checks required no-store and no Location. All 20 cross-user attempts returned 403 with no body. Direct authenticated and attachment GETs were denied throughout. For both new keys, signing and anonymous reads returned 400 NoSuchKey and public GET returned 400 NoSuchBucket. Anonymous function request returned 401. Sampled successful and post-logout responses showed private, no-store, max-age=0 and CF-Cache-Status DYNAMIC.

At 21:24:24 provider counts were two users, zero sessions, two v4 profiles, four objects and four intents. Only sanitized statuses, hashes and counts retained. No token, password, file path, provider access link or user record is included.

## Limits and review

This confirms subsequent requests through the corrected path using the exact same two sessions issued for this run, including access to both pre-existing and newly uploaded objects. The prior run's tokens were discarded. We did not replay them or purge a CDN. A legacy authenticated or signed URL cached before cutover may remain usable until drained. See the [transition controls](../../product/DEPLOYMENT_RUNBOOK.md#cutover-and-containment). Previously downloaded local copies are outside server control.

The active Preview has no file-serving feature. No browser UI, finalization, independently witnessed acceptance or managed singleton deployment is claimed. The separate local PostgreSQL test exercised 005, the delivery policy, version change, reacceptance and session withdrawal. Two Deno tests covered invalid and foreign keys and a policy switch during fetch. Hosted advisor warnings before and after the run concerned leaked-password protection and authenticated definer functions. No new definer or privilege grant was added. Review the built-in service credential boundary before integrating.

**Teardown verified at 2026-12-18T21:26:27+05:00.** Only the authorized lab was paused. The provider inventory showed INACTIVE for that project and ACTIVE_HEALTHY for the existing Preview.
