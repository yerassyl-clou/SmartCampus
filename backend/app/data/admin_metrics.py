"""Project frozen DATA_OPS_V2 rows without deriving counts from client events."""

import csv
from datetime import datetime, timedelta
from io import StringIO
from uuid import UUID
from zoneinfo import ZoneInfo

COMMON = (
    "snapshot_id",
    "workspace_id",
    "release_id",
    "classification",
    "mode",
    "window_from",
    "window_until",
    "timezone",
    "as_of",
    "observed_from",
)
FIELDS = COMMON + (
    "metric",
    "effective_from",
    "effective_until",
    "value",
    "denominator",
    "coverage_status",
    "coverage_percent",
    "coverage_as_of",
    "source_version",
    "limitation",
)
METRICS = ("total_registered", "new_registered", "active_accounts", "rolling_30_day_mau")
# Neither transfer intent nor generic document_ready proves either of these.
MISSING = {
    "syllabus_uploaded": "No confirmed syllabus transfer aggregate in DATA_OPS_V2 v2.7.0",
    "syllabus_ready": "Ready documents are not classified as syllabuses in DATA_OPS_V2 v2.7.0",
}


def project(rows: list[dict], snapshot: UUID, workspace: UUID, release: str) -> list[dict]:
    selected = {}
    common = None
    for source in rows:
        metric = source["metric"]
        if metric not in METRICS or source["mode"] != "live":
            continue
        row = {key: source[key] for key in FIELDS}
        scope = {key: row[key] for key in COMMON}
        if (
            scope["snapshot_id"] != str(snapshot)
            or scope["workspace_id"] != str(workspace)
            or scope["release_id"] != release
            or scope["classification"] != "registered"
            or scope["timezone"] != "Asia/Almaty"
            or not scope["as_of"]
            or (common is not None and scope != common)
            or metric in selected
        ):
            raise ValueError("inconsistent snapshot")
        common = scope
        status = row["coverage_status"]
        if status not in ("complete", "partial", "unavailable"):
            raise ValueError("unknown coverage")
        if status == "unavailable" or row["value"] is None:
            row.update(
                value=None,
                coverage_status="unavailable",
                coverage_percent=None,
                limitation=row["limitation"] or "No confirmed value for this interval",
            )
        elif status == "partial" and not row["limitation"]:
            row["limitation"] = "Partial source coverage"
        # A complete receipt for a clipped interval does not cover a full day/month.
        if (
            status == "complete"
            and row["value"] is not None
            and metric in ("active_accounts", "rolling_30_day_mau")
            and row["effective_until"]
            and row["effective_from"]
        ):
            end = datetime.fromisoformat(row["effective_until"]).astimezone(ZoneInfo("Asia/Almaty"))
            day = end.replace(hour=0, minute=0, second=0, microsecond=0)
            start = day - timedelta(days=29 if metric == "rolling_30_day_mau" else 0)
            if datetime.fromisoformat(row["effective_from"]) > start:
                row.update(
                    coverage_status="partial",
                    coverage_percent=None,
                    limitation="Observation starts after the activity window opens",
                )
        if any(
            isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) for v in row.values()
        ):
            raise ValueError("unsafe spreadsheet cell")
        for key in ("value", "denominator"):
            if row[key] is not None and (type(row[key]) is not int or row[key] < 0):
                raise ValueError("invalid aggregate")
        selected[metric] = row

    if not common:
        raise ValueError("missing snapshot")
    result = []
    for metric in (*METRICS, *MISSING):
        if metric in selected:
            result.append(selected[metric])
        else:
            result.append(
                dict.fromkeys(FIELDS)
                | common
                | {
                    "metric": metric,
                    "coverage_status": "unavailable",
                    "limitation": MISSING.get(metric, "Metric absent from frozen snapshot"),
                }
            )
    return result


def export_csv(rows: list[dict]) -> str:
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: "null" if v is None else v for k, v in row.items()})
    return stream.getvalue()
