# AI provider budgets in Grafana — isolated Preview only

This is additive operations packaging, not an application migration, a quota
change, a provider approval, or a production dashboard update. Use after the
reviewed Preview database and exact app SHA are ready. Existing product
analytics (DAU/MAU, users, documents, ordinary chat and historic Groq counters)
remain unchanged.

## Three different observations

| Surface | Meaning | Never infer |
| --- | --- | --- |
| Provider/account quota evidence | Current verified account/model/window limit and matching headroom. Record only documented exact organization or provider headers/dashboard and preserve provider reset/window semantics. | More headroom after creating another API key; model context length as throughput; missing remaining quota as zero or full; cash spend from token use. |
| Application limits / Assistant local brakes | Its own admitted windows, reservations and cap, including unknown outcomes kept on hold. Distinct ordinary and full-document lanes. | Provider account allowance or an admission permit. Two lanes using the same vendor account are a shared pool, never additive. |
| Application dispatch and status | Normalized privacy-safe budget and terminal indicators. A mark is an app send boundary, not proof of delivery. The Assistant ledger counts only proven decoded 429s as a lower bound; the ordinary ledger currently folds 429 into `provider_error`. | Complete upstream 429 coverage from those old rows, local throttle events as vendor responses, exact number of participants, or a money charge. |

RPD, RPM, TPM, TPD, neurons/day, account grant tokens, and concurrency each
have their own row and unit. Do not sum windows, models/aliases of a pool, or
the two lane rows for the same provider. A missing window end is *unknown*,
not UTC/Almaty midnight. AxForge's free period requires its own verified
start/end; don't infer a month from the calendar. Incident counts and
rollups use UTF-8-safe fixed enum labels only.

## Isolate the datasource

1. Verify project ID, owning organization, environment and trusted operator role
   against the accepted Preview receipt. **If uncertain, stop.** Do not use
   the production Supabase project, the current `SmartCampus Production`
   Grafana datasource, or a shared DB administrator login.
2. Through the existing secret workflow create the standalone PostgreSQL login
   `smartcampus_provider_budget_preview_reader` in the verified Preview DB
   with no memberships, no elevated permissions, `NOINHERIT`, and a unique
   secret. Permit no create/write in the datasource. Don't paste the login
   or credentials into JSON, logs, CLI history or documentation. Require
   the exact TLS Supabase endpoint; set the reader statement timeout to four
   seconds. Verify it cannot read participant, workspace or ledger tables.
3. In the **same approved setup session**, attest the verified environment with
   `SET smartcampus.ops_analytics_target = 'isolated_preview';`, then run
   `database/supabase/operations/provider_budget_observability_preview.sql`.
   Script also insists on the exact already-existing isolated Preview login
   role `sc_assistant_preview_login` and checks the dashboard role. This is
   a scope sanity check, not a replacement for verifying the actual database.
   New schema creation intentionally fails if the name already exists; reconcile
   any previous outcome instead of retrying or overwriting. Take no production
   action merely because the script exists.
4. Create a separate private PostgreSQL Grafana datasource for that login; no
   anonymous, shared link, production credentials, or cross-environment reads.
   Import `smartcampus-ai-provider-budget-preview.json` into a private
   engineering folder and bind only that Preview datasource. Check RBAC, inspect
   queries as the intended viewer, and run bounded `EXPLAIN` at representative
   size before enabling the five-minute refresh. Do not edit the existing
   SmartCampus live dashboard or create public screenshots of this one.

## Populate evidence without provider transmissions or personal data

The role running Grafana cannot write or view internal receipts. A reviewed,
dedicated operator collector, once approved, replaces each observed-limit row
only with exact account evidence, verified zero paid continuation, real
scope/window and a short validity (maximum 15 minutes). Project application
limit rows are independently supplied by the exact admission policy/ledger
revision, not copied from the provider. When limits are known but quota balance
isn't, leave `remaining_units` null. Vendor docs, rate headers that only give
daily requests and input/combined token minutes, or an API key alone do not
prove all dimensions. Store no headers verbatim and no account/model keys,
endpoint URL, provider receipt ID, organization ID or other identifiers.
The table is not a dispatch authority and setting a row cannot enable a route.

Exact upstream HTTP 429 requires a future bounded aggregate producer at the
trusted network boundary for each promoted app/provider lane. Count only an
observed status 429, before body normalization; use privacy-safe per-hour
replacement snapshots with coverage, not increment-from-replayed-log reads.
Never de-duplicate on question text. Count transport attempts separately from
logical chat operations; suppress any private event ID before exporting. No
request contents, authorization values, remote error bodies or stack traces.
Only mark a closed UTC hour complete when you know the whole stream was
processed, including proven zero hours. The dashboard displays the 24-hour
exact count only with 24 verified hours. Partial/lost telemetry stays unknown.
For a provider confirmation human or plugin, prefer existing account readbacks,
not new inference just to fill a dashboard.

Application-rejected no-send cases are separate. Confirmed billing guard
rejections are counts where existing settlement durably carries that
classification; not all prevented attempts are persisted by the current code.
No interval is declared fully observed by a missing row. Remove old exact-status
rollup buckets after the operator's approved minimal retention by the collector;
no retention or cleanup job is enabled here. Dashboard reads do not make the
metadata stale threshold disappear and cannot write to upstream storage.

## Acceptance and rollback

- Local: `python -B tools/full_syllabus/check_provider_budget_dashboard.py --postgres-bin <local-bin>`.
  Disposable PostgreSQL fixtures validate syntax, role access, NULL, staleness,
  secretless projection, shared-lane isolation, proper zero/unknown distinction and 429 coverage.
- Hosted Preview: after exact migration and app pinned, reconcile a single
  synthetic existing/approved probe with aggregate-only diagnostics. Reconcile
  reserve and actual separately; 429 can be tested with an offline stub.
  No provider, telemetry or product dashboard mutation was made by this patch.
- Current production dashboard remains authoritative for its historical
  metrics; do not add this schema to prod until a separate approval and a
  different explicitly production-scoped reviewed artifact.
- Roll back by removing only this private dashboard/datasource and reader access.
  Disable refresh before revocation. Views and reports never change provider
  controls or product records; do not undo production events or reopen gates.

References: [Grafana PostgreSQL data source](https://grafana.com/docs/grafana/latest/datasources/postgres/),
[Groq account limits and header units](https://console.groq.com/docs/rate-limits),
[Cloudflare Workers AI pricing/neurons](https://developers.cloudflare.com/workers-ai/platform/pricing/).
