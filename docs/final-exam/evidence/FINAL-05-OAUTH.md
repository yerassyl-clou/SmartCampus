# FINAL-05 · Owner-only OAuth Preview

[Task](https://app.clickup.com/t/z8q7hby8dm) · 18 December 2026 · FINAL-13 handoff

This change starts at main `96f682c` with the accepted shell, PostgreSQL contracts and ingestion code. The broader infrastructure and integration drafts (#52, #62) stay separate. No Production release, public signup, recruitment, course writes, uploads or provider inference are authorized by this handoff.

## Environment contract

* Keep the two existing Vercel projects on the same team, with Vercel Authentication enabled. The existing main Production branch, skipped automatic builds, disabled automatic custom-domain assignment and closed pages remain unchanged. The repository workflow verifies pull requests to main only. There is no push workflow or automatic branch sync in this tree.
* The existing synthetic Preview on `chore/cloud-deployment` at `00b6fc9` retains its alias and shared Preview variables. The frontend build guard there requires synthetic mode. No shared settings or domain changes are needed.
* On `codex/f05-oauth` Preview only, use `VITE_APP_MODE=workspace`, `VITE_RELEASE_MODE=workspace`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` and `WORKSPACE_API_ORIGIN` (the protected backend branch origin). Leave `VITE_API_BASE_URL` unset. The frontend sets `VITE_WORKSPACE_ORIGIN` from the platform branch URL. Only the exact session path is rewritten. Callback and account pages use no-store and no-referrer. Sign into Vercel in the same browser before starting PKCE.
* Backend Preview uses `SMARTCAMPUS_RELEASE_MODE=workspace`, `SMARTCAMPUS_WORKSPACE_AUTH=1`, `SMARTCAMPUS_SUPABASE_URL` and `SMARTCAMPUS_SUPABASE_PUBLISHABLE_KEY`. The server verifies with Auth and the session RPC using the caller's bearer. It never needs an admin key. A successful response permits account display only. Course access still requires current consent. Legacy SQLite routes stay local.
* For a manual Preview, deploy each exact Git SHA with the OAuth branch ref, backend first. Omit the Production target. Limit the per-deployment ignored build command to this Preview branch only. Check the returned Git SHA, Preview target, branch aliases, Vercel protection, build result and unchanged Production projects. Use the same branch after a normal merge by fast-forwarding it to the merge SHA. Keep it available for the test window.
* Google External Testing uses the existing dedicated Web client and only OpenID, email and profile. Its redirect is the staging Auth provider callback. Supabase Site URL is the protected frontend origin, with exactly its `/auth/callback` as the app return. The browser uses the redirect flow. Google JavaScript SDK access is unnecessary. Keep signup, anonymous login and manual linking disabled. Pre-create only the authorized, verified owner using the Auth admin UI. Grant the singleton private row from that user's confirmed UUID, normalized email and the staging Auth issuer. Never derive access from user metadata. Do not grant consent during setup.

## Recovery and verification

The isolated project had zero users, sessions, user rows, buckets and objects. Its only public data was the privacy-v2 version row. Migration texts 001 and 002 matched repository SHA-256 digests, and the hosted auto-RLS trigger had also protected consent_policy. Rebuilt that application baseline with the original policy timestamp and a disposable Auth fixture. A logical archive restored on fresh PostgreSQL with eight RLS tables, nine app functions and the profile trigger. This checks the empty application baseline only. The provider-managed Auth service and its configuration are outside the archive.

Applied only 004 and 005 to this baseline after disposable PostgreSQL tests. Their hosted hashes matched Git. Migration 003 is an unrelated upload feature. The hosted empty-session check returned invalid, anon lacked execute permission, and authenticated could not read the allowlist. Advisor review found seven existing authenticated definer RPC warnings. The new public RPC is invoker-only. The private owner and consent policy tables intentionally have no direct client policies.

Before acceptance, attach CI and the actual Chrome result to the PR, including account verification, refresh, logout, direct private navigation, another login, and an independent signed-out browser. Use counts and statuses only. The full FINAL-05 gates for consent, private Storage, populated recovery, budget and operational rollback remain separate.

## Rollback

1. Disable the branch auth switch and redeploy a held Preview. Disable Google in staging, revoke the test session and withdraw the private owner grant. Leave signup disabled. Restore the old staging Site URL and the single return on the 8 December protected Preview identified in #52. Keep Vercel protection intact.
2. Withdraw the test branch aliases when testing ends. Revert code through a reviewed PR. Preserve the restrictive database checks until a reviewed forward migration replaces them. For pre-user recovery, rehearse the recorded 001 and 002 baseline, hosted RLS and version row in an empty isolated project. Never restore an empty archive over a populated database.
3. A future release needs separate Production authorization, data, secrets and consent, exact application callback `https://smartcampus.live/auth/callback`, the Production Supabase provider callback in Google, protected acceptance, budget review and a tested return to the holding pages. Do not promote this Preview.

[Google redirect matching](https://developers.google.com/identity/protocols/oauth2/web-server) · [Supabase provider configuration](https://supabase.com/docs/guides/auth/social-sign-in/auth-google) · [Return URLs](https://supabase.com/docs/guides/auth/redirect-urls) · [Session revocation](https://supabase.com/docs/guides/auth/sessions) · [Vercel protected rewrites](https://vercel.com/changelog/deployment-protection-now-supports-protected-rewrites)
