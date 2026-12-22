"""Synthetic, shareable regressions; the originating syllabi are private."""
import pytest

from backend.app.services.syllabus_answers import plan, structured_answer


def src(*pairs, doc="d"):
    return [
        dict(document_id=doc, chunk_id=f"{doc}-{i}", page_or_section=loc, quote=quote)
        for i, (loc, quote) in enumerate(pairs)
    ]


def ask(q, rows):
    result = structured_answer(plan(q, "ru"), rows, {"ready"})
    by_id = {row["chunk_id"]: row for row in rows}
    for citation in result["citations"]:
        row = by_id[citation["chunk_id"]]
        assert citation["quote"] and citation["quote"] in row["quote"]
        assert citation["document_id"] == row["document_id"]
        assert citation["page_or_section"] == row["page_or_section"]
    return result


@pytest.mark.parametrize("q", [
    "Какую тему изучаем на 2-й неделе?",
    "Какая тема на второй неделе курса?",
    "What is the topic for week 2?",
    "What is covered in the second week?",
])
def test_week_and_topic_are_joined_only_within_one_table(q):
    rows = src(("table:1,row:1", "Week | Textbook chapter | Topic"),
               ("table:1,row:2", "1 | tools | Introduction"),
               ("table:1,row:3", "2 | reading | Energy balances"),
               ("table:1,row:4", "3 | notes | Reaction rates"),
               ("table:2,row:1", "Item | Payments | Note"),
               ("table:2,row:2", "2 | tuition | Not a lecture"))
    a = ask(q, rows)
    assert a["kind"] == "grounded" and "Energy balances" in a["text"]
    assert "tuition" not in a["text"] and "Reaction rates" not in a["text"]
    assert [c["page_or_section"] for c in a["citations"]] == ["table:1,row:1", "table:1,row:3"]


@pytest.mark.parametrize("label", [
    "Number of credits: 4 (2/0/1)", "4 credits", "Number of credits | 4",
    "Number of Credits: 4, 1/2/0 Course code-BIO123", "Nuinber of Credits | 4"
])
def test_explicit_metadata_only(label):
    rows = src(("page:1", f"Organic Chemistry\n{label}\nSemester: Spring"),
               ("page:2", "Prerequisites:\n8 credits"))
    a = ask("Сколько кредитов у этого курса?", rows)
    assert a["kind"] == "grounded" and "4" in a["text"] and "8" not in a["text"]
    assert a["citations"][0]["quote"] == label


@pytest.mark.parametrize("q", [
    "Сколько кредитов даёт внешний курс Астрономия?",
    "Сколько кредитов за это задание?",
    "How many credits does Astronomy offer?",
    "How many credits do I need to graduate?",
    "How many credits for my internship?",
])
def test_do_not_answer_a_different_credit_question(q):
    assert ask(q, src(("page:1", "Credits: 4")))["kind"] == "insufficient"


def test_unknown_week_unreadable_credit_and_unrelated_number():
    rows = src(("page:1", "Example: 8 credits\nCredits: ?"),
               ("page:2", "References\n2 Systems of equations"), ("table:1,row:1", "2 | Unrelated"))
    for q in ["Какая тема на неделе 2?", "How many course credits?"]:
        a = ask(q, rows)
        assert a["kind"] == "insufficient" and a["citations"] == []


def test_table_header_never_crosses_doc_and_credit_conflicts_are_visible():
    rows = src(("table:1,row:1", "Week | Topic"), ("page:1", "Credits: 4"))
    rows += src(("table:1,row:2", "2 | Another topic"), ("page:1", "5 credits"), doc="b")
    assert ask("Topic for week 2?", rows)["kind"] == "insufficient"
    a = ask("How many credits?", rows)
    assert "Version 1" in a["text"] and "Version 2" in a["text"]
    assert {c["document_id"] for c in a["citations"]} == {"d", "b"}


def test_pdf_calendar_provenance_and_boundary():
    rows = src(("page:4", "Week Classwork\nTopic Lecture\n1 Fluid dynamics 2 1\n"
                         "2 Heat transfer 2 1\nReferences\n3 Some unrelated title"))
    a = ask("What is the topic for week 2?", rows)
    assert a["text"].startswith("Heat transfer") and "Week Classwork" in a["citations"][0]["quote"]
    assert "Heat transfer" in a["citations"][0]["quote"]
    assert ask("What is the topic for week 3?", rows)["kind"] == "insufficient"


def test_compound_retrieval_preserves_both_citations_and_no_assumed_value():
    rows = src(("page:1", "4 credits"), ("table:2,row:1", "Week | Topic"),
               ("table:2,row:2", "2 | Outline diagrams"))
    a = ask("Сколько кредитов у курса и какая тема на второй неделе?", rows)
    assert "4" in a["text"] and "Outline diagrams" in a["text"]
    assert len(a["citations"]) == 3
    b = ask("Сколько кредитов у курса и какая тема на девятой неделе?", rows)
    assert "4" in b["text"] and "не удалось найти" in b["text"]


@pytest.mark.parametrize("q", [
    "Что НЕ изучают на второй неделе?",
    "What topic is NOT covered in week 2?",
    "Когда экзамен по теме второй недели?",
    "What topic does the Astronomy course cover in week 2?",
])
def test_other_week_predicates_cannot_turn_into_the_positive_topic(q):
    rows = src(("table:1,row:1", "Week | Topic"), ("table:1,row:2", "2 | Energy balances"))
    assert ask(q, rows)["kind"] == "insufficient"


def test_only_marked_syllabus_supports_metadata_other_sources_still_supply_requested_fields():
    rows = src(("page:1", "3 credits"), doc="syll")
    rows += src(("page:1", "9 credits"), ("page:2", "Instructor: Casey Example"), doc="extra")
    q = plan("Сколько кредитов у курса? Кто ведёт курс?", "ru")
    a = structured_answer(q, rows, {"ready"}, syllabus_ids={"syll"})
    assert "3" in a["text"] and "9" not in a["text"] and "Casey Example" in a["text"]
    assert {c["document_id"] for c in a["citations"]} == {"syll", "extra"}
    b = structured_answer(plan("Сколько кредитов у курса?", "ru"), rows, {"ready"}, syllabus_ids=set())
    assert b["kind"] == "insufficient" and "Это силлабус" in b["text"]


def test_cannot_equate_generic_credits_and_ects():
    q = "How many ECTS credits is this course worth?"
    assert ask(q, src(("page:1", "3 credits")))["kind"] == "insufficient"
    assert ask(q, src(("page:1", "3 ECTS credits")))["text"].startswith("Course credits (ECTS): 3")


def test_exam_credit_request_does_not_return_an_exam_percentage():
    rows = src(("page:1", "3 credits"), ("page:2,row:1", "Final exam | 40%"))
    a = ask("How many credits is the final exam worth?", rows)
    assert a["kind"] == "insufficient" and not a["citations"]


@pytest.mark.parametrize("q,locale", [
    ("How many ECTS credits does this course carry?", "en"),
    ("What is the ECTS value of this course?", "en"),
    ("Осы пәнде қанша ECTS кредиті бар?", "kk"),
    ("Пән неше ECTS кредитінен тұрады?", "kk"),
    ("Пәннің ECTS кредиттерінің саны қанша?", "kk"),
])
@pytest.mark.parametrize("label", ["Credits (ECTS): 5", "Number of ECTS credits: 5", "5 ECTS"])
def test_ects_multilingual_binds_to_the_explicit_unit(q, locale, label):
    rows = src(("page:1", f"Course details\n{label}\nCredit hours: 20\nAssessment: 60%"))
    p = plan(q, locale)
    assert p.fields == ("ects",) and p.locale == locale
    a = structured_answer(p, rows, {"ready"}, syllabus_ids={"d"})
    assert a["kind"] == "grounded" and "ECTS" in a["text"] and "5" in a["text"]
    assert a["citations"][0]["quote"] == label
    if locale == "kk":
        assert "Кредит саны" in a["text"]


@pytest.mark.parametrize("q,loc", [
    ("What topic is covered in week three?", "en"),
    ("What is the topic of the third week?", "en"),
    ("Какая тема на третьей неделе?", "ru"),
    ("Үшінші аптада қандай тақырып өтіледі?", "kk"),
    ("3-аптада қандай тақырып қарастырылады?", "kk"),
])
def test_week_three_names_come_from_the_correct_row(q, loc):
    rows = src(("table:1,row:1", "Week | Topic | Reading"), ("table:1,row:2", "2 | Other week | Other"),
               ("table:1,row:3", "3 | Network layers | Read section 4"))
    p = plan(q, loc)
    assert p.fields == ("week:3",)
    a = structured_answer(p, rows, {"ready"}, syllabus_ids={"d"})
    assert a["kind"] == "grounded" and a["text"].startswith("Network layers")
    assert [r["page_or_section"] for r in a["citations"]] == ["table:1,row:1", "table:1,row:3"]


@pytest.mark.parametrize("line", ["Credit hours: 5", "5 credits", "ECTS: 5–8", "ECTS: 50%",
                                 "Credits: 5/10", "Prerequisites:\nECTS: 5"])
def test_no_invented_ects_total(line):
    a = ask("What is the ECTS value of this course?", src(("page:1", line)))
    assert a["kind"] == "insufficient" and not a["citations"]


def test_explicit_week_topic_line_citation_is_retained():
    a = ask("What is the topic of the third week?", src(("page:2", "Week 3: Topic: Query plans")))
    assert a["text"].startswith("Query plans") and a["citations"][0]["quote"] == "Week 3: Topic: Query plans"


@pytest.mark.parametrize("q,locale,expected", [
    ("How many ECTS credits does this course carry?", "en", "Course credits (ECTS): 6"),
    ("Бұл пәнде қанша ECTS кредиті бар?", "kk", "Кредит саны (ECTS): 6"),
])
def test_exact_hosted_ects_paragraph_grounding(q, locale, expected):
    line = ("Course: Release QA Synthetic ITPM. ECTS credits: 6. "
            "The synthetic grading weight for the final exam is 64%.")
    rows = src(("paragraph:2", line), ("table:1,row:1", "Week | Topic"),
               ("table:1,row:4", "3 | Stakeholder interviews"))
    p = plan(q, locale)
    assert p.fields == ("ects",) and p.locale == locale
    a = structured_answer(p, rows, {"ready"}, syllabus_ids={"d"})
    assert a["kind"] == "grounded" and a["text"] == f"{expected} [1]"
    assert len(a["citations"]) == 1
    assert a["citations"][0]["quote"] == "ECTS credits: 6"
    assert a["citations"][0]["page_or_section"] == "paragraph:2"


@pytest.mark.parametrize("loc,line", [
    ("paragraph:2", "Course: Mechanics. Credits: 6. Assessment: 64%."),
    ("paragraph:2", "Course: Mechanics. ECTS credits: 64%."),
    ("paragraph:2", "Course: Mechanics. ECTS credits: 6–8."),
    ("paragraph:2", "Course: Mechanics. ECTS credits: 6 in Fall."),
    ("paragraph:2", "Course: Mechanics. For example: ECTS credits: 7."),
    ("paragraph:2", "Course: Mechanics. Transfer credits. ECTS credits: 7."),
    ("paragraph:2", "Course: Mechanics. Prerequisites: Lab; ECTS credits: 7."),
    ("paragraph:2", "Prerequisites: Mechanics.\nECTS credits: 7"),
    ("paragraph:2", "Course: Mechanics. ECTS credits: see 2026 catalogue."),
    ("paragraph:2", "Course: Mechanics | ECTS credits: 6. The final exam is 64%."),
    ("paragraph:25", "Course: Mechanics. ECTS credits: 6. The final exam is 64%."),
    ("table:2,row:1", "Course: Mechanics. ECTS credits: 6. The final exam is 64%."),
])
def test_inline_ects_does_not_lift_credits_from_unrelated_context(loc, line):
    a = ask("How many ECTS credits does this course carry?", src((loc, line)))
    assert a["kind"] == "insufficient" and not a["citations"]


def test_inline_ects_decimal_and_multiple_explicit_values_stay_distinct():
    a = ask("How many ECTS credits does this course carry?",
            src(("paragraph:1", "Course: Mechanics; ECTS credits: 4.5. ECTS credits: 5.5.")))
    assert "Version 1" in a["text"] and "Version 2" in a["text"]
    assert "(ECTS): 4.5" in a["text"] and "(ECTS): 5.5" in a["text"]
