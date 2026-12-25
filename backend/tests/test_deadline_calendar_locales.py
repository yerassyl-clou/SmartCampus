"""D4-DUE-05: exact local calendar dates, provenance and UUID continuity."""
from io import BytesIO
from types import SimpleNamespace
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest
from docx import Document

from backend.app.routes.v2 import pg_chat
from backend.app.routes.v2.workspace import store
from backend.app.services.deadline_candidates import extract_candidates
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_v2_workspace import api, consent, key, workspace  # noqa: F401


@pytest.mark.parametrize("text,literal,expected", [
    ("Прототип проекта: до 18 марта 2027, 17:00 по Алматы.", "18 марта 2027", "2027-03-18"),
    ("Итоговый отчёт: до 8 апреля 2027, 12:00 по Алматы.", "8 апреля 2027", "2027-04-08"),
    ("Другая задача: 18 марта 2027, 12:00.", "18 марта 2027", "2027-03-18"),
    ("Отчёт до 18 марта 2027г.", "18 марта 2027", "2027-03-18"),
    ("Отчёт до 18 марта 2027года", "18 марта 2027", "2027-03-18"),
    ("Проект сдать не позднее 29 февраля 2028.", "29 февраля 2028", "2028-02-29"),
    ("Жоба: 2027 жылғы 18 наурызда сағат 17:00-ге дейін.", "2027 жылғы 18 наурызда", "2027-03-18"),
    ("Есеп: 2027 жылдың 8 сәуірі, Алматы уақытымен.", "2027 жылдың 8 сәуірі", "2027-04-08"),
    ("Тапсырма: 18 наурыз 2027 жылы.", "18 наурыз 2027", "2027-03-18"),
    ("Емтихан: 2027 ж. 20 қыркүйекте.", "2027 ж. 20 қыркүйекте", "2027-09-20"),
    ("Report due November 30, 2026.", "November 30, 2026", "2026-11-30"),
    ("Report due 8 April 2027.", "8 April 2027", "2027-04-08"),
    ("Report due Apr. 8, 2027.", "Apr. 8, 2027", "2027-04-08"),
    ("Draft report due April 8, 2027.", "April 8, 2027", "2027-04-08"),
    ("Предварительный отчёт: до 8 апреля 2027.", "8 апреля 2027", "2027-04-08"),
    ("Deadline: no later than 2027-03-18.", "2027-03-18", "2027-03-18"),
    ("Project due March 18, 2027 at 17:00 UTC+5.", "March 18, 2027", "2027-03-18"),
    ("Project due 2027-03-18T17:00+05:00.", "2027-03-18", "2027-03-18"),
    ("Project due March 18, 2027 17:00 Asia/Almaty.", "March 18, 2027", "2027-03-18"),
    ("Moscow fieldwork report due March 18, 2027 at 17:00 по Алматы.", "March 18, 2027", "2027-03-18"),
    ("Срок сдачи проекта:\n18 марта\n2027, 17:00\nпо Алматы", "18 марта\n2027", "2027-03-18"),
    ("Report due March\n18, 2027 at 17:00 Almaty time.", "March\n18, 2027", "2027-03-18"),
])
def test_explicit_supported_calendars_keep_literal_and_exact_quote(text, literal, expected):
    rows = extract_candidates(text)
    assert len(rows) == 1
    row, = rows
    assert (row["literal"], row["date"], row["quote"]) == (literal, expected, text)
    assert literal in row["quote"] and row["slot"] is not None


@pytest.mark.parametrize("text", [
    "Report due 2027-02-29.", "Report due 31 April 2027.", "Срок сдачи 30 февраля 2027.",
    "Жоба: 2027 жылғы 31 сәуір.", "Project due 0000-01-01.", "Report due 2027-03-18-21.",
    "Срок: 18 марта.", "Project due March 18.", "Жоба: 18 наурызда.", "Report due 18/03/27.",
    "Report due 18 March\n\n2027.", "Report due 18 марта 2027график.",
    "Deadline is not March 18, 2027.", "Срок не 18 марта 2027.", "Жоба 2027 жылғы 18 наурыз емес.",
    "Deadline is not on March 18, 2027.", "Срок не на 18 марта 2027.", "Емтихан 18 наурыз 2027 күні емес.",
    "Deadline: March 18, 2027 — not the deadline.", "18 марта 2027 — не дата сдачи проекта.",
    "Project due March 18, 2027; not the deadline.", "Project due March 18, 2027.\n— not the deadline.",
    "Deadline March 18, 2027 has been cancelled.", "Экзамен назначат позже; дата неизвестна (18 марта 2027).",
    "Final exam date will be announced March 18, 2027.", "Report due March 18, 2027 (TBD).",
    "Предварительный срок: 18 марта 2027.", "Емтихан 2027 жылғы 18 наурыз, белгісіз.",
    "Project due 18 or 19 March 2027.", "Отчёт до 18–19 марта 2027.",
    "Project due March 18, 2027 or 8 April 2027.", "Жоба 2027 жылғы 18 наурыз немесе 2027 жылғы 19 наурыз.",
    "Deadline: 2027-02-30 / 2027-03-01.", "Project kickoff: March 18, 2027.",
    "Syllabus approved: March 18, 2027.", "Reference published 2027-03-18.", "По другому курсу проект: 18 марта 2027.",
    "For another course only:\nReport due March 18, 2027.", "Other course:\nNotes\nReport due March 18, 2027.",
    "Example assignment deadline: March 18, 2027.", "Final exam: March 18, 2027 at 17:00 UTC+6.",
    "Final exam: March 18, 2027 at 17:00 UTC.", "Final exam: 2027-03-18T23:59Z.",
    "Final exam: 2027-03-18T23:59-04:00.", "Deadline: 18 марта 2027 в 17:00 по Москве.",
    "Final exam: March 18, 2027 at 17:00 New York time.", "Deadline: March 18, 2027 at 17:00 London time.",
    "Deadline: March 18, 2027 at 5pm ET.", "Deadline: March 18, 2027 at 5pm PT.",
    "Deadline: March 18, 2027 at 23:30 (Moscow).", "Deadline: March 18, 2027 at 23:30 (New York).",
    "Deadline: March 18, 2027 at 23:30 London.", "Сдача: 18 марта 2027 в 23:30 (Москва).",
    "Жоба: 2027 жылғы 18 наурызда 23:30 Лондон уақытымен.",
    "Deadline: March 18, 2027\n23:30\n(Moscow)", "Deadline: March 18, 2027\n23:30 (Moscow)",
    "Deadline: March 18, 2027 at 23:30−03:00.", "Deadline: March 18, 2027 at 23:30 UTC−03:00.",
    "Deadline: March 18, 2027 at 17:00 UTC+5:0.", "Deadline: March 18, 2027 at 17:00 UTC+05:000.", "Deadline: March 18, 2027 at 25:00.",
    "Deadline:\n18 March\n2027\n17:00\nUTC+6",
])
def test_no_confirmable_candidate_for_invalid_ambiguous_foreign_or_non_deadline(text):
    assert not any(row["date"] is not None for row in extract_candidates(text))


def test_same_quote_bilingual_date_does_not_duplicate_old_candidate():
    text = "Report due 18 марта 2027 (March 18, 2027)."
    row, = extract_candidates(text)
    assert row["slot"] == 0 and row["literal"] == "March 18, 2027" and row["quote"] == text
    # Independent task declarations are still independent despite same date.
    separate = extract_candidates("Project due March 18, 2027; Report due March 18, 2027")
    assert len(separate) == 2 and {row["slot"] for row in separate} == {0, 1}
    two_new = extract_candidates("Отчёт до 18 марта 2027 (18 March 2027).")
    assert len(two_new) == 1 and two_new[0]["date"] == "2027-03-18"


def test_old_legacy_slots_stable_despite_earlier_suppression_and_added_local_dates():
    text = ("Approved January 4, 2027.\nПрототип проекта: до 18 марта 2027.\n"
            "Report due March\n18, 2027.\nFinal exam: April 8, 2027.\nDiscuss Week 8.\n"
            "Lab due 2027-04-10.")
    rows = extract_candidates(text)
    assert [(r["literal"], r["slot"]) for r in rows if isinstance(r["slot"], int)] == [
        ("April 8, 2027", 1), ("Week 8", 2), ("2027-04-10", 3),
    ]
    assert len(rows) == 5 and all(row["literal"] in row["quote"] for row in rows)


def _insert_chunks(db, course, text_rows):
    document = str(uuid4())
    values = [(str(uuid4()), document, course, loc, quote) for loc, quote in text_rows]
    db.executemany("INSERT INTO chunks VALUES (?,?,?,?,?)", values)
    return values


def test_fixture_api_actual_docx_two_exact_candidates_and_review_scoped_conflicts(workspace):
    c, actor = workspace
    consent(c)
    course = c.post("courses", json={"name": "River Studio"}, headers=key()).json()["data"]["id"]
    foreign = c.post("courses", json={"name": "Foreign"}, headers=key()).json()["data"]["id"]
    doc = Document()
    paragraphs = ["Студия речных карт", "Оценивание", "Проект: 35%", "Сдача",
                  "Прототип проекта: до 18 марта 2027, 17:00 по Алматы.",
                  "Итоговый отчёт: до 8 апреля 2027, 12:00 по Алматы."]
    for line in paragraphs:
        doc.add_paragraph(line)
    out = BytesIO(); doc.save(out)
    extracted = ingest_document(out.getvalue(), "f1.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    db_store = api.dependency_overrides[store]()
    with db_store.connection() as db:
        own = _insert_chunks(db, course, extracted.chunks)
        _insert_chunks(db, foreign, [("paragraph:1", "Foreign project due May 9, 2027.")])
    path = f"courses/{course}/candidates"
    response = c.get(path)
    assert response.status_code == 200
    first, second = response.json()["data"]["items"]
    assert {(r["date"], r["literal"]) for r in (first, second)} == {
        ("2027-03-18", "18 марта 2027"), ("2027-04-08", "8 апреля 2027"),
    }
    by_chunk = {row[0]: row for row in own}
    for item in (first, second):
        source = item["source"]
        _, document_id, _, locator, exact = by_chunk[source["chunk_id"]]
        assert source == {"document_id": document_id, "chunk_id": source["chunk_id"],
                          "page_or_section": locator, "quote": exact}
        assert item["literal"] in exact and "по Алматы" in exact and ":00" in exact
        assert c.get(f"documents/{document_id}/source", params={"chunk_id": source["chunk_id"]}).json()["data"] == source
    assert c.get("deadlines").json()["data"]["items"] == []  # no auto-confirm
    with db_store.connection() as db:
        conflict = _insert_chunks(db, course, [("paragraph:1", "Прототип проекта: до 19 марта 2027, 17:00 по Алматы.")])
    all_items = c.get(path).json()["data"]["items"]
    assert {item["date"] for item in all_items} == {"2027-03-18", "2027-03-19", "2027-04-08"}
    conflicting = next(i for i in all_items if i["source"]["chunk_id"] == conflict[0][0])
    assert conflicting["date"] == "2027-03-19" and conflicting["source"]["document_id"] != first["source"]["document_id"]
    # Foreign scope is not visible or offered even when it is another owned course.
    assert all(i["course_id"] == course for i in all_items)
    owner = actor[0]; actor[0] = str(uuid4()); consent(c)
    assert c.get(path).status_code == 404
    assert c.post(f"candidates/{first['id']}/confirm", headers=key()).status_code == 404
    actor[0] = owner
    assert c.get("deadlines").json()["data"]["items"] == []
    receipt = c.post(f"candidates/{first['id']}/confirm", headers=key())
    assert receipt.status_code == 201 and receipt.json()["data"]["date"] == first["date"]
    assert len(c.get("deadlines").json()["data"]["items"]) == 1
    assert len(c.get(path).json()["data"]["items"]) == 2


def _legacy_candidate(chunk, slot, literal):
    return str(uuid5(NAMESPACE_URL, f"{chunk}/{slot}/{literal}"))


def test_fixture_and_pg_available_hide_reviewed_preupgrade_id_with_new_matches(workspace):
    c, actor = workspace; consent(c)
    course = c.post("courses", json={"name": "Stable IDs"}, headers=key()).json()["data"]["id"]
    quote = "Approved January 4, 2027.\nПрототип проекта: 18 марта 2027.\nReport due April 8, 2027.\nDiscuss Week 8."
    with api.dependency_overrides[store]().connection() as db:
        chunk, document, _, locator, _ = _insert_chunks(db, course, [("page:1", quote)])[0]
        reviewed = _legacy_candidate(chunk, 1, "April 8, 2027")
        db.execute("INSERT INTO decisions VALUES (?,?,?)", (reviewed, actor[0], "{}"))
    candidates = c.get(f"courses/{course}/candidates").json()["data"]["items"]
    assert {item["literal"] for item in candidates} == {"18 марта 2027", "Week 8"}
    assert next(i["id"] for i in candidates if i["date"] is None) == _legacy_candidate(chunk, 2, "Week 8")
    assert c.post(f"candidates/{reviewed}/confirm", headers=key()).status_code == 404
    assert c.get("deadlines").json()["data"]["items"] == []

    # A direct production candidate adapter probe (database stub only, no
    # native PG): assert the actual existing ready/owner/course SQL contract
    # and same candidate UUID + source object, without external model access.
    class DB:
        def execute(self, sql, args):
            if "FROM candidate_decisions" in sql:
                assert args == (actor[0],)
                return [{"candidate_id": UUID(reviewed)}]
            assert "x.owner_key=%s" in sql and "d.ingestion_status='ready'" in sql
            assert "d.deleted_at IS NULL" in sql and "x.deleted_at IS NULL" in sql and "c.deleted_at IS NULL" in sql
            assert "d.course_id=%s" in sql and args == (actor[0], course, course)
            return [{"course_id": course, "document_id": document, "chunk_id": chunk,
                     "page_or_section": locator, "quote": quote}]
    pg = list(pg_chat.available(DB(), actor[0], course))
    assert pg == candidates
