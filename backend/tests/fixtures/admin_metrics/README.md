# FINAL-13 operator report

The [JSON](normal.json) and [CSV](normal.csv) are synthetic HTTP examples checked
by test_admin_metrics.py. The live/registered labels exercise the SQL row shape
offline. No production counts are included. DAU and MAU use the pilot fixture.
Registration values here simulate a dated eligibility receipt and a measured zero.

The workspace service creates reports with an authenticated POST to
`/api/v2/admin/metrics` with an empty object and an Idempotency-Key UUID.
Replay the same snapshot through GET with `?snapshot_id=<uuid>` on that
path or `/api/v2/admin/metrics/export`. Each call rechecks operator access.
The historical #76 HTTP transport runs only inside the offline test suite.

The window contains today and the previous 29 calendar days in Asia/Almaty,
up to the snapshot cutoff. Membership and confirmed registered accounts
exclude operators. Only ready documents, confirmed deadlines and grounded
replies qualify as activity. A syllabus requires an explicit declaration.
User messages, saved assistant replies and unique chat users count separately.
The local producer captures operations from installation. Unobserved intervals
stay partial and missing evidence stays null with a reason. The offline pair
also tests unavailable rows before additional activity receipts exist.
