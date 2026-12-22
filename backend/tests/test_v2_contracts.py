"""Offline validation of API v2.1.0 contracts against #54/#60 decoders and FINAL-18 parity."""

import csv
import io
import json
import re
from pathlib import Path
import sys
import unittest
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
FIXTURES_PATH = ROOT / "contracts/api/api-v2-fixtures.json"
PILOT_DIR = ROOT / "docs/final-exam/pilot"
if str(PILOT_DIR) not in sys.path:
    sys.path.insert(0, str(PILOT_DIR))

import check_metrics  # noqa: E402


UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DEADLINE_STATES = {"overdue", "due_today", "upcoming", "completed"}
DEADLINE_ORIGINS = {"manual", "document"}
LOCALES = {"en", "ru", "kk"}


def _require_uuid(value):
    assert isinstance(value, str) and len(value) == 36 and UUID_RE.match(value), f"invalid UUID: {value!r}"
    UUID(value)
    return value.lower()


def _decode_source_row(row):
    """Mirror #60 sourceRow and #54 excerpt decoders."""
    assert isinstance(row, dict)
    assert isinstance(row.get("quote"), str) and row["quote"].strip()
    assert isinstance(row.get("page_or_section"), str) and row["page_or_section"].strip()
    _require_uuid(row.get("document_id"))
    _require_uuid(row.get("chunk_id"))


def _decode_message_row(row):
    """Mirror #60 chatClient.js messageRow decoder."""
    assert isinstance(row, dict)
    _require_uuid(row.get("id"))
    assert isinstance(row.get("text"), str) and row["text"].strip()
    role = row.get("role")
    if role == "user":
        return
    assert role == "assistant", f"unexpected message role: {role!r}"
    assert row.get("locale") in LOCALES
    citations = row.get("citations")
    assert isinstance(citations, list)
    kind = row.get("kind")
    assert (kind == "grounded" and len(citations) > 0) or (kind == "insufficient" and len(citations) == 0)
    for cite in citations:
        _decode_source_row(cite)


def _decode_course_row(row):
    """Mirror #54 ServiceWorkspace.jsx courseRow decoder."""
    assert isinstance(row, dict)
    _require_uuid(row.get("id"))
    assert isinstance(row.get("name"), str) and 1 <= len(row["name"].strip()) <= 80


def _decode_deadline_row(row):
    """Mirror #54 ServiceWorkspace.jsx deadlineRow decoder."""
    assert isinstance(row, dict)
    _require_uuid(row.get("id"))
    _require_uuid(row.get("course_id"))
    assert isinstance(row.get("title"), str) and row["title"].strip()
    assert isinstance(row.get("date"), str) and DATE_RE.match(row["date"])
    assert isinstance(row.get("completed"), bool)
    assert row.get("state") in DEADLINE_STATES
    assert row.get("origin") in DEADLINE_ORIGINS


def _decode_candidate_row(row, course_id):
    """Mirror #54 ServiceCourseDocuments.jsx parseCandidate decoder."""
    assert isinstance(row, dict)
    _require_uuid(row.get("id"))
    assert row.get("course_id") == course_id
    assert isinstance(row.get("literal"), str) and row["literal"].strip()
    assert isinstance(row.get("title"), str) and row["title"].strip()
    date_val = row.get("date")
    assert date_val is None or (isinstance(date_val, str) and DATE_RE.match(date_val))
    _decode_source_row(row.get("source"))


def _parse_csv_surface(csv_text):
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert rows, "CSV export must not be empty"
    first = rows[0]
    meta = {field: first[field] for field in check_metrics.ENVELOPE}
    metrics = []
    for row in rows:
        for field in check_metrics.ENVELOPE:
            assert row[field] == meta[field], f"CSV metadata mismatch for {field}"
        metrics.append({
            "metric": row["metric"],
            "from": row["from"],
            "until": row["until"],
            "value": None if row["value"] == "" else int(row["value"]),
            "denominator": None if row["denominator"] == "" else int(row["denominator"]),
            "availability": row["availability"],
            "limitation": row["limitation"],
        })
    return {"meta": meta, "metrics": metrics}


class ApiV2ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))

    def test_envelopes_and_no_store_headers(self):
        self.assertEqual(self.catalog["version"], "2.1.0")
        for op in self.catalog["operations"]:
            self.assertEqual(op["response_headers"].get("Cache-Control"), "no-store")
            if op.get("content_type") == "text/csv":
                self.assertIsInstance(op["response"], str)
            else:
                self.assertEqual(set(op["response"].keys()), {"data", "request_id"})
                _require_uuid(op["response"]["request_id"])

        for err in self.catalog["negative_operations"]:
            self.assertTrue(err.get("case_ids"))
            self.assertEqual(err["response_headers"].get("Cache-Control"), "no-store")
            self.assertEqual(set(err["response"].keys()), {"error", "request_id"})
            _require_uuid(err["response"]["request_id"])
            body = err["response"]["error"]
            self.assertTrue(body["code"])
            self.assertTrue(body["message_key"].startswith("errors."))

    def test_session_and_courses_contract(self):
        sessions = [op for op in self.catalog["operations"] if op["path"] == "/api/v2/session"]
        self.assertGreaterEqual(len(sessions), 5)
        states = set()
        declined_versions = set()
        for op in sessions:
            data = op["response"]["data"]
            self.assertIn(data["role"], {"student", "admin"})
            self.assertIs(data["verified"], True)
            self.assertEqual(data["allowed_mode"], "workspace")
            self.assertEqual(data["current_notice_version"], self.catalog["notice_version"])
            self.assertIn(data["consent_state"], {"accepted", "missing", "declined", "stale"})
            states.add(data["consent_state"])
            if data["consent_state"] == "accepted":
                self.assertEqual(data["notice_version"], data["current_notice_version"])
            elif data["consent_state"] == "missing":
                self.assertIsNone(data["notice_version"])
            elif data["consent_state"] == "declined":
                version = data["notice_version"]
                declined_versions.add(version)
                if version is not None:
                    self.assertIsInstance(version, str)
                    self.assertTrue(version)
                    self.assertNotEqual(version, data["current_notice_version"])
            elif data["consent_state"] == "stale":
                self.assertIsNotNone(data["notice_version"])
                self.assertNotEqual(data["notice_version"], data["current_notice_version"])
            self.assertEqual(set(data["prefs"].keys()), {"locale", "theme"})
        self.assertEqual(states, {"accepted", "missing", "declined", "stale"})
        self.assertIn(None, declined_versions)
        self.assertTrue(any(version is not None for version in declined_versions))

        decline = next(op for op in self.catalog["operations"] if op.get("scenario") == "save_current_notice_decline")
        self.assertEqual(decline["status"], 200)
        self.assertEqual(decline["request"], {"notice_version": self.catalog["notice_version"], "accepted": False})
        self.assertEqual(decline["response"]["data"], {"accepted": False})

        course_list = next(op for op in self.catalog["operations"] if op["method"] == "GET" and op["path"] == "/api/v2/courses")
        data = course_list["response"]["data"]
        self.assertIsInstance(data["owned_count"], int)
        self.assertEqual(data["course_limit"], 10)
        for item in data["items"]:
            _decode_course_row(item)
            self.assertIsInstance(item["document_count"], int)
            self.assertTrue(item["created_at"])

    def test_54_and_60_client_decoders_accept_canonical_fixtures(self):
        ops = self.catalog["operations"]
        course_id = "00000000-0000-0000-0000-000000000001"
        for op in ops:
            path = op["path"].split("?", 1)[0]
            method = op["method"]
            if op.get("content_type") == "text/csv":
                continue
            data = op["response"]["data"]
            if path == "/api/v2/courses" and method == "GET":
                for item in data["items"]:
                    _decode_course_row(item)
            elif path.startswith("/api/v2/courses/") and path.count("/") == 4 and method in {"GET", "PATCH"}:
                _decode_course_row(data)
            elif path == "/api/v2/courses" and method == "POST":
                _decode_course_row(data)
            elif path.partition("?")[0].endswith("/source") and method == "GET":
                _decode_source_row(data)
            elif path.endswith("/threads") and method in {"GET", "POST"}:
                rows = data["items"] if method == "GET" else [data]
                for row in rows:
                    _require_uuid(row["id"])
                    self.assertNotEqual(row["id"], course_id)
                    self.assertEqual(_require_uuid(row["course_id"]), course_id)
            elif path.endswith("/messages"):
                rows = data["items"] if method == "GET" else [data]
                for row in rows:
                    _decode_message_row(row)
            elif path == "/api/v2/deadlines" and method == "GET":
                for row in data["items"]:
                    _decode_deadline_row(row)
            elif (path.endswith("/deadlines") and method == "POST") or (
                path.startswith("/api/v2/deadlines/") and method == "PATCH"
            ) or path.endswith("/confirm"):
                _decode_deadline_row(data)
            elif path.endswith("/candidates") and method == "GET":
                for row in data["items"]:
                    _decode_candidate_row(row, course_id)

    def test_candidate_source_matches_chunk_lookup(self):
        operations = self.catalog["operations"]
        lookup = next(op for op in operations if op["method"] == "GET" and "/source?" in op["path"])
        source = lookup["response"]["data"]
        self.assertEqual(
            lookup["path"],
            f"/api/v2/documents/{source['document_id']}/source?chunk_id={source['chunk_id']}",
        )
        candidates = next(op for op in operations if op["method"] == "GET" and op["path"].endswith("/candidates"))
        # The fixture contains two different full chunks. Chat citations, in
        # contrast, may quote different substrings of a single chunk.
        excerpts = {}
        for row in candidates["response"]["data"]["items"]:
            item = row["source"]
            self.assertEqual(excerpts.setdefault(item["chunk_id"], item), item)
        self.assertEqual(excerpts[source["chunk_id"]], source)
        self.assertGreaterEqual(len(excerpts), 2)

    def test_admin_metrics_json_and_csv_parity(self):
        ops = self.catalog["operations"]
        pairs = (
            ("observed_synthetic_snapshot", "observed_synthetic_snapshot_csv"),
            ("unavailable_activity_source_null_handling", "unavailable_activity_source_csv"),
        )
        for json_name, csv_name in pairs:
            json_op = next(op for op in ops if op.get("scenario") == json_name)
            csv_op = next(op for op in ops if op.get("scenario") == csv_name)
            self.assertEqual(json_op["role"], "admin")
            self.assertEqual(csv_op["role"], "admin")
            oracle = json_op["response"]["data"]
            csv_surface = _parse_csv_surface(csv_op["response"])
            self.assertEqual(check_metrics.common_projection(oracle), check_metrics.common_projection(csv_surface))
            if "unavailable" in json_name:
                for row in oracle["metrics"]:
                    self.assertIsNone(row["value"])
                    self.assertIsNone(row["denominator"])
                    self.assertEqual(row["availability"], "unavailable")

    def test_negative_fixtures_cover_required_statuses(self):
        statuses = {err["status"] for err in self.catalog["negative_operations"]}
        codes = {err["response"]["error"]["code"] for err in self.catalog["negative_operations"]}
        self.assertEqual(statuses, {401, 403, 404, 409, 413, 415, 422, 429, 503})
        self.assertTrue(
            {
                "session_required",
                "consent_required",
                "admin_required",
                "resource_missing",
                "idempotency_conflict",
                "send_pending",
                "body_too_large",
                "upload_size_limit_exceeded",
                "json_required",
                "consent_invalid",
                "explicit_date_required",
                "invalid_request",
                "course_limit",
                "thread_limit",
                "provider_rate_limit",
                "provider_timeout",
                "storage_unavailable",
            }
            <= codes
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
