# AxForge controlled Auto reserve — candidate, not production GO

Base: `c1c9f51cd2abfc0cae011b3151f777e9a29a7484` (PR #137). The
standalone public AxForge route, V3 policy and existing canonical meter remain
authoritative. This branch does not change Cloudflare, Groq, Gemini, the local
searcher, OCR, chat UI, native operation SQL, or shared routing code. No live
inference, provider credentials, deployment, account enrollment, migration,
rollback, billing/feature configuration or student content was used.

## What was missing

Read-only catalog inspection on 25 December 2026 (19:47 Almaty):
Production already has the AxForge Standing V3 schema, the Auto bridge table
and its claim/mark/local-close functions; the isolated Preview does not.
`assistant_auto_public_bridge_held.sql` remains the reviewed historical
installation artifact, **not a new migration to replay**. Existence is not
admission: the Production AxForge personal lane and original account are
paused. An original account row exists; the bounded-account registration,
current release's V3 issue/revoke and fresh contract observation were absent
in the inspected metadata. These facts are time-scoped; before changing
anything, recheck read-only against the selected release and exact preimages.

The original Auto hook also lacked a dedicated Auto-only opt-in (shared public
routing and the existing direct-public gate alone could reach it). If the
held native bridge was absent, a SQL exception at the attempted claim could
leave a generating parent without a useful local opportunity. A confirmed
unknown Ax settlement left the original parent generating until expiry.
This patch:

- requires **`SMARTCAMPUS_AUTO_AXFORGE_FALLBACK=reviewed-public-axforge-v1`**,
  default off; checks again at preflight, claim boundary, mark, live wire
  and publication. The existing shared public selector, independent Ax
  public/standing gates and native approval still must all pass; the flag
  alone permits nothing. Direct AxForge and withdrawal are unchanged.
- checks existing native functions/API EXECUTE and enabled expected bridge
  triggers/functions through the catalog **before claim**; missing,
  malformed or inaccessible readiness is a preclaim skip into the existing
  safe local recovery, never permission to send. This availability probe
  does not prove function body identity or grants; the native claim/mark,
  wire/publication checks and release operator preimage review still apply.
- after the native ledger positively acknowledges `uncertain`, projects
  the linked original Auto parent as `uncertain / unknown / check_status`
  in a separate, exact, best-effort status transaction. The existing
  native trigger independently requires the linked operation to be
  uncertain; no original question, locale, usage, consent or messages are
  modified. Failure or lost ACK returns status-only, with no retry.

## Dispatch policy and content

Local answers continue to win. For a finite, exact public intent in RU/EN/KK
only, after Cloudflare is definitely unavailable **before any physical
mark**, reuse existing native `claim_auto_axforge_public`. Its same-parent
fence proves the previous CF/Gemini did not commit a send/usage mark and
has no unknown receipt or hold. A server error label alone is not evidence.
No broad raw question, history, tasks, identifiers or binary file is sent.
Only code-owned academic intents and immutable controller-reviewed
nonpersonal public excerpts from a rights-reviewed, owned, Ready,
declared, all-native-text PDF with complete manifest qualify. A readable
DOCX, a scanned/partial PDF, a personal document, mixed/incomplete text,
cross-owner source or changed source is not eligible for this lane.
Those formats can remain usable in existing permitted local lanes.

**No second external attempt after possible spend.** A 429, 402, 5xx,
timeout, malformed usage, or lost continuation/settlement ACK after a
possible send cannot be reinterpreted as an uncharged failure. Retain the
gross account reservation and shared personal mark, reconcile via native
receipt, neither retry Ax nor send to another provider. A definite
pre-mark denial/cancellation may use the existing local recovery if its
native proof permits; an accounted known terminal follows the existing
native local proof. Never manufacture or persist an unproved local answer
alongside an unknown external delivery. No unverified quote is presented.

Native scope is intentionally narrower than "all students": the current
signed issue head for a deployment binds **one exact reviewed source
instance**, including document/chunk fingerprint and edition authority.
An identical file uploaded by a different student gets different IDs and
is not automatically eligible. Public availability is not rights approval.
Broader multi-owner/edition enrollment needs a separately reviewed owner
catalog/authorization design preserving RLS, per-actor consent and the
same shared meter; do not fake matching IDs/digests or turn on a blanket
student route. This PR prepares the controlled reserve, not that expansion.

## Free/privacy evidence (official documentation reviewed 25 Dec 2026)

- [Free grant](https://axforge.ai/free-llm-api/) and [Terms](https://axforge.ai/terms.html):
  the current advertised launch offer is 3 million shared serverless tokens
  for 30 days, subject to eligibility/card verification; Qwen3.8 27B is included.
  Card verification itself is not a charge. Exhausting the allowance can
  consume prepaid balance if available. It is not an unconditional zero-cost
  contract. Verify actual account, grant period, remaining floor, no paid or
  bonus balance/auto-topup/paid continuation, exclusive writer, retained
  legacy/outside/unknown reservations. Do not create another account, rotate
  keys, guess renewal, or add money to bypass the limit. The existing
  conservative 2.7M cumulative gross ceiling is not the vendor allowance;
  the shared personal 15/day Almaty cap is separate.
- [Errors/limits](https://dev.axforge.ai/docs/errors-limits/) describe one
  Free in-flight request per account, shared model seats and per-key request
  limits, 402 insufficient quota, 429 limited and 503 model unavailable.
  Generic vendor retry advice does not override SmartCampus accounting.
  The existing atomic native gross+personal marker and one-in-flight fence
  remain unchanged. Unknown blocks subsequent Ax admission.
- [Qwen model](https://qwen-3-8-27b.axforge.ai/) lists wire
  `qwen3.8-27b` / NVFP4 (the existing reviewed billed model pin is
  `qwen3.8-27b-nvfp4`); [regions](https://dev.axforge.ai/docs/regions-data/)
  describe Germany edge, Stockholm/Málaga and EEA-only inference.
  Exact actual key/account model-catalog, billing ID, routing pair and
  region evidence still require owner confirmation. Public docs do not
  establish current credential scope.
- [Privacy](https://axforge.ai/privacy.html), [DPA](https://axforge.ai/dpa/)
  and [retention](https://axforge.ai/trust/retention/) describe no prompt/
  response disk, log, backup or training retention for serverless API but
  account-isolated RAM until eviction/nightly restart (05:00–08:15 UTC).
  This is **not strict ZDR**; API metadata 90d, billing aggregates 24m,
  access/security logs 12m, metadata backup rotation 35d. Console chat
  storage is distinct. [AUP](https://axforge.ai/acceptable-use/) requires
  review of high-risk scenarios; extracting published assessment weights
  is not making consequential student/grade/eligibility decisions.
  Separate Ax recipient notice, explicit source-bound opt-in, current
  workspace consent and withdrawal remain required.

These are public-doc observations, not a signed exact contract-byte
observer result, account balance evidence, approval to activate, or an
endorsement of paid services.

## Reproduction (synthetic, no provider)

From the repository root, with exact CI dependencies, no credentials or hosted
DSN and a local PostgreSQL bin directory:

```sh
unset SMARTCAMPUS_DATABASE_URL DATABASE_URL
export OPENAI_API_KEY='' GROQ_API_KEY='' CLOUDFLARE_API_TOKEN='' AXFORGE_API_KEY='' GEMINI_API_KEY=''
export PYTHON_DOTENV_DISABLED=1 SMARTCAMPUS_RELEASE_MODE=fixture
python -m pytest -q backend/tests/test_dot3_axforge_reserve.py backend/tests/test_auto_public_bridge.py
python -m pytest -q backend/tests/test_axforge_public* backend/tests/test_axforge_standing_base.py backend/tests/test_phase2_axforge* backend/tests/test_production_native_pdf_source.py
python -m tools.full_syllabus.check_auto_public_bridge_postgres "$(pg_config --bindir)"
python -m tools.full_syllabus.check_axforge_public_standing_v3_single "$(pg_config --bindir)"
```

If Unix-domain sockets are unavailable but localhost TCP is allowed, append
`--tcp-loopback` to the Auto bridge command. It initializes a fresh synthetic
cluster in /tmp with a random SCRAM password, explicitly pins 127.0.0.1, no
Unix listener or existing server, verifies the cluster directory, and shuts
it down. No hosted DSN or provider traffic. Native SQL fixtures install into
that disposable cluster only. All source content is fictional.

New tests exercise real PDF ingestion/native proof and exact citation
reopening offsets in RU/EN/KK; actual DOCX ingestion yields no native PDF
proof. Native regression checks wrong/changed source, absent proof, disabled
bridge, same-parent concurrency, one atomic gross+personal reservation,
pre-mark consent withdrawal, known accounted local closure, unresolved
unknown hold, no replay/new sender, and exact parent state/history.
Mock HTTPX requests use the actual adapter with in-process transport only:
429/500/503/timeout, one mark and one transport, unknown settlement, no
second send, status ACK/race behavior. The broad unit tests use synthetic
mapping, not a live Qwen answer.

**Local result on this candidate, 25 Dec 2026:** 336 focused tests passed
(including three gate-revocation boundaries and real synthetic PDF/DOCX
parsing), native Auto bridge on PostgreSQL 17.12 over temporary localhost
TCP completed 23 PASS lines (some repeated setup checks), Standing V3
single-user on PostgreSQL 17.12 completed 37 PASS lines. The initial full
backend suite with the new PG binaries discoverable hit a pre-existing
Unix-socket-only metrics fixture at setup; the cloud host denies AF_UNIX.
The full unit configuration excludes native PG discovery and is reported
separately from the explicit native Ax harness. No live provider traffic.
The final PR body records the broader suite result.

## Activation sequence — owner/main integrator only, no extra deploy now

1. Review the exact patch, merge only via the main integrator's consolidated
   candidate. Revalidate native bridge/current release, roles, function
   preimages, enabled trigger identities, RLS and old/gross/unknown ledger
   state in the intended tenant. Do not replay the installed bridge or copy
   Production identity into Preview; its absence is expected for this
   production-bound operations SQL. Keep optional lane paused by default.
2. Verify account-level Free facts, rights for **one exact** native PDF
   (synthetic or approved public), canonical sections and authority binding.
   Verify exact installed credential and role privately; no secrets in PR.
   Adopt existing bounded nonrenewing account registration only after review
   and reconciliation, without resetting or reusing a consumed cap.
3. Qualify matching deployment-bound public Ax issue and revoke, existing
   standing/base/native proof, exact seven-URL contract observation and
   account+key+model+region bindings; verify separate consent and revocation.
   Review paused/dormant flags and the shared public selector with the
   integrator. In addition to the independent Ax public/standing/bounded
   controls, only then set the new Auto-only gate to the exact value above.
   Do not flip broad CF or Gemini flags just for AxForge.
4. Use the already approved staged pair and existing release budget; obtain
   a specific owner-authorized **one-shot** real synthetic/rights-reviewed
   public attempt. Confirm expected source-bound useful answer, cited
   original passage(s) open, visible history persists on reload, exact
   personal+native Ax ledger settlement/free-only receipt, withdrawal and
   no further sender. A direct/public transport smoke or a Preview fixture
   is not the live same-parent production Auto reserve witness. If primary
   CF has already been marked or spend is uncertain, do not force Ax or
   retry; stop at the existing local/status path.
5. If scope or live evidence is missing: HOLD, leave independent gate and
   Ax lane paused. If rollback is needed, use the existing pause/revoke
   path (both independent Ax gates/verified native controls); preserve
   all history and unknown/gross/personal counters; never restore old
   signed grants or reuse an operation. A generalized multi-student
   public-edition gate needs separate design and review.

This PR is an offline-reviewed candidate for a bounded exact-source reserve,
not a provider activation or blanket student release.
