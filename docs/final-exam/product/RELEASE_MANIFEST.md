# FINAL-17 · Release decision and operator runbook

**HOLD · 14 December 2026, Asia/Almaty.** The release checkpoint passed without a Workspace or Public Demo GO. Keep the existing public holding deployments. The latest protected routing evidence is dated 11 December. Relative health returned `200 ok`, readiness returned `200 demo_only`, and session without an app bearer returned `401 session_required`. The public release SHA, live URL, operator approval, workspace recovery timestamp and pilot observation start are pending. [FINAL-05](https://github.com/yerassyl-clou/SmartCampus/pull/52) · [FINAL-13 staging evidence](https://github.com/yerassyl-clou/SmartCampus/blob/3b20c2af6f12b0686ad5da47298a93b5658a3a79/docs/final-exam/product/STAGING_MANIFEST.md)

| Release input | Evidence required by the operator | Current decision |
| --- | --- | --- |
| Accepted build | FINAL-13 exact UI, API, schema and config, then independent FINAL-14 verdict on that same build | Protected synthetic integration only. #43 and #55–57 supply no accepted service stack. #54 `effc821` and #60 `5c18a07` passed local fixture checks together with #58. The combined interface remains unqualified for hosted use. FINAL-14 `fdb250e` recommends HOLD. [Qualification evidence](https://github.com/yerassyl-clou/SmartCampus/blob/fdb250eddc958aa2911a12a9c5cc89cbcb731b33/docs/final-exam/quality/TESTING_REPORT.md) |
| Signup and scope | Approved processing, data locations, access/deletion and retention, eligible verified Google identity, signed mode decision | Public signup held |
| Private workspace | Surviving login, durable owned course and file, resumable 10,000,000-byte upload, grounded citation, deletion with two authorized test identities | Accepted schema, durable adapters, private Storage and authorized Google OAuth remain pending. Owned service journeys still need verification. |
| Budget and operations | Current per-provider headroom, lower app admission ceilings, durable per-request quota reservations, no paid resources | Free plans observed. Provider call and account-headroom verification outstanding |
| Recovery | Exact previous frontend/backend/config, tested database and private-object restoration and post-recovery service smoke | Static Production fallback and protected synthetic Preview rollback are documented. Hosted workspace and private-object restoration still require rehearsal. |
| Pilot measurement | Protected dashboard/export, no test events in cohort, same snapshot ID and cutoff across surfaces | Live analytics unavailable. Pending the authorized workspace release and accepted FINAL-09/11/12 sources. |

## Release mode decision

Record the selected mode, approval and observed checks. Apply the [published release states](../AGENT_PLAYBOOK.md#privacy-legal-release-gate-and-post-exam).

| Decision | Acceptance checks |
| --- | --- |
| Workspace GO | Verify operator authority, processing and data-location approval, external Google OAuth, private account boundaries, upload and recovery, approved inference, quota accounting, and privacy and deletion. Verify the owned workflow and protected pilot instrumentation at the qualified revision before opening the observation window. |
| Public Demo GO | Verify independent mode-specific qualification and operator approval for public synthetic hosting, notice and logging. Check guest course, syllabus, deadline, cited example and replay. Confirm the build disables real signup and personal upload and that private API and storage paths enforce the synthetic release mode. Record pilot metrics as unavailable. |
| HOLD | Keep the public holding deployments. Use the protected synthetic Preview for permitted internal QA and the offline prototype for defense preparation. |

## Release checklist

- [ ] Record FINAL-13's accepted candidate and FINAL-14's independent verdict for the same source pins, schema and mode.
- [ ] Record operator approval and the mode-specific privacy, access and workload checks.
- [ ] Rehearse applicable rollback with the prior immutable deployment pair and verify recovery in isolation before staged promotion.
- [ ] Establish health, readiness, error and quota baselines. Workspace GO also requires verified owner separation, durable data and protected analytics on that candidate.
- [ ] Verify and record the public URLs, release ID, timestamp and operator after an authorized promotion. Start pilot observation only after Workspace GO.
- [x] Build and clean-launch the local synthetic exam archive. Defense-computer playback and examiner delivery access remain pending.

## Operator sequence

1. On the release day, record the immutable candidate and prior deployment IDs, config revision, mode, schema version, UTC and Almaty time, reviewer verdict and the person granting release authority. Recheck that the staging SHA and schema match the qualification report.
2. Verify file and DB recovery separately on a permissioned destination. Record elapsed time, counts, checksums and reopening of an owned fixture with the same actor. Confirm that backward compatibility covers the old app and any writes made since backup.
3. Read provider quotas before enabling an approved workload. Capture counts and status classes only. Establish a baseline for direct/proxied health, response time and error rate at a timestamp. For workspace, check login-to-private-upload-to-cited-answer, then logout and reopen. For public demo, exercise the guest path and the synthetic mode gates. Recheck the applicable quota, error baseline and aggregate exclusions afterward.
4. Only after a mode-specific GO and separate operator release approval, publish the qualified pair. Verify HTTPS, deep links, cache and the applicable account boundaries and OAuth callback. Record the exact live URL, release SHA/time and rollback target. If a gate fails, retain the holding page and record the cause and owner. Outreach and the pilot observation window start only in the approved workspace production mode.
5. During the pilot, review availability and errors, Auth failures, parse queue/backlog and cleanup age, DB/storage/egress and Groq allowance before each observation and after changes. Hold affected intake on lost durable accounting, exhausted budget, private-file access failure or uncertain ownership. Log fixed event names, aggregate counts and deployment identifiers. Keep prompts, file content, tokens and identities outside evidence.
6. For rollback, stop affected intake, record the last good IDs and recovery point, switch only under explicit operator authority and re-run the same baseline on the restored revision. Reconcile intervening writes before any data recovery. Record the operator, trigger, revised IDs and the observed smoke result. Workspace rollback rehearsal remains pending.

| Existing Production fallback | Immutable holding deployment |
| --- | --- |
| [Frontend holding page](https://smartcampus-frontend-mauve.vercel.app) | `dpl_5ZteGYuGMKYDv7wUPYU5Ba5LxK63` |
| [Backend holding page](https://smartcampus-backend-iota.vercel.app) | `dpl_HLozRerXctNoHAZUquV6dJA4gjz3` |

The public fallback contains only the static page. Protected Previews use separate immutable URLs. Vercel Hobby Instant Rollback applies to eligible Production deployments. Preserve the existing fallback before any future promotion. [Vercel rollback documentation](https://vercel.com/docs/instant-rollback)

## Exam product file · Offline functional prototype

`05-smartcampus-product.zip` was built from accepted main `6ef8fa3e9872a5a16b92b5d218b2c5583565fb16` with the merged FINAL-06 synthetic shell. It includes the built offline frontend, the pinned frontend source and lock file, a Python loopback launcher and English setup instructions. The read-only guest flow works with an authored Design Research course, syllabus excerpt, sample deadline and locally replayed cited answer. Google sign-in, live inference, personal uploads, parsing, private storage and pilot analytics are unavailable. Hosted release and independent qualification remain held.

| Verification | Result |
| --- | --- |
| Two clean Node.js 24.18.0 / npm 11.16.0 builds | Byte-identical ZIPs, 40 files. SHA-256 `9a8fadf4a98d728366267774605f9caad2ba8c006063a465c71e64a37d5a6352`. |
| Clean extraction and loopback launch | ZIP integrity passed. Python 3.12.1 started the prebuilt site with `python3 run_demo.py`. The launcher did not serve source paths or `/api/health`. |
| Chromium at 375 and 1440 CSS px | Guest navigation, course, syllabus control, deadline, cited replay, deep-link reload and held sign-in/admin passed. The browser check blocked external requests and recorded zero attempted external or service calls. |
| Archive scope | Pinned frontend source, compiled static files, launcher and setup guide. The archive excludes dependency trees, local environments, credentials, personal data, database dumps, private backups and temporary output. npm warned about install-script declarations during the source build. Offline playback uses the built files. |
| Exam handoff | [File 05 on FINAL-17](https://app.clickup.com/t/z8q7hby8e0) and [separate MP4 on FINAL-20](https://app.clickup.com/t/z8q7hby8e3). [Delivery receipts](../handoffs/FINAL-17.md) |

### F17-PACKAGE-01 · Operator recheck on 14 December

The current **40-file offline exam candidate** is 169,288 bytes. The authenticated team-task download matched the candidate checksum above. The existing ZIP passed CRC verification. All 30 frontend source files matched the pinned Git revision, the launcher and English README matched the packager, and the eight built files were present. No rebuild was performed.

Extract into a new empty folder and run `python3 run_demo.py` there. Open the printed loopback URL, choose **Try the demo**, open Design Research and inspect its deadline and syllabus. Select **Play sample answer** and open the section 3 citation. A fresh operator run passed at 375 and 1440 CSS px, including the 30 November deadline, citation text, reload, held sign-in and admin routes. Chromium attempted no external or service requests. Direct probes of the README, source package and API health returned 404.

The [backup index](https://github.com/yerassyl-clou/SmartCampus/blob/89c57406a9d02ac4440383fe0aadee1b265317ab/docs/final-exam/demo/VIDEO_INDEX.md) identifies a separate authored demo. The authenticated download and offline copy of `SmartCampus-FINAL-20.mp4` both matched SHA-256 `6ff7b445f5491571aa5d6b6def28e1e1fac16aaaed4b1979e3fb9f5b27badc01`. Full local decoding with `ffmpeg -v error -xerror -i SmartCampus-FINAL-20.mp4 -f null -` passed. FFprobe reported H.264, 3,541 frames and 141.64 seconds.

Pending human checks include defense-device launch and playback, independent verification of the submitted ZIP, instructor-equivalent access to both materials and single-ZIP format approval. Keep public release and recruitment on HOLD.

### Reproduction only

Rebuild from this packager revision with Node.js 24.18.0, npm 11.16.0 and Python 3.12.1. Choose a fresh output path outside the checkout. [Packager](../../../infra/release/build_trial_zip.py)

```sh
python3 infra/release/build_trial_zip.py --exam-fallback \
  --commit 6ef8fa3e9872a5a16b92b5d218b2c5583565fb16 \
  --output /tmp/05-smartcampus-product.zip
```

To restore the offline fallback after a failed presentation-machine check, extract a fresh copy, verify its checksum and rerun the guest path. Use the separate FINAL-20 recording if the machine cannot run Python. Keep the hosted hold during either fallback.

### Superseded 49-file source trial

Exclude this historical trial from submission. On 8 December the [trial packager](../../../infra/release/build_trial_zip.py) exported 49 files from `6c328b24f77e54f4e4efc0d520d1ce973510ac78`. Two archives matched SHA-256 `33d98d2b9a26b5cd9a3b645bd0399ab3831066a8f1d7d010078013e57bc65d83`. Clean extraction, fictional seed (3 courses, 6 deadlines, 6 documents), local API health and deadlines (HTTP 200), dependency install and frontend build passed. npm reported one moderate and one high dependency advisory. A 14 December rebuild of the source-only trial reproduced the original checksum.
