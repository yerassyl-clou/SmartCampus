"""Synthetic paraphrases independent of the initial compact grammar."""
import pytest

from backend.tests.test_compact_syllabus import LINES, TITLE, ask
from backend.tests.test_local_student_questions import assess

NOTES = LINES[4]
EXAM = LINES[5]
WEIGHT = LINES[-1]


@pytest.mark.parametrize("lang,query,expected", [
    ("en", "When is the final exam?", [EXAM]),
    ("ru", "Подскажи, когда у нас итоговый экзамен?", [EXAM]),
    ("kk", "Қорытынды емтихан қашан болады?", [EXAM]),
    ("ru", "А сколько весит итоговый экзамен?", [WEIGHT]),
    ("en", "How much is the final exam worth?", [WEIGHT]),
    ("kk", "Қорытынды емтиханның салмағы қандай?", [WEIGHT]),
    ("en", "What is the course objective?", [LINES[1]]),
    ("ru", "В чём цель этого курса?", [LINES[1]]),
    ("kk", "Пәннің мақсаты қандай?", [LINES[1]]),
    ("en", "What is the course about?", [LINES[2]]),
    ("ru", "О чём этот курс?", [LINES[2]]),
    ("kk", "Бұл пән не туралы?", [LINES[2]]),
    ("en", "How is this course graded?", LINES[7:]),
    ("ru", "Как распределяются баллы по курсу?", LINES[7:]),
    ("kk", "Пән қалай бағаланады?", LINES[7:]),
    ("en", "When is the final exam and how much is it worth?", [EXAM, WEIGHT]),
    ("ru", "Когда итоговый экзамен и сколько он весит?", [EXAM, WEIGHT]),
    ("kk", "Қорытынды емтихан қашан болады және оның үлесі қанша?", [EXAM, WEIGHT]),
    ("kk", "When is the final exam? Answer in Kazakh.", [EXAM]),
])
def test_compact_paraphrase(lang, query, expected):
    answer = ask(query).result
    assert answer and answer["locale"] == lang
    assert [c["quote"] for c in answer["citations"]] == expected


@pytest.mark.parametrize("query", ["When are the field notes due?", "What is the deadline for Field notes?",
                                    "When must I submit the field notes?"])
def test_exact_assignment_despite_other_grades_or_deadlines(query):
    for replacement in ([], ["Hello Field notes | 15 April 2028"], [NOTES, "Field notes | 29 April 2028"],
                        ["Field notes draft | 15 April 2028"]):
        assert not ask(query, LINES[:4]+replacement+LINES[5:]).result
    lines = LINES[:4]+["Observation log | 11 March 2028"]+LINES[4:]
    answer = ask(query, lines).result
    assert answer and [c["quote"] for c in answer["citations"]] == [NOTES]


@pytest.mark.parametrize("line", ["Attendance requirement | 55%", "Minimum attendance | 55%",
                                  "Порог посещаемости | 55%", "Қатысу талабы | 55%"])
def test_threshold_is_not_a_grade_even_if_total_matches(line):
    assert not ask("How is my grade split?", LINES[:7]+[line, WEIGHT]).result


@pytest.mark.parametrize("lang,query", [
    ("ru", "Что будем изучать на 4-й неделе?"),
    ("en", "What are we covering in week 4?"),
    ("kk", "4-аптада не өтеміз?"),
])
def test_week_topic_is_not_an_exam_week(lang, query):
    topic = "Week 4: Topic: Marine navigation."
    lines = LINES[:3]+["Week 3: Topic: Wave motion.", topic]+LINES[3:]
    result = ask(query, lines).result
    assert result and result["locale"] == lang
    assert [c["quote"] for c in result["citations"]] == [topic]
    assert not ask(query, lines[:4]+["Week 4: Topic: Reef ecology."]+lines[4:]).result
    assert not ask("Which week is the final exam?", lines).result


@pytest.mark.parametrize("query", ["When is the final exam and how much is it worth?",
                                    "Когда итоговый экзамен и сколько он весит?"])
def test_both_facts_required(query):
    for lines in (LINES[:6], LINES[:5]+LINES[6:], LINES+[WEIGHT], LINES[:5]+[EXAM, EXAM]+LINES[6:]):
        assert not ask(query, lines).result
    assert not assess([("page:1", "\n".join(LINES))], query, title=TITLE).result
    assert not ask(query, stale=True).result
    assert not ask(query, title="Different course").result


@pytest.mark.parametrize("locale,query,heading", [
    ("ru", "О чём этот курс?", "Описание курса"),
    ("kk", "Бұл пән не туралы?", "Пәннің сипаттамасы"),
])
def test_localized_heading_keeps_original_evidence(locale, query, heading):
    from backend.app.services.assistant.local_focus import local_focused_answer
    from backend.tests.test_local_course_root import snapshot

    sentence = "Students compare seasonal migration patterns."
    source = snapshot([("paragraph:1", "Course title: Birds"), ("paragraph:2", "Course description: " + sentence)])
    answer = local_focused_answer(source, locale=locale, question=query)
    assert answer and heading in answer.text and "Course description" not in answer.text
    assert sentence in answer.text
    cite, = answer.citations
    assert source.spans[1].excerpt[cite.quote_start:cite.quote_end] == sentence


@pytest.mark.parametrize("lang,query,indexes", [
    ("en", "What is the primary aim of the course?", [1]),
    ("ru", "В чём основная цель предмета?", [1]),
    ("kk", "Осы пәннің негізгі мақсаты қандай?", [1]),
    ("en", "What date is our final exam scheduled for?", [4]),
    ("ru", "На какое число назначен финальный экзамен?", [4]),
    ("kk", "Қорытынды емтиханның күні қашан?", [4]),
    ("en", "When is the map diary due and when is our final exam?", [3, 4]),
    ("kk", "Пәннің мақсаты қандай және емтиханның үлесі қанша?", [1, 7]),
    ("ru", "Когда состоится финальный экзамен и сколько процентов он весит?", [4, 7]),
])
def test_alternate_headings_and_independent_compound_facts(lang, query, indexes):
    lines = ["Map Studio", "Course objective: draw city maps.", "Course description: urban geography.",
             "Map diary deadline: 15 October 2028.", "Final exam: 19 December 2028.",
             "Course grading", "Map diary | 65%", "Final exam | 35%", "Total | 100%"]
    parts = [(f"paragraph:{i}", line) for i, line in enumerate(lines, 1)]
    answer = assess(parts, query, ui="ru" if lang == "kk" else "kk", title=lines[0]).result
    assert answer and answer["locale"] == lang
    assert [c["quote"] for c in answer["citations"]] == [lines[i] for i in indexes]


@pytest.mark.parametrize("query", ["...", "?!", "Please, ...", "А сколько он весит?"])
def test_unresolved_input_never_invents_a_subject(query):
    assert not ask(query).result


def test_competing_calendar_dates_report_conflict():
    result = ask("When is the final exam?", [TITLE, "Final exam: 10 May 2028.", "Final exam: 19 May 2028."])
    assert result.outcome == "conflict" and not result.result and not result.external_eligible
