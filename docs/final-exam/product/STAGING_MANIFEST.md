# FINAL-13 · Shared staging manifest

## 14 December 2026 · Producer correction retest

This disposable composition uses the updated frontend inputs. The isolated notice proposal is a separate experiment. Both use the same synthetic actor verifier and disposable SQLite database with the provider disabled.

| Input | Verified pin |
| --- | --- |
| Frontend base | `6c328b24f77e54f4e4efc0d520d1ce973510ac78` |
| FINAL-10 #54 | `f05b3e80f9e42d8b115078981cc88854a1765e48` |
| FINAL-12 #60 | `a876b06a443270787c68f7a23c831897ecc8f493` |
| FINAL-14 #58 | `fdb250eddc958aa2911a12a9c5cc89cbcb731b33`. The `backend/app` subtree `93ef467aaa4f3dc2c15ddc1f6d16644941b70005` also matches the FINAL-11 #57 pin `a24ea7cb8d0c234468a0858047fb29c52f15a385`. The only backend difference is the added FINAL-14 release test. |
| `combined-workspace.patch` | SHA-256 `e1f2af6205e9079c38e441cd5c10916de90f1e6cbc372e070c986b9cd4a6070d` |
| `notice-proposal.patch` | SHA-256 `69b69c2f508cb26f921813f315577fac2544e92c9cbe09193712aa4dd6e3858d` |
| Normal composition | Runtime tree `3d47a326eb6f25099c200ca4316b51e11b9f29a8`, frontend subtree `91da8c9bd4920cae42dbe7df9cc3db2e8181832d` |
| Notice proposal composition | Runtime tree `43aebb21917bbaea914f0eca927e971984bfdd21`, frontend subtree `3ed185230fca4dae4f0ebe93b6f64398b478be94` |

From the FINAL-13 checkout, fetch the exact pins if absent and run the [export script](../../../infra/integration/export_review_candidate.sh). It verifies both patches, applies them with zero fuzz and checks both tree IDs with temporary indexes. The runtime trees are local exports. The PR commit identifies the reproducible integration tooling.

```bash
git fetch --no-tags origin 6c328b24f77e54f4e4efc0d520d1ce973510ac78 f05b3e80f9e42d8b115078981cc88854a1765e48 a876b06a443270787c68f7a23c831897ecc8f493 fdb250eddc958aa2911a12a9c5cc89cbcb731b33
bash infra/integration/export_review_candidate.sh
# Set root to the private export directory printed above.
for variant in combined proposal; do
  (cd "$root/$variant/frontend" && npm ci && npx playwright install chromium && npm run build)
done
(cd "$root/combined/frontend" && npm test -- --project=v2-chat-admin --project=v2-shell --project=v2-courses --project=production --project=demo)
# Run separately with backend/requirements.txt installed. Both probes currently exit 1.
python3 infra/integration/check_consent.py "$root/combined"
python3 infra/integration/check_consent.py "$root/proposal"
```

`npm run build` passed on both trees. The normal composition passed all 25 Node service tests and 40 Chromium cases in the same project scope as the earlier 34-case run. These counts belong to this revision. Danaya's earlier independent 104-case result and subsequent 110-case producer suite are separately reported. [Producer composition guidance](https://github.com/yerassyl-clou/SmartCampus/blob/a876b06a443270787c68f7a23c831897ecc8f493/docs/final-exam/quality/UX_INTEGRATION_QA.md#reproduction-for-final-13-and-final-14)

Run the [independent consent and exact-source checks](../handoffs/FINAL-13.md#retest-the-new-producer-revisions) against each runtime export. F13-CONSENT-01 and F14-STAGE-01 remain open. The exact results and the proposed producer contract are in the [FINAL-14 handoff](../handoffs/FINAL-13.md#14-december--f13-consent-01-f11-source-01-and-the-next-final-14-candidate).

## 14 December 2026 · Combined local service route checks

This fixture candidate follows the earlier local composition below. It exercises the normal development workspace against the FINAL-14 loopback API with synthetic identities, an injected answer selector and disposable SQLite.

| Input | Verified pin |
| --- | --- |
| Frontend base | `6c328b24f77e54f4e4efc0d520d1ce973510ac78` |
| [FINAL-10 #54](https://github.com/yerassyl-clou/SmartCampus/pull/54) | `effc821de1f6c1e93f137c3a8fed2cb62cd33dd3` adds gated courses, deadlines and document source decisions. |
| [FINAL-12 #60](https://github.com/yerassyl-clou/SmartCampus/pull/60) | `5c18a0793af1f919de1056f536c01a0af4b00fd8` adds gated chat, history, source checks and the combined browser runner. |
| [FINAL-14 #58](https://github.com/yerassyl-clou/SmartCampus/pull/58) | `fdb250eddc958aa2911a12a9c5cc89cbcb731b33` supplies backend, database and test configuration. The backend subtree `fa86d322b3e2589fdb47c0f7047f861f190bbcb7` matches the previous local fixture candidate. |
| [FINAL-12 composition patch](https://github.com/yerassyl-clou/SmartCampus/blob/5c18a0793af1f919de1056f536c01a0af4b00fd8/docs/final-exam/quality/combined-workspace.patch) | SHA-256 `7692ade4d8adc90c007108f7421d4190f8dc5947f0e022aa5e9fff93a9d17bf8`. It reconciles the auth route and Playwright project definitions. |

Starting from a checkout containing the pins, run the following in Bash. The expected runtime tree is `3451bed7c5aae70a2487f5eaa05d99090957fdc7`, with frontend subtree `07259a49d2ff92693fd646615953faf12765aeec`. The patch applied with zero fuzz. The temporary index keeps the source checkout's index separate.

```bash
set -euo pipefail
candidate_root=$(mktemp -d)
candidate_dir="$candidate_root/runtime"
mkdir "$candidate_dir"
base=6c328b24f77e54f4e4efc0d520d1ce973510ac78
course=effc821de1f6c1e93f137c3a8fed2cb62cd33dd3
chat=5c18a0793af1f919de1056f536c01a0af4b00fd8
api=fdb250eddc958aa2911a12a9c5cc89cbcb731b33
repo_git_dir=$(git rev-parse --absolute-git-dir)

git archive "$base" frontend | tar -xf - -C "$candidate_dir"
for source in "$course" "$chat"; do
  git diff --name-only -z "$base" "$source" -- frontend |
    xargs -0 git archive "$source" -- | tar -xf - -C "$candidate_dir"
done
git show "$chat:docs/final-exam/quality/combined-workspace.patch" > "$candidate_root/combined-workspace.patch"
(cd "$candidate_root" &&
  printf '%s  %s\n' 7692ade4d8adc90c007108f7421d4190f8dc5947f0e022aa5e9fff93a9d17bf8 combined-workspace.patch |
  shasum -a 256 -c)
(cd "$candidate_dir" && patch --fuzz=0 -p1 < "$candidate_root/combined-workspace.patch")
git archive "$api" backend database pytest.ini | tar -xf - -C "$candidate_dir"

runtime_tree=$(
  export GIT_INDEX_FILE="$candidate_root/runtime.index"
  cd "$candidate_dir"
  git --git-dir="$repo_git_dir" --work-tree="$candidate_dir" -c core.autocrlf=false \
    add --force -- frontend backend database pytest.ini
  git --git-dir="$repo_git_dir" --work-tree="$candidate_dir" write-tree
)
test "$runtime_tree" = 3451bed7c5aae70a2487f5eaa05d99090957fdc7
```

Install the frontend lockfile with `npm ci` and Chromium with `npx playwright install chromium`. In `frontend`, `npm run build` passed. The scoped run below passed all 25 service tests and 34 Chromium cases across the chat/admin, shell, courses, production and demo projects.

```bash
npm test -- --project=v2-chat-admin --project=v2-shell --project=v2-courses \
  --project=production --project=demo
```

From the runtime root, use a virtual environment with `backend/requirements.txt` installed and port 5218 free. Use the clean runtime export without a backend `.env`. The separate normal-route runner passed with the pinned #58 backend.

```bash
python frontend/tests/fixtures/chat_candidate_http.py --candidate-root "$PWD" \
  --workspace-browser --captures ../local-service-captures
```

- At 375 and 1440 CSS px, the ordinary course and deadline routes passed creation, rename or completion, reopen and deletion. The source dialog displayed seeded excerpt text and restored keyboard focus. The exact date retained its extracted origin after reload, the relative suggestion was rejected, and upload stayed held.
- Both widths passed new chat with distinct course and thread IDs, one persisted question and answer after a lost acknowledgement and retry, history recovery after a backend restart and the original French excerpt with its exact section. EN, RU and KK passed in both themes. A provider 503 preserved the draft, a mismatched course issued no history request, sign-out returned to the guard, a second owner could not read the thread or source, and course deletion revoked fixture access.
- Student navigation issued no metrics request. Direct metrics and CSV requests returned `403 admin_required`. Authorized aggregate success and live metrics remain unverified. The captures belong to local synthetic service evidence. [Producer QA](https://github.com/yerassyl-clou/SmartCampus/blob/5c18a0793af1f919de1056f536c01a0af4b00fd8/docs/final-exam/quality/UX_INTEGRATION_QA.md)

Independent FINAL-14 fixture review is pending. Hosted service qualification requires the accepted schema, durable adapters, authorized OAuth identities, private Storage with actual stored-byte ingestion and cleanup, approved provider and metering, authorized aggregates, and a verified isolated restore. Use the 11 December protected pair for synthetic routing checks.

## 14 December 2026 · Local composition with FINAL-12

The earlier local fixture candidate combined the then-current FINAL-10 and FINAL-12 inputs with the existing FINAL-14 API and QA stack. Main was checked at `6ef8fa3e9872a5a16b92b5d218b2c5583565fb16`. Its frontend, backend, database and pytest configuration match the 11 December composition baseline. The protected hosted candidate and fallback remain the immutable links below.

| Input | Verified pin |
| --- | --- |
| [FINAL-10 #54](https://github.com/yerassyl-clou/SmartCampus/pull/54) | `225f4d09098cc8a022e582d6ebc1a3e0b15fe142`. The updated head adds handoff evidence. The deployed frontend ancestor is `8b226658f1470b53ce75b96f2327a37b5ff28449`. |
| [FINAL-12 #60](https://github.com/yerassyl-clou/SmartCampus/pull/60) | `a199a4b5bc652806f56d626188237591970b6373`. The updated head adds QA and handoff evidence. Its runtime matches `f296b23a481762a6561826a494a7062fd8e334db`. |
| [FINAL-14 #58](https://github.com/yerassyl-clou/SmartCampus/pull/58) | `fdb250eddc958aa2911a12a9c5cc89cbcb731b33`. The backend subtree `fa86d322b3e2589fdb47c0f7047f861f190bbcb7` matches the protected synthetic API. Compared with the FINAL-11 fixture in FINAL-12's 11 December local QA, the only backend change is the release test. |

Reproduce the four tested paths from the producer commits in an empty directory. The expected runtime tree is `fcc2750d241fbf76f7b7a9e8edcf96a317545a70`. It matches the tracked frontend, backend, database and test configuration exported for this run.

```sh
candidate_dir=$(mktemp -d)
frontend_tree=$(git merge-tree --write-tree \
  225f4d09098cc8a022e582d6ebc1a3e0b15fe142 \
  a199a4b5bc652806f56d626188237591970b6373)
runtime_tree=$({
  git ls-tree "$frontend_tree" frontend
  git ls-tree fdb250eddc958aa2911a12a9c5cc89cbcb731b33 backend database pytest.ini
} | git mktree)
test "$runtime_tree" = fcc2750d241fbf76f7b7a9e8edcf96a317545a70 &&
  git archive "$runtime_tree" | tar -xf - -C "$candidate_dir"
```

The production build passed. `npm test` passed 22 service tests and 102 Chromium cases. That includes seven FINAL-12 cases covering held thread and analytics routes, session recovery, student denial, and localized keyboard navigation at 375 and 1440 px. The Chromium regression also covered the fixture course and deadline flows and the local TUS resume. `python -m pytest backend/tests/test_v2_release.py -q` passed the one added FINAL-14 backend release test with a Starlette dependency warning.

The checks use synthetic records, local test services and intercepted responses. Hosted service qualification remains held for approved application migrations, durable sessions and workspace data, private Storage, authorized Google identities, the provider, analytics and a verified isolated restore. Keep the 11 December Preview for routing checks and give this local tree to FINAL-14 for fixture review only.

## 11 December 2026 · Current protected routing candidate

`smartcampus-preview-synthetic-1211` is the protected synthetic routing candidate. The 8 December pair below remains the synthetic fallback. A service-backed candidate still requires independent acceptance of FINAL-05 and FINAL-12.

| Component | Exact pin |
| --- | --- |
| Frontend source | [FINAL-10 #54](https://github.com/yerassyl-clou/SmartCampus/pull/54) `8b226658f1470b53ce75b96f2327a37b5ff28449` |
| API and QA stack | [FINAL-14 #58](https://github.com/yerassyl-clou/SmartCampus/pull/58) `fdb250eddc958aa2911a12a9c5cc89cbcb731b33` |
| Local integrated source | `686055f27b0b4878506396199f2a56be7ffb57ae`, tree `69dbf5157ec3b7b83ce7630b36af9e757464074f`. Reproduce the tree by running `git merge-tree --write-tree` on the pinned frontend and API revisions, in that order. |
| Frontend Preview | [Synthetic demo](https://smartcampus-frontend-ce3j7g8b9-yerassyl-clous-projects.vercel.app/demo) · `dpl_DUuLPun9wmUeSdhzQEoRtBTGhQrw`. The routing config has SHA-256 `2d27d474e72cd43d4c70c1f92bf7cb088c321c2872af88d4775983727bacc8c6`. Vercel reported Ready, no aliases and 74/74 matching source digests. |
| Backend Preview | [Pinned readiness endpoint](https://smartcampus-backend-2lzhi9t8c-yerassyl-clous-projects.vercel.app/api/v2/ready) · `dpl_nRM9E482eht9KLkwPvLcuBhtQHYP`. Subtree `fa86d322b3e2589fdb47c0f7047f861f190bbcb7` matches the 8 December candidate byte for byte. |
| FINAL-12 | Producer branch `f296b23a481762a6561826a494a7062fd8e334db`. Its existing local-composition checks are recorded below. No accepted service revision is available. |

**Observed routing.** Ordinary Chrome with the operator's Vercel session received FastAPI JSON over all three relative paths. Health returned `200 ok`, readiness returned `200 demo_only`, and session without an application bearer returned `401 session_required`. Clean Chromium navigations reached Vercel login. Both local TUS runs passed at 375 and 1440 px. The full `npm test` run on the pinned frontend passed all 22 service tests and 95 Chromium cases, including the cross-origin cookie regression and production-build check. The two existing offline session checks passed on the byte-identical backend subtree. They observed a verified fixture actor and a session `503 storage_unavailable` with readiness `demo_only`. [Exact FINAL-05 evidence](https://github.com/yerassyl-clou/SmartCampus/blob/fda790a19454ea8886e555ef26c8b4b007637443/docs/final-exam/evidence/FINAL-05/protected-routing-2026-12-11.md)

**Synthetic rollback.** Withdraw the 11 December frontend link from the handoff and use the 8 December frontend and the shared pinned backend below. In ordinary authorized Chrome, recheck relative health, readiness and session denial and validate signed-out protection from a separate browser context. A no-cookie readback on 11 December confirmed HTTP 302 on the fallback frontend and shared backend. The switch uses immutable Preview URLs. The hosted data restore and service rollback procedure below still requires a separate authorized recovery destination, accepted producer revisions and an isolated end-to-end verification.

## 8 December 2026 · Prior synthetic pair and fixture results

**8 December 2026, Asia/Almaty.** `smartcampus-preview-synthetic-1208` serves the guest workspace on two protected Vercel Hobby deployments. The operator verified the demo and the FastAPI process through the normal Vercel team session. The named build is available for fixture and routing checks. Application sign-in, private files, durable workspace data, live Groq, analytics and release qualification remain held. The coordinated target for the integrated service build is 12 December.

| Input | Revision | Included in this build |
| --- | --- | --- |
| Accepted main with FINAL-06 PKCE shell | `6c328b24f77e54f4e4efc0d520d1ce973510ac78` | Common baseline |
| [#54](https://github.com/yerassyl-clou/SmartCampus/pull/54) FINAL-10 | `606ae52a674b57a4c387bd9baf92a902156ae439` | UI source, fixture course/document adapter |
| [#55](https://github.com/yerassyl-clou/SmartCampus/pull/55) FINAL-04 | `6167dcce4d7621c3547b4095b95c8c4144c283a8` | Ancestor of #56, fixture contracts |
| [#56](https://github.com/yerassyl-clou/SmartCampus/pull/56) FINAL-08 | `abb18bf20f2072d2e1005ae20660b3b2f87dfd50` | Ancestor of #57, fixture store |
| [#57](https://github.com/yerassyl-clou/SmartCampus/pull/57) FINAL-11 | `a24ea7cb8d0c234468a0858047fb29c52f15a385` | Ancestor of #58, fixture provider |
| [#58](https://github.com/yerassyl-clou/SmartCampus/pull/58) FINAL-14 | `fdb250eddc958aa2911a12a9c5cc89cbcb731b33` | QA stack tip and second integration parent |
| [#43](https://github.com/yerassyl-clou/SmartCampus/pull/43) FINAL-03/07/09 | `90d412440b31710298aa1e2bb22361007c4825cb` | Separate disposable DB rehearsal only. No hosted migration |
| FINAL-12 | Producer branch `a1f34ce` adds the backlog draft and integration acceptance cases only. No accepted runtime revision supplied. | Excluded |

Local merge commit `12266c1197ecb439523e9370e04e56825ca2c75e`, tree `957478668f5d6f4d99de09707736666f13a665c4`. Runtime files were exported from that commit. To reproduce the source in a disposable checkout, fetch the pinned #54 and #58 heads, verify their full SHAs above and run `git merge-tree --write-tree 606ae52a674b57a4c387bd9baf92a902156ae439 fdb250eddc958aa2911a12a9c5cc89cbcb731b33`. The printed tree must match. A detached merge of those parents reproduces that tree even when the local commit timestamp differs. The integration branch was not published. Configuration and operator evidence live in [FINAL-05 PR #52](https://github.com/yerassyl-clou/SmartCampus/pull/52).

| Runtime | Immutable endpoint | Operator readback |
| --- | --- | --- |
| Vite UI | [Protected frontend](https://smartcampus-frontend-5mg0ugyo1-yerassyl-clous-projects.vercel.app/demo) | Example replay, workspace sign-in paused. The callback with no code showed sign-in unavailable. |
| FastAPI | [Protected backend readiness](https://smartcampus-backend-2lzhi9t8c-yerassyl-clous-projects.vercel.app/api/v2/ready) | Direct and frontend-proxied health returned ok/public-demo. Readiness returned demo_only/public-demo. |
| Previous pair | [Prior frontend](https://smartcampus-frontend-nhusae0yw-yerassyl-clous-projects.vercel.app) · [prior backend](https://smartcampus-backend-hln2gry53-yerassyl-clous-projects.vercel.app/api/health) | Protected legacy smoke only, source recorded as `1171f57c288907e394bded333ac7dd48e9707c6d`. No prior qualified workspace. |

**Access and rollback.** Approved Vercel project viewers open the exact links and sign in to Vercel. Team access is confirmed only for the operator. Ask Yerassyl for individual project access through the normal provider workflow. Use only the built-in guest examples and read-only health endpoints. On a smoke regression, withdraw this pair from the handoff and re-open the two prior immutable links together. Verify the prior health route and the two static Production holds. Follow #52 for callback restoration and the separate database/object recovery procedure. No production alias is involved in switching these test links.

**8 December operator recheck.** The Vercel API returned the recorded candidate metadata on the current pair. Current and prior pairs were Ready and continued to require Vercel Authentication. Verified anonymous protection on callback, health, readiness and session for the applicable current endpoints, and confirmed the Production holding responses. See [the FINAL-05 operator readback](https://github.com/yerassyl-clou/SmartCampus/pull/52) for the observed results. The prior pair is still a protected guest/legacy fallback. A workspace rollback requires a qualified workspace baseline and a separate recovery destination.

**Authenticated connector follow-up.** On the same pinned runtime, direct Vercel-authenticated requests reached `/api/v2/ready` (200 `demo_only`) and `/api/v2/session` (401 `session_required` without an app bearer). The frontend callback returned 200 with `no-store` and `no-referrer`. The rewritten API paths hit Vercel SSO in the connector context, so review the protected browser path before service sign-off. FINAL-05's local preflight on #43 reproduced profile-policy recursion and grant drift. Obtain the corrected migration pin, Vercel-authenticated browser route, and the durable #56 adapter before building the service candidate. The existing synthetic pair remains available for direct operator checks.

**Supabase and UI integration checkpoint.** The authorized Free staging project is healthy and empty, with Google, signup and anonymous login disabled. FINAL-05 narrowed execution on its automatic RLS guard and verified that the event trigger still enables RLS for new tables. The current protected deployment remains on the runtime pin above. A separate local composition of that pin with FINAL-10 `81026b1591b94c10915634ee94b87f223e2b4e3b` and FINAL-12 `f296b23a481762a6561826a494a7062fd8e334db` produced tree `b20302c0b431731795cf888fa8cce8f9a2120548`. The 22 changed workspace HTTP, document operation and resumable upload tests passed with synthetic fixtures. The combined backend is unchanged. The normal workspace has no hosted service adapter, and the new shared frontend transport still omits the Vercel browser cookie on same-origin requests. Hosted integration needs the approved routing, schema, adapters, private Storage and recovery before Google activation or service qualification. [FINAL-05 evidence](https://github.com/yerassyl-clou/SmartCampus/pull/52)

**Routing acceptance update.** The projects are confirmed in the same Vercel team. Vercel documents ordinary browser authentication across their protected rewrite. The prior connector's share-link SSO result does not exercise that mechanism. Five loopback browser checks on a temporary #54 variant showed that the proposed same-origin credential mode preserves the frontend cookie and keeps it off cross-origin traffic. The normal hosted-browser check remains open, including the application-layer `401 session_required` result after Vercel authentication. Danaya owns the transport correction and regressions under [F10-PREVIEW-01](https://github.com/yerassyl-clou/SmartCampus/pull/54#issuecomment-7520186851). Keep the existing rewrite for the browser acceptance attempt before considering a Preview-only workload rule. No producer dependency changed in this checkpoint.

## Service-backed qualification sequence

1. Gleb supplies reviewed schema, grants, policies, storage reservation/cleanup, parser and durable metering revisions. The database currently admits 10,485,760 bytes on the reservation table at the #43 pin. The agreed upper bound is 10,000,000 bytes. Record at-limit acceptance and rejection at 10,000,001, plus 10 courses per owner and 5 documents per course.
2. Ratislav supplies accepted session/course/metrics examples and durable store/provider wiring. Danaya supplies the matching service adapter and FINAL-12 UI revision. Pin both sides and the exact schema before applying reviewed migrations to the isolated project.
3. Yerassyl verifies project/ref, backup with a restore into isolation, private bucket policy and object recovery, sign-up hold, exact broker and frontend redirects, two authorized Google test identities, budgets and prior deployment pair. Store secrets and test account access outside the handoff.
4. Deploy the backend Preview first and the protected frontend against its exact origin. Read back anonymous protection and authenticated same-origin health and readiness. Run the cases below against that same candidate. Record expected/observed, SHA, mode and timestamp plus a sanitized evidence pointer for each.
5. Recover to the previous authorized revision in isolation and repeat login, owned file read, no-session denial, health and quotas. Submit this record to Ratislav for FINAL-14. A changed producer SHA invalidates the affected case until rechecked.

| Journey | Evidence to collect on service-backed staging | Status on 8 Dec |
| --- | --- | --- |
| Registration, login, consent, logout and return | New signup held. Approved synthetic returning accounts complete PKCE and reload. Public registration needs separate release authorization. | Held |
| Create course | Owner creates and reopens its stored course after backend restart | Fixture only |
| Upload readable PDF and DOCX | Direct private upload with exact bytes, allowed type and scoped reservation | Fixture only |
| Resume interrupted upload | Same reservation resumes without double charge | Fixture only |
| Parse document | Actual stored bytes produce terminal status and stable locator | Blocked on parser |
| Follow source | Open owned page/section from the cited answer | Fixture only |
| Confirm deadline | Candidate becomes active only after confirmation, exactly once | Fixture only |
| Reopen course after login | Session and course survive sign-out/reopen | Held |
| Ask a grounded question | Approved synthetic material, authorized provider, recorded cost class and owned citation | Fixture only |
| Reopen conversation | Persisted turn read back after a new session and worker restart | Fixture only |
| Delete owned document | Object, chunks and source access removed with evidenced completion | Blocked |
| Owner separation | Two approved participants see only their respective authorized records | Hosted check held |
| Analytics permissions | Authorized aggregate snapshot matches SQL, API, UI and CSV, private account data excluded | Hosted check held |

**Local results.** On the combined tree, `python -m pytest backend/tests -q` passed 142 tests with one Starlette dependency deprecation warning. In frontend, `npm ci`, `npm run build` and `npm test` passed with 94 Chromium tests. The browser suite includes 375px and 1440px fixture cases. The PostgreSQL 16.13 rehearsal in #52 tested only migrations, fixture data and database restoration. The release and independent FINAL-14 service qualification remain on hold.

**Session checkpoint.** [Offline session check](../../../infra/integration/check_session.py) exercises the real #58 actor verifier with an intercepted Supabase user-info response. The verified Google fixture resolved to its expected actor. The unmodified session route then returned 503 storage_unavailable and no-store, while readiness returned demo_only. Both cases passed. Run with the candidate's backend dependencies and `PYTHONPATH=/path/to/clean/candidate/backend python infra/integration/check_session.py`. The assertions describe this pinned diagnostic baseline. Reclassify the expected outcome when the durable adapter arrives. In the pinned API, readiness is a constant demo_only. The owner must implement dependency-aware readiness for the selected release profile and verify Auth, accepted schema, private storage, quota and recovery before approving a workspace mode.

**Hosted recovery checkpoint for the next operator.** Before an approved hosted migration, confirm the isolated source reference and a separate recovery destination. Pause synthetic writes for a consistent recovery point. Use the operator's private database connection to export custom roles, schema and data separately according to the version-matched Supabase CLI procedure. Record included schemas, migration history and custom Auth/Storage policies. Copy authorized private object bytes separately through the supported Storage interface and record their count and checksums. Keep credentialed URLs, SQL exports and object manifests in restricted storage. Restore roles, schema and data to the empty recovery target; reapply the approved Auth and redirect configuration, then restore object bytes. Verify the source and recovered counts, checksums, permitted user reads, private-file visibility, signed-out behavior, health and readiness. Preserve the source until the reviewer verifies the result. Hosted execution needs an approved destination and private operator access; this run only restored the local fixture kit. [Supabase backup and restore](https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore) · [Database backup coverage](https://supabase.com/docs/guides/platform/backups)
