# FINAL V2 Risk Register

**Baseline:** Approved FINAL task index, risk IDs and ratings  
**Owner input:** Gleb · **Evidence cut:** 18 December 2026, Asia/Almaty  
**State:** Canonical baseline IDs preserved; FINAL-14 recipient verification
and current disposition receipts are pending. Ratings below are the approved
baseline ratings, not a new likelihood assessment by the FINAL-15 owner.
The FINAL-14 issue log is a 16 December snapshot. The later FINAL-07 offline
acceptance is cited separately; it does not close any hosted gate.

## Register

| ID | Category / risk | Baseline likelihood × impact | Trigger / signal | Accountable owner(s) | Response / mitigation | Status at evidence cut | Evidence / source |
|---|---|---|---|---|---|---|---|
| RSK-V2-01 | Privacy / legal: real-data localization or processing authority unresolved | High × Critical | No qualified disposition by 30 Nov 12:40; without it, real Auth and files remain off | Yerassyl | Keep real Auth and personal files off; use only a separately lawful public synthetic demo; record the decision before release. | Open / release HOLD; no current authorized release ID verified. | Approved trigger/rating in [Task Index](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/TASK_INDEX.md); dated [FINAL-18 status](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/handoffs/FINAL-18.md). |
| RSK-V2-02 | Identity / external Google OAuth or account verification fails | Medium × High | External verified account is denied by consent/client configuration or trusted identity mapping is unavailable | Yerassyl / Ratislav | Do not enable real registration; disclose the block and retain a guest/synthetic path only if that path independently passes its gate. | Open / hosted provider acceptance not verified in the reviewed evidence. | Task Index baseline; FINAL-05 cloud/auth gate and release evidence required. |
| RSK-V2-03 | Privacy/security / tenant leak or UI direct-path bypass | Medium × Critical | Any T03/T08/T13 denial check fails or cross-owner access is observed | Gleb / Ratislav | Stop real APIs, disable affected grants, correct ownership checks, then replay two-account and direct-path cases on the exact candidate before release. | Open / local implementation evidence is not hosted two-account acceptance. | Task Index baseline; FINAL-03/07 local evidence limitations and [FINAL-14 open release issues](https://github.com/yerassyl-clou/SmartCampus/blob/137bc7eb3d3b529a871b29a8904dcc807c1d3000/docs/final-exam/risk/ISSUE_LOG.md). |
| RSK-V2-04 | Capacity / TUS, Storage or parser quota/latency strands uploads or reservations | High × High | Oversize, aborted or slow uploads can strand reservations. The earlier R14-02 snapshot recorded differing caps (10 MiB vs 10,000,000 bytes). | Gleb / Danaya / Yerassyl | Keep the accepted local 10,000,000-byte limit; use scoped leases, bounded parsing, verified cleanup and hard quota/defer behavior. Before enabling hosted upload, verify resume and two-account isolation in an authorized environment. | Open for hosted verification. FINAL-07 reconciled the cap offline; hosted Storage/TUS resume, two-account isolation and account headroom remain unverified. | Task Index baseline; [accepted offline ingestion QA](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/quality/INGESTION_QA.md) and [historical FINAL-14 issue R14-02](https://github.com/yerassyl-clou/SmartCampus/blob/137bc7eb3d3b529a871b29a8904dcc807c1d3000/docs/final-exam/risk/ISSUE_LOG.md). |
| RSK-V2-05 | Cost/service capacity / Groq request or token pressure | High × High | Provider headers/counters fall below budget or quota responses occur | Ratislav / Gleb | Tighten quota, reserve before dispatch, keep same-tier admitted-message behavior, disable fan-out and expose safe limit UX. | Open / project-wide provider usage and current account headers unavailable; actual spend unknown. | Task Index baseline; R14-01 identifies `F11-PROVIDER-01` as fail-closed; [resource plan](../finance/RESOURCE_PLAN.md) records assumptions, not measured headroom. |
| RSK-V2-06 | Delivery / owner capacity shortfall or earlier LMS cutoff | High × High | Differentiated owner availability is unconfirmed at the 25 Nov planning gate or the official LMS cutoff precedes planned completion | Yerassyl | Publish artifact skeleton early, prioritize Must scope, document compression/fallback and preserve formal review. Confirm capacity and official cutoff rather than assume. | Open / capacity unconfirmed; current 19 Dec packaging target is internal and official 20 Dec cutoff hour remains unconfirmed. | Task Index baseline; R14-03 reports stage/release decision evidence incomplete; dated submission overlay in [Roadmap](../planning/ROADMAP.md). |
| RSK-V2-07 | Adoption / weak participant response | Medium × Medium | Fewer than five verified eligible participants by 1 Dec 12:00 | Danaya / Yerassyl | Only after release approval, use one permitted reminder and prepare honest null/small-sample reporting; never recruit during HOLD. | Unmeasured / release and recruitment remain HOLD; no pilot denominator or outcomes available. | Task Index baseline; dated [FINAL-18 status](https://github.com/yerassyl-clou/SmartCampus/blob/96f682c82864184012dab4e3e62f0e0e2e51e89b/docs/final-exam/handoffs/FINAL-18.md). |
| RSK-V2-08 | Quality / invalid source citation or inferred deadline | Medium × High | T09 returns a wrong source excerpt or T12 auto-converts a relative/ambiguous date | Ratislav / Gleb | Do not infer missing support or auto-create deadlines; show safe insufficient-evidence state and retain the original source context; block release on a Must failure. | Open / no current integrated hosted acceptance for these cases is established here. | Task Index baseline and approved [US05/US06 criteria](../requirements/USER_STORIES.md). |

The ID, baseline rating, named owners and original trigger are preserved from
the approved Task Index; they are not newly invented FINAL-15 candidate IDs.
Status notes distinguish a known open gate from an unmeasured event. Where
the baseline gives no current probability observation, this register does
not derive one from elapsed time or local tests.

## FINAL-14 transfer

| Handoff | Recipient | Payload | State / receipt |
|---|---|---|---|
| H-F15-RATISLAV-01 | Ratislav / [FINAL-14](https://app.clickup.com/t/z8q7hby8dx) | Canonical RSK-V2-01…08 IDs, baseline ratings, triggers, owners, responses, current evidence and related FINAL-14 open issues. RSK-V2-04 maps directly to R14-02; R14-01/03 describe release/provider/authorization gates; R14-04 is related UI/admin qualification context, not a replacement risk ID. | Ready for recipient check after this revision is published; no FINAL-14 receipt or acceptance is recorded yet. Request Ratislav to confirm the mapping and file-07 reuse. Source: [FINAL-14 issue log at SHA `137bc7e`](https://github.com/yerassyl-clou/SmartCampus/blob/137bc7eb3d3b529a871b29a8904dcc807c1d3000/docs/final-exam/risk/ISSUE_LOG.md). |

The FINAL-14 `R14-01`…`R14-04` items are related open release issues, not
replacement risk IDs. The issue log is pinned at SHA
`137bc7eb3d3b529a871b29a8904dcc807c1d3000`. Do not mark an issue resolved
because a mitigation is planned; Ratislav records the consumer decision and
exact evidence.

## Change control and review

No new scope change is proposed by this register. A changed owner, rating,
trigger, mitigation or release mode needs an explicit coordinator/recipient
decision with dated evidence. Public deployment and recruitment remain HOLD
until the applicable legal, authorization, privacy, quota and technical gates
are verified on an exact candidate.
