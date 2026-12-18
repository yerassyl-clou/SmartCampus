# Resource and cost baseline

**Owner: Gleb · Status: planning baseline; actuals not verified**
**As of: 18 December 2026, Asia/Almaty**

## Separate the economic model from exam operations

| View | Amount / status | Classification |
|---|---|---|
| Historical annual business projection | $2,040 projected net from 28 department-months | Historical forecast from SRC-03; not actual revenue, signed demand or current funding |
| Exam-window billed-operations budget | $0 cap | Budget control from V2 plan; not a verified zero invoice |
| Actual provider charges | Unknown | No billing receipt or authorized usage snapshot in the reviewed materials |
| Human/operator effort | Unknown | Planning estimate is not an actual timesheet; unpaid work is not zero effort |

The source workbook and monthly distribution for the historical forecast are
not available in this repository snapshot. See `FORECAST.csv`; its annual
scenario is calculated once, M1-M12 are deliberately unallocated, and the
historical M10 claim is unverified.

## Scenario planning (estimates, not observations)

The following are planning figures in the approved V2 contract. Actual
provider entitlements, consumption and headroom were not observed in the
available evidence. Demand estimates do not guarantee that the provider
account can serve the cohort.

| Cohort | Documents / source storage demand | Estimated DB demand | Desired AI demand / application daily ceiling | Non-AI requests/day | Guard / expected action |
|---|---|---:|---|---:|---|
| 10 | 40 / 80 MB | 60.8 MB | 60 / 110 | 250 | 40 ingestion attempts/day; reserve AI usage before sending; stop at guard |
| 20 | 80 / 160 MB | 71.6 MB | 100 / 110 | 500 | Spread ingestion over at least two full daily caps; defer at capacity |
| 30 | 120 / 240 MB | 82.4 MB | 140 / 110 | 750 | At most 110 AI requests and 40 ingests/day; prioritize bounded use |
| 100 stress | 400 / 800 MB desired | 158 MB before ceilings | 420 / 110 | 2,500 | Global originals cap 700 MB; reject/defer new work at caps; no upsell implied |

Planning assumptions in the approved contract: each student creates 2
courses, uses 4 documents averaging 2 MB, processed documents consume about
0.25 MB each in database demand, and profile/history/events add about
0.08 MB per student. These are scenario inputs, not measured usage.

## Controls and unresolved verification

- Supabase Free published limits in the V2 contract include 500 MB database
  per project and 1 GB Storage; actual account state and remaining capacity
  are unknown. Application controls include 10 MB per object, 10 courses per
  owner, 5 documents per course, 40 MB per owner and 700 MB shared stored /
  reserved bytes.
- The V2 plan sets database warning/stop markers of 250/300 MB, but they
  require observed measurement and a conservative projection before use.
- Groq application admission is capped at 110 requests/day, 4/minute and
  reserved token partitions. Provider headers and current account limits
  must be checked; published reference limits are not entitlements.
- Vercel account entitlements, measured execution and billing remain
  unknown. The plan's published service limits are reference values only.
- If account usage or billing cannot be verified, do not claim zero spend.
  Keep the live workspace disabled, stop new uploads/dynamic demo at guard,
  and use a clearly labeled synthetic replay only if independently allowed.
- Actual usage, charges, labor and approved costs belong in FINAL-19 with
  dated source evidence. Do not replace missing actuals with estimates or
  zeros.

## Source

`docs/final-exam/AGENT_PLAYBOOK.md` (SRC-02), resource and quota contract;
`docs/final-exam/SOURCE_REGISTER.md` (SRC-03, SRC-09); `FINAL-15_Guide.md`.
