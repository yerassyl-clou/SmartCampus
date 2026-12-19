# FINAL-13 operator report

The [JSON](normal.json) and [CSV](normal.csv) are synthetic HTTP examples checked
by test_admin_metrics.py. The live/registered labels exercise the SQL row shape
offline. No production counts are included. DAU and MAU use the pilot fixture.
Registration values here simulate a dated eligibility receipt and a measured zero.

Use the existing workspace auth settings and set the server-only
`SMARTCAMPUS_METRICS_WORKSPACE_ID`, `SMARTCAMPUS_METRICS_RELEASE_ID` and
`SMARTCAMPUS_METRICS_OBSERVED_FROM` from the verified release and observation
record. Missing configuration fails closed. Send the current workspace bearer
token on each request. The PostgREST calls use the publishable key and that
token. The session response's owner label is never an operator grant.

* GET `/api/v2/admin/metrics?from=2026-11-01&to=2026-12-08T05:00:00Z`
  freezes a report. Use a half-open interval up to 90 days. Dates mean
  Almaty midnight and timestamps require an offset. The end is also the
  historical cutoff. Supply a full 30-day envelope for rolling MAU.
* Read `data[0].snapshot_id` and reuse it for GET
  `/api/v2/admin/metrics/export?snapshot_id=<uuid>` or replay JSON via
  `/api/v2/admin/metrics?snapshot_id=<uuid>`. CSV nulls are literal `null`.
  Keep partial coverage visible, including effective bounds.
* DATA_OPS_V2 v2.7.0 computes eligibility and distinct activity in SQL.
  Only ready owned documents, saved deadlines and successful cited answers
  qualify. A login never qualifies. Dated eligibility and registration
  evidence and exact interval coverage are required for historical counts.
  Missing evidence remains unavailable. No generic document or intent is
  counted as a syllabus. Separate confirmed transfer and ready aggregates
  need a future producer and frozen RPC support.
* During integration remove the duplicate FINAL-11 deny-only route in the
  combined candidate. Retain a single handler per path and test the actual
  UI and operator credentials in an approved isolated environment.
