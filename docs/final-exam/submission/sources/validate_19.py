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

    final_snapshots = [row for row in burnup if row["series_id"] == "FINAL21"]
    assert final_snapshots, "Missing FINAL21 observations"
    assert all(row["scope_total"] == "21" for row in final_snapshots)
    for row in final_snapshots:
        if row["accepted_done"].isdigit() and row["remaining_not_done"].isdigit():
            assert int(row["accepted_done"]) + int(row["remaining_not_done"]) == 21
        assert row["source"], f"Missing source for FINAL cutoff {row['cutoff_date_almaty']}"
    required_cutoffs = {
        ("2026-12-17", "10:00"): {
            "counts": ("5", "16"),
            "ledger": "5 Done / 16 not Done",
        },
        ("2026-12-18", "10:00"): {
            "counts": ("6", "15"),
            "ledger": "6 Done / 15 In Progress",
        },
        ("2026-12-18", "19:21:50"): {
            "counts": ("6", "15"),
            "ledger": "6 Done / 13 In Progress / 2 Review",
        },
    }
    indexed_cutoffs = {
        (row["cutoff_date_almaty"], row["cutoff_time_almaty"]): row
        for row in final_snapshots
    }
    for cutoff, requirement in required_cutoffs.items():
        row = indexed_cutoffs.get(cutoff)
        assert row is not None, f"Missing required reviewer cutoff {cutoff}"
        assert (row["accepted_done"], row["remaining_not_done"]) == requirement["counts"]
        assert "reviewer-confirmed" in row["classification"]
    assert any(row["accepted_done"] == "unknown" for row in burnup)
    monthly_forecast = [
        row for row in forecast
        if row["scenario"] == "Historical baseline" and row["period"].startswith("M")
    ]
    assert len(monthly_forecast) == 13
    assert [monthly_forecast[i]["cumulative_net_usd"] for i in (0, 9, 10, 12)] == [
        "-800", "-30", "490", "2040"
    ]

    daily_cutoffs = {
        (row["observed_date"], row["observed_time_almaty"]): row
        for row in daily
        if row["scope"] == "FINAL scope (21 tasks)"
    }
    for cutoff, requirement in required_cutoffs.items():
        assert cutoff in daily_cutoffs, f"Missing dated ledger event {cutoff}"
        assert "reviewer-confirmed" in daily_cutoffs[cutoff]["event_class"]
        event = daily_cutoffs[cutoff]["work_or_status_event"]
        assert requirement["ledger"] in event

    timeline = (DOCS / "monitoring" / "EVENT_TIMELINE.md").read_text(encoding="utf-8")
    event_rows = [line for line in timeline.splitlines() if line.startswith("| 2026-")]
    assert 8 <= len(event_rows) <= 15, f"Timeline has {len(event_rows)} dated events"
    assert "Git PR merge events" in timeline
    assert "ClickUp task closure records" in timeline
    retrospective = (DOCS / "monitoring" / "RETROSPECTIVE.md").read_text(encoding="utf-8")
    assert all(f"P-0{i}" in retrospective for i in range(1, 4))
    assert "Unconfirmed" in retrospective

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
    actual_minutes = contribution["actual_human_minutes"]
    if actual_minutes is not None:
        assert isinstance(actual_minutes, int) and actual_minutes >= 0
        assert contribution.get("actual_human_minutes_evidence")
    confirmer = contribution["confirmed_by"]
    confirmed_at = contribution["confirmed_at"]
    assert (confirmer is None) == (confirmed_at is None)
    if confirmer is not None:
        assert isinstance(confirmer, str) and confirmer.strip()
        assert isinstance(confirmed_at, str) and confirmed_at.strip()
        assert contribution.get("confirmation_evidence")

    pdf = DOCS / "submission" / "08-financial-and-resource-management-report.pdf"
    reader = PdfReader(str(pdf))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert len(reader.pages) == 4
    for phrase in (
        "2,040", "M10", "unknown", "FINAL-15", "speaker notes",
        "reviewer-attested", "18 Dec", "10:00",
    ):
        assert phrase.lower() in text.lower(), f"PDF is missing {phrase!r}"
    assert not any(token in text for token in
                   ("{{FORECAST}}", "{{ACTUALS}}", "{{EFFORT}}",
                    "{{CHARTS}}", "{{CONTRIBUTORS}}"))
    uris = {
        annotation.get_object().get("/A", {}).get("/URI")
        for page in reader.pages
        for annotation in (page.get("/Annots") or [])
        if annotation.get_object().get("/A", {}).get("/URI")
    }
    assert all("app.clickup.co/" not in uri and "/blob/feature/" not in uri for uri in uris)
    assert uris, "PDF has no clickable source references"
    assert any("a1b0e7d640c561aac52ede5fe2ce7339b44fa8a3/docs/final-exam/finance/FORECAST.csv" in uri for uri in uris)
    assert any("5c3e11afda6772efaa17c534fe418983013dfa47" in uri for uri in uris)
    assert any("1100310000326391" in uri for uri in uris)

    print(
        f"PASS: arithmetic/scenarios, {len(burnup)} burnup rows, "
        f"{len(final_snapshots)} FINAL cutoffs, {len(daily)} dated ledger rows, "
        f"{len(event_rows)} timeline events, "
        f"3 proposed actions, activity/JSON schemas, and "
        f"{len(reader.pages)}-page PDF text/links"
    )


if __name__ == "__main__":
    main()
