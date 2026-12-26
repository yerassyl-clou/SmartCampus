"""Exact-title compact materials with altered names, dates and weights."""
import pytest
from backend.tests.test_local_student_questions import assess

TITLE = "Coastal Research | Fall 2028"
LINES = [TITLE, "Learning objective: collect samples.", "Course overview: salinity and tides.",
         "Assignment | Due date", "Field notes | 15 April 2028", "Final exam date | 23 May 2028",
         "Grading breakdown", "Quiz | 30%", "Field notes | 25%", "Final exam | 45%"]


def ask(question, lines=LINES, title=TITLE, stale=False):
    chunks = [(f"paragraph:{i}", line) for i, line in enumerate(lines, 1)]
    return assess(chunks, question, ui="kk", title=title, stale=stale)


@pytest.mark.parametrize("question,indexes", [
    ("When must I submit the field notes?", [4]),
    ("How is my grade split?", [7, 8, 9]),
    ("What day is the final exam on?", [5]),
    ("When is our final exam and what percentage is it worth?", [5, 9]),
    ("Give me a short overview of this course", [2]),
    ("What should I be able to do by the end of the course?", [1]),
])
def test_compact_exact_quotes(question, indexes):
    result = ask(question).result
    assert result and result["locale"] == "en"
    assert [c["quote"] for c in result["citations"]] == [LINES[i] for i in indexes]


@pytest.mark.parametrize("replacement", [
    "Final exam date | 31 April 2028", "Old final exam date | 21 April 2028",
    "Course title: Computational Biology", "Final exam date | 23 May 2028 or later",
    "Final exam date | 23 May 2028\nFinal exam date | 24 May 2028",
])
def test_compact_no_foreign_or_unproved_date(replacement):
    assert not ask("What day is our final on?", LINES[:5] + [replacement] + LINES[6:]).result


def test_compact_partial_scope_and_conflict():
    question = "How much of my grade comes from the final exam?"
    assert not ask(question, stale=True).result
    assert not ask(question, LINES[:-1] + ["Final exam | 20%"]).result
    assert not ask(question, LINES + ["Final exam | 20%"]).result
    assert not ask(question, title="Unrelated course").result
    assert not ask("When must I submit the other log?").result


@pytest.mark.parametrize("title,lines,question,expected,locale", [
    ("История города • осень 2028", ["Отчёт «Район» сдайте до 11 мая 2028 года.",
     "Оценивание", "Дневник — 60%", "Итоговый экзамен — 40%"],
     "Когда сдавать «Район» и сколько весит экзамен?", [0, 3], "ru"),
    ("Өсімдіктер әлемі", ["«Дәптер» тапсырмасының соңғы мерзімі — 2028 жылғы 21 сәуір.",
     "Қорытынды емтихан күні — 2028 жылғы 9 маусым.", "Бағалау жүйесі",
     "Тест | 55%", "Қорытынды емтихан | 45%", "Барлығы | 100%", "Өту шегі | 70%"],
     "Дәптерді қашан тапсырамыз және емтихан қай күні?", [0, 1], "kk"),
])
def test_multilingual_compact_compound(title, lines, question, expected, locale):
    chunks = [(f"paragraph:{i}", line) for i, line in enumerate([title, *lines], 1)]
    result = assess(chunks, question, ui="en", title=title).result
    assert result and result["locale"] == locale
    assert [c["quote"] for c in result["citations"]] == [lines[i] for i in expected]


def test_one_persistable_citation_for_adjacent_facts_on_same_page():
    title = "Дала зерттеулері"
    due = "«Сызба» тапсырмасының соңғы мерзімі — 2028 жылғы 21 сәуір."
    exam = "Қорытынды емтихан күні — 2028 жылғы 9 маусым."
    query = "Сызбаны қашан тапсырамыз және емтихан қай күні?"
    result = assess([("page:1", "\n".join([title, due, exam]))], query, title=title).result
    assert result and [c["quote"] for c in result["citations"]] == [due + "\n" + exam]
