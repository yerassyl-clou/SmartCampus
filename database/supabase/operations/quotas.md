# Workspace quota rollout

1. Record the current API URL, frontend deployment, active schema versions, Almaty receipts and dispatch totals. Check the two quota functions in public and smartcampus_private. For rehearsal only, strip the standalone outer BEGIN and COMMIT from each migration and rollback_quotas.sql. Run the three bodies in that order in one transaction and end it with ROLLBACK. Compare function bodies and grants to the baseline.
2. Apply chat_dispatch, then personal_uploads in protected Preview. The API role must already exist on upgrades. Fresh installations run preview_api.sql after the migrations. A rejected or skipped selection does not require a new ledger row. Old registered settled rows with zero tokens and a local or skipped outcome are excluded. Positive usage, holds and uncertain dispatches stay charged. Historical rows are preserved.
3. Deploy the API and pin its URL in the frontend on the same revision. Verify the usage endpoint as an admitted student. Replays use the same Idempotency-Key. Check local answers and the provider boundary across rolling minutes, personal upload admission across courses, retries and processing times. Keep the 4/minute general-search guard and the independent provider budgets. The next admitted chat marks registered sends older than three minutes as uncertain, retaining the full reservation. Never resend automatically.
4. Promote only after Preview acceptance, review and CI. The 15 daily starts share up to 150 processing attempts with all students. Each new transfer needs 10 MB free within the 40 MB personal and 700 MB shared accounting limits. Five documents fit in one course. Keep the OCR worker and concurrency unchanged.
5. To roll back, restore the old frontend and API pin, drain new requests and undo the CPU rollout first, then apply rollback_quotas.sql as the database operator. Keep both ledgers. The old policy may refuse further questions or uploads until midnight. Verify the old health revision, current consent checks, function bodies and retained totals. Use a new forward migration for any subsequent rollout.

## Processing CPU

Rehearse processing_cpu_budget and rollback_processing_cpu.sql together before applying the forward migration. Verify that only production contains smartcampus_private.production_admission. Apply SQL before the API. Old workers conservatively retain the entire hold. Restore the old API and frontend and drain new workers before SQL rollback. Keep receipts and columns through rollback. The restored 40-attempt limit may block further processing today.

Over 720 hours plus two minutes of overlap, production reserves up to 7,200 CPU seconds and Preview 1,200. This leaves 6,000 of the team's 14,400 seconds for existing usage, other functions and estimation error. Count pre-rollout attempts toward the daily ceiling. Check team usage before rollout and monitor it separately. Do not duplicate these allocations on additional projects. Stop rollout if shared usage threatens the reserve.

Each lease holds 125 seconds. Reconcile successful and failed parses once with process and child CPU plus 35% and 1.25 seconds for overhead. Missing samples and abandoned leases retain the hold. The ledger estimates ingestion costs only. Compare against Vercel function-invocations functionCpuTimeMs, including transfers and refreshes. It cannot enforce a team-wide billing cap. Exhaustion can occur below 150 and persist across midnight. Keep the free plans and the worker timeout unchanged.

Overlapping workers can count the same CPU twice. Settlement may exceed the hold. Charge the full estimate and refuse new starts until the rolling window has room again.

## Syllabus chat admission

Apply the additive syllabus_window migration before deploying the API. The
server routes structured plans to a separate rolling 60-second window with
60 starts across the workspace and 6 per signed-in owner across all courses. Two independent local search slots
queue requests for up to three seconds per lock.
A new start counts even when the requested field is missing. Idempotent
replays do not count. General searches keep start_chat() at four per minute,
including searches that find no eligible quote. The external ledger, daily
limits, two in-flight sends and token reservations are unchanged.

Rehearse with SC_CHAT_LOAD=1 sh tools/closed_stage/rehearse.sh after the
usual closed-stage build. The test uses an isolated Unix socket, 50 synthetic
identities and a barrier. Check all 50 responses and their individual sources,
both quota boundaries, expiration, replays and zero external sends.
Never run that workload against a hosted database.

Restore the previous API and its frontend pin for a code rollback. The old
API ignores the new table. Only after draining new requests and waiting
a minute, rollback_syllabus_window.sql can remove the short-lived window
and function. Reapply via a new forward migration if required.
