# Held owner-static Cloudflare Free scope V3

Not published, not installed, not live. Exact source base #134
`6fa510cf155b69972d5fe3b7cecd0c15c9b6d002`. Additive production-only
native operation, not automatic Supabase migration. Separate owner-bound
static mode replaces the recurring observer requirement only for the exact
approved Cloudflare model/account/credential/host/issue+revoke pair. Uses a
real fresh initial V2 evidence row (not a fabricated subscription/Free
receipt). Owner elects a bounded `p_until` after the exact review; this
authorization is no later than Dec 29 00:00 Almaty (Dec 28 19:00 UTC), and
the existing signed witness expires Jan 1. Native function independently
caps any elected time at current exact witness expiry and eight days.
No renewal inside this route. A future review may authorize a new exact
scope; no indefinite self-extension.

Official current Cloudflare Workers AI pricing documents 10,000 free
neurons per UTC day and errors on exceeding quota:
https://developers.cloudflare.com/workers-ai/platform/pricing/
https://developers.cloudflare.com/workers-ai/platform/errors/
No paid plan, AI Gateway credits, inference alternate, or other account
writer. Provider account and credential must be verified at initial
cutover. Owner no-upgrade agreement and complete Preview writer fence
(including no inference credential in Preview) are conditions, not
observable continuously without a separate observer. Hard provider denial
still possible. Do not advertise unlimited service or guaranteed uptime.

Native scope remains immutable; signed proof, host, key sequence,
revocation, consent, model, source, privacy, canonical personal 15 and
recipient/wire checks unchanged. V2 observed receipts are unchanged.
Static V2 positive renewals are blocked natively; actual hard negative
plan/fence/credential/ledger observations remain sticky. Obsolete
evidence-unavailable invalidations do not kill this separately authorized
lease. Disable obsolete recurring job before activation. Revocation/cold
pause independent. Rollback to observed mode requires new signed exact
binding/cold drain, never delete a static record to fall back. The native
observed V2 positive writer now inherits the latest same-account immutable
static scope, including its frozen and dynamic anonymous carry and frozen
Preview allocation, and will refuse a candidate below that exposure or above
the current UTC day's static low-water (even if the selected deployment has
changed). Carry these bounds in the new reviewed owner scope and actual
initial observation; a zero low-water stays closed until UTC rollover.
Local-only rollback requires no V2 resume. No old generation is reactivated.

Internal max at most 7,000 neurons, never above old current real seed cap.
Each UTC window subtracts frozen whole-Preview gross/carry, frozen verified
pre-seed production carry plus subsequent live late/uncertain full upper,
and anonymous prior aggregate gap (persistent cumulative gross minus
surviving max(reserve,actual), excluding definitively reversed pre-wire
attempts). This may deliberately reduce availability on erasure without
retaining personal records. Previous pre-seed gap must be reconciled and
covered by trusted seed carry before approval. Missing/overflow fails shut.
Zero-inclusive static low-water is separately sealed by the same native
advisory quota lock used for reserve/settle/marker; no same-day increase.
Existing optional fair-share remains untouched; never enable it implicitly.
Old and new burst/technical request/TPM/daily and idempotency policy remain.

New-wire-only reserve/prospective, mark and immediate committed near-wire
check re-read dynamic room, including actual late overruns. A known
transmitted receipt still may settle/publish under current authority;
capacity changes do not themselves withdraw consent. Deliberate three-minute
UTC drain (04:57–05:00 Almaty) is new-wire only. Unknown acknowledgement
and marked-but-unsent cost stay conservatively held; no retry/fallback.

Local verification:
- exact Python Standing/runtime+pilot tests 25 passed / 56 subtests;
- run `python tools/full_syllabus/check_cf_owner_static_v3_postgres.py /opt/homebrew/opt/postgresql@16/bin` in a disposable local fixture, no vendor;
- run preimage/ACL readback against actual prod, independent native review,
  exact newly reviewed backend host and initial real V2 qualifier followed by
  cold static activation; no automatic promotion.
