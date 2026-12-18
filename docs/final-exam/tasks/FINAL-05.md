# FINAL-05 · $0 deployment, OAuth and release authority

**14 December update · F05-STAGE-01.** Local rehearsal, backup verification and restoration now use the same reviewed migration revision, file order and SHA-256 digests. The four-migration baseline and a five-migration synthetic candidate both passed schema and data recovery in disposable PostgreSQL clusters. Hosted acceptance remains open for the reviewed schema, private Storage, durable session adapters, authorized Google sign-in, owner-only object access and isolated hosted database and object recovery. [Local results and exact commands](../evidence/FINAL-05/postgres-candidate-restore-2026-12-14.md)

**11 December update.** Ordinary Vercel-authenticated Chrome reached the FastAPI health, readiness and unauthenticated application session responses through the exact protected synthetic rewrite. The [routing evidence](../evidence/FINAL-05/protected-routing-2026-12-11.md) pins the corrected frontend and existing backend. F05-STAGE-01 remains open for hosted schema, private Storage, OAuth and backup recovery.

**8 December update.** The protected synthetic Preview and restored Free Supabase project are available. The exact callback, deployment pair, permissions, prior revision and outstanding service checks are in the [current operator readback](../evidence/FINAL-05/preview-2026-12-08.md). F05-STAGE-01 remains open. The November observations below describe the previous pair.

Owner: Yerassyl. Acceptance, reviewer disposition and merge belong to the separate Reviewer session. Scope C05.1, C07.1/3/4 and C08.1/4. See the [ClickUp task](https://app.clickup.com/t/z8q7hby8dm). Approved execution baseline `34275e2a8ffcc0378efb74e5f20200334a1e421c`; FINAL-01 accepted integration `6a5798d1a398b2512b9809e0e3b96fc14377a0b4`. Original owner due 26 November 14:00 Almaty, original acceptance 15:00, both elapsed. Independent preparation resumed after integration on 26 November. Actual human and agent-only minutes are unknown; planned owner effort 125 minutes. Acceptance is pending.

- [Preliminary contract](../product/INFRA_PRELIMINARY.md), [release and account gates](../product/CLOUD_GATES.md), [deployment and rollback runbook](../product/DEPLOYMENT_RUNBOOK.md), [handoffs](../handoffs/FINAL-05.md), [activity](../activity/FINAL-05.csv), [contribution](../contributions/FINAL-05.json).
- The `infra/deploy` JSON templates and `infra/environment/final-05.env.example` document proposed isolated configuration. The repository runtime continues to use its existing configuration.
- [Local evidence](../evidence/FINAL-05/checks.json) covers template structure, credential-free synthetic defaults and local runtime observations. Hosted HTTPS, effective Vercel limits, redirect enforcement, test-account login, log redaction and deployed migration/restore remain unverified. Actual approved charges are unknown. Only $0 operation was authorized.
- The dated FINAL-01 acceptance is in [PR #50](https://github.com/yerassyl-clou/SmartCampus/pull/50) and the [status ledger](../STATUS_LEDGER.md). The prior connector limit was cleared. The verified Yerassyl connector synchronized FINAL-01 to Done and FINAL-05 to In Progress. Open FINAL-01 portfolio evidence stays in the ledger.

## Slides 14–15

**On slide:** “Supabase Free preview verified in Frankfurt. Public signup is disabled. The application remains in local synthetic mode while protected hosting and Auth are verified.”

**Speaker notes:** “The team can validate the interface without signing in to cloud providers. Before deployment, confirm the exact account plan, locations, remaining limits and environment separation. Prove rollback in isolated preview and keep registration held until the authorized release decision.”

**Visual:** Use the gate table and the synthetic routing and rollback sequence in the runbook. Actual console imagery requires a permissioned redacted capture.

**AI disclosure:** Codex drafted provider documentation comparisons, deployment templates and evidence. The owner retains authority for cloud changes and release.

## Continuation evidence

[Provider console readback and HTTPS probes](../evidence/FINAL-05/cloud-readback.md) record the saved signup hold, quota observations and blocked first-deployment path. Both Vercel Hobby projects now have static Production holding pages and protected Preview deployments. Direct and proxied health are verified. Supabase has one exact Preview callback. Groq Free and a synthetic API request are verified; the sensitive key is stored for backend Preview only.

Local verification on continuation: Python 3.12 backend suite passed 129 tests with one dependency warning; frontend `npm ci && npm run build` passed. JSON, CSV, relative Markdown links and `git diff --check` passed. PR #52 remains a draft pending accepted PKCE, schema/private Storage, authenticated response cache evidence and migration/rollback smoke. See [hosted evidence](../evidence/FINAL-05/hosted-checks.json).
