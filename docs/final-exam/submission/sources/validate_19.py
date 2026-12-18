#!/usr/bin/env python3
"""Validate the FINAL-19 finance, performance and handoff packet."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DOCS = ROOT / "docs" / "final-exam"
sys.path.insert(0, str(HERE))
import build_08  # noqa: E402


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        if reader.fieldnames is None or any(None in row for row in rows):
            raise AssertionError(f"CSV has inconsistent columns: {path}")
        return rows


def main() -> None:
    build_08.validate_forecast()
    burnup = read_csv(DOCS / "monitoring" / "BURNUP.csv")
    daily = read_csv(DOCS / "monitoring" / "DAILY_PERFORMANCE.csv")
    forecast = read_csv(DOCS / "finance" / "FORECAST.csv")
    assert len(daily) == 15, f"Expected 15 dated work/evidence records, got {len(daily)}"

    final_snapshots = [row for row in burnup if row["series_id"] == "FINAL21"]
    assert [(row["accepted_done"], row["remaining_not_done"])
            for row in final_snapshots] == [("3", "18"), ("3", "18")]
    assert all(row["scope_total"] == "21" for row in final_snapshots)
    assert any(row["accepted_done"] == "unknown" for row in burnup)
    assert len([row for row in forecast if row["period"].startswith("M")]) == 12

    timeline = (DOCS / "monitoring" / "EVENT_TIMELINE.md").read_text(encoding="utf-8")
    event_rows = [line for line in timeline.splitlines() if line.startswith("| 2026-")]
    assert 8 <= len(event_rows) <= 15, f"Timeline has {len(event_rows)} dated events"
    retrospective = (DOCS / "monitoring" / "RETROSPECTIVE.md").read_text(encoding="utf-8")
    assert all(f"P-0{i}" in retrospective for i in range(1, 4))

    activity = read_csv(DOCS / "activity" / "FINAL-19.csv")
    assert len(activity) >= 1
    for field in ("local_date", "stable_id", "owner", "started_at", "end",
                  "planned_minutes", "hands_on_minutes_or_null", "effort_type",
                  "from_status", "to_status", "blocker", "source"):
        assert field in activity[0], f"Missing activity field: {field}"

    contribution = json.loads(
        (DOCS / "contributions" / "FINAL-19.json").read_text(encoding="utf-8")
    )
    assert contribution["id"] == "FINAL-19"
    assert contribution["actual_human_minutes"] is None
    assert contribution["confirmed_by"] is None

    pdf = DOCS / "submission" / "08-financial-and-resource-management-report.pdf"
    reader = PdfReader(str(pdf))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert len(reader.pages) >= 3
    for phrase in ("2,040", "M10", "unknown", "FINAL-15", "speaker notes"):
        assert phrase.lower() in text.lower(), f"PDF is missing {phrase!r}"
    assert not any(token in text for token in
                   ("{{FORECAST}}", "{{ACTUALS}}", "{{EFFORT}}",
                    "{{CHARTS}}", "{{CONTRIBUTORS}}"))
    assert any(
        annotation.get_object().get("/A", {}).get("/URI")
        for page in reader.pages
        for annotation in (page.get("/Annots") or [])
    ), "PDF has no clickable source references"

    print(
        f"PASS: arithmetic/scenarios, {len(burnup)} burnup rows, "
        f"{len(daily)} dated ledger rows, {len(event_rows)} timeline events, "
        f"3 proposed actions, activity/JSON schemas, and "
        f"{len(reader.pages)}-page PDF text/links"
    )


if __name__ == "__main__":
    main()
