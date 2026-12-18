# FINAL-05 · Protected synthetic routing, 11 December 2026

**11 December, Asia/Almaty (UTC+05:00).** The protected rewrite passed from the operator's normal signed-in Chrome session. This evidence covers the named synthetic Preview and the transport correction in [F10-PREVIEW-01](https://github.com/yerassyl-clou/SmartCampus/pull/54#issuecomment-7530933742). F05-STAGE-01 remains open for the hosted service gates below.

## Candidate and deployment

| Input | Pinned revision or endpoint |
| --- | --- |
| Candidate | Local merge `686055f27b0b4878506396199f2a56be7ffb57ae`, tree `69dbf5157ec3b7b83ce7630b36af9e757464074f`. Reproduce the tree with `git merge-tree --write-tree 8b226658f1470b53ce75b96f2327a37b5ff28449 fdb250eddc958aa2911a12a9c5cc89cbcb731b33`. |
| Frontend input | [FINAL-10 #54](https://github.com/yerassyl-clou/SmartCampus/pull/54) `8b226658f1470b53ce75b96f2327a37b5ff28449`, integrated frontend subtree `1d4872129d945a03e2b2f79080d17fecf616ffb1`. |
| API and QA stack | [FINAL-14 #58](https://github.com/yerassyl-clou/SmartCampus/pull/58) `fdb250eddc958aa2911a12a9c5cc89cbcb731b33`. Backend subtree `fa86d322b3e2589fdb47c0f7047f861f190bbcb7` matches the previously deployed `12266c1197ecb439523e9370e04e56825ca2c75e`. |
| Frontend Preview | [Exact demo](https://smartcampus-frontend-ce3j7g8b9-yerassyl-clous-projects.vercel.app/demo), `dpl_DUuLPun9wmUeSdhzQEoRtBTGhQrw`. Vercel reported `READY`, Preview and zero assigned aliases. |
| Reused backend Preview | [Exact readiness](https://smartcampus-backend-2lzhi9t8c-yerassyl-clous-projects.vercel.app/api/v2/ready), `dpl_nRM9E482eht9KLkwPvLcuBhtQHYP`. Same `READY` Preview from the [8 December candidate](preview-2026-12-08.md). |

Export the whole tracked `frontend/` tree from the candidate, then render `frontend/vercel.json` from the [existing template](../../../../infra/deploy/frontend.vercel.template.json). Set the first rewrite destination to the exact backend origin above plus `/api/:path*`. Keep the prior API and SPA rule order and cache/referrer headers. Set the per-deployment build command to `VITE_APP_MODE=public-demo VITE_RELEASE_MODE=synthetic npm run build`. The resulting config SHA-256 is `2d27d474e72cd43d4c70c1f92bf7cb088c321c2872af88d4775983727bacc8c6`. Vercel's source file listing matched all 74 submitted file digests, including that config. The build fetched all 74 files and completed Vite. The same existing Hobby team owns both projects and Vercel Authentication is enabled on both.

## Acceptance observations

On the new frontend's `/demo` page in ordinary Chrome, the signed-in operator issued three relative GET requests with `credentials: 'same-origin'`, `cache: 'no-store'` and `redirect: 'error'`, using the existing browser session and no application bearer. The same browser also loaded the exact backend's direct readiness endpoint.

| Request | Observed |
| --- | --- |
| Relative `/api/v2/health` | HTTP 200, FastAPI `application/json`, `ok` and `public-demo`, `Cache-Control: no-store`. |
| Relative `/api/v2/ready` | HTTP 200, FastAPI `application/json`, `demo_only` and `public-demo`, `Cache-Control: no-store`. |
| Relative `/api/v2/session` | HTTP 401, FastAPI `application/json`, `error.code = session_required`, `Cache-Control: no-store`. |
| Signed-out browser and edge requests | A fresh Chromium context with zero initial cookies visited `/demo` and `/api/v2/health`. Each navigation returned 302, then 307 at `vercel.com/sso-api`, and reached the Vercel login page. Separate no-cookie HTTPS requests returned 302 on all three frontend API paths with `no-store, max-age=0` and `X-Robots-Tag: noindex`. |
| Cross-origin workspace and direct Storage/TUS | The pinned local Chromium transport regression sent the fixture cookie on relative and explicit same-origin reads and omitted it on a separate API origin. The local Storage/TUS fixture rejected any cookie and passed at 375 and 1440 px. Both runs resumed the same 10,000,000-byte PDF from offset 6,291,456 and verified the final SHA-256. |

All 22 existing frontend service tests passed on the integrated tree. The signed-in checks used the operator's existing Vercel browser session and the exact deployment hostname. Local cookie and Storage checks use loopback fixtures. Hosted private Storage remains pending.

## Handoff and rollback

Keep the named 11 December Preview as the synthetic routing candidate for [FINAL-13](https://github.com/yerassyl-clou/SmartCampus/pull/62). If it regresses, withdraw that frontend URL and use the [8 December immutable frontend](https://smartcampus-frontend-5mg0ugyo1-yerassyl-clous-projects.vercel.app/demo) with the same existing backend for the earlier synthetic baseline. Retest ordinary browser health, readiness, session denial and anonymous protection if exercising that fallback. Further legacy and recovery steps remain in the [deployment runbook](../../product/DEPLOYMENT_RUNBOOK.md).

The Supabase callback still belongs to the 8 December frontend. The 11 December synthetic Preview keeps application sign-in held. Hosted OAuth requires accepted dependencies, an approved callback and test identities. Reviewed schema and private Storage, the durable workspace/session adapter, and a verified hosted backup and isolated restore remain gates. Leave F10-ADAPTER-01 open pending service-backed qualification. [Vercel protected rewrite behavior](https://vercel.com/changelog/deployment-protection-now-supports-protected-rewrites)

The 11 December read-only Supabase check returned `ACTIVE_HEALTHY`, zero migrations, zero public tables, zero Auth users or sessions, and zero Storage buckets or objects. Exact producer revisions for [#43](https://github.com/yerassyl-clou/SmartCampus/pull/43), [#55](https://github.com/yerassyl-clou/SmartCampus/pull/55), [#56](https://github.com/yerassyl-clou/SmartCampus/pull/56) and [#57](https://github.com/yerassyl-clou/SmartCampus/pull/57) remain `90d41244`, `6167dcce`, `abb18bf2` and `a24ea7cb`. The prior schema/RLS and grants findings, API-contract gaps, durable store and provider/persistent-chat gates still apply. The known-revision migration preflight is recorded separately in the earlier runbook.
