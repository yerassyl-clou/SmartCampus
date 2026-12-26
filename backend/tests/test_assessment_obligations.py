"""Independent changes of section purpose, relation, revision and requested fields."""
import pytest

from backend.app.services.assistant.assessment_sections import projection, supported
from backend.app.services.assistant.source_veto import source_veto
from backend.tests.test_assessment_sections import TITLE, QUESTION, local
from backend.tests.test_assistant_claim_binding import deliver
from backend.tests.test_auto_compose import _source

PAIR = ("Final exam | 37%", "Project | 24%")
CLAIM = "The final exam contributes 37% and the project counts for 24%."


@pytest.mark.parametrize("heading", [
    "Respondents' preferred assessments", "Опрос студентов", "Сауалнама нәтижелері",
])
@pytest.mark.parametrize("tail", [(), ("Portfolio | 39%", "Total | 100%")])
def test_measurement_scope(heading, tail):
    for label, expected in [(heading, False), ("Assessment weights", True)]:
        rows = (TITLE, label, *PAIR, *tail)
        assert bool(local(rows).result) is expected
        assert source_veto(_source(rows), QUESTION) is not expected
        assert bool(deliver(QUESTION, CLAIM, PAIR, source=rows).citations) is expected


@pytest.mark.parametrize("weights,allowed", [((39, 44), True), ((51, 49), True), ((52, 49), False)])
def test_partial_upper_bound(weights, allowed):
    rows = (TITLE, "Grade weights", f"Project: {weights[0]}%", f"Final exam: {weights[1]}%")
    assert bool(local(rows).result) is allowed


@pytest.mark.parametrize("note", [
    "The final exam contributes 18 percent.",
    "Теперь доля проекта составляет 42 процента.",
    "Жоба 29 пайыз береді.",
])
def test_spelled_unit_outside_table(note):
    rows = (TITLE, "Assessment", *PAIR, "Course information", note)
    assert source_veto(_source(rows), QUESTION)
    assert not local(rows).result
    assert not deliver(QUESTION, CLAIM, PAIR, source=rows).citations


@pytest.mark.parametrize("question,language,due,instruction", [
    ("What must I attach to the Delta sketch, and when is it due?", "en",
     "Delta sketch deadline: 7 June 2033.", "Delta sketch shall include a key and four charts."),
    ("Что приложить к заданию «Смета» и когда сдавать?", "ru",
     "Срок сдачи задания «Смета» — 7 июня 2033 года.", "К заданию «Смета» прикрепите таблицу и два графика."),
    ("«Өзен» тапсырмасына не тіркеу керек және мерзімі қандай?", "kk",
     "«Өзен» тапсырмасын тапсыру мерзімі — 2033 жылғы 7 маусым.", "«Өзен» тапсырмасына сызба мен үш сурет тіркеу керек."),
])
@pytest.mark.parametrize("reverse", [True, False])
def test_independent_content_obligation(question, language, due, instruction, reverse):
    rows = (TITLE, *((instruction, due) if reverse else (due, instruction)))
    proof = local(rows, question, "ru" if language == "en" else "en")
    assert proof.outcome == "complete" and proof.result["locale"] == language
    text = proof.result["text"]
    assert "2033-06-07" in text and instruction in text
    assert {cite["quote"] for cite in proof.result["citations"]} == {due, instruction}
    facts = projection(_source(rows), question)
    assert not supported(facts, text.replace(instruction, ""), [due, instruction])
    assert not supported(facts, text, [due])
    assert not local((TITLE, due), question).result
    assert source_veto(_source((TITLE, due)), question)


@pytest.mark.parametrize("extra", ["Updated deadline: 9 July 2033.", "Revised deadline: 12 June 2033.",
                                    "Новый срок: 8 июня 2033 года."])
def test_section_revision_without_repeated_subject(extra):
    rows = (TITLE, "Assignment: Soil log", "Requirements: A cross section and a legend.",
            "Deadline: 7 June 2033.")
    q = "When is Soil log due and what must I hand in?"
    assert local(rows, q).outcome == "complete"
    assert not local((*rows, extra), q).result
    assert source_veto(_source((*rows, extra)), q)


def test_no_complete_badge_when_other_field_is_unproved():
    rows = (TITLE, "Assessment", *PAIR)
    q = "How much are the project and final exam worth, and who will grade them?"
    assert local(rows, q).outcome != "complete"


def test_two_requested_assignments_keep_date_identity():
    rows = (TITLE, "Assignment | Due date", "Linen sample | 14 May 2033", "Silk sample | 9 July 2033")
    q = "When are the Silk sample and Linen sample due?"
    result = local(rows, q).result
    assert result and len(result["citations"]) == 2
    for name, date in (("Silk sample", "2033-07-09"), ("Linen sample", "2033-05-14")):
        assert any(name in line and date in line for line in result["text"].splitlines())
