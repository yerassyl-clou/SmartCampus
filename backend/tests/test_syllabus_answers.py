"""Invented examples only. No student documents or network services."""
from uuid import uuid4

from backend.app.services.syllabus_answers import plan, state_answer, structured_answer


def rows(*entries):
    document = str(uuid4())
    return [dict(document_id=document, chunk_id=str(uuid4()), page_or_section=location, quote=text)
            for location, text in entries]


def ask(question, sources):
    result = structured_answer(plan(question, "en"), sources, {"ready"})
    for citation in result["citations"]:
        source, = [s for s in sources if s["chunk_id"] == citation["chunk_id"]]
        assert citation["quote"] in source["quote"]
        assert source["document_id"] == citation["document_id"]
    return result


def test_separate_fields_and_table_rows_across_languages():
    sources = rows(
        ("paragraph:1", "Instructor: Avery Example, senior lecturer"),
        ("table:1,row:1", "Instructor | Office hours | E-mail"),
        ("table:1,row:2", "Senior lecturer | Wednesday | avery@example.test"),
        ("table:3,row:1", "Participation | 12 %"),
        ("table:3,row:2", "Fieldwork | 53%"),
        ("table:3,row:3", "Final exam | 35%"),
        ("table:3,row:4", "Total | 100 %"),
        ("table:4,row:1", "A | 95-100% | Excellent"),
    )
    for question in ("Как распределены баллы? Кто препод, как ему написать?",
                     "Кто читает курс и как с ним связаться? Из чего складывается оценка?"):
        result = ask(question, sources)
        assert result["kind"] == "grounded" and result["locale"] == "ru"
        assert all(term in result["text"] for term in
                   ["12%", "53%", "35%", "Avery Example", "avery@example.test"])
        assert len(result["citations"]) == 5
        assert {c["page_or_section"] for c in result["citations"]} == {
            "paragraph:1", "table:1,row:2", "table:3,row:1", "table:3,row:2", "table:3,row:3"}
        assert "95" not in result["text"]


def test_reconstruct_legacy_cell_citations_without_crossing_document_boundaries():
    old = rows(
        ("table:4,row:1,cell:1", "Participation"), ("table:4,row:1,cell:2", "28%"),
        ("table:4,row:2,cell:1", "Project"), ("table:4,row:2,cell:2", "72 %"),
        ("table:4,row:3,cell:1", "Total"), ("table:4,row:3,cell:2", "100%"),
    )
    result = ask("Сколько баллов дают за работы?", old)
    assert "28% [1][2]" in result["text"] and "72% [3][4]" in result["text"]
    assert [c["quote"] for c in result["citations"]] == ["Participation", "28%", "Project", "72 %"]
    old[1]["document_id"] = str(uuid4())
    assert ask("Как формируется оценка?", old)["kind"] == "insufficient"


def test_formula_requires_independent_policy_evidence_and_keeps_both_locations():
    sources = rows(
        ("page:3,row:1", "Practice | 54%"),
        ("page:3,row:2", "Final examination | 46%"),
        ("page:3,row:3", "Total | 100%"),
        ("page:8", "Intermediate attestations (on 6th and 12th weeks) cover class work.\n"
                   "Maximum for each attestation is 27 points. Final exam is worth 46 points."),
    )
    question = "Как рассчитывается финальная оценка?"
    result = ask(question, sources)
    assert "27 + 27 + 46 = 100" in result["text"]
    assert [c["page_or_section"] for c in result["citations"]] == ["page:8", "page:3,row:1", "page:3,row:2"]
    sources[-1]["quote"] = "The maximum for both attestations is 54 points. Final exam is worth 46 points."
    assert "27" not in ask(question, sources)["text"]


def test_partial_and_missing_answers_and_distinct_upload_states():
    sources = rows(("paragraph:8", "Instructor: Casey Example"))
    partial = ask("Кто ведёт курс и какой у него телефон?", sources)
    assert partial["kind"] == "grounded" and "Casey Example" in partial["text"]
    assert "не удалось найти номер телефона" in partial["text"]
    assert len(partial["citations"]) == 1
    unknown = ask("По какому телефону можно позвонить?", sources)
    assert unknown["kind"] == "insufficient" and unknown["citations"] == []
    assert "телефона" in unknown["text"]
    assert state_answer({"ready"}, "ru") is None
    assert "ещё обрабатывается" in state_answer({"processing"}, "ru")["text"]
    assert "Не удалось прочитать" in state_answer({"failed"}, "ru")["text"]
    assert state_answer({"failed", "ready"}, "ru") is None


def test_named_questions_use_policy_spans_not_unrelated_numbers():
    sources = rows(("page:4", "Attendance 15%. Final exam duration is 85 min. Maximum number of points is 47.\n"
                              "If student missed more than 23% of lessons student receives «F (Fail)» grade.\n"
                              "Plagiarized papers shall be graded with zero points! Late submissions are not allowed."))
    for question, expected in [
        ("Сколько длится экзамен?", "85 мин"),
        ("Чем грозят пропуски?", "23%"),
        ("Что будет за плагиат?", "0 баллов"),
        ("Разрешено ли сдать работу с опозданием?", "не принимаются"),
    ]:
        result = ask(question, sources)
        assert expected in result["text"]
        assert len(result["citations"]) == 1 and "Attendance" not in result["citations"][0]["quote"]
