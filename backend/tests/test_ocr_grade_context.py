"""Retained text is evidence only for the table it actually describes."""
from uuid import uuid4

import pytest

from backend.app.services import partial_pdf_search as partial
from backend.app.services.assistant.local_natural_answer import local_natural_answer
from backend.app.services.assistant.local_natural_intents import NaturalIntent
from backend.tests.test_local_course_root import snapshot
from backend.tests.test_partial_pdf_search import source_row

TITLE = "River Studies"
ROWS = "Practice: 35%\nProject: 65%"
QUESTION = "What is the grading breakdown?"


def receipt(before, after, rows=ROWS):
    chunks = [dict(locator=f"page:{n}", excerpt=text) for n, text in (
        (1, "Course: " + TITLE + "\n" + before), (3, rows), (4, after or "End."))]
    return partial.checked_partial_source(uuid4(), source_row(chunks, page_count=4))


@pytest.mark.parametrize("note", [
    "These assessment weights apply only to Forest Studies.",
    "These percentages describe workload, not grade weights.",
    "These figures do not count toward the course grade.",
    "Приведённые ниже веса применяются только в курсе «Лес».",
    "Эти проценты отражают учебную нагрузку, а не итоговую оценку.",
    "Төмендегі бағалар тек Орман пәніне арналған.",
    "Бұл пайыздар оқу жүктемесін көрсетеді.",
])
@pytest.mark.parametrize("before", [False, True])
def test_qualifier_across_pages(note, before):
    source = receipt(note if before else "", "" if before else note)
    assert not partial.search(source, QUESTION, "en", TITLE)["citations"]


@pytest.mark.parametrize("heading", ["Student workload by activity (hours, not grade weights):",
                                     "Credit distribution", "Project rubric", "Attendance thresholds"])
def test_non_grade_table(heading):
    assert not partial.search(receipt(heading, "", "Practice: 60%"), QUESTION, "en", TITLE)["citations"]


def test_separate_grading_section_and_wrapped_current_note():
    source = receipt("Workload\nPractice: 60%\nGrading weights:",
                     "These weights apply only\nto River Studies.")
    result = partial.search(source, QUESTION, "en", TITLE)
    assert [c["quote"] for c in result["citations"]] == ROWS.splitlines()
    for c in result["citations"]:
        opened = partial.open_citation(source, c["chunk_index"], c["quote_start"], c["quote_end"],
                                       c["quote_sha256"], question=QUESTION, locale="en", course_title=TITLE)
        assert opened["excerpt"] == c["quote"]


@pytest.mark.parametrize("note", ["These weights apply only to Forest Studies.",
                                  "These percentages describe workload, not grade weights.", ""])
def test_ready_table(note):
    from backend.tests.test_local_current_percentage import WEB, WEIGHTS
    source = snapshot(WEB + WEIGHTS + ((("paragraph:20", note),) if note else ()))
    result, fields = local_natural_answer(source, NaturalIntent(("grading",)), "en",
                                          course_title="Fictional Design Studio")
    assert bool(result and fields) == (not note)


@pytest.mark.parametrize("locale,question", [
    ("en", "What is this course about and how is the final grade calculated?"),
    ("ru", "О чём этот курс и как рассчитывается итоговая оценка?"),
    ("kk", "Бұл пән не туралы және бағалау жүйесі қандай?"),
])
def test_compound_reopens_only_current_rows(locale, question):
    overview = "Course overview: This course explores rivers."
    source = receipt(overview, "These assessment weights apply only to River Studies.")
    answer = partial.search(source, question, locale, TITLE)
    assert [c["quote"] for c in answer["citations"]] == [overview, *ROWS.splitlines()]
    other = receipt(overview, "These assessment weights apply only\nto Forest Studies.")
    assert not partial.search(other, question, locale, TITLE)["citations"]
    c = answer["citations"][1]
    with pytest.raises(ValueError):
        partial.open_citation(other, c["chunk_index"], c["quote_start"], c["quote_end"],
                              c["quote_sha256"], question=question, locale=locale, course_title=TITLE)


@pytest.mark.parametrize("note", ["", "These weights apply only to Forest Studies.",
                                  "These percentages describe workload, not grade weights."])
def test_ready_pdf_ignores_attendance_threshold(note):
    parts = (("page:1", "Course title: River Studies\nCourse objective: Compare the seasonal flow patterns of rivers."),
             ("page:2", "Course grading"),
             ("page:2,row:2", "Laboratory work 21%"), ("page:2,row:3", "Project 46%"),
             ("page:2,row:4", "Final exam 33%"), ("page:2,row:5", "Total 100%"),
             ("page:2,row:6", "Attendance requirement 76%"))
    source = snapshot(parts + ((("page:3", note),) if note else ()))
    result, fields = local_natural_answer(source, NaturalIntent(("grading",)), "en", course_title=TITLE)
    if note:
        assert not result and not fields
    else:
        assert [c["quote"] for c in result["citations"]] == [line for _, line in parts[2:5]]


def test_foreign_note_before_generic_heading_and_current_table_after_workload():
    foreign = receipt("These weights apply only to Forest Studies.\nGrading weights:", "")
    assert not partial.search(foreign, QUESTION, "en", TITLE)["citations"]
    own = receipt("Workload\nPractice: 60%\nGrading weights:", "These weights apply only to River Studies.")
    assert [c["quote"] for c in partial.search(own, QUESTION, "en", TITLE)["citations"]] == ROWS.splitlines()
