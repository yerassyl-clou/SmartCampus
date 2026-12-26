"""Exercise coverage separately from quote provenance and from Auto admission."""
import pytest

from backend.app.services.assistant import auto_broad_cf, validate as v
from backend.app.services.assistant.task_evidence import check_delivery
from backend.app.routes.v2.assistant import AssistantFailure
from backend.tests.test_assistant_cf_compact_claim_overflow import claim, reply
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_auto_compact_followup import _load
from backend.tests.test_auto_compose import ROWS, _source, _send, _empty_wire
from backend.tests.test_auto_natural import ARBITRARY, _cf_consent
from backend.tests.test_compact_syllabus import LINES, ask
from backend.tests.test_p0_prototype_followups import _configure
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


def deliver(question, rows, *lines, status="partial"):
    source = _source(rows)
    body = v.validate_for_delivery(reply(list(map(claim, lines)), status=status), source,
                                   locale="en", question=question, allow_compact_quote_overflow=True)
    assert body.citations, body.status  # deliberately passes provenance
    return check_delivery(body, source, question, "en")


@pytest.mark.parametrize("question", [
    ARBITRARY, "Compare the project and final exam.",
    "Чем отличается итоговый экзамен от проекта?",
    "Жоба мен қорытынды емтиханның айырмашылығы қандай?",
])
def test_two_sides_same_property(question):
    for lines in ([ROWS[7]], [ROWS[4]], [*ROWS[4:6], ROWS[7]]):
        checked = deliver(question, ROWS, *lines)
        assert checked.status == "missing" and not checked.citations and "18 May" not in checked.text
    assert len(deliver(question, ROWS, *ROWS[4:6]).citations) == 2


def test_shared_property_and_document_specific_subjects():
    rows = (*ROWS, "Project deadline: 7 June 2027.")
    assert not deliver(ARBITRARY, rows, rows[-1], rows[5]).citations
    assert not deliver("By what date must I submit Field notes?", LINES, LINES[5]).citations
    assert not deliver("What skills will I learn?", LINES, LINES[2]).citations
    assert deliver("What skills will I learn?", LINES, LINES[1]).citations
    source = _source(["Week 5: wind."])
    recovered = v.validate_for_delivery(reply([claim(source.full_text)], status="partial"), source,
                                        question="What topics are listed for week 5?", locale="en")
    assert recovered.citations
    assert not check_delivery(recovered, source, "What topics are listed for week 6?", "en").citations


def test_cannot_silently_drop_an_obligation():
    question = "What skills should I gain and what is the final exam date?"
    body = deliver(question, LINES, LINES[5], status="grounded")
    assert body.status == "partial" and body.text.endswith(v._NOTES["en"]["partial"])


@pytest.mark.parametrize("query", [
    "What day is the final exam in Physics?", "How much is the exam worth in another course?",
    "What is the exam weight in physics?", "What is the final exam date for calculus?",
    "How many points is the exam worth?", "What percentage of the exam is multiple choice?",
    "When is the final exam for group B?",
    "What is not covered in this course?", "Что не входит в темы курса?",
    "What day do I submit field notes and who will grade them?",
    "What date do I submit field notes and when is the lab?",
])
def test_no_foreign_negated_or_unproved_compact_completion(query):
    assert not ask(query).result


def test_new_subject_comes_from_source():
    for label in ("Pollen inventory", "Coast map"):
        lines = [line.replace("Field notes", label) for line in LINES]
        answer = ask(f"On what date should we submit {label}?", lines)
        assert answer.outcome == "partial"
        assert [c["quote"] for c in answer.result["citations"]] == [lines[4]]


def test_uncertain_plan_preserves_original_and_one_child(stage, monkeypatch):
    _configure(monkeypatch)
    _load(stage, ["Marine Ecology", *LINES[1:]])
    query = "What skills should I gain and what is the final exam date?"
    calls = []

    def sender(request, *, actor, key, thread_id, payload):
        calls.append((payload.question, payload.locale, str(payload.document_id)))
        raise AssistantFailure("assistant_provider_limit")

    monkeypatch.setattr(auto_broad_cf, "ask_auto_cf_only", sender)
    assert _send(stage, "ru", query)["route"] == "local"
    _cf_consent(stage)
    assert _send(stage, "ru", query, local_only=True)["route"] == "local"
    assert not calls
    _send(stage, "ru", query)
    assert calls == [(query, "en", str(stage[7]))]
    _empty_wire(stage)


def test_unseen_comparison_uses_source_labels_without_known_roles():
    rows = ("Course: Wildlife", "Habitat map | 15%", "Species census | 85%", "Fieldwork | 9 May 2028")
    query = "Compare Habitat map and Species census."
    assert not deliver(query, rows, rows[-1]).citations
    assert not deliver(query, rows, rows[1]).citations
    assert len(deliver(query, rows, *rows[1:3]).citations) == 2


def test_full_packet_literals_bound_to_independent_assessment():
    from uuid import uuid4
    from backend.app.data.assistant_auto_pin import AutoSourcePin, bind_auto_source
    from backend.app.data.assistant_pg import PreparedRequest
    from backend.app.data.assistant_publish_pg import validate_delivery
    from backend.app.routes.v2.assistant import AssistantQuestion
    from backend.app.services.assistant.contracts import ProviderResult
    from backend.app.services.assistant.providers.cloudflare import MODEL

    query = "How much is our final exam worth and when do we sit it?"
    source = _source(LINES)
    approved = ask(query).compact_rows
    assert approved == (LINES[9], LINES[5])
    payload = AssistantQuestion(document_id=str(source.document_id), question=query, locale="en")
    prep = PreparedRequest("test", ("fixture",), False, False, "a"*64, source)
    pin = AutoSourcePin(uuid4(), uuid4(), uuid4(), uuid4(), source.document_id, source.fingerprint,
                        prep.request_fingerprint, broad_cf_only=True, compact_rows=approved)

    def answer(*lines):
        response = ProviderResult("cloudflare", MODEL, finish_reason="stop", usage_known=True,
            input_tokens=100, output_tokens=42, content=reply(list(map(claim, lines)), status="partial"))
        return validate_delivery(prep, payload, response).body

    with bind_auto_source(pin):
        assert len(answer(*approved).citations) == 2
        assert not answer(LINES[4]).citations
        assert not answer(LINES[8]).citations


def test_unclassified_topic_uses_source_terms():
    query = "Which tools are needed for contour mapping?"
    rows = ("Tools for contour mapping include a compass.", "The submission cutoff is 7 May 2028.")
    assert deliver(query, rows, rows[0]).citations
    assert not deliver(query, rows, rows[1]).citations


@pytest.mark.parametrize("pinned", [False, True])
def test_final_gate_after_recovery_with_or_without_auto_pin(monkeypatch, pinned):
    from contextlib import nullcontext
    from uuid import uuid4
    from backend.app.data import assistant_publish_pg as publish
    from backend.app.data.assistant_auto_pin import AutoSourcePin, bind_auto_source
    from backend.app.data.assistant_pg import PreparedRequest
    from backend.app.routes.v2.assistant import AssistantQuestion
    from backend.app.services.assistant.contracts import ProviderResult
    from backend.app.services.assistant.providers.cloudflare import MODEL

    source = _source(ROWS)
    payload = AssistantQuestion(document_id=str(source.document_id), question=ARBITRARY, locale="en")
    prep = PreparedRequest("test", ("fixture",), False, False, "a"*64, source)
    pin = AutoSourcePin(uuid4(), uuid4(), uuid4(), uuid4(), source.document_id, source.fingerprint,
                        prep.request_fingerprint, broad_cf_only=True)
    raw = reply([claim(ROWS[7])], status="partial")
    response = ProviderResult("cloudflare", MODEL, finish_reason="stop", usage_known=True,
                              input_tokens=100, output_tokens=42, content=raw)
    with bind_auto_source(pin) if pinned else nullcontext():
        checked = publish.validate_delivery(prep, payload, response)
        assert checked.body.status == "missing" and not checked.body.citations
        assert checked.output_tokens == 42
        # Even an independently located, well-formed excerpt must pass the
        # original task check after the normal parsing path.
        excerpt = v.validate_for_delivery(raw, source, locale="en", question="What is the submission cutoff?")
        assert excerpt.citations
        monkeypatch.setattr(publish, "validate_for_delivery", lambda *a, **kw: excerpt)
        assert not publish.validate_delivery(prep, payload, response).body.citations


def test_index_never_authorizes_substitution_duplicates_or_false_completeness():
    query = "How much is our final exam worth and when do we sit it?"
    source = _source(LINES)
    approved = ask(query).compact_rows
    assert len(approved) == 2

    def validate(*claims):
        raw = reply(list(claims), status="grounded")
        body = v.validate_for_delivery(raw, source, locale="en", question=query, compact_rows=approved)
        return check_delivery(body, source, query, "en")

    with pytest.raises(v.ValidationError):
        validate(claim(approved[0]), claim(approved[0]))
    assert validate(claim(approved[1])).status != "grounded"
    for wrong in (claim(LINES[4]), claim(LINES[8]), dict(text=approved[1], quotes=[LINES[4]])):
        body = validate(claim(approved[0]), wrong)
        assert body.status != "grounded" and "April" not in body.text and "25%" not in body.text


@pytest.mark.parametrize("padding", [(), ("Description: " + "Weather. "*100,)*10])
@pytest.mark.parametrize("query", ["Compare the project and final exam.", "What is the grading breakdown?"])
def test_merged_citation_cannot_mask_absent_or_swapped_values(query, padding):
    from dataclasses import replace
    rows = ("Arctic studies", "Grading breakdown", "Project | 35%", "Final exam | 65%")
    source = _source((*padding, *rows), one_chunk=True) if not padding else _source((*padding, "\n".join(rows)))
    assert (source.utf8_bytes > 8192) is bool(padding)
    body = v.validate_for_delivery(reply([claim(row) for row in rows[2:]], status="grounded"),
                                   source, locale="en", question=query)
    assert len(body.citations) == 1
    assert check_delivery(body, source, query, "en").citations
    for bad in ("Project | 35% [1]", "Project and final exam: 35% [1]",
                "Project | 65% [1]\nFinal exam | 35% [1]", "Project | 35% [1]\nFinal exam [1]"):
        checked = check_delivery(replace(body, text=bad), source, query, "en")
        assert checked.status == "missing" and not checked.citations
