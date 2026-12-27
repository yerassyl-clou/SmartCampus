from unittest.mock import Mock
from uuid import uuid4

import pytest
from backend.app.data import auto_chat_assessment_pg as api
from backend.app.routes.v2.auto_turns import AutoQuestion
from backend.tests.test_local_course_root import snapshot

TITLE = "Coastal Physics"
GOAL = "Course objective: Learn to compare coastal measurements."
DESC = "This course introduces optical measurements and digital mapping."
FRONT = (
    ("paragraph:1", "Course title: " + TITLE),
    ("paragraph:2", "1. Brief course description:"),
    ("paragraph:3", DESC),
    ("paragraph:4", GOAL),
)
TABLE = tuple(
    (f"table:1,row:{i}", value)
    for i, value in enumerate(
        ("Assessment component | Weight (%)", "Project | 63", "Final exam | 37", "Total | 100"), 1
    )
)


def ask(monkeypatch, question, locale="en", rows=FRONT + TABLE, title=TITLE):
    source = snapshot(rows)
    db = Mock()
    db.execute.return_value.fetchall.return_value = source.spans
    selected = {"document_id": str(source.document_id), "is_syllabus": True, "source_sha256": "1" * 64}
    monkeypatch.setattr(api, "_resolve_document", lambda *args: (selected, question, None))
    monkeypatch.setattr(api, "_assemble_locked_source", lambda *args: source)
    if hasattr(api, "_locked_snapshot"):
        monkeypatch.setattr(api, "_locked_snapshot", lambda *args: source)
    body = AutoQuestion(
        question=question,
        locale=locale,
        document_id=str(source.document_id),
        include_recent_context=False,
        local_only=False,
    )
    a = api.evaluate_local(db, uuid4(), {"course_id": uuid4(), "course_title": title}, body)
    assert not a.external_eligible
    if a.result:
        used = set()
        for n, cite in enumerate(a.result["citations"], 1):
            assert f"[{n}]" in a.result["text"]
            assert cite["document_id"] == str(source.document_id)
            assert cite["chunk_id"] not in used
            used.add(cite["chunk_id"])
            (span,) = [s for s in source.spans if str(s.chunk_id) == cite["chunk_id"]]
            assert span.locator == cite["page_or_section"] and span.excerpt.count(cite["quote"]) == 1
    return a


@pytest.mark.parametrize(
    "locale,q,expected",
    [
        ("ru", "Подскажи, какая цель курса и какая разбалловка?", GOAL),
        ("kk", "Пәннің мақсаты қандай және бағалау жүйесі қандай?", GOAL),
        ("en", "What is this course about and how is it graded?", DESC),
        ("en", "Explain the course objectives and assessment criteria.", GOAL),
        ("ru", "Какая разбалловка? Какая цель курса?", GOAL),
        ("en", "What is the grading breakdown? What is the objective of this course?", GOAL),
    ],
)
def test_separate_course_fields(monkeypatch, locale, q, expected):
    a = ask(monkeypatch, q, locale)
    assert a.result and a.result["locale"] == locale
    assert all(v in a.result["text"] for v in (expected, "63%", "37%"))
    assert any(expected in c["quote"] for c in a.result["citations"])


@pytest.mark.parametrize(
    "locale,q,missing",
    [
        ("ru", "Какая разбалловка и когда финальный экзамен?", "дата финального экзамена"),
        ("en", "How is this course graded and when is the midterm?", "midterm date"),
        ("kk", "Қорытынды емтихан қашан болады және қанша балл береді?", "емтихан күні"),
    ],
)
def test_date_never_inferred_from_weight(monkeypatch, locale, q, missing):
    a = ask(monkeypatch, q, locale, FRONT + (("paragraph:5", "Project deadline: 18 May 2035."),) + TABLE)
    assert a.outcome == "partial" and "37%" in a.result["text"]
    assert missing in a.result["text"].lower() and "2035" not in a.result["text"]


@pytest.mark.parametrize(
    "note",
    [
        "These weights apply only to Forest Studies.",
        "These figures describe workload, not course grades.",
        "The above table is superseded.",
        "These weights refer only to the individual project rubric.",
        "Эти проценты относятся к другой дисциплине.",
        "Бұл пайыздар басқа пәнге тиесілі.",
    ],
)
def test_grade_restriction_preserves_objective(monkeypatch, note):
    a = ask(
        monkeypatch, "Какая цель курса и какая разбалловка?", "ru", FRONT + TABLE + (("paragraph:8", note),)
    )
    assert a.result and GOAL in a.result["text"] and "37%" not in a.result["text"]
    assert a.outcome == "partial" and "grading" in a.missing


def test_exact_metadata_three_fields(monkeypatch):
    rows = (
        FRONT[:1]
        + (
            ("paragraph:5", "Instructor: Alma Example"),
            ("paragraph:6", "Instructor email: alma@example.org"),
            ("paragraph:7", "Credits: 4"),
        )
        + FRONT[1:]
    )
    a = ask(monkeypatch, "Кто преподаватель, какая у него почта и сколько кредитов?", "ru", rows)
    assert a.result and all(v in a.result["text"] for v in ("Alma Example", "alma@example.org", "Credits: 4"))
    assert len(a.result["citations"]) == 3


def test_assignment_goal_is_not_course_goal(monkeypatch):
    a = ask(
        monkeypatch,
        "Какая цель курса и какая разбалловка?",
        "ru",
        FRONT[:-1] + (("paragraph:5", "Assignment objective: Learn to measure pressure."),) + TABLE,
    )
    assert a.result and "37%" in a.result["text"] and "pressure" not in a.result["text"]
    assert "objective" in a.missing


@pytest.mark.parametrize(
    "locale,question",
    [
        ("ru", "Когда сдавать «River atlas»?"),
        ("kk", "«River atlas» қашан тапсыру керек?"),
    ],
)
def test_one_named_submission(monkeypatch, locale, question):
    deadline = "The river atlas is due on 24 July 2032."
    rows = (
        FRONT + (("paragraph:5", "The hills atlas is due on 22 May 2032."), ("paragraph:6", deadline)) + TABLE
    )
    a = ask(monkeypatch, question, locale, rows)
    assert a.result and [c["quote"] for c in a.result["citations"]] == [deadline]


def test_second_table_is_not_another_vote(monkeypatch):
    other = tuple(
        (loc.replace("table:1", "table:2"), t.replace("63", "48").replace("37", "52")) for loc, t in TABLE
    )
    a = ask(monkeypatch, "Какая цель курса и какая разбалловка?", "ru", FRONT + TABLE + other)
    assert a.result and GOAL in a.result["text"] and "%" not in a.result["text"]


@pytest.mark.parametrize(
    "heading", ["Appendix A: another course syllabus", "Example: grading in a separate course"]
)
def test_independent_late_table(monkeypatch, heading):
    other = tuple(
        (loc.replace("table:1", "table:2"), t.replace("63", "48").replace("37", "52")) for loc, t in TABLE
    )
    rows = FRONT + TABLE + (("paragraph:9", heading), ("paragraph:10", "Course title: Alpine History")) + other
    a = ask(monkeypatch, "Какая цель курса и какая разбалловка?", "ru", rows)
    assert a.result and GOAL in a.result["text"] and "37%" in a.result["text"] and "52%" not in a.result["text"]


def test_date_required_with_exact_event_not_a_grade(monkeypatch):
    rows = FRONT + (("paragraph:6", "Final exam date: 17 June 2032."),) + TABLE
    a = ask(monkeypatch, "Какая разбалловка и когда финальный экзамен?", "ru", rows)
    assert a.result and "37%" in a.result["text"] and "17 June 2032" in a.result["text"]
    a = ask(
        monkeypatch,
        "Какая разбалловка и когда финальный экзамен?",
        "ru",
        rows + (("paragraph:10", "Final exam date: 19 June 2032."),),
    )
    assert a.result and "37%" in a.result["text"] and "2032" not in a.result["text"]


def test_foreign_subsection_cannot_supply_metadata(monkeypatch):
    rows = FRONT + (("paragraph:8", "Prerequisite course: Other Studies"), ("paragraph:9", "Credits: 8"))
    a = ask(monkeypatch, "Какая цель курса и сколько кредитов?", "ru", rows)
    assert not a.result or "Credits: 8" not in a.result["text"]


def test_contacts_do_not_cross_staff(monkeypatch):
    rows = FRONT + (
        ("paragraph:5", "Instructor: Ian Example"),
        ("paragraph:6", "Instructor: Rui Example"),
        ("paragraph:7", "Instructor email: rui@example.org"),
        ("paragraph:8", "Credits: 5"),
    )
    a = ask(monkeypatch, "Кто преподаватель, какая у него почта и сколько кредитов?", "ru", rows)
    assert a.result and "Credits: 5" in a.result["text"] and "@" not in a.result["text"]


def test_same_page_adjacent_metadata(monkeypatch):
    a = ask(
        monkeypatch,
        "Кто преподаватель и сколько кредитов?",
        "ru",
        (("page:1", "Course title: " + TITLE + "\nInstructor: Ina Example\nCredits: 5"),),
    )
    assert a.result and "Credits: 5" in a.result["text"] and "Ina Example" in a.result["text"]
    assert [c["quote"] for c in a.result["citations"]] == ["Instructor: Ina Example\nCredits: 5"]


def test_wrong_named_objective_is_not_selected(monkeypatch):
    rows = FRONT[:2] + (("paragraph:3", '"Alpine History" course aims to teach ancient history.'),) + TABLE
    a = ask(monkeypatch, "What is this course about and how is it graded?", "en", rows)
    assert not a.result or "ancient history" not in a.result["text"]


def test_additional_date_and_deadline_are_independent(monkeypatch):
    rows = FRONT + (
        ("paragraph:5", "Project deadline: 18 May 2035."),
        ("paragraph:6", "Final exam requirements: Bring a calculator."),
    )
    a = ask(monkeypatch, "What are the deadlines and the final exam requirements?", rows=rows)
    assert a.result and "18 May 2035" in a.result["text"] and "calculator" in a.result["text"]


@pytest.mark.parametrize(
    "note",
    [
        "This syllabus applies to another course.",
        "Берілген ақпаратты тек басқа пәннің студенттері пайдалана алады.",
        "Жоғарыдағы ақпарат күшін жойды.",
        "Пока не выяснено, к какому курсу относится данный абзац.",
        "Бұл материал басқа пәнге тиесілі.",
        "The preceding paragraph belongs exclusively to another course.",
    ],
)
def test_foreign_document_or_revocation_blocks_egress_and_publication(monkeypatch, note):
    a = ask(
        monkeypatch,
        "What is this course about and how is it graded?",
        rows=FRONT + TABLE + (("paragraph:11", note),),
    )
    assert a.result is None


def test_compound_wrong_course_code(monkeypatch):
    rows = (("paragraph:1", "Course title: GEO230 Coastal Physics"),) + FRONT[1:] + TABLE
    a = ask(monkeypatch, "Какая цель курса и какая разбалловка?", "ru", rows, "GEO205 Coastal Physics")
    assert a.result is None


@pytest.mark.parametrize(
    "note",
    [
        "These weights are obsolete.",
        "Эта разбалловка устарела.",
        "Бұл бағалау кестесі ескірген.",
        "The preceding table is for another course.",
    ],
)
def test_invalid_grade_suffix_retains_only_goal(monkeypatch, note):
    a = ask(
        monkeypatch, "Какая цель курса и какая разбалловка?", "ru", FRONT + TABLE + (("paragraph:7", note),)
    )
    assert a.result and GOAL in a.result["text"] and "37%" not in a.result["text"]


def test_maximum_never_guarantees_points(monkeypatch):
    a = ask(monkeypatch, "Что мне нужно сделать, чтобы получить максимальный балл?", "ru")
    assert a.result and "63%" in a.result["text"]
    assert a.missing == ("maximum",) and "Не удалось подтвердить" in a.result["text"]


def test_deadline_is_not_any_task_date(monkeypatch):
    rows = FRONT + (
        ("paragraph:8", "Project: 28 March 2031."),
        ("paragraph:9", "Final exam requirements: Bring a pen."),
    )
    a = ask(monkeypatch, "What are the deadlines and the final exam requirements?", rows=rows)
    assert a.result and "2031" not in a.result["text"] and "deadlines" in a.missing


def test_assignment_and_points_not_equated_with_grade(monkeypatch):
    a = ask(monkeypatch, "Что нужно сдать и сколько баллов я получу?", "ru")
    assert a.result and "37%" in a.result["text"] and "points" in a.missing
    assert "assignments" in a.missing


def test_not_current_grade_preserves_unrelated_objective(monkeypatch):
    rows = FRONT + TABLE + (("paragraph:9", "These weights are no longer valid."),)
    a = ask(monkeypatch, "Какая цель курса и какая разбалловка?", "ru", rows)
    assert a.result and GOAL in a.result["text"] and "37%" not in a.result["text"]


@pytest.mark.parametrize(
    "note",
    [
        "Weights for Biology.",
        "These percentages represent study hours.",
        "This is a sample.",
        "These are credit hours.",
        "These values are illustrative only.",
        "Table withdrawn.",
        "The preceding table is outdated.",
        "The table refers to Biology.",
        "These percentages belong exclusively to Biology.",
        "These are only examples.",
        "These are previous semester weights.",
        "These values are no longer applicable.",
        "These values do not contribute to the final grade.",
        "This breakdown is an example only.",
        "Распределение относится к другому семестру.",
        "Эти проценты показывают часы занятий.",
        "Бұл пайыздар тек мысал ретінде берілген.",
        "Указанная таблица приведена для примера.",
        "The split above is for an individual assignment.",
        "The figures reflect study time.",
    ],
)
def test_status_after_table_cannot_be_missed(monkeypatch, note):
    a = ask(
        monkeypatch, "Какая цель курса и какая разбалловка?", "ru", FRONT + TABLE + (("paragraph:7", note),)
    )
    assert (
        a.result and a.covered == ("objective",) and GOAL in a.result["text"] and "37%" not in a.result["text"]
    )


@pytest.mark.parametrize(
    "note",
    [
        "Этот абзац относится к курсу История.",
        "All of the above is for another course.",
        "This paragraph belongs to Earth Studies.",
        "Бұл мәтін геология пәніне арналған.",
    ],
)
def test_reject_ambiguously_reassigned_prose(monkeypatch, note):
    a = ask(
        monkeypatch, "Какая цель курса и какая разбалловка?", "ru", FRONT + TABLE + (("paragraph:7", note),)
    )
    assert not a.result


@pytest.mark.parametrize(
    "declaration",
    [
        "Assessment from a different department.",
        "Updated breakdown",
        "New grading: Final exam 80%, Projects 20%.",
        "The grading percentages above are just an example.",
        "The tables above do not affect your course grade.",
        "This assessment concerns only a lab.",
        "Эта таблица относится к другому курсу.",
        "These grades are superseded.",
        "The weights above belong to another semester.",
        "The weights have been withdrawn.",
        "New grade: Final 20%, Project 80%.",
        "These percentages allocate study hours.",
        "The above is not part of the course assessment.",
        "These numbers are illustrative.",
        "This table is not for this class.",
        "Обновлённая таблица оценок.",
        "Жаңа бағалау жүйесі.",
    ],
)
def test_later_revision_or_role_change(monkeypatch, declaration):
    rows = FRONT + TABLE + (("paragraph:10", "Calendar"), ("paragraph:11", declaration))
    a = ask(monkeypatch, "Какая цель курса и какая разбалловка?", "ru", rows)
    assert a.result and a.covered == ("objective",) and "37%" not in a.result["text"]
