from backend.app.services.assistant.local_compound import requested_fields


def test_local_student_clauses():
    for query, fields in [
        ("КАКОВЫ  цели дисциплины?!", ("objective",)),
        ("Какие требования по посещаемости?", ("attendance",)),
        ("Қандай тапсырмаларды орындау керек?", ("assignments",)),
        ("What score do I need for an A?", ("scale",)),
        ("Расскажи о курсе и его разбалловке.", ("overview", "grading")),
        ("Цель лабораторной работы?", ()),
        ("Attendance policy for MATH 123?", ()),
    ]:
        assert requested_fields(query, "Physics") == fields


def test_policy_and_aims_are_local(monkeypatch):
    from backend.tests.test_local_compound import ask

    rows = (
        ("paragraph:1", "SYLLABUS"),
        ("paragraph:2", "Discipline: Coastal Physics"),
        ("paragraph:3", "GENERAL COURSE AIMS:\nTo measure waves in shallow water."),
        ("paragraph:4", "Attendance must be more than 76%"),
    )
    assert "76%" in ask(monkeypatch, "Attendance policy?", rows=rows).result["text"]
    assert (
        "measure waves"
        in ask(monkeypatch, "Какая цель дисциплины?", "ru", rows).result["text"]
    )
    assert not ask(monkeypatch, "Attendance policy?", rows=rows, title="Biology").result
    assert not ask(
        monkeypatch,
        "Attendance policy?",
        rows=rows + (("paragraph:5", "Previous syllabus"),),
    ).result


def test_task_list_is_not_a_lecture_schedule(monkeypatch):
    from backend.tests.test_local_compound import ask

    rows = (
        ("paragraph:1", "SYLLABUS"),
        ("paragraph:2", "Discipline: Coastal Physics"),
        ("paragraph:3", "Week | SIS | Cost (in points)"),
        ("paragraph:4", "2 | Tide map | 5"),
    )
    assert "Tide map" in ask(monkeypatch, "Deliverables?", rows=rows).result["text"]
    assert not ask(
        monkeypatch,
        "Deliverables?",
        rows=rows[:2] + (("paragraph:3", "Week | Topic | Hours"), rows[3]),
    ).result


def test_disjoint_fields_and_missing(monkeypatch):
    from backend.tests.test_local_compound import ask

    rows = (
        ("paragraph:1", "SYLLABUS"),
        ("paragraph:2", "Discipline: Coastal Physics"),
        ("paragraph:3", "GENERAL COURSE AIMS:\nTo measure waves in shallow water."),
        ("paragraph:4", "Attendance must be more than 76%"),
    )
    result = ask(monkeypatch, "Course aims and attendance policy?", rows=rows)
    assert (
        set(result.covered) == {"attendance", "objective"}
        and len(result.result["citations"]) == 2
    )
    partial = ask(monkeypatch, "Course aims and required coursework?", rows=rows)
    assert partial.missing == ("assignments",) and partial.covered == ("objective",)


def test_scale_requires_the_actual_scale(monkeypatch):
    from backend.tests.test_local_compound import ask

    rows = (
        ("paragraph:1", "SYLLABUS"),
        ("paragraph:2", "Discipline: Coastal Physics"),
        ("paragraph:3", "Grade | Achievement percentage | Assessment criterion"),
        ("paragraph:4", "«Excellent» | A | 93-100% | Complete"),
        ("paragraph:5", "«Excellent» | A - | 89-92% | Good"),
    )
    assert (
        "93-100%"
        in ask(monkeypatch, "What score do I need for an A?", rows=rows).result["text"]
    )
    for bad in (
        rows[:2] + rows[3:],
        rows + (("paragraph:6", "Grades withdrawn"),),
        rows[:-1],
    ):
        assert not ask(monkeypatch, "What score do I need for an A?", rows=bad).result


def test_event_is_not_a_percentage(monkeypatch):
    from backend.tests.test_local_compound import ask

    rows = (
        ("paragraph:1", "SYLLABUS"),
        ("paragraph:2", "Discipline: Coastal Physics"),
        ("paragraph:3", "Final exam 40%"),
    )
    assert not ask(monkeypatch, "Which week is the final exam?", rows=rows).result
    positive = rows + (("paragraph:4", "The Final Exam is held in Week 13."),)
    assert (
        "Week 13"
        in ask(monkeypatch, "Which week is the final exam?", rows=positive).result[
            "text"
        ]
    )
    assert not ask(
        monkeypatch,
        "Which week is the final exam?",
        rows=positive + (("paragraph:5", "The Final Exam is held in Week 14."),),
    ).result


def test_lab_scope_and_minimum_attendance(monkeypatch):
    from backend.tests.test_local_compound import ask

    rows = (
        ("paragraph:1", "SYLLABUS"),
        ("paragraph:2", "Discipline: Coastal Physics"),
        ("paragraph:3", "Minimum attendance: 76%"),
        ("paragraph:4", "Lab 2"),
        (
            "paragraph:5",
            "COURSE OBJECTIVES\nThe main objective of the course is to measure waves.",
        ),
    )
    assert not ask(monkeypatch, "Какая цель дисциплины?", "ru", rows).result
    assert "76%" in ask(monkeypatch, "Attendance policy?", rows=rows).result["text"]
    assert not ask(monkeypatch, "How is it graded?", rows=rows).result


def test_assignment_and_deadline_are_distinct(monkeypatch):
    from backend.tests.test_local_compound import ask

    rows = (
        ("paragraph:1", "SYLLABUS"),
        ("paragraph:2", "Discipline: Coastal Physics"),
        ("paragraph:3", "Required assignments: Wave report."),
    )
    result = ask(
        monkeypatch, "What are the assignments and their deadlines?", rows=rows
    )
    assert result.covered == ("assignments",)
    assert result.missing == ("deadlines",)
    assert "Wave report" in result.result["text"]


def test_overview_retains_separate_learning_outcomes():
    from backend.app.services.assistant.local_student_evidence import student_answer
    from backend.tests.test_local_course_root import snapshot

    rows = (
        ("paragraph:1", "SYLLABUS"),
        ("paragraph:2", "Discipline: Coastal Physics"),
        (
            "paragraph:3",
            "COURSE DESCRIPTION\nThis course introduces wave measurements.",
        ),
        (
            "paragraph:4",
            "COURSE OUTCOMES\nStudents will be able to compare tidal amplitudes.",
        ),
    )
    result = student_answer(snapshot(rows), "Coastal Physics", ("overview",), "en")[3]
    assert "wave measurements" in result["text"]
    assert "tidal amplitudes" in result["text"]
