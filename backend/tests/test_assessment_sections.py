"""Disclosure-free paired controls for selected-document evidence."""
import pytest

from backend.app.services.assistant.assessment_sections import grading, projection
from backend.app.services.assistant.source_veto import source_veto
from backend.tests.test_assistant_claim_binding import deliver
from backend.tests.test_auto_compose import _source
from backend.tests.test_local_student_questions import assess

TITLE = "Wetland design"
PAIR = ("Project | 31%", "Final exam | 48%")
SCALE = ("Evaluation matrix", "Field journal | 21%", *PAIR, "Total | 100%")
QUESTION = "How much are the project and final exam worth?"
ANSWER = "The project counts for 31% and the final exam is worth 48%."
EXTRA = ("Campus poll", "Responses | 87%")
DEADLINE = "When is the Marsh Atlas due and what are its requirements?"
ASSIGNMENT = ("Marsh Atlas deadline: 16 March 2032.", "Marsh Atlas requirements: PDF, 3 maps.")


def local(rows, question=QUESTION, menu="kk"):
    return assess([(f"paragraph:{i}", line) for i, line in enumerate(rows, 1)], question, menu, title=TITLE)


@pytest.mark.parametrize("other", [(), EXTRA, ("Responses reached 87%.",),
                                    ("Attendance", "Attendance | 72%"), ("Materials", "Bring boots.")])
@pytest.mark.parametrize("before", [True, False])
def test_section_independence(other, before):
    rows = (TITLE, *(other + SCALE if before else SCALE + other))
    src = _source(rows)
    assert not source_veto(src, QUESTION)
    answer = deliver(QUESTION, ANSWER, PAIR, source=rows)
    assert answer.status == "grounded" and ANSWER in answer.text
    assert [item.row.text for item in projection(src, QUESTION)] == list(PAIR)
    proof = local(rows)
    assert proof.outcome == "complete" and proof.result["locale"] == "en"
    assert [item["quote"] for item in proof.result["citations"]] == list(PAIR)


@pytest.mark.parametrize("suffix", [
    ("Revision", "In the new marking scheme the project accounts for 19%."),
    ("Change notice", "Final exam | 56%"),
    ("Spring 2031", "Project | 57%", "Final exam | 43%"),
    ("Project cancelled.",), ("The project may count for 31% if approved.",),
])
def test_external_correction_blocks_both_sides_of_transport(suffix):
    rows = (TITLE, *SCALE, *EXTRA, *suffix)
    assert source_veto(_source(rows), QUESTION)
    assert not local(rows).result
    assert not deliver(QUESTION, ANSWER, PAIR, source=rows).citations


def test_not_an_exhaustive_scale_and_wrong_dimension():
    rows = (TITLE, "Grading", *PAIR)
    assert len(grading(_source(rows))) == 2
    assert not grading(_source((*rows, "Total | 100%")))
    query = "Compare the formats of the project and final exam."
    assert source_veto(_source(rows), query)
    assert not deliver(query, ANSWER, PAIR, source=rows).citations


@pytest.mark.parametrize("parts", [
    ASSIGNMENT, ASSIGNMENT[::-1],
    ("Submission | Deadline | Requirements", "Marsh Atlas | 2032-03-16 | PDF, 3 maps."),
    ("Submission | Requirements | Deadline", "Marsh Atlas | PDF, 3 maps. | 16 March 2032"),
    ("Assignment: Marsh Atlas", "Deadline: 16 March 2032.", "Requirements: PDF, 3 maps."),
])
def test_assignment_column_order_and_prose(parts):
    rows = (TITLE, *SCALE, *parts, "Other", "Habitat log due: 19 April 2032.")
    outcome = local(rows, DEADLINE)
    assert outcome.outcome == "complete"
    text = outcome.result["text"]
    assert "2032-03-16" in text and "PDF, 3 maps." in text and "19 April" not in text


@pytest.mark.parametrize("change", [
    "Marsh Atlas is due on 27 March 2032.", "The Marsh Atlas was cancelled.",
    "Marsh Atlas requirements: printed copy.", "Marsh Atlas is optional.",
])
def test_outside_submission_conflicts(change):
    rows = (TITLE, *ASSIGNMENT, *EXTRA, change)
    assert source_veto(_source(rows), DEADLINE)
    assert not local(rows, DEADLINE).result


@pytest.mark.parametrize("policy", ["Minimum attendance | 75%", "At least 80% answered."])
def test_unrelated_threshold_does_not_change_egress_or_answer(policy):
    rows = (TITLE, *SCALE, "Student survey", policy)
    assert source_veto(_source(rows), QUESTION)  # prior egress restriction stays in force
    assert local(rows).outcome == "complete"
    assert deliver(QUESTION, ANSWER, PAIR, source=rows).status == "grounded"


def test_amendment_without_new_number_and_absent_property():
    rows = (TITLE, *SCALE, "Notice", "Project weight changed.")
    assert source_veto(_source(rows), QUESTION)
    assert not deliver(QUESTION, ANSWER, PAIR, source=rows).citations
    assert not local((TITLE, "Assignment: Marsh Atlas", "Workshop notes"), DEADLINE).result


@pytest.mark.parametrize("question,locale,header,row", [
    ("Назови требования и срок сдачи задания «Атлас».", "ru",
     "Задание | Срок сдачи | Требования", "Атлас | 16 марта 2032 года | PDF"),
    ("«Жер бедері» тапсырмасының мерзімі мен талаптары қандай?", "kk",
     "Тапсырма | Талаптар | Мерзімі", "Жер бедері | PDF | 2032 жылғы 16 наурыз"),
])
def test_localized_date_and_columns(question, locale, header, row):
    answer = local((TITLE, header, row, *EXTRA), question, menu="en").result
    assert answer and answer["locale"] == locale
    assert "2032-03-16" in answer["text"] and "PDF" in answer["text"]
    assert [cite["quote"] for cite in answer["citations"]] == [row]


def test_separate_cell_correction_and_swapped_claim():
    rows = (TITLE, *SCALE, *EXTRA)
    swapped = ANSWER.replace("31%", "TEMP").replace("48%", "31%").replace("TEMP", "48%")
    assert not deliver(QUESTION, swapped, PAIR, source=rows).citations
    revised = (*rows, "Project", "15%")
    assert source_veto(_source(revised), QUESTION)
    assert not local(revised).result


@pytest.mark.parametrize("suffix", ["Course title: Foreign studies", "CS 402 Advanced Forestry"])
def test_separate_date_column_never_clears_foreign_identity(suffix):
    rows = (TITLE, "Assignment | Requirements | Deadline", "Marsh Atlas | PDF | 16 March 2032", suffix)
    assert not local(rows, DEADLINE).result
