# Ordinary Groq quota rollout notes

This change is dormant. Apply and opt in **only to an isolated Preview** after
fresh/upgrade, two-session PostgreSQL racing-reservation, ordinary chat, source
reauthorization, idempotent reply and rollback tests. Do not activate production
from this document, test production keys, or change a billing plan. The on_demand
wire option selects a service tier; it does **not** itself guarantee Free billing.

## Operational acceptance

1. Confirm the exact organization and model openai/gpt-oss-20b from the Groq
   Limits, Billing and ordinary chat restricted credential records. Verify Free
   with no paid continuation, conversion or automatic top-up, current four caps
   and any split input/output minute rates. If ITPM/OTPM applies, do not enable
   this combined-TPM-only path unless its cap is no greater than both split caps
   and accounted total still includes full input and output. Lower the verified
   TPM if needed. Dashboard access/Free defaults do not establish the actual
   organization and no proof may come from a secret's mere presence.
2. Use **one** bounded writer for the account. Establish the *maximum* amount
   other workload(s) on that organization/model could still spend in each
   compatible rolling window, including Preview/production sharing an account,
   legacy service callers, organization users and unfinished requests. Zero is
   defensible only for verified exclusivity, never because console sampled zero
   once. If cap/exclusivity is unknown, leave this candidate disabled. Configure
   non-secret SMARTCAMPUS_ORDINARY_GROQ_ACCOUNT_TAG only on the bound backend
   and record exactly matching policy proof in the isolated database. Review the
   account tag and policy again on any key/org/project/plan change; never read a
   secret value from Vercel or include it in evidence.
3. An operator uses the already-authorized DB channel to write the singleton
   policy row. Store a SHA-256 of separately reviewed non-secret evidence, actual
   limit values (clamped to the official Free ceilings), and a verification expiry
   of no more than 24h. Unset, mismatched, incomplete or stale proof fails closed
   for external dispatch. If operating use cannot keep that proof fresh, do not
   roll out. This code does not implement monitoring credentials, automatic proof
   renewal or provider account verification.
4. In a matching Preview only, measure existing synthetic ordinary traffic with
   SMARTCAMPUS_GROQ_RATE_LIMIT_OBSERVATIONS=1. The SDK uses the same one request
   and emits only known bounded numerical RPD/TPM headers. Neither raw errors,
   model payloads, account identifiers, keys nor user identities are collected.
   No extra calls solely to populate headers. Distinguish missing/stale
   observations from zero; request headers are **RPD**, token headers **TPM**,
   and neither shows actual RPM/TPD or plan. HTTP 429 settlements use
   outcome_code=provider_rate_limit for sanitized SQL aggregate counts; an
   admission denial before HTTP is not an upstream 429.
5. When fail-closed guard is enabled, the product ceilings become:
   - 15 external ordinary-chat sends per student in each Almaty calendar day,
     shared app 90 and registered class 75 at most, lowered by account evidence
     or external bounds. The remaining 15 class slots are shared with non-student
     traffic; 15/person is a ceiling, not an allowance guarantee.
   - Independent provider-facing rolling lookbacks: 24h RPD and TPD, 60s RPM
     and TPM, at most 90, 165,000, 4, 6,000 before subtracting outside hard bounds.
     Conservative full 1,500-token holds, uncertain sends, zero inferred cache
     credits and charged overruns are counted. Local syllabus responses do
     not create a reservation. Existing 2 concurrent and other app guards remain.
     No separation by API key: changing keys does not create a new pool.
   - Existing app rollup/digest has 110/90 hardcoded with Almaty midnight. Before
     any later production activation, adapt the **same read-only aggregate** to
     derive active global/student app caps and read separate rolling provider
     headroom; alternate use consumes both constraints. Display an absent or
     expired provider proof as unverified; app limits are not Groq balances.
     Keep DAU/MAU, activity receipts, historical counters, existing dashboard
     semantics and Full Syllabus Assistant quota independent.
6. Rollback: do not delete ledgers or force a down migration. Keep strict mode
   enabled with invalid/unavailable evidence to shut external ordinary Groq
   without affecting local answers. Older app/new DB OFF is unchanged; older app
   in strict mode cannot send without a trusted account tag and normally sees
   unavailable. Re-enable prior external path only if permission, separate safe
   organization caps/paid guard and hosted verification explicitly permit it.
   Holding enforced=false as shipped **does not certify existing 110/90**
   as safe against a 100-RPD Free organization; it only preserves deployed v1.
7. Full-document traffic is separate. Any new provider for ordinary chat needs
   ordinary-purpose consent, structured excerpts only, pinned exact server route
   and a per-mode reserve in a single authoritative account ledger. If ordinary
   and full assistant share an account, both modes draw down the total once;
   preserve a reserved Full Syllabus slice at admission (do not duplicate or
   invent quota). Do not fallback after an ambiguous send.

## Worked capacity, proposal only

The ordinary selector reserves up to 1,200 bounded input tokens including framing
plus 300 completion/reasoning tokens (1,500 total estimate). Four starts in any
rolling minute can consume the 6,000-token local minute envelope; dispatch
concurrency is still two. Proposed 75 student/day uses up to 112,500 reserved
tokens, below the 165,000 daily envelope; daily requests and burst limits
normally bind before steady-state tokens at these assumptions. At zero outside
spend and no expiration or health reduction, 10/25/50/100 DAU would share at
most 75 external ordinary-student sends/day (mean 7.5/3/1.5/0.75). At 3 external
sends/student/day the coverage is 30/30, 75/75, 75/150, 75/300. Local answers are
not counted. Long-document QA and non-verified provider capacity are not added.
The higher advertised 15 ceiling cannot be promised to all users. These figures
are engineering ceilings, not observed account remaining balance.

Groq list prices reviewed 2026-12-22: $0.17 input and $0.36 output per million
tokens (cached input $0.09/M). Hypothetical paid envelope for 1,200+300 is
about $0.000312/call, not authorization to spend. True cost must be $0. No
provider request or account/Billing mutation was made in this code review.
Official sources: [organization limits and header semantics](https://console.groq.com/docs/rate-limits),
[exact model and list pricing](https://console.groq.com/docs/model/openai/gpt-oss-20b),
[tiers](https://console.groq.com/docs/service-tiers), [data policy/ZDR](https://console.groq.com/docs/your-data).
