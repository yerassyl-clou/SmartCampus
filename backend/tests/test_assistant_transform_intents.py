"""Syllabus transformations remain cited and do not override factual Q&A."""
import json
from uuid import UUID

import pytest

from backend.app.data.assistant_pg import PreparedRequest
from backend.app.data.assistant_publish_pg import validate_delivery
from backend.app.routes.v2.assistant import AssistantQuestion
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.contracts import ProviderResult
from backend.app.services.assistant.preview_fixture_v2 import QUESTION
from backend.app.services.assistant.prompt import resolve_effective_locale
from backend.app.services.assistant.providers.cloudflare import MODEL
from backend.app.services.assistant.validate import AnswerRejection, ValidationError


def deliver(question, claim, cite, *, locale="en", extra=()):
    source = assemble_context(UUID(int=80), [
        {"chunk_index": i, "chunk_id": UUID(int=11 + i),
         "locator": f"paragraph:{i + 1}", "excerpt": line}
        for i, line in enumerate((cite, *extra))
    ])
    request = AssistantQuestion(document_id=str(source.document_id), question=question, locale=locale)
    request = request.model_copy(update={"locale": resolve_effective_locale(question, locale)})
    prepared = PreparedRequest("test", ("synthetic-cloudflare",), False, False, "b" * 64, source)
    result = validate_delivery(prepared, request, ProviderResult(
        "cloudflare", MODEL, finish_reason="stop", usage_known=True,
        input_tokens=250, output_tokens=80,
        content=json.dumps({
            "status": "grounded", "claims": [{"text": claim, "quotes": [cite]}], "note": "",
        }, ensure_ascii=False),
    ))
    return source, result.body


DEFINITION = "Population density is defined as the number of people living in a given area."
POLICY = "Project deadline: Submissions close at the end of the lab session."
TOPIC = "This course introduces coastal erosion."


@pytest.mark.parametrize(("question", "claim", "quote"), [
    ("Explain population density in plain language.",
     "In simple terms, population density means the number of people living in a given area.", DEFINITION),
    ("Explain the project deadline policy in plain language.", POLICY, POLICY),
    ("Summarize the project deadline policy.", POLICY, POLICY),
    ("Summarize this syllabus.", "The course gives an introduction to coastal erosion.", TOPIC),
])
def test_local_publication_keeps_a_verified_nonnumeric_transform(question, claim, quote):
    source, answer = deliver(question, claim, quote)
    assert answer.status == "grounded" and answer.withheld is None
    assert answer.text == claim + " [1]"
    citation, = answer.citations
    assert citation.chunk_id == source.spans[0].chunk_id
    assert source.spans[0].excerpt[citation.quote_start:citation.quote_end] == quote


@pytest.mark.parametrize(("question", "ui", "expected"), [
    ("Переведи раздел на английский.", "ru", "en"),
    ("Translate the objectives into Kazakh.", "en", "kk"),
    ("Мәтінді орыс тіліне аудар.", "kk", "ru"),
    ("Could you please translate this into Russian?", "kk", "ru"),
    ("Translate the introduction in Russian.", "en", "ru"),
    ("Translate this introduction to Russian literature.", "kk", "kk"),
    ("Translate the overview into English and then into Russian.", "kk", "kk"),
    ("Translate «into Russian» to English.", "ru", "en"),
    ("Translate the objectives into Kazakh and Russian.", "en", "en"),
    ("What does «translate into Russian» mean?", "kk", "en"),
])
def test_explicit_single_translation_target_precedes_question_and_ui_language(question, ui, expected):
    assert resolve_effective_locale(question, ui) == expected


def test_translation_keeps_verified_dates_and_source_language_for_quote():
    quote = "The project deadline is 2027-05-18."
    claim = "Срок сдачи проекта 18 мая 2027"
    source, answer = deliver("Please translate the project deadline into Russian.", claim, quote)
    assert answer.status == "grounded" and answer.text == claim + " [1]"
    cite, = answer.citations
    assert cite.chunk_id == source.spans[0].chunk_id
    assert source.spans[0].excerpt[cite.quote_start:cite.quote_end] == quote


@pytest.mark.parametrize(("question", "claim", "quote"), [
    ("What is the exact project deadline date?", POLICY, POLICY),
    ("Explain when is the project deadline?", POLICY, POLICY),
    ("Explain the project deadline: which calendar day do we submit?", POLICY, POLICY),
    ("Explain the River Survey project submission deadline policy.",
     "Estuary Mapping project deadline: submissions close when the field trip ends.",
     "Estuary Mapping project deadline: submissions close when the field trip ends."),
    ("Explain the footnote.", "The footnote is defined as the final exam.",
     "The footnote refers to the final exam."),
    ("Explain population density.", "Salinity means the concentration of dissolved salt.",
     "Salinity is defined as the concentration of dissolved salt."),
    ("Explain the term population density in simple words.",
     "In simple terms, salinity means the concentration of dissolved salt.",
     "Salinity is defined as the concentration of dissolved salt."),
    ("Summarize the project deadline and final exam weight.", POLICY, POLICY),
    ("Explain the project deadline policy.",
     "Final exam deadline: Submissions close at the end of the lab session.",
     "Final exam deadline: Submissions close at the end of the lab session."),
    ("Summarize the project deadline policy.",
     "Project deadline: Submissions close at the start of the lab session.", POLICY),
    ("Explain population density in plain language.",
     "In simple terms, population density means the number of students living in a given area.", DEFINITION),
    ("Explain population density.", "The number of people living in a given area means population density.", DEFINITION),
    ("Explain population density.", "Population density does not mean the number of people living in a given area.", DEFINITION),
    ("Please translate the project deadline into Russian.", "Срок сдачи проекта 19 мая 2027",
     "The project deadline is 2027-05-18."),
    ("Please translate the final exam weight into Russian.", "Итоговый экзамен 40%",
     "The final exam pass threshold is 40%."),
])
def test_transform_cannot_mask_a_missing_value_changed_fact_or_unrelated_scope(question, claim, quote):
    _, answer = deliver(question, claim, quote)
    assert answer.status != "grounded"
    assert claim not in answer.text
    assert answer.withheld in (AnswerRejection.SEMANTIC, AnswerRejection.NUMERIC_DATE)


@pytest.mark.parametrize(("question", "wrong", "source_text"), [
    ("Translate the project deadline into Kazakh.", "Срок сдачи проекта 18 мая 2027",
     "The project deadline is 2027-05-18."),
    ("Translate this introduction in Russian.", "The course covers coastal erosion берегов.",
     "The course covers coastal erosion берегов."),
    ("Translate the course objective into Kazakh.",
     "Курс посвящён эрозии берегов. Пәннің мақсаты: эрозия.",
     "Курс посвящён эрозии берегов. Пәннің мақсаты: эрозия."),
])
def test_wrong_or_weak_translation_language_only_delivers_verified_original_as_partial(question, wrong, source_text):
    source, answer = deliver(question, wrong, source_text)
    assert answer.status == "partial" and answer.withheld is AnswerRejection.SEMANTIC
    assert f"«{source_text}» [1]" in answer.text
    cite, = answer.citations
    assert cite.chunk_id == source.spans[0].chunk_id
    assert source.spans[0].excerpt[cite.quote_start:cite.quote_end] == source_text


def test_kazakh_translation_still_keeps_dates_and_original_quote():
    quote = "The project deadline is 2027-05-18."
    claim = "Жоба мерзімі 18 мамыр 2027"
    source, answer = deliver("Translate the project deadline into Kazakh.", claim, quote)
    assert answer.status == "grounded" and answer.text == claim + " [1]"
    cite, = answer.citations
    assert source.spans[0].excerpt[cite.quote_start:cite.quote_end] == quote


def test_fake_translation_citation_remains_fatal():
    source = assemble_context(UUID(int=80), [
        {"chunk_index": 0, "chunk_id": UUID(int=11), "locator": "paragraph:1", "excerpt": POLICY}
    ])
    request = AssistantQuestion(document_id=str(source.document_id),
                                question="Translate the project deadline into Russian.", locale="ru")
    prepared = PreparedRequest("test", ("synthetic-cloudflare",), False, False, "b" * 64, source)
    with pytest.raises(ValidationError) as error:
        validate_delivery(prepared, request, ProviderResult(
            "cloudflare", MODEL, finish_reason="stop", usage_known=True, input_tokens=250, output_tokens=80,
            content=json.dumps({"status": "grounded", "note": "", "claims": [{
                "text": "Срок сдачи проекта 18 мая 2027", "quotes": ["Project deadline: 18 May 2027"]
            }]}),
        ))
    assert error.value.reason is AnswerRejection.QUOTE


def test_explicit_multipart_overview_keeps_the_f8_completeness_gate():
    objective = "Course objective: Understand coastal erosion."
    _, answer = deliver(QUESTION, objective, objective, extra=(
        "Grading breakdown", "Labs | 20%", "Project | 35%", "Final exam | 45 %",
        "Submission cutoff: 18 May 2027.", "Final deliverable: a printed atlas.",
    ))
    assert answer.status == "partial" and answer.withheld is AnswerRejection.SEMANTIC
