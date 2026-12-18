"""Check FINAL-18 metrics using the checked-in synthetic fixture only."""

import csv
from copy import deepcopy
from datetime import datetime, time, timedelta
import json
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo


HERE = Path(__file__).resolve().parent
ALMATY = ZoneInfo("Asia/Almaty")
QUALIFYING = {"document_ready", "deadline_saved", "chat_grounded"}
ELIGIBILITY_FLAGS = ("verified_at_event", "consented_at_event", "server_committed")
ENVELOPE = (
    "snapshot_id", "as_of", "release_id", "timezone", "observed_from",
    "classification", "source_version",
)
FIELDS = ("metric", "from", "until", "value", "denominator", "availability", "limitation")
REQUIRED_SURFACES = {"sql", "api", "ui", "csv"}
LIMITATIONS = {
    "observed": "",
    "partial": "known observation window starts after the requested window",
    "unavailable": "activity source unavailable",
}


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.utcoffset() is None:
        raise ValueError("timestamps must include a UTC offset")
    return result


def activity_windows(as_of, observed_from):
    local_date = as_of.astimezone(ALMATY).date()
    return {
        "dau": datetime.combine(local_date, time.min, ALMATY),
        "mau_30d": datetime.combine(local_date - timedelta(days=29), time.min, ALMATY),
        "eligible_active": observed_from,
    }


def required_boolean(record, field):
    value = record.get(field)
    if type(value) is not bool:
        raise ValueError(f"{field} must be a Boolean")
    return value


def eligible_events(events, release_id):
    event_ids = {}
    operations = {}
    for event in events:
        actor = event.get("actor")
        if not isinstance(actor, str) or not actor.strip():
            raise ValueError("actor must be a nonblank string ID")
        flags = tuple(required_boolean(event, field) for field in ELIGIBILITY_FLAGS)
        previous = event_ids.setdefault(event["event_id"], event)
        if event != previous:
            raise ValueError("conflicting event ID")
        if (event["environment"], event["mode"], event["release_id"]) != (
            "production", "workspace", release_id
        ):
            continue
        if (event["cohort"] != "eligible" or not all(flags)
                or event["event_type"] not in QUALIFYING):
            continue
        key = (event["event_type"], event["operation_id"])
        occurrence = (actor, instant(event["occurred_at"]))
        if operations.setdefault(key, occurrence) != occurrence:
            raise ValueError("conflicting operation")
    return list(operations.values())


def project(scenario):
    meta = scenario["meta"]
    as_of = instant(meta["as_of"])
    observed_from = instant(meta["observed_from"])
    if observed_from > as_of:
        raise ValueError("observed_from is later than as_of")
    source_available = required_boolean(scenario, "activity_source_available")
    events = eligible_events(scenario["events"], meta["release_id"])
    rows = []
    for metric, start in activity_windows(as_of, observed_from).items():
        covered_start = max(start, observed_from)
        if covered_start == as_of:
            state, value = "unavailable", None
            limitation = "no elapsed observation coverage"
        elif not source_available:
            state, value = "unavailable", None
            limitation = LIMITATIONS[state]
        else:
            state = "observed" if covered_start == start else "partial"
            value = len({actor for actor, occurred in events if covered_start <= occurred < as_of})
            limitation = LIMITATIONS[state]
        rows.append({
            "metric": metric, "from": covered_start.isoformat(), "until": meta["as_of"],
            "value": value,
            "denominator": scenario["eligible_account_denominator"], "availability": state,
            "limitation": limitation,
        })
    return {"meta": meta, "metrics": rows}


def common_projection(surface):
    meta = surface["meta"]
    if set(meta) != set(ENVELOPE):
        raise ValueError("snapshot metadata fields differ")
    rows = []
    for metric in surface["metrics"]:
        if set(metric) != set(FIELDS):
            raise ValueError("metric fields differ")
        if metric["availability"] == "unavailable" and metric["value"] is not None:
            raise ValueError("unavailable count must be null")
        for field in ("value", "denominator"):
            count = metric[field]
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError(f"metric {field} must be a nonnegative integer or null")
        rows.append(metric)
    if len({row["metric"] for row in rows}) != len(rows):
        raise ValueError("duplicate metric in snapshot")
    return meta, sorted(rows, key=lambda row: row["metric"])


def reconcile(oracle, surfaces):
    missing = REQUIRED_SURFACES.difference(surfaces)
    if missing:
        raise ValueError(f"missing snapshot surfaces: {', '.join(sorted(missing))}")
    expected = common_projection(oracle)
    for name, projection in surfaces.items():
        if common_projection(projection) != expected:
            raise ValueError(f"{name} differs from the expected snapshot")


def csv_projection(path=HERE / "metrics-fixture.csv"):
    with path.open(newline="", encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    snapshot = {field: rows[0][field] for field in ENVELOPE}
    normalized_rows = []
    for row in rows:
        if any(row[field] != snapshot[field] for field in ENVELOPE):
            raise ValueError("CSV contains mixed snapshot metadata")
        metric = {field: row[field] for field in FIELDS}
        for field in ("value", "denominator"):
            metric[field] = None if metric[field] == "" else int(metric[field])
        normalized_rows.append(metric)
    return {"meta": snapshot, "metrics": normalized_rows}


class MetricsFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads((HERE / "metrics-fixture.json").read_text(encoding="utf-8"))
        if cls.fixture["meta"]["classification"] != "synthetic-offline":
            raise ValueError("this runner is limited to the offline example")

    def values(self, scenario=None):
        result = project(self.fixture if scenario is None else scenario)
        return {row["metric"]: row["value"] for row in result["metrics"]}

    def test_almaty_midnight_rolling_window_and_cutoff(self):
        self.assertEqual(self.values(), {"dau": 2, "mau_30d": 4, "eligible_active": 5})
        rows = {row["metric"]: row for row in project(self.fixture)["metrics"]}
        self.assertEqual(rows["dau"]["from"], "2026-12-08T00:00:00+05:00")
        self.assertEqual(rows["mau_30d"]["from"], "2026-11-09T00:00:00+05:00")
        self.assertEqual({row["until"] for row in rows.values()}, {"2026-12-08T10:00:00+05:00"})
        boundary_cases = {
            "out-of-ma": {"dau": 0, "mau_30d": 0, "eligible_active": 1},
            "start-of-ma": {"dau": 0, "mau_30d": 1, "eligible_active": 1},
            "previous-day": {"dau": 0, "mau_30d": 1, "eligible_active": 1},
            "start-of-day": {"dau": 1, "mau_30d": 1, "eligible_active": 1},
            "future-cutoff": {"dau": 0, "mau_30d": 0, "eligible_active": 0},
        }
        for event_id, expected in boundary_cases.items():
            with self.subTest(event_id=event_id):
                event = next(row for row in self.fixture["events"] if row["event_id"] == event_id)
                self.assertEqual(self.values(dict(self.fixture, events=[event])), expected)

    def test_exclusions_and_qualified_events(self):
        projected = eligible_events(self.fixture["events"], self.fixture["meta"]["release_id"])
        self.assertEqual({actor for actor, _ in projected}, set("abcdef"))
        self.assertEqual(len(projected), 7)

    def test_actor_must_be_a_nonblank_string_id(self):
        event = next(event for event in self.fixture["events"] if event["event_id"] == "start-of-day")
        for invalid in (None, "", " \t\n\u2003", 7, 7.0, True, [], {}):
            with self.subTest(actor=invalid):
                scenario = dict(self.fixture, events=[dict(event, actor=invalid)])
                with self.assertRaisesRegex(ValueError, "actor must be a nonblank string ID"):
                    project(scenario)
        for environment in ("production", "preview"):
            with self.subTest(actor="missing", environment=environment):
                missing = dict(event, environment=environment)
                del missing["actor"]
                with self.assertRaisesRegex(ValueError, "actor must be a nonblank string ID"):
                    project(dict(self.fixture, events=[missing]))

    def test_distinct_actor_ids_are_counted_once_per_window(self):
        events = {event["event_id"]: event for event in self.fixture["events"]}
        repeated = [events["start-of-day"], events["repeat-actor"]]
        self.assertEqual(repeated[0]["actor"], repeated[1]["actor"])
        self.assertEqual(self.values(dict(self.fixture, events=repeated)), {
            "dau": 1, "mau_30d": 1, "eligible_active": 1,
        })
        distinct = repeated + [events[key] for key in ("other-actor", "previous-day", "out-of-ma")]
        self.assertEqual(self.values(dict(self.fixture, events=distinct)), {
            "dau": 2, "mau_30d": 3, "eligible_active": 4,
        })

    def test_rejects_non_boolean_or_missing_eligibility_flags(self):
        event = self.fixture["events"][3]
        release_id = self.fixture["meta"]["release_id"]
        for field in ("verified_at_event", "consented_at_event", "server_committed"):
            for invalid in ("false", "true", 0, 1, 0.0, 1.0, None):
                with self.subTest(field=field, invalid=invalid):
                    malformed = dict(event, **{field: invalid})
                    with self.assertRaisesRegex(ValueError, f"{field} must be a Boolean"):
                        eligible_events([malformed], release_id)
            with self.subTest(field=field, invalid="missing on an excluded event"):
                malformed = dict(event, environment="preview")
                del malformed[field]
                with self.assertRaisesRegex(ValueError, f"{field} must be a Boolean"):
                    eligible_events([malformed], release_id)

    def test_boolean_eligibility_flags_are_accepted(self):
        event = self.fixture["events"][3]
        release_id = self.fixture["meta"]["release_id"]
        for field in ("verified_at_event", "consented_at_event", "server_committed"):
            for flag in (True, False):
                with self.subTest(field=field, flag=flag):
                    candidate = dict(event, **{field: flag})
                    self.assertEqual(len(eligible_events([candidate], release_id)), int(flag))

    def test_idempotent_replays_and_conflicts(self):
        scenario = deepcopy(self.fixture)
        events = scenario["events"]
        original = next(event for event in events if event["event_id"] == "start-of-day")
        events.extend([original, dict(original, event_id="replayed-operation")])
        self.assertEqual(project(scenario), project(self.fixture))
        self.assertEqual(len(eligible_events(events, scenario["meta"]["release_id"])), 7)
        for event_id in (original["event_id"], "conflicting-operation"):
            with self.subTest(event_id=event_id):
                conflict = dict(original, event_id=event_id, actor="changed")
                with self.assertRaisesRegex(ValueError, "conflicting"):
                    eligible_events(events + [conflict], scenario["meta"]["release_id"])

    def test_unavailable_versus_zero(self):
        missing = dict(self.fixture, activity_source_available=False, eligible_account_denominator=None)
        unknown = project(missing)
        self.assertEqual(common_projection(unknown), common_projection(self.fixture["unavailable_example"]))
        partial_sources = project(dict(self.fixture, activity_source_available=False))
        self.assertEqual({row["denominator"] for row in partial_sources["metrics"]}, {6})
        self.assertEqual({row["value"] for row in partial_sources["metrics"]}, {None})
        self.assertEqual(self.values(dict(self.fixture, events=[])), {
            "dau": 0, "mau_30d": 0, "eligible_active": 0,
        })
        invalid = deepcopy(unknown)
        invalid["metrics"][0]["value"] = 0
        with self.assertRaisesRegex(ValueError, "must be null"):
            common_projection(invalid)

    def test_known_partial_coverage(self):
        meta = dict(self.fixture["meta"], observed_from="2026-12-01T12:00:00+05:00")
        scenario = dict(self.fixture, meta=meta)
        rows = {row["metric"]: row for row in project(scenario)["metrics"]}
        self.assertEqual(rows["dau"]["availability"], "observed")
        self.assertEqual(rows["mau_30d"]["availability"], "partial")
        self.assertEqual(rows["mau_30d"]["from"], meta["observed_from"])
        self.assertEqual(rows["mau_30d"]["value"], 3)

    def test_equal_observation_endpoints_are_unavailable(self):
        meta = dict(self.fixture["meta"], observed_from="2026-12-08T05:00:00Z")
        scenario = dict(self.fixture, meta=meta)
        for row in project(scenario)["metrics"]:
            with self.subTest(metric=row["metric"]):
                self.assertEqual(instant(row["from"]), instant(row["until"]))
                self.assertEqual(row["availability"], "unavailable")
                self.assertEqual(row["limitation"], "no elapsed observation coverage")
                self.assertIsNone(row["value"])
                self.assertEqual(row["denominator"], self.fixture["eligible_account_denominator"])

    def test_reversed_observation_window_is_rejected(self):
        meta = dict(self.fixture["meta"], observed_from="2026-12-08T05:00:01Z")
        with self.assertRaisesRegex(ValueError, "observed_from is later than as_of"):
            project(dict(self.fixture, meta=meta))

    def test_midnight_dau_is_unavailable_while_longer_windows_have_coverage(self):
        meta = dict(self.fixture["meta"], as_of="2026-12-07T19:00:00Z")
        scenario = dict(self.fixture, meta=meta)
        self.assertEqual(self.values(scenario), {"dau": None, "mau_30d": 2, "eligible_active": 3})
        dau = next(row for row in project(scenario)["metrics"] if row["metric"] == "dau")
        self.assertEqual(dau["from"], "2026-12-08T00:00:00+05:00")
        self.assertEqual(instant(dau["from"]), instant(dau["until"]))
        self.assertEqual(dau["availability"], "unavailable")
        self.assertEqual(dau["limitation"], "no elapsed observation coverage")

    def test_partial_day_and_month_count_only_actual_coverage(self):
        meta = dict(self.fixture["meta"], observed_from="2026-12-08T09:59:59+05:00")
        rows = project(dict(self.fixture, meta=meta))["metrics"]
        for row in rows:
            with self.subTest(metric=row["metric"]):
                state = "observed" if row["metric"] == "eligible_active" else "partial"
                self.assertEqual(row["availability"], state)
                self.assertEqual(row["from"], meta["observed_from"])
                self.assertEqual(row["value"], 1)

    def test_nonempty_coverage_with_only_ineligible_events_can_report_zero(self):
        events = [event for event in self.fixture["events"] if event["event_id"] == "staff"]
        for row in project(dict(self.fixture, events=events))["metrics"]:
            with self.subTest(metric=row["metric"]):
                self.assertEqual(row["availability"], "observed")
                self.assertLess(instant(row["from"]), instant(row["until"]))
                self.assertEqual(row["value"], 0)

    def test_activity_source_availability_requires_a_boolean(self):
        invalid = dict(self.fixture, activity_source_available="false", events=[])
        with self.assertRaisesRegex(ValueError, "activity_source_available must be a Boolean"):
            project(invalid)

    def test_sql_api_ui_csv_parity(self):
        surfaces = dict(self.fixture["surface_examples"], csv=csv_projection())
        reconcile(project(self.fixture), surfaces)

    def test_reconciliation_requires_each_surface(self):
        baseline = (project(self.fixture), dict(self.fixture["surface_examples"], csv=csv_projection()))
        for oracle, surfaces in (baseline, self.midnight_projections()):
            snapshot = oracle["meta"]["snapshot_id"]
            for missing in ("sql", "api", "ui", "csv"):
                with self.subTest(snapshot=snapshot, missing=missing):
                    incomplete = surfaces.copy()
                    del incomplete[missing]
                    with self.assertRaisesRegex(ValueError, f"missing snapshot surfaces: {missing}$"):
                        reconcile(oracle, incomplete)
            with self.subTest(snapshot=snapshot, provided="csv only"):
                with self.assertRaisesRegex(ValueError, "missing snapshot surfaces: api, sql, ui$"):
                    reconcile(oracle, {"csv": surfaces["csv"]})

    def midnight_projections(self):
        example = self.fixture["midnight_example"]
        meta = example["meta"]
        events = [event for event in self.fixture["events"] if event["event_id"] == "start-of-day"]
        scenario = dict(self.fixture, meta=meta, events=events)
        surfaces = {
            surface: {"meta": meta, "metrics": rows}
            for surface, rows in example["surface_examples"].items()
        }
        surfaces["csv"] = csv_projection(HERE / "metrics-midnight-fixture.csv")
        return project(scenario), surfaces

    def test_midnight_sql_api_ui_csv_parity(self):
        reconcile(*self.midnight_projections())

    def test_reconciliation_detects_inconsistent_inputs(self):
        baseline = project(self.fixture)
        surfaces = dict(self.fixture["surface_examples"], csv=csv_projection())
        for field in ENVELOPE:
            with self.subTest(field=field):
                changed = deepcopy(baseline)
                changed["meta"][field] = "mismatched"
                with self.assertRaisesRegex(ValueError, "differs"):
                    reconcile(baseline, dict(surfaces, api=changed))
        for field in FIELDS:
            with self.subTest(field=field):
                changed = deepcopy(baseline)
                changed["metrics"][0][field] = "mismatched"
                message = "nonnegative integer" if field in ("value", "denominator") else "differs"
                with self.assertRaisesRegex(ValueError, message):
                    reconcile(baseline, dict(surfaces, api=changed))
        for field in ("value", "denominator"):
            for invalid in (True, float(baseline["metrics"][0][field]), -1):
                with self.subTest(field=field, invalid=invalid):
                    changed = deepcopy(baseline)
                    changed["metrics"][0][field] = invalid
                    with self.assertRaisesRegex(ValueError, "nonnegative integer"):
                        reconcile(baseline, dict(surfaces, api=changed))


if __name__ == "__main__":
    unittest.main(verbosity=2)
