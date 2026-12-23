# Post-core ordinary Groq: one production writer (held)

This is a separate release. Do not add it to the core assistant PR, arm a
live policy from a cron job, change billing, or use Groq for full syllabi.
Preview and local app builds use local extraction even if a Groq key was
accidentally configured. Keep their Groq key unset. Existing deployments
are immutable; before arming, prove all old build URLs, old mode runtimes,
scheduled jobs and enabled keys cannot spend on this organization. Do not
infer zero from an empty or sampled dashboard.

## Activation conditions

1. Apply the reviewed additive migration and verify fresh/upgrade and
   stale/missing-proof rollback. It adds no active proof. Verify the exact
   production backend deployment ID, Git SHA, live and different preview
   Supabase tenants, Free organization/default project for the exact
   openai/gpt-oss-20b credential, as well as billing with no paid
   continuation/top-up and applicable ZDR/ordinary-purpose consent.
   Provider sees only the exact pre-reviewed nonpersonal question, locale
   and one short verified quote with a per-request source alias, never
   persisted chunk/user IDs, full files, history, attachments or tools.
   Independently review the current institution policy, applicable age rules,
   consent notice and Groq Personal Inference ZDR and Free account controls.
   Groq documents GPT-OSS-20B automatic volatile prefix caching cannot be
   manually disabled. Do not infer ZDR removes this operational cache, and
   never send ordinary private/student data based only on ZDR or regexes.
   Explicitly install ordinary_groq_public_eligibility.sql when authorized;
   its empty operator-only registry means local. Qualify each exact selected
   question + short quote against a reviewed synthetic/public-nonpersonal
   source, its owned unaltered chunk, exact production build and consent.
   Do not seed production automatically or read private records to qualify.
2. Before issuing any live capability, verify all four provider quotas from
   the exact authenticated organization (and cap any split input/output
   limits independently or conservatively use their minimum as combined
   TPM). Include a defensible bound for every outside mark seen in the
   trailing 24h/60s plus 20s of dispatch headroom. For one measured diagnostic (one call, known bound
   <=1500 total), conservative outside bounds are 1 request and 1500
   tokens in each still-overlapping window. Only clear a bound after the
   full applicable horizon plus that headroom since the last possible
   outside dispatch and backlog are known. Do not use remaining RPD/TPM headers as this proof. If
   outside callers, ambiguity or probe upper cannot be bounded, stay local.
3. An authorized operator uses the existing secure provisioning path to
   bind SHA-256 of the exact version of the backend key, non-secret tag,
   deployment/tenant/code, Free and ordinary privacy outcomes, all four
   limits and external bounds, evidence hash, verified_at and valid_until.
   Reissue evidence only after fresh explicit review (max 24h; never auto-
   renew). Never read a key from a Vercel log, paste it or put it in SQL.
   Leave OPENAI_LOG unset or not DEBUG, and ensure the effective
   openai._base_client logger is not DEBUG (including parent loggers).
   The SDK's DEBUG output can contain the question and excerpts. Ordinary
   Groq uses direct, bounded HTTP with no SDK, and this additional preflight
   declines unsafe settings before loading a key, reserving or sending.
   The route rechecks around the native commit and at dispatch.
   Only the selected build sets production environment
   SMARTCAMPUS_ORDINARY_GROQ_FREE_GATE=prod-shared-personal-v1 and the existing
   mode/account variables. Old/alternate deployments with wrong binding
   cannot mark against this policy. Guard separately against legacy tenants.
4. Start with consented synthetic ordinary questions and real browser at
   the exact live domain/API version. Verify results, citation/reload,
   idempotent retry, local extractive fallback, withdraw/rollback, privacy,
   usage and external billing before wider use. Production-only quota:
   up to 15 external sends/student per Almaty day and 5 per rolling minute;
   provider cap of 4 RPM and other shared Free caps may bind earlier. Local syllabus answers
   do not consume the external allowance. App usage is personal accounting,
   not provider availability or a capacity guarantee. These counts apply only
   to ordinary Groq. Cross-provider per-student budgets and single-charge
   fallback require the separately reviewed person/operation ledger.
   The combined Groq adapter refuses to reserve until both production
   canonical wrappers ordinary_begin_with_personal(uuid) and
   ordinary_settle_with_personal(uuid,text) exist. No legacy/unmetered
   route and no trial wrapper can unlock this build. Begin must atomically
   mark the Groq send and verified person under the stable ordinary operation
   as attempt ordinal 1, with no fallback. Before the native mark the pinned
   Production resolver supplies cryptographically verified latest issue and
   revoke sequences and their minimum signed expiry for this exact host, SHA
   and tenant. The same pair and expiry go into the canonical gate, and their
   current watermarks and consent are rechecked at the dispatch boundary. It must return newly_marked and a
   current launch lease. Canonical terminal settlement is in the same
   transaction as vendor settlement; unknown delivery remains uncertain.
   The Groq ledger remains the sole authoritative writer for Groq quota units.
   Until all external surfaces for the selected cohort share the same visible
   personal ledger after a drained cutover, leave the separate Groq gate off.

## Outage and rollback

The first marked unknown delivery, provider 429, protocol rejection or lost
settlement conservatively stops subsequent Groq sends account-wide. This
reuses the durable ledger; a sending row also prevents concurrent starts
before an upstream 429 can be settled. 429, timeout and post-mark results
are never retried/fallen back; later turns may use local extraction,
independent of the protected Full Syllabus Assistant. The frozen window is
24h plus dispatch headroom; do not delete ledger rows or reset a breaker
to force another send. The server anchors a five-second monotonic lease
before marking and only arms it after commit. Recheck before entering HTTP
and again immediately after TLS at the physical HTTPCore write boundary
before *any* application bytes (including Authorization headers), as well as
before each body write. Tighten connect/write/pool timeouts to the lease
remainder. Production and CI pin HTTPX 0.28.1 and HTTPCore 1.0.9; an
unrecognized implementation is held, not downgraded to a weaker transport. Provider accounting uses
80 seconds and 24h+20s marker lookbacks, not a guarantee of its exact receipt
time. A stale mark retains the conservative hold and is not retried.
An unacknowledged database commit is a separate pending state: close the
connection, do not send, settle, fall back or overwrite the original receipt.
Same-idempotency-key replay reports pending; inspection/reconciliation may
determine later whether the two matching marks actually committed.
Unlisted source aliases and duplicate JSON keys are protocol rejections,
not valid no-answer selections. A rejection with exact pinned-model usage
settles those actual tokens but still freezes Groq; unknown retains gross.
The read-only aggregate keeps deployment proof versus circuit states separate
and shows unknown rolling headroom when blocked. It cannot attest that
runtime is using the matching key/project.

Rollback: revoke the DB proof or remove the pinned writer fields before
changing aliases/old deployment; already marked sends cannot be recalled.
Disable the production writer env and remove the account key from old
deployments when approved. Check ordinary local answers, full assistant,
history and metrics. Never down-migrate or restore the 110/90/6 external
budget. No deployment, hosted DB change, provider request, key access or
quota activation is made by this patch.


### Separate recipient authorization and withdrawal

The general Cloudflare issue/revoke pair proves the deployed host and common
meter, not the Groq recipient. This route additionally requires a current
production-only capsule of the distinct Groq-ordinary purpose, with its own
reviewed public signing key (no key reused from another purpose), signed exact
manifest and independently confirmed Personal Inference account. Neither
the signing key nor an active approval or permit is shipped by default.
The canonical manifest binds the exact recipient/operator, endpoint, 20B
model, writer tag and fingerprint, Free/no paid continuation, verified ZDR,
volatile automatic prefix-cache disclosure, notice content digest and
approved data class. Do not enroll a real account unless those claims,
age/contract terms and exact current quota proof are true.

The separate ordinary Groq disclosure is displayed and affirmed only by
explicit action. It never changes a Cloudflare/other Assistant consent.
A new offer and acceptance require a currently active signed Groq writer,
recipient and notice, the shared lane and a live individually approved
source for this actor. If inactive/stale, show only withdrawal of an
existing opt-in, no positive status; workspace privacy-v2 is not an external
AI opt-in. Users can withdraw even during a send or after withdrawing workspace
consent; old idempotency keys cannot reaccept. New acceptance rotates an
epoch; a base-consent change invalidates the prior epoch. A fresh provider
approval cannot take over an in-flight receipt. At mark, before TLS writes,
and before publication, validate the same signed receipt, consent epoch,
approved prompt+quote and full current owned source digest. Definite
pre-mark denial is local; committed denial is not a fallback or retry.

The scoped billing-only path may complete after revoke for the authenticated
owner and exact marked native/canonical operation. Known authentic model usage
is preserved for accounting; capacity still holds gross reserved tokens.
Unknown usage remains gross/uncertain. Denied publication records only a
content-free terminal receipt; no user/assistant messages or citation are
saved. If billing cannot be authenticated, keep the original pending hold.

Install ordinary_groq_recipient_scope.sql only as a reviewed owner operation
after the exact common-meter and payload tables. Do not activate ahead of
signed launch/withdrawal browser checks. Owner retention must remove expired
or revoked permits and old settled dispatch scopes by the narrow pruning
routine; actor and physical source deletion cascade, and soft source deletion
erases its permits at mutation. No provider request, hosted installation,
signing key generation, or hosted activation is done by this code.


### Owner signer preflight

The existing bundled owner keys pin only the issue and revoke audiences.
They cannot sign the separate Groq-ordinary grant. Before making it live,
confirm the owner-managed signer can hold a distinct purpose-restricted
Ed25519 identity independent from both prior keys. Obtain the owner's
approval for this new identity or their confirmation of a compatible
existing separate identity and approve any local system prompt in person.
Only publish the public key, unique key ID, reviewed purpose and validity
interval in the repository, never a private key, Keychain item, login cookie,
or API key. The exact runtime rejects duplicate key bytes across purposes.
If the owner-managed signer cannot provide this without an unapproved export
or broadening of permissions, leave Groq disabled. Both the current short
Groq grant and the generic deployment issue/revoke then need independent
exact target and evidence approval; do not repurpose the Cloudflare signature.

### Protected Preview is a separate synthetic qualification

Do not override VERCEL_ENV or move the Production database/credentials to a
Preview deployment. Preview never enters the ordinary writer. Before a real
Groq Preview, review and implement an independent synthetic-only purpose,
exact official Vercel identity, deployment/branch/SHA, distinct Preview
Supabase ref and allowlisted verified actor, one owned immutable pre-reviewed
synthetic document/question/quote/full-chunk digest, current dedicated
notice and actor epoch, and exact key/account/Free/Inference-ZDR proof with
the disclosed volatile prefix-cache. Accept no files, user-selected arbitrary
material, class claims, public ordinary traffic or another route after mark.

The workspace databases are physically distinct. One Personal Free
organization cannot have concurrent independent write budgets in those
databases. Either design and independently review a single account control
plane that meters both targets without exposing workspace data, or reserve
an exclusive bounded Preview writer window: first disable *all* other
Groq writers, drain and conservatively carry historical minute/day token and
request bounds; issue one exact synthetic grant, atomically reserve the
provider and synthetic person's physical attempt in one Preview transaction,
fresh post-TLS check and at most one send; disable Preview and reconcile its
gross receipt into Production's authority before re-enabling the latter.
A manual Boolean, credentials copied across tenants or two uncorrelated
tenant-local canonical rows do not prove account exclusivity. No synthetic
Preview mount or hosted action is completed by this production consent patch.

### Course-scoped approved public draft hints

The optional English Groq privacy panel can show a fixed public FAQ registry
after recipient consent, only in an actor-owned ordinary-chat course. The
read-only GET reuses the exact current production/canonical lane, normal
course source selector, publicly approved proof class and exact live native
permit. A matching excerpt inside a longer or syllabus file is not advertised.
The browser selects only a draft; existing Send/consent/dispatch rules and
shared budget are unchanged. A lane may become unavailable or exhausted
before Send; unchanged local behavior takes over on a pre-dispatch denial.

Register only institution-approved public content, not student uploads or
arbitrary questions, using the existing owner-only permit operation. The
three checked-in English question/quote pairs are in
`backend/app/services/ordinary_groq_public_help.py`; the registry itself
enrolls nobody. Publish/review the relevant source, ingest the exact approved
non-syllabus help text into the explicitly enrolled course, and verify the
actual full chunk and actor/course/target before recording a permit. Other
languages, edited prompts, expired permits and courses without one do not show
an approved card. Do not add a migration or make a live inference for this UI.
