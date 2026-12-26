from hashlib import sha256
import json
from uuid import UUID

import pytest

from app.services.assistant.context import assemble_context
from app.services.assistant.validate import ValidationError, response_schema, validate_answer


def context(*chunks):
    rows = [{
        "chunk_id": UUID(int=i + 1),
        "chunk_index": i,
        "locator": locator,
        "excerpt": excerpt,
    } for i, (locator, excerpt) in enumerate(chunks)]
    return assemble_context(UUID(int=42), rows)


BASE = context(
    ("page:2", "The course introduces team risk management and project planning."),
    ("page:10", "Labs | 20%\nProject | 40%\nFinal exam | 40%\nTotal | 100%"),
    ("page:12", "Final due May 18, 2027."),
    ("page:13", "Make-up exam | 30 points\nMidterm | 30%\nQuiz | 15%"),
)


def model(*claims, status="grounded", note=""):
    return json.dumps({
        "status": status,
        "claims": [{"text": text, "quotes": list(quotes)} for text, quotes in claims],
        "note": note,
    }, ensure_ascii=False)


@pytest.mark.parametrize("locale, text, proof", [
    ("ru", "Итоговый экзамен составляет 40%", "Final exam | 40%"),
    ("kk", "Қорытынды емтихан 40 пайыз", "Final exam | 40%"),
    ("en", "Final due 18 May 2027", "Final due May 18, 2027."),
])
def test_claims_grounded_in_exact_ru_and_kk_cross_language_grading_and_dates(locale, text, proof):
    value = validate_answer(model((text, (proof,))), BASE, locale=locale)
    assert value.kind == "grounded"
    assert value.text == text + " [1]"
    for proof in value.citations:
        span = next(x for x in BASE.spans if x.chunk_id == proof.chunk_id)
        exact = span.excerpt[proof.quote_start:proof.quote_end]
        assert proof.digest == sha256((proof.locator + "\0" + exact).encode()).hexdigest()


def test_multi_claim_dedup_merges_same_chunk_in_minimal_contiguous_slice():
    answer = validate_answer(model(
        ("Labs are 20%", ("Labs | 20%",)),
        ("Final exam: 40%", ("Final exam | 40%",)),
    ), BASE, locale="en")
    assert len(answer.citations) == 1
    citation = answer.citations[0]
    chunk = BASE.spans[1]
    assert chunk.excerpt[citation.quote_start:citation.quote_end] == (
        "Labs | 20%\nProject | 40%\nFinal exam | 40%"
    )
    assert answer.text == "Labs are 20% [1]\nFinal exam: 40% [1]"


def test_quote_crossing_records_emits_both_verified_sources():
    source = context(("table:1,row:2,cell:1", "Final exam"), ("table:1,row:2,cell:2", "40%"))
    answer = validate_answer(model(("Final exam is 40%", ("Final exam\n40%",))), source, locale="en")
    assert answer.text == "Final exam is 40% [1][2]"
    assert [(p.chunk_id.int, p.quote_start, p.quote_end) for p in answer.citations] == [
        (1, 0, 10), (2, 0, 3)
    ]


def test_independent_transposed_columns_support_facts_only_with_both_exact_sources():
    source = context(
        ("table:1,row:1", "Criteria | Labs | Project | Final exam | Total"),
        ("table:1,row:2", "Total | 20% | 30% | 50% | 100%"),
    )
    h, v = (part.excerpt for part in source.spans)
    answer = validate_answer(model(("Final exam is 50%", (h, v))), source, locale="en")
    assert len(answer.citations) == 2
    with pytest.raises(ValidationError, match="^assistant_unverified_answer$"):
        validate_answer(model(("Final exam is 30%", (h, v))), source, locale="en")


def test_full_breakdown_requires_all_deterministically_known_components():
    labs = ("Labs 20%", ("Labs | 20%",))
    project = ("Project 40%", ("Project | 40%",))
    final = ("Final exam 40%", ("Final exam | 40%",))
    with pytest.raises(ValidationError):
        validate_answer(model(labs, final), BASE, locale="en", question="What is the grading breakdown?")
    ready = validate_answer(
        model(labs, project, final), BASE, locale="en", question="What is the grading breakdown?"
    )
    assert ready.text.count("%") == 3


@pytest.mark.parametrize("text,quote", [
    ("Labs are 40%", "Labs | 20%\nProject | 40%"),
    ("Final exam is 30%", "Make-up exam | 30 points"),
    ("Make-up exam is 30%", "Make-up exam | 30 points"),
    ("Labs are 20 points", "Labs | 20%"),
    ("The final exam is optional at 40%", "Final exam | 40%"),
    ("The final exam covers physics and is 40%", "Final exam | 40%"),
    ("Final due 18 June 2027", "Final due May 18, 2027."),
    ("Final after May 18, 2027", "Final due May 18, 2027."),
    ("Final due 18 May 2028", "Final due May 18, 2027."),
    ("Final exam is 40%", "Final exam 40%"),
    ("The course teaches typography", "The course introduces team risk management and project planning."),
])
def test_mismatched_roles_units_dates_claims_or_quote_are_not_grounded(text, quote):
    with pytest.raises(ValidationError, match="^assistant_unverified_answer$"):
        validate_answer(model((text, (quote,))), BASE, locale="en")


def test_qualifier_cannot_be_removed_by_quoting_a_shorter_substring():
    source = context(("page:1", "Final exam is 40% only if the coordinator approves."))
    with pytest.raises(ValidationError):
        validate_answer(model(("Final exam is 40%", ("Final exam is 40%",))), source, locale="en")


def test_duplicate_substrings_require_disambiguating_context():
    source = context(("page:1", "Draft: Final exam | 40%"), ("page:2", "Official: Final exam | 40%"))
    with pytest.raises(ValidationError):
        validate_answer(model(("Final exam is 40%", ("Final exam | 40%",))), source, locale="en")
    answer = validate_answer(model(("Final exam is 40%", ("Official: Final exam | 40%",))), source, locale="en")
    assert answer.citations[0].chunk_id.int == 2


def test_conflict_needs_both_actual_conflicting_values_not_different_components():
    source = context(("page:1", "Final exam | 40%"), ("page:2", "Final exam | 45%"))
    answer = validate_answer(model(
        ("Final exam is 40%", ("Final exam | 40%",)),
        ("Final exam is 45%", ("Final exam | 45%",)),
        status="conflict",
    ), source, locale="en")
    assert "conflicting information" in answer.text
    assert len(answer.citations) == 2
    with pytest.raises(ValidationError):
        validate_answer(model(
            ("Labs are 20%", ("Labs | 20%",)),
            ("Project is 40%", ("Project | 40%",)),
            status="conflict",
        ), BASE, locale="en")


@pytest.mark.parametrize("status", ["missing", "clarify", "social"])
def test_unverified_notes_replaced_with_local_templates(status):
    answer = validate_answer(model(status=status, note="Invented extra statement 42."), BASE, locale="ru")
    assert answer.status == status
    assert answer.kind == "insufficient"
    assert not answer.citations and "42" not in answer.text
    with pytest.raises(ValidationError):
        validate_answer(model(
            ("Labs are 20%", ("Labs | 20%",)), status=status
        ), BASE, locale="ru")


@pytest.mark.parametrize("raw", [
    '{"status":"missing","status":"grounded","claims":[],"note":""}',
    '{"status":"missing","claims":[],"note":"","extra":true}',
    '{"status":"missing","claims":[],"note":NaN}',
    '{"status":"grounded","claims":[{"text":"A","text":"B","quotes":["quote"]}],"note":""}',
    '[]',
    '',
    '{"status":"fake","claims":[],"note":""}',
    '{"status":"grounded","claims":[],"note":""}',
    '{"status":"missing","claims":[],"note":42}',
    model(("Labs are 20% [1]", ("Labs | 20%",))),
    model(("Labs are 20%", ("Labs | 20%", "Labs | 20%"))),
    model(("Labs are 20%", ("Labs | 20%", "Final exam | 40%"))),
    model(("Labs are 20%", ("Labs | 20%",) * 4)),
    model(*[("Labs are 20%", ("Labs | 20%",))] * 13),
])
def test_strict_schema_and_no_model_selected_markers_or_unrelated_citations(raw):
    with pytest.raises(ValidationError, match="^assistant_unverified_answer$"):
        validate_answer(raw, BASE, locale="en")


def test_schema_is_closed_at_root_and_claim_and_limits_are_explicit():
    schema = response_schema()
    assert schema["additionalProperties"] is False
    assert schema["properties"]["claims"]["maxItems"] == 12
    assert schema["$defs"]["_Claim"]["additionalProperties"] is False
    assert schema["$defs"]["_Claim"]["properties"]["quotes"]["maxItems"] == 3


def test_ordered_denominator_is_not_a_grade_and_cannot_be_swapped():
    source = context(("page:1", "Final exam: 30 points out of 40 points"))
    quote = source.full_text
    good = validate_answer(model(("Final exam 30 points out of 40 points", (quote,))), source, locale="en")
    assert good.kind == "grounded"
    for bad in ("Final exam 40 points", "Final exam 40 points out of 30 points"):
        with pytest.raises(ValidationError):
            validate_answer(model((bad, (quote,))), source, locale="en")


def test_additional_different_units_are_not_treated_as_a_competing_assessment():
    source = context(("page:1", "Final exam | 40% | 60 minutes"))
    answer = validate_answer(model(("Final exam 40%", (source.full_text,))), source, locale="en")
    assert answer.kind == "grounded"


def test_unquoted_contradictory_assessment_elsewhere_prevents_grounded_single_value():
    source = context(("page:1", "Final exam | 40%"), ("page:12", "Final exam | 60%"))
    q = "What is the final exam weight?"
    a = ("Final exam is 40%", ("Final exam | 40%",))
    b = ("Final exam is 60%", ("Final exam | 60%",))
    with pytest.raises(ValidationError):
        validate_answer(model(a), source, locale="en", question=q)
    with pytest.raises(ValidationError):
        validate_answer(model(a, status="partial"), source, locale="en", question=q)
    assert validate_answer(model(a, b, status="conflict"), source, locale="en", question=q).status == "conflict"


def test_answer_must_address_requested_assessment_and_dimension():
    q = "What is the final exam weight?"
    with pytest.raises(ValidationError):
        validate_answer(model(("Labs are 20%", ("Labs | 20%",))), BASE, locale="en", question=q)
    with pytest.raises(ValidationError):
        validate_answer(
            model(("Final exam is 40%", ("Final exam | 40%",))),
            BASE, locale="en", question="When is the final exam due?"
        )
    good = validate_answer(
        model(("Final exam is 40%", ("Final exam | 40%",))), BASE, locale="en", question=q
    )
    assert good.kind == "grounded"


def test_llm_prose_language_is_checked_but_original_quote_is_marked():
    with pytest.raises(ValidationError):
        validate_answer(model(("Final exam is 40%", ("Final exam | 40%",))), BASE, locale="ru")
    with pytest.raises(ValidationError):
        validate_answer(model(("Final exam | 40%", ("Final exam | 40%",))), BASE, locale="ru")
    quote = BASE.spans[0].excerpt
    val = validate_answer(model((quote, (quote,))), BASE, locale="ru")
    assert val.text == f"Из силлабуса: «{quote}» [1]"


def test_generic_credits_are_not_ects_credits_even_with_same_number():
    source = context(("page:1", "Course workload equals 3 credits."))
    with pytest.raises(ValidationError):
        validate_answer(model(("Credits: 3 ECTS", ("Course workload equals 3 credits.",))),
                        source, locale="en", question="How many ECTS?")
    with pytest.raises(ValidationError):
        validate_answer(model(("Course workload equals 3 credits.", ("Course workload equals 3 credits.",))),
                        source, locale="en", question="How many ECTS?")
    marked = context(("page:1", "Course workload equals 3 ECTS credits."))
    assert validate_answer(model(("Credits: 3 ECTS", ("Course workload equals 3 ECTS credits.",))),
                           marked, locale="en", question="How many ECTS?").kind == "grounded"


def test_reversed_prose_relationship_is_not_rendered_from_lexical_overlap():
    source = context(("page:1", "Attendance is required for lab access."))
    with pytest.raises(ValidationError):
        validate_answer(
            model(("Lab access is required for attendance.", ("Attendance is required for lab access.",))),
            source, locale="en", question="What do I need for lab access?"
        )
    value = validate_answer(
        model(("Attendance is required for lab access.", ("Attendance is required for lab access.",))),
        source, locale="en", question="What do I need for lab access?"
    )
    assert value.text == "Attendance is required for lab access. [1]"


def test_cross_language_overview_is_explicitly_extractive_not_model_paraphrase():
    quote = "The course introduces team risk management and project planning."
    value = validate_answer(
        model(("Курс посвящён управлению рисками и планированию проектов.", (quote,))),
        BASE, locale="ru", question="О чём курс IT Project Management?"
    )
    assert value.status == "grounded"
    assert value.text == f"Подтверждённые выдержки из силлабуса: «{quote}» [1]"
    assert "посвящён" not in value.text
    with pytest.raises(ValidationError):
        validate_answer(model(("Курс посвящён туризму.", ("Labs | 20%",))),
                        BASE, locale="ru", question="О чём курс?")


@pytest.mark.parametrize("locale,question,good,bad", [
    ("en", "What is due in the last week?", "Last week project deadline: 18 May 2027.",
     "Week 14 project deadline: 18 May 2027."),
    ("ru", "Какая тема на 3-й неделе?", "3-я неделя: управление рисками.",
     "2-я неделя: управление рисками."),
    ("kk", "Үшінші апта тақырыбы қандай?", "3 апта: жобалық тәуекелдер.",
     "4 апта: жобалық тәуекелдер."),
])
def test_week_needs_explicit_same_number_or_last_in_the_same_cited_clause(locale, question, good, bad):
    source = context(("page:1", good), ("page:2", bad))
    assert validate_answer(model((good, (good,))), source, locale=locale, question=question).kind == "grounded"
    with pytest.raises(ValidationError):
        validate_answer(model((bad, (bad,))), source, locale=locale, question=question)


def test_week_anchor_may_not_be_borrowed_from_the_previous_page():
    source = context(("page:1", "Week 3"), ("page:2", "Topic: risk management."))
    with pytest.raises(ValidationError):
        validate_answer(
            model(("Topic: risk management.", ("Week 3\nTopic: risk management.",))),
            source, locale="en", question="What is the topic in Week 3?"
        )


def test_same_numbered_table_row_can_link_topic_with_original_language_marked():
    source = context(("table:2,row:6,cell:1", "Week 3"), ("table:2,row:6,cell:2", "Risk management"))
    answer = validate_answer(
        model(("Risk management", ("Week 3\nRisk management",))),
        source, locale="ru", question="Какая тема на третьей неделе?"
    )
    assert answer.kind == "grounded"
    assert answer.text == "Из силлабуса: «Risk management» [1][2]"


def test_last_week_relative_requirement_does_not_invent_a_calendar_date():
    quote = "The final project is due in the last week."
    source = context(("page:1", quote))
    assert validate_answer(model((quote, (quote,))), source, locale="en",
                           question="What is due in the last week?").kind == "grounded"
    with pytest.raises(ValidationError):
        validate_answer(model((quote, (quote,))), source, locale="en",
                        question="On what date is the final project due in the last week?")


def test_omitted_adjacent_qualifier_requires_quote_from_same_source():
    source = context(("page:1", "Final exam counts 40%.\nUnless the alternate assessment has been assigned."))
    with pytest.raises(ValidationError):
        validate_answer(model(("Final exam counts 40%.", ("Final exam counts 40%.",))),
                        source, locale="en")
    separate = context(("page:1", "Final exam counts 40%."),
                       ("page:2", "Unless the alternate assessment has been assigned."))
    assert validate_answer(model(("Final exam counts 40%.", ("Final exam counts 40%.",))),
                           separate, locale="en").kind == "grounded"


def test_extractive_overview_and_grade_are_allowed_in_one_explicit_question():
    overview = "The course introduces team risk management and project planning."
    certified = validate_answer(model((overview, (overview,)),
                            ("Final exam: 40%", ("Final exam | 40%",))), BASE,
                            locale="en", question="What is covered and what is the weight of the final exam?")
    assert certified.kind == "grounded"
    assert overview in certified.text and "Final exam: 40%" in certified.text


_RU_ATTENDANCE="Какие правила посещения и есть ли за это баллы?"
_RU_MIDTERM_WEEK="На какой неделе будет мидтерм?"


def test_real_ru_attendance_separate_rule_and_weight_no_number_conversion():
    from app.services.assistant.validate import validate_for_delivery
    source=context(("table:3,row:1","Attendance | 7 %"),("table:4,row:3","Attendance is mandatory."),
                   ("page:63","Intermediate attestations (on 7th and 15th week)"))
    answer=validate_for_delivery(model(("Посещение — 7%",("Attendance | 7 %",)),
        ("Attendance is mandatory.",("Attendance is mandatory.",))),source,locale="ru",question=_RU_ATTENDANCE)
    assert answer.status=="grounded" and len(answer.citations)==2
    assert "Посещение — 7%" in answer.text and "Attendance is mandatory." in answer.text
    partial=validate_for_delivery(model(("Посещение — 7%",("Attendance | 7 %",))),source,locale="ru",question=_RU_ATTENDANCE)
    assert partial.status=="partial" and len(partial.citations)==1
    rule=validate_for_delivery(model(("Attendance is mandatory.",("Attendance is mandatory.",))),source,locale="ru",question=_RU_ATTENDANCE)
    assert rule.status=="partial" and len(rule.citations)==1
    bad=validate_for_delivery(model(("Посещение — 7 баллов",("Attendance | 7 %",))),source,locale="ru",question=_RU_ATTENDANCE)
    assert bad.status=="partial" and bad.citations and "Attendance | 7 %" in bad.text
    assert "Посещение — 7 баллов" not in bad.text


def test_real_ru_attendance_threshold_and_joint_points_not_attendance_grade():
    from app.services.assistant.validate import validate_for_delivery
    source=context(("table:3,row:1","Attendance | 7 %"),
                   ("table:4,row:3","1. | Attendance must be more than 70%"),
                   ("page:63","Maximum number of points within attendance, activity, homework, quiz and laboratories for each attestation is 30 points."),
                   ("paragraph:1","Attendance does not carry points."))
    for text,quote in (("Посещение — 70%","1. | Attendance must be more than 70%"),
                       ("Посещение — 30 баллов",source.spans[2].excerpt),
                       ("Посещение — 7 баллов","Attendance | 7 %")):
        out=validate_for_delivery(model((text,(quote,))),source,locale="ru",question=_RU_ATTENDANCE)
        assert text not in out.text
        if text=="Посещение — 7 баллов":
            assert out.status=="partial" and len(out.citations)==1 and "Attendance | 7 %" in out.text
        else:
            assert out.status=="missing" and not out.citations
    negative=validate_for_delivery(model(("Attendance does not carry points.",(source.spans[3].excerpt,))),source,locale="ru",question=_RU_ATTENDANCE)
    assert negative.status=="partial" and negative.citations
    # Bad quote remains a hard error even alongside a good independent fact.
    with pytest.raises(ValidationError):validate_for_delivery(model(("Посещение — 7%",("Attendance | 7 %",)),
        ("Unsafe fabricated",("No such source",))),source,locale="ru",question=_RU_ATTENDANCE)


def test_real_ru_midterm_week_does_not_map_two_attestations_or_grade_percentage():
    from app.services.assistant.validate import validate_for_delivery
    source=context(("page:63","Intermediate attestations (on 7th and 15th week)"),
                   ("table:4,row:3","Midterm exam | 20%"))
    for text,quote in (("Мидтерм будет на 7-й неделе.",source.spans[0].excerpt),
                       ("Мидтерм — 20%",source.spans[1].excerpt)):
        answer=validate_for_delivery(model((text,(quote,))),source,locale="ru",question=_RU_MIDTERM_WEEK)
        assert answer.status=="missing" and not answer.citations
