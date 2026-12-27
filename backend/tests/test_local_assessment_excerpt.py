from dataclasses import replace

import pytest
from backend.app.services.assistant.local_assessment_excerpt import (
    _repeat_calendar,
    assessment_excerpt,
)
from backend.tests.test_local_compound import ask
from backend.tests.test_local_course_root import snapshot

name = "Syllabus Environmental Studies Spring 2036"
front = [
    ("paragraph:1", "SYLLABUS"),
    ("paragraph:2", "Semester: Spring 2036"),
    ("paragraph:3", "Discipline: Environmental Studies"),
    ("paragraph:4", "Course objective: Learn to measure changes in water quality."),
    ("paragraph:5", "COURSE ASSESSMENT PARAMETERS"),
]
rows = (
    front
    + [
        (f"table:7,row:{i}", t)
        for i, t in enumerate(["Attendance | 12 %", "Project | 28%", "Final exam | 60 %", "Total | 100%"], 1)
    ]
    + [
        (f"table:8,row:{i}", t)
        for i, t in enumerate(
            [
                "№ | Assessment criteria | Weeks | Total",
                "№ | Assessment criteria | 1 | 2 | 3 | Total",
                "1. | Attendance must be more than 80%",
                "2. | Participation | 6 | 6 | | 12",
                "3. | Project | 14 | 14 | | 28",
                "4. | Final examination | | | 60 | 60",
                "| Total | 40 | 60 | 100",
            ],
            1,
        )
    ]
)


@pytest.mark.parametrize(
    "lang,q,caution",
    [
        ("en", "What is the grading breakdown?", "different labels"),
        ("ru", "Как рассчитывается итоговая оценка?", "другие названия"),
        ("kk", "Пән қалай бағаланады?", "атаулар өзгеше"),
    ],
)
def test_distinguish_calendar_from_percentages(monkeypatch, lang, q, caution):
    a = ask(monkeypatch, q, lang, rows, name)
    assert a.result and a.covered == ("grading",)
    assert all(
        v in a.result["text"] for v in (caution, "Attendance | 12 %", "Project | 28%", "Final exam | 60 %")
    )
    assert "80%" not in a.result["text"] and "Participation" in a.result["text"]


def test_preserve_goal_and_disputed_schedule(monkeypatch):
    a = ask(monkeypatch, "Какая цель курса и какая разбалловка?", "ru", rows, name)
    assert a.result and a.covered == ("objective", "grading")
    assert "water quality" in a.result["text"] and "недельном плане" in a.result["text"]


@pytest.mark.parametrize(
    "line",
    [
        "Previous semester",
        "Assessment from a different department.",
        "Updated breakdown",
        "New grading: Final exam 80%, Projects 20%.",
        "The grading percentages above are just an example.",
        "The tables above do not affect your course grade.",
        "This assessment concerns only a lab.",
        "Эта таблица относится к другому курсу.",
        "These grades are superseded.",
        "This is not the current version.",
        "The weights above belong to another semester.",
        "Course name: Marine Law",
        "This rubric is for an assignment.",
        "The weights have been withdrawn.",
        "These percentages allocate study hours.",
        "The above is not part of the course assessment.",
        "These numbers are illustrative.",
        "This table is not for this class.",
        "Project 80%",
        "Discipline: Earth Science",
        "Semester: Spring 2037",
        "COURSE ASSESSMENT CRITERIA",
        "Бұл бағалау кестесі ескірген.",
    ],
)
def test_veto_late_changes(line):
    assert not assessment_excerpt(snapshot(rows + [("paragraph:8", line)]), name, "en")


@pytest.mark.parametrize(
    "index,token,new",
    [
        (5, "Attendance", "Study hours"),
        (5, "12", "13"),
        (7, "Final exam", "Assignment rubric"),
        (6, "28%", "28"),
        (8, "100", "90"),
        (12, "12", "20"),
        (11, "Attendance", "Project"),
        (15, "100", "80"),
        (4, "COURSE", "ASSIGNMENT"),
    ],
)
def test_no_transfer_of_role_or_value(index, token, new):
    loc, t = rows[index]
    assert token in t
    data = rows[:index] + [(loc, t.replace(token, new))] + rows[index + 1 :]
    assert not assessment_excerpt(snapshot(data), name, "en")


@pytest.mark.parametrize(
    "wrong",
    [
        "Syllabus Environmental Studies Spring 2035",
        "Environmental Design",
        "ES",
        "BIO210 Environmental Studies",
    ],
)
def test_not_authorized_by_similarity(wrong):
    assert not assessment_excerpt(snapshot(rows), wrong, "en")


def test_no_unmanifested_recovery():
    assert not assessment_excerpt(replace(snapshot(rows), coverage="legacy"), name, "en")


def test_repeated_pdf_requires_labels_not_just_the_same_numbers():
    first = snapshot(
        [("page:2,row:5", "Homework 25%"), ("page:2,row:6", "Final exam 75%"), ("page:2,row:7", "Total 100%")]
    ).spans
    second = [
        ("page:3", "1 Homework"),
        ("page:3,row:3", "* * 25%"),
        ("page:3,row:4", "2 Final exam 75%"),
        ("page:3,row:5", "Total 100%"),
    ]
    assert _repeat_calendar(first, snapshot(second).spans)
    assert not _repeat_calendar(first, snapshot([("page:3", "1 Seminars")] + second[1:]).spans)


PDF_TITLE = "Object Analysis and Design"
PDF_ROWS = [
    ("page:1", "School of Science\nSYLLABUS\nDiscipline: SYS412 Object Analysis and Design\nTerm: Spring 2034"),
    (
        "page:2",
        "COURSE ASSESSMENT CRITERIA\nAssessment occurs continuously throughout the course. The evaluation will be based on the\nlevels of (maximums in %):\nCOURSE ASSESSMENT PARAMETERS*\nType of activity Final scores",
    ),
    ("page:2,row:26", "Laboratory works 12%"),
    ("page:2", "Practices,\nParticipation points\n18%"),
    ("page:2,row:30", "Project 16%"),
    ("page:2", "Midterm, End term\nexams\n21%"),
    ("page:2,row:34", "Final exam 33%"),
    ("page:2,row:35", "Total 100%"),
    ("page:2", "*Can be changed with prior announcement"),
]


@pytest.mark.parametrize("course", [PDF_TITLE, "SYS412", "Syllabus Object Analysis and Design 2034"])
def test_fragmented_rows_have_physical_proofs(monkeypatch, course):
    a = ask(monkeypatch, "Разбалловка", "ru", PDF_ROWS, course)
    assert a.result and a.covered == ("grading",)
    assert "Participation points — 18%" in a.result["text"] and "exams — 21%" in a.result["text"]
    assert "prior announcement" in a.result["text"]
    assert PDF_ROWS[3][1] in [c["quote"] for c in a.result["citations"]]


@pytest.mark.parametrize(
    "tail",
    [
        "New weights are pending.",
        "The table is for another course.",
        "Final exam 11%",
        "Term: Fall 2035",
        "Course code: SYS221",
        "These numbers are illustrative.",
        "Total | 125",
        "Эти баллы относятся к другой практике.",
        "These figures are obsolete.",
        "Веса изменены.",
        "Защита отчёта по практике 50",
        "Final Examination | 79 Marks",
        "Оценка за задание, а не за курс.",
        "Course title: Earth Science",
    ],
)
def test_late_context_cannot_replace_pdf_grade(tail):
    assert not assessment_excerpt(snapshot(PDF_ROWS + [("page:3", tail)]), PDF_TITLE, "en")


def test_out_of_order_or_unassigned_pdf_cell_is_not_repaired():
    for new in [
        ("page:3", PDF_ROWS[3][1]),
        ("page:2", "18%"),
        ("page:2", "Practice 18%\nExam 9%"),
        ("page:2", "Student workload 18%"),
    ]:
        assert not assessment_excerpt(snapshot(PDF_ROWS[:3] + [new] + PDF_ROWS[4:]), PDF_TITLE, "ru")


def test_practice_points_are_not_percentages(monkeypatch):
    data = [
        ("page:1", "СИЛЛАБУС ПРАКТИКИ\nНаименование практики — производственная практика"),
        (
            "page:2",
            "Критерии оценки производственной практики\nНаименование Количество\nбаллов Примечание\nОформление отчёта\nпо практике\n35\nПосещаемость 19\nЗащита отчёта по практике 46\nИТОГО 100",
        ),
    ]
    a = ask(monkeypatch, "Какая разбалловка?", "ru", data, "Производственная практика")
    assert (
        a.result
        and a.covered == ("grading",)
        and "35 баллов" in a.result["text"]
        and "%" not in a.result["text"]
    )
    assert not assessment_excerpt(snapshot(data + [("page:3", "Критерии оценки отменены.")]), "Практика", "ru")
