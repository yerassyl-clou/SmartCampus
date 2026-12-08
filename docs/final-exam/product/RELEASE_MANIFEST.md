# FINAL-17 · Release decision and operator runbook

**HOLD · 8 December 2026, Asia/Almaty.** The two public aliases serve the static message “This service is not open to the public.” Both return HTTP 200 with no-store and noindex. Their health paths return 404. A protected synthetic Preview is available for internal checks through [FINAL-05](https://github.com/yerassyl-clou/SmartCampus/pull/52). Public release SHA, live workspace URL, release approval, recovery timestamp and pilot observation start are pending. The team targets 14 December subject to the checks below.

| Release input | Evidence required by the operator | Current decision |
| --- | --- | --- |
| Accepted build | FINAL-13 exact UI, API, schema and config, then independent FINAL-14 verdict on that same build | Open [qualification review](https://github.com/yerassyl-clou/SmartCampus/pull/58) |
| Signup and scope | Approved processing, data locations, access/deletion and retention, eligible verified Google identity, signed mode decision | Public signup held |
| Private workspace | Surviving login, durable owned course and file, resumable 10,000,000-byte upload, grounded citation, deletion with two authorized test identities | Fixture and partial hosted evidence |
| Budget and operations | Current per-provider headroom, lower app admission ceilings, durable per-request quota reservations, no paid resources | Free plans observed. Provider call and account-headroom verification outstanding |
| Recovery | Exact previous frontend/backend/config, tested database and private-object restoration and post-recovery service smoke | Prior static pair pinned below. Local PostgreSQL rehearsal only |
| Pilot measurement | Protected dashboard/export, no test events in cohort, same snapshot ID and cutoff across surfaces | Pending FINAL-09/12/18 |

## Release mode decision

Record the selected mode, approval and observed checks. Apply the [published release states](../AGENT_PLAYBOOK.md#privacy-legal-release-gate-and-post-exam).

| Decision | Acceptance checks |
| --- | --- |
| Workspace GO | Verify operator authority, processing and data-location approval, external Google OAuth, private account boundaries, upload and recovery, approved inference, quota accounting, and privacy and deletion. Verify the owned workflow and protected pilot instrumentation at the qualified revision before opening the observation window. |
| Public demo GO | Verify approval for public synthetic hosting, notice and logging. Check guest course, syllabus, deadline, cited example and replay. Confirm the build disables real signup and personal upload and that private API and storage paths enforce the synthetic release mode. Record pilot metrics as unavailable. |
| Hold public deployment | Keep the public holding deployments when neither public mode qualifies. Use the protected synthetic Preview for permitted internal QA and verify the offline demo for defense use. |

## Operator sequence

1. On the release day, record the immutable candidate and prior deployment IDs, config revision, mode, schema version, UTC and Almaty time, reviewer verdict and the person granting release authority. Recheck that the staging SHA and schema match the qualification report.
2. Verify file and DB recovery separately on a permissioned destination. Record elapsed time, counts, checksums and reopening of an owned fixture with the same actor. Confirm that backward compatibility covers the old app and any writes made since backup.
3. Read provider quotas before enabling an approved workload. Capture counts and status classes only. Establish a baseline for direct/proxied health, response time and error rate at a timestamp. For workspace, check login-to-private-upload-to-cited-answer, then logout and reopen. For public demo, exercise the guest path and the synthetic mode gates. Recheck the applicable quota, error baseline and aggregate exclusions afterward.
4. Only after a mode-specific GO and separate operator release approval, publish the qualified pair. Verify HTTPS, deep links, cache and the applicable account boundaries and OAuth callback. Record the exact live URL, release SHA/time and rollback target. If a gate fails, retain the holding page and record the cause and owner. Outreach and the pilot observation window start only in the approved workspace production mode.
5. During the pilot, review availability and errors, Auth failures, parse queue/backlog and cleanup age, DB/storage/egress and Groq allowance before each observation and after changes. Hold affected intake on lost durable accounting, exhausted budget, private-file access failure or uncertain ownership. Log fixed event names, aggregate counts and deployment identifiers. Keep prompts, file content, tokens and identities outside evidence.
6. For rollback, stop affected intake, record the last good IDs and recovery point, switch only under explicit operator authority and re-run the same baseline on the restored revision. Reconcile intervening writes before any data recovery. No release-level rollback rehearsal has been recorded.

| Existing Production fallback | Immutable holding deployment |
| --- | --- |
| [Frontend holding page](https://smartcampus-frontend-mauve.vercel.app) | `dpl_5ZteGYuGMKYDv7wUPYU5Ba5LxK63` |
| [Backend holding page](https://smartcampus-backend-iota.vercel.app) | `dpl_HLozRerXctNoHAZUquV6dJA4gjz3` |

The public fallback contains only the static page. Protected Previews use separate immutable URLs. Vercel Hobby Instant Rollback applies to eligible Production deployments. Preserve the existing fallback before any future promotion. [Vercel rollback documentation](https://vercel.com/docs/instant-rollback)

## Exam product file

Build the team-selected `05-smartcampus-product.zip` only from the selected revision. Verify a clean extract, run the documented starts, then record its SHA-256, the actual qualified link and the accessible offline demo from FINAL-20. A rehearsal ZIP may be built locally from accepted main while the final revision and examiner access remain pending. Publish only the verified final artifact in the submission directory.

On 8 December the [trial packager](../../../infra/release/build_trial_zip.py) exported 49 files from `6c328b24f77e54f4e4efc0d520d1ce973510ac78`. Two archives matched SHA-256 `33d98d2b9a26b5cd9a3b645bd0399ab3831066a8f1d7d010078013e57bc65d83`. Clean extraction, fictional seed (3 courses, 6 deadlines, 6 documents), local API health and deadlines (HTTP 200), dependency install and frontend build passed. npm reported one moderate and one high dependency advisory. These checks support archive preparation. The candidate ZIP for the exam still requires the qualified revision and reviewed live and offline access links.
