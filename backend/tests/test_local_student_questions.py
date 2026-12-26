"""End-to-end local assessment with synthetic native chunks and a read-only DB projection."""
from hashlib import sha256

import pytest

from backend.app.data.auto_chat_assessment_pg import evaluate_local
from backend.app.routes.v2.auto_turns import AutoQuestion
from backend.app.services.assistant.prompt import resolve_effective_locale
from backend.app.services.document_ingestion import ingest_document
from backend.tests.test_auto_final_exam_schedule import COURSE as TITLE, DATE, PROJECT, S04, S04_SHA, WEIGHT
from backend.tests.test_kk_current_page_grade import ACTOR, COURSE, DOC, FRONT, GRADE, QUESTIONS, TITLE as KK_TITLE, _Projection


@pytest.fixture(scope="module")
def chunks():
    raw = S04.read_bytes()
    assert sha256(raw).hexdigest() == S04_SHA
    return ingest_document(raw, "s04.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document").chunks


def assess(chunks, question, ui="en", *, title=TITLE, stale=False):
    db = _Projection([(text,) for _, text in chunks], locators=[loc for loc, _ in chunks])
    if stale:
        db.records[-1]["excerpt"] += " Changed."
    body = AutoQuestion(question=question, locale=ui, document_id=str(DOC),
                        local_only=True, include_recent_context=False)
    result = evaluate_local(db, ACTOR, dict(course_id=COURSE, course_title=title), body)
    assert not result.external_eligible
    return result


@pytest.mark.parametrize("ui", ("ru", "kk", "en"))
@pytest.mark.parametrize("lang,question", [
    ("en", "Can you tell me when the final exam is?"),
    ("en", "Could you please tell me what day the final exam will be held?"),
    ("en", "What day is the final exam?"),
    ("en", "When is the final-exam?"),
    ("en", "When’s the final exam?"),
    ("en", "When will our final exam take place?"),
    ("en", "Can you tell me when the exam is?"),
    ("ru", "Когда у нас экзамен?"),
    ("kk", "Емтихан қашан өтеді?"),
    ("ru", "Подскажи, когда у нас итоговый экзамен?"),
    ("ru", "Когда финал?"),
    ("kk", "Айтыңызшы, қорытынды емтихан қашан өтеді?"),
    ("kk", "Қорытынды емтихан қашан болады?"),
])
def test_exam_date_only(chunks, ui, lang, question):
    answer = assess(chunks, question, ui).result
    assert answer and answer["locale"] == lang
    cite, = answer["citations"]
    assert (cite["page_or_section"], cite["quote"]) == ("paragraph:7", DATE)
    assert DATE in answer["text"] and "%" not in answer["text"] and "18 March" not in answer["text"]


@pytest.mark.parametrize("lang,question", [
    ("en", "What is the final exam weight?"),
    ("ru", "Сколько процентов весит итоговый экзамен?"),
    ("kk", "Қорытынды емтиханның салмағы қандай?"),
])
def test_weight_only(chunks, lang, question):
    answer = assess(chunks, question).result
    assert answer and answer["locale"] == lang and "40%" in answer["text"] and "April" not in answer["text"]
    assert [(c["page_or_section"], c["quote"]) for c in answer["citations"]] == [("table:1,row:4", WEIGHT)]
    assert not assess([row for row in chunks if row[1] != WEIGHT], question).result


@pytest.mark.parametrize("question", [
    "Can you tell me when the final exam is and how much it counts?",
    "Не говори, когда итоговый экзамен", "Қорытынды емтихан қашан және салмағы қандай?",
    "Is the final exam in April?", "Is the final exam on 08/04/2027?",
    "Do you know the scheduled date for the final exam in another course?",
    "Какой вес и дата итогового экзамена?", "I wonder when the final exam might be",
])
def test_no_lexical_substitution(chunks, question):
    result = assess(chunks, question)
    assert result.outcome == "clarify" and not result.result


@pytest.mark.parametrize("question", ["Когда финал?", "Can you tell me when the final exam is?",
                                      "Қорытынды емтихан қашан болады?"])
def test_unproved_or_stale(chunks, question):
    assert not assess([row for row in chunks if row[1] != DATE], question).result
    assert not assess(chunks, question, title="Another Course").result
    assert assess(chunks, question, stale=True).outcome == "source_ineligible"
    assert not assess((*chunks, ("paragraph:9", "Final exam: scheduled 9 April 2027.")), question).result


def test_short_final_needs_unique_exam(chunks):
    result = assess((*chunks, ("paragraph:9", "Midterm exam: scheduled 9 March 2027.")), "Когда финал?")
    assert result.outcome == "clarify" and not result.result


@pytest.mark.parametrize("ui", ("ru", "kk", "en"))
@pytest.mark.parametrize("lang", QUESTIONS)
def test_grade_language_and_original_quote(ui, lang):
    pages = [("page:1", "\n".join(FRONT)), ("page:2", "\n".join(GRADE))]
    answer = assess(pages, QUESTIONS[lang], ui, title=KK_TITLE).result
    assert answer and answer["locale"] == lang
    assert [c["quote"] for c in answer["citations"]] == ["\n".join(GRADE[:4])]


@pytest.mark.parametrize("ui", ("ru", "kk", "en"))
@pytest.mark.parametrize("lang,question", [
    ("kk", "Когда финал? Ответь на казахском."),
    ("ru", "When is the final exam? Please answer in Russian."),
    ("en", "Пән қалай бағаланады? Ағылшынша жауап беріңіз."),
    ("ru", "Как распределяются баллы по курсу Web Programming?"),
    ("kk", "Web Programming пәні қалай бағаланады?"),
])
def test_explicit_language_and_course_names(ui, lang, question):
    assert resolve_effective_locale(question, ui) == lang


@pytest.mark.parametrize("lang,question,expected", [
    ("en", "Could you tell me what the course is about?", "Learn to compare fictional coastal maps."),
    ("ru", "Подскажи, о чём этот курс?", "Learn to compare fictional coastal maps."),
    ("kk", "Бұл пән не туралы?", "Learn to compare fictional coastal maps."),
    ("en", "What is the purpose of this course?", "Course objective: Learn to compare fictional coastal maps."),
    ("ru", "Подскажи, в чём цель курса?", "Course objective: Learn to compare fictional coastal maps."),
    ("kk", "Осы пәннің мақсаты қандай?", "Course objective: Learn to compare fictional coastal maps."),
    ("en", "What will we cover in week 8?", "Interpreting simulated tides."),
    ("ru", "Что будет на 8-й неделе?", "Interpreting simulated tides."),
    ("kk", "8-аптада не өтеміз?", "Interpreting simulated tides."),
    ("en", "Can you tell me how many credits this course is worth?", "Credits: 5"),
    ("ru", "Подскажи, сколько кредитов у курса?", "Credits: 5"),
    ("kk", "Пәнде неше кредит бар?", "Credits: 5"),
    ("en", "Can you tell me when the project is due?", PROJECT),
    ("ru", "Когда сдавать проект?", PROJECT),
    ("kk", "Жобаны қашан тапсыру керек?", PROJECT),
])
def test_course_facts(chunks, lang, question, expected):
    parts = (*chunks[:3], ("paragraph:10", "Credits: 5"), *chunks[3:])
    answer = assess(parts, question, "kk" if lang == "en" else "en").result
    assert answer and answer["locale"] == lang
    assert any(expected in c["quote"] and any(c["page_or_section"] == loc and c["quote"] in text
               for loc, text in parts) for c in answer["citations"])


@pytest.mark.parametrize("lang", QUESTIONS)
def test_four_component_breakdown(lang):
    from backend.tests.test_local_current_percentage import WEB
    grades = (("Attendance", 7), ("Project", 33), ("Quizzes and Midterm/Endterm", 20), ("Final exam", 40))
    rows = tuple((f"table:3,row:{i}", f"{name} | {value}%") for i, (name, value) in enumerate(grades, 1))
    answer = assess(WEB + rows, QUESTIONS[lang], title="Fictional Design Studio").result
    assert answer and answer["locale"] == lang
    assert all(text in [c["quote"] for c in answer["citations"]] for _, text in rows)


@pytest.mark.parametrize("question", ["What is the final exam weight?", "Сколько процентов весит итоговый экзамен?",
                                      "Қорытынды емтиханның салмағы қандай?"])
def test_weight_conflict(chunks, question):
    result = assess((*chunks, ("table:2,row:1", "Final exam | 30%")), question)
    assert result.outcome == "conflict" and not result.result
