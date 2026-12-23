# Shared personal meter c42: inactive exact candidate

Base c42ea8e4eabe3f168fffa5d6eaca9db5e1d93012. Not a release or pre-authorized
activation. This operator-reviewed forward SQL candidate is intentionally
outside automated migrations. Installation seeds one dormant lock epoch and
no provider entitlement, credentials, deployment pins or activation data.
Legacy runtime remains unchanged while dormant.

Personal usage charges only the logical operation's first committed external
mark. Unknown/lost commit holds; prewire failure and local search are free.
Native provider budgets remain separate sole writers. Guard covers Almaty
15/day and 5/min using a conservative 65s lookback and exact bounded 5s body
handoff. Existing tighter provider and abuse caps remain; this patch neither
alters vendor terms nor promises sum of nominal capacities. Profile removal
cascades through only the personal meter's identifiers; existing vendor
usage accounting remains separate. Cross-provider canonical IDs are private
and retention beyond authorized account lifecycle still needs product review.

First activation is owner-only quiet cutover after stopping old ingress and
draining all dispatch workers. Reconcile effective free vendor budgets and
current provider/document permission, exact signed issue+revoke and production
SHA, team, deployment, tenant, app authorities and release validity. Backfill
blocks on unfinished leases and imports durable first marks only, including
uncertain holds and excluding the historical confirmed zero local/skipped
Groq cases. Once sealed, direct legacy acknowledgments are refused at
database commit unless their native provider marker has the precise canonical
receipt. A rollback after seal means pause/local only, not old unmetered
egress. The owner-only resume takes the same writer locks, requires a
paused and drained exact reviewed release and preserves both prior ledgers.
Only the manual operator procedure and hosted acceptance are still untested;
expiry is conservatively bounded at 24 hours. Separate owner pauses on
Cloudflare and ordinary Groq stop only their exact lane; they are checked at
mark, commit, and the live payload read, and never create an AxForge/Gemini
seat. A body already emitted before the last read cannot be taken back.

Only pinned Cloudflare and ordinary Groq are candidates. Optional providers
remain out until their independent durable same-transaction canonical marker
and privacy/account release gates exist. New Cloudflare flow requires both the
existing signed proof and explicit PERSONAL_METER_GATE setting
SMARTCAMPUS_ASSISTANT_PERSONAL_METER_GATE=personal-canonical-v1.
One exact positive commit binds its request to the monotonic+live release
guard at the body writer. The returned lease is clamped to the reviewed
activation, signed proof, native provider-policy expiry, and for Cloudflare
the provider UTC minute/day boundary. The Cloudflare body callback rechecks
the exact live DB pause/recipient/account/mark in a fresh actor transaction.
The matching Groq SQL read is implemented, but its separate caller must wire
the read into its live dispatch fence. Recency checks significantly narrow
but cannot eliminate a pause/revocation race after the final read/before I/O;
do not advertise zero-lag cancellation. Bound provider accounting independently. Ordinary uses separately reviewed signed resolver
adapter: SQL rejects unless the transaction includes both authenticated
issue/revoke sequence numbers and bounded signature expiry. Do not emulate
those settings with fixture or unknown live proof. Signed ownership is not
granted by an env flag or a nullable capsule record. Candidate Python
status reads authenticated personal use separately from vendor caps.

Run tools/full_syllabus/check_personal_candidate_postgres.py against a fresh
private no-TCP native PostgreSQL socket marked disposable_local_only. It
runs exact c42 migration chain and existing dormant fixture before synthetic
candidate cases. None of these tests establishes live entitlement, current
signed authority, payments, or another deployment. Keep the qualified Preview
and frozen Cloudflare core independent; this is not an instruction to promote.
