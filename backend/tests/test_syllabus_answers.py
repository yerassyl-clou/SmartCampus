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


def test_exam_type_negation_and_conditional_penalties():
    sources = rows(("page:5", "Midterm exam lasts 45 minutes. Final exam lasts 120 minutes. "
                              "Students who miss more than 20% of classes will not receive F. "
                              "Plagiarism might receive zero points."))
    result = ask("Сколько длится финальный экзамен и что будет за пропуски?", sources)
    assert "120 мин" in result["text"] and "45" not in result["text"]
    assert "не удалось найти правило о пропусках" in result["text"]
    assert "45 мин" in ask("Сколько длится промежуточный экзамен?", sources)["text"]
    assert ask("Наказание за плагиат?", sources)["kind"] == "insufficient"
    assert "120" not in ask("Сколько длится финальный экзамен?",
                            rows(("page:2", "Midterm exam lasts 120 minutes.")))["text"]


def test_never_combine_teachers_and_addresses_across_sources():
    sparse = rows(("page:1", "Instructor: Alex Green"), ("page:2", "Help desk: tech@example.test"))
    complete = rows(("page:1", "Instructor: Jane Grey"), ("page:2", "Email: jane@example.test"))
    question = "Кто ведёт курс и как с ним связаться?"
    result = ask(question, sparse + complete)
    assert "Jane Grey" in result["text"] and "jane@example.test" in result["text"]
    assert "Alex" not in result["text"] and "tech@" not in result["text"]
    assert {item["document_id"] for item in result["citations"]} == {complete[0]["document_id"]}
    assert "не удалось найти контакт" in ask(question, sparse)["text"]


def test_exam_and_policy_are_independent_even_in_a_single_sentence():
    sources = rows(("page:5,row:8", "Final exam 50%"), ("page:7", "Plagiarism gets F."))
    question = "Сколько баллов за экзамен и что за плагиат?"
    result = ask(question, sources)
    assert "50% [1]" in result["text"] and "ставят F. [2]" in result["text"]
    assert "не удалось найти вес экзамена" in ask(question, sources[1:])["text"]
    assert "не удалось найти последствия плагиата" in ask(question, sources[:1])["text"]


def test_repeated_excerpt_identifies_the_selected_occurrence():
    from backend.app.services.syllabus_evidence import passages
    sources = rows(("page:1", "Reading quiz: 20 points. Practice quiz: 20 points."))
    part, = passages(sources)
    start = part.text.rindex("20 points")
    excerpt = part.excerpt(start, start + len("20 points"))
    assert "Practice" in excerpt.text and part.text.count(excerpt.text) == 1


def test_each_subquestion_keeps_its_own_exam():
    sources = rows(("page:4", "Midterm exam lasts 45 minutes. Final exam lasts 120 minutes."),
                   ("page:5,row:1", "Midterm exam | 20%"),
                   ("page:5,row:2", "Final exam | 45%"))
    result = ask("Сколько длится финальный экзамен и сколько баллов за промежуточный экзамен?", sources)
    assert "120 мин" in result["text"] and "20%" in result["text"] and "45" not in result["text"]
    assert [r["page_or_section"] for r in result["citations"]] == ["page:4", "page:5,row:1"]
    result = ask("Сколько баллов за финальный экзамен? Сколько длится промежуточный экзамен?", sources)
    assert "45 мин" in result["text"] and "45%" in result["text"] and "120" not in result["text"]


def test_assistant_contact_does_not_fill_in_for_the_lecturer():
    sources = rows(("paragraph:1", "Instructor: Alex Green"),
                   ("paragraph:2", "Teaching assistant: Jane Grey"),
                   ("paragraph:3", "Email: jane@example.test"))
    result = ask("Кто ведёт курс и как с ним связаться?", sources)
    assert "Alex Green" in result["text"] and "jane@" not in result["text"]
    assert "не удалось найти контакт" in result["text"]
    assert len(result["citations"]) == 1


def test_exception_prevents_unqualified_prohibition():
    for phrase in ("unless an extension has been approved", "except for medical leave",
                   "if they are more than a week late", "without prior approval"):
        result = ask("Можно сдать работу после дедлайна?",
                     rows(("page:7", f"Late submissions are not accepted {phrase}.")))
        assert result["kind"] == "insufficient"
        assert result["citations"] == []


def test_coordinated_exam_questions_retain_both_kinds_and_report_a_missing_one():
    sources = rows(("page:2", "Final exam duration: 105 minutes."),
                   ("page:3", "Midterm exam lasts 55 minutes."),
                   ("page:4,row:1", "Midterm exam | 18%"),
                   ("page:4,row:2", "Final exam | 59%"))
    duration = ask("Сколько длится итоговый и промежуточный экзамен?", sources)
    assert "105 мин. [1]" in duration["text"] and "55 мин. [2]" in duration["text"]
    weight = "Сколько баллов за промежуточный и финальный экзамены?"
    result = ask(weight, sources)
    assert "18% [1]" in result["text"] and "59% [2]" in result["text"]
    partial = ask(weight, sources[:-1])
    assert "18% [1]" in partial["text"] and "не удалось найти вес итогового экзамена" in partial["text"]


def test_next_sentence_or_paragraph_can_qualify_the_rule():
    rule = "Late submissions are not accepted."
    exception = "However, approved extensions are permitted."
    question = "Можно сдавать работы после дедлайна?"
    joined = ask(question, rows(("page:3", rule + " " + exception)))
    assert rule[:-1] in joined["text"] and exception in joined["text"]
    assert joined["citations"][0]["quote"] == rule + " " + exception
    separate = ask(question, rows(("paragraph:3", rule), ("paragraph:4", exception)))
    assert exception in separate["text"]
    assert [c["quote"] for c in separate["citations"]] == [rule[:-1], exception]
    unrelated = ask(question, rows(("paragraph:3", rule)) + rows(("paragraph:1", exception)))
    assert exception not in unrelated["text"] and len(unrelated["citations"]) == 1


def test_alternative_wording_and_percentage_rows_without_total():
    sources = rows(("paragraph:1", "Instructor: Morgan Example"),
                   ("table:2,row:1", "Participation | 25%"),
                   ("table:2,row:2", "Final examination: project | 75%"),
                   ("paragraph:5", "Students who miss over 22% of classes get F."))
    result = ask("Из чего складывается общий балл и кто преподаёт курс?", sources)
    assert "25% [1]" in result["text"] and "75% [2]" in result["text"]
    assert "Morgan Example [3]" in result["text"]
    assert "22%" in ask("Что будет, если пропущу занятия?", sources)["text"]
    for question in ("Сколько весит финал?", "Какой вес у итогового экзамена?"):
        answer = ask(question, sources)
        assert "75% [1]" in answer["text"] and len(answer["citations"]) == 1
        assert answer["citations"][0]["quote"] == "Final examination: project | 75%"
    sources[3].update(quote="Total | 87%", page_or_section="table:2,row:3")
    assert ask("Покажи разбивку баллов", sources)["kind"] == "insufficient"
    sources[2]["page_or_section"] = "table:3,row:1"
    assert ask("Как распределены баллы?", sources[:3])["kind"] == "insufficient"


def test_exam_weight_uses_table_units_and_keeps_transposed_headers():
    question = "Сколько баллов за финальный экзамен?"
    vertical = rows(("paragraph:4", "Weights in %"),
                    ("table:2,row:1", "Assignments | 19"),
                    ("table:2,row:2", "Final exam | 81"),
                    ("table:2,row:3", "Total | 100"))
    answer = ask(question, vertical)
    assert "81% [1][2]" in answer["text"] and "19" not in answer["text"]
    assert [c["quote"] for c in answer["citations"]] == ["Final exam | 81", "Weights in %"]
    rotated = rows(("page:7,row:1", "Grading | Homework | Final exam | Total"),
                   ("page:7,row:2", "Total | 35% | 65% | 100%"))
    answer = ask(question, rotated)
    assert "65% [1][2]" in answer["text"] and "35%" not in answer["text"]
    assert [c["quote"] for c in answer["citations"]] == [r["quote"] for r in rotated]
    assert ask("Сколько баллов за промежуточный экзамен?", rotated)["kind"] == "insufficient"


def test_exam_maximum_must_refer_to_that_exam():
    question = "Сколько баллов за экзамен?"
    evidence = rows(("page:5", "The final exam is marked out of 52 points."))
    answer = ask(question, evidence)
    assert "52 балл. [1]" in answer["text"]
    assert answer["citations"][0]["quote"] == "final exam is marked out of 52 points"
    bands = rows(("page:6", "In the final examination, D grade is awarded. For 12–19 points\nout of 47, C applies."))
    assert "47 балл. [1]" in ask(question, bands)["text"]
    unrelated = rows(("page:2", "Final exam is mandatory. Midterm is graded out of 32."))
    assert ask(question, unrelated)["kind"] == "insufficient"
    unrelated = rows(("page:2", "The final exam is marked out of 52 questions."))
    assert ask(question, unrelated)["kind"] == "insufficient"


def test_unknown_followup_and_exam_adjectives_keep_their_scope():
    sources = rows(("page:2", "Instructor: Riley Example"),
                   ("page:7", "Final exam lasts 92 minutes. Midterm exam lasts 54 minutes."))
    answer = ask("Как зовут преподавателя и где купить учебник?", sources)
    assert "Riley Example [1]" in answer["text"] and "остальную часть" in answer["text"]
    answer = ask("Как влияет на итоговую оценку и сколько длится промежуточный экзамен?", sources)
    assert "54 мин" in answer["text"] and "92" not in answer["text"]


def test_breakdown_and_calculation_require_consistent_units():
    mixed = rows(("table:4,row:1", "Assignments | 38 points"),
                 ("table:4,row:2", "Final exam | 62%"),
                 ("table:4,row:3", "Total | 100%"))
    assert ask("Как распределены баллы?", mixed)["kind"] == "insufficient"
    mixed[0]["quote"] = "Assignments | 38"
    mixed[1]["quote"] = "Final exam | 62"
    result = ask("Сколько баллов за экзамен?", mixed)
    assert "62% [1][2]" in result["text"]
    assert [c["quote"] for c in result["citations"]] == ["Final exam | 62", "Total | 100%"]
    mixed[2]["quote"] = "Total | 100"
    assert ask("Как распределены баллы?", mixed)["kind"] == "insufficient"
    prefix = "Two attestations. Each attestation is 24 points. Final exam is worth "
    for unit in ("%", " questions", " hours", "%. The project is worth 27 points",
                 "%. Maximum number of points is 27"):
        result = ask("Как формируется оценка?", rows(("page:2", prefix + "52" + unit + ".")))
        assert result["kind"] == "insufficient"
    result = ask("Как формируется оценка?", rows(("page:2", prefix + "52 points.")))
    assert "24 + 24 + 52" in result["text"] and result["citations"][0]["quote"].endswith("52 points")
    result = ask("Как формируется оценка?", rows(("page:2", prefix.split(" is worth")[0] +
                                                 " lasts 70 minutes. Maximum number of points is 52.")))
    assert "24 + 24 + 52" in result["text"]


def test_no_table_may_supply_the_header_or_units_of_another_table():
    header = ("table:1,row:1", "Grading | Homework | Final exam | Total")
    transpose = rows(header, ("table:2,row:1", "Total | 24% | 76% | 100%"))
    split = rows(("table:1,row:1", "Homework | 24%"),
                 ("table:2,row:2", "Final exam | 76%"), ("table:2,row:3", "Total | 100%"))
    shifted = rows(("table:1,row:4", "Weights in %"), ("table:2,row:1", "Homework | 24"),
                   ("table:2,row:2", "Final exam | 76"), ("table:2,row:3", "Total | 100"))
    for data in (transpose, split, shifted):
        assert ask("Как распределены баллы?", data)["kind"] == "insufficient"
    for data in (transpose, shifted):
        assert ask("Сколько баллов за экзамен?", data)["kind"] == "insufficient"


def test_colloquial_grading_uses_table_preserves_units_and_question_language():
    table = rows(("page:2", "COURSE ASSESSMENT CRITERIA"),
                 ("page:2,row:1", "Participation | 0%"),
                 ("page:2,row:2", "Quizzes | » 29%"),
                 ("page:2,row:3", "Final examination: Project | 71%"),
                 ("page:2,row:4", "Total | 100%"),
                 ("page:5,row:1", "A | 95–100% | Excellent"))
    for question in ("Привет, какая разбалловка по дисциплине?", "какая разбалловка по дисциплине",
                     "ДОБРЫЙ ДЕНЬ! Покажи разбалловку.", "Расскажи про разбалловку за курс",
                     "Как распределяются баллы?"):
        result = ask(question, table)
        assert result["kind"] == "grounded" and result["locale"] == "ru"
        assert all(s in result["text"] for s in ("0% [1]", "29% [2]", "71% [3]"))
        assert [c["quote"] for c in result["citations"]] == [r["quote"] for r in table[1:4]]
    english = structured_answer(plan("What is the grading breakdown?", "ru"), table, {"ready"})
    assert english["locale"] == "en" and "Quizzes — 29%" in english["text"]
    assert "71% [1]" in ask("Сколько весит финал?", table)["text"]
    assert ask("Какая шкала перевода баллов в буквенные оценки?", table)["kind"] == "insufficient"


def test_overview_only_uses_named_sections_and_authorized_title_or_acronym():
    docs = rows(("page:1", ("Discipline: Data Science Methods\nInstructor: Casey Example\n"
                           "COURSE DESCRIPTION:\nStudents learn data analysis and visualisation.\n"
                           "COURSE PREREQUISITES:\nQuantum mechanics.")),
                ("page:2", ("LEARNING OUTCOMES:\nStudents will apply regression and evaluate models.\n"
                           "COURSE ASSESSMENT CRITERIA:\nTest 100%")))
    for question in ("что ты знаешь о курсе data science methods", "О чём DSM?", "Расскажи о курсе",
                     "О чем этот курс?", "Какие темы изучают на курсе?"):
        result = ask(question, docs)
        assert result["kind"] == "grounded" and result["locale"] == "ru"
        assert [c["page_or_section"] for c in result["citations"]] == ["page:1", "page:2"]
        excerpts = " ".join(c["quote"] for c in result["citations"])
        assert "data analysis" in excerpts and "regression" in excerpts
        assert all(s not in excerpts for s in ("Casey", "Quantum", "100%"))
        assert "[1]" in result["text"] and "[2]" in result["text"]
    wrong = ask("Что ты знаешь о курсе Art History?", docs)
    assert wrong["kind"] == "insufficient" and not wrong["citations"]
    assert ask("О чём курс?", rows(("page:1", "Course calendar\nFinal exam 100%")))["kind"] == "insufficient"


def test_overview_separate_word_paragraphs_and_english_question():
    docs = rows(("paragraph:1", "Course Description"), ("paragraph:2", "Students design tidal sensors."),
                ("paragraph:3", "Learning Outcomes"), ("paragraph:4", "Build a sensor and measure currents."))
    result = structured_answer(plan("What is this course about?", "ru"), docs, {"ready"})
    assert result["locale"] == "en" and "tidal sensors" in result["text"] and "measure currents" in result["text"]
    assert [c["page_or_section"] for c in result["citations"]] == ["paragraph:2", "paragraph:4"]
    separate = rows(("paragraph:1", "Course Description")) + rows(("paragraph:2", "Unrelated feedback."))
    assert ask("О чём курс?", separate)["kind"] == "insufficient"


def test_partial_table_is_explicit_and_never_filled_from_letter_grades():
    partial = rows(("paragraph:1", "Evaluation"), ("table:1,row:1", "Final exam | 32%"),
                   ("table:2,row:1", "A | 95-100% | Excellent"))
    result = ask("Как распределяются баллы?", partial)
    assert result["kind"] == "grounded" and "32% [1]" in result["text"]
    assert "Полной разбивки" in result["text"] and "68" not in result["text"]
    assert ask("Какая разбалловка?", partial[2:])["kind"] == "insufficient"
    points = rows(("table:1,row:1", "Quizzes | 18 points"), ("table:1,row:2", "Exam | 64 points"))
    result = ask("Как распределены баллы?", points)
    assert "18 балл." in result["text"] and "64 балл." in result["text"] and "%" not in result["text"]
    assert ask("Какая разбалловка?", rows(("page:1", "Missing an exam costs 20%")))["kind"] == "insufficient"


def test_competing_documents_are_never_silently_resolved_by_upload_order():
    first = rows(("table:1,row:1", "Quizzes | 33%"), ("table:1,row:2", "Final exam | 67%"))
    second = rows(("table:1,row:1", "Quizzes | 44%"), ("table:1,row:2", "Final exam | 56%"))
    for question in ("Как распределены баллы?", "Сколько весит финал?"):
        for pair in (first + second, second + first):
            result = ask(question, pair)
            assert "различаются" in result["text"] and "67%" in result["text"] and "56%" in result["text"]
            assert {r["document_id"] for r in result["citations"]} == {first[0]["document_id"], second[0]["document_id"]}
        identical = rows(("table:1,row:1", "Quizzes | 33%"), ("table:1,row:2", "Final exam | 67%"))
        assert "различаются" not in ask(question, first + identical)["text"]


def test_overview_alias_does_not_override_an_explicit_other_discipline_or_negation():
    docs = rows(("page:1", "Course Description: Students will not study regression in this module."))
    for alias, title in (("AISD", "AI System Design"), ("AI System Design", "aisd")):
        result = structured_answer(plan(f"О чём {alias}?", "en"), docs, {"ready"}, course_title=title)
        assert "not study regression" in result["text"]
        assert "регрессия" not in result["text"]
    docs[0]["quote"] = "Discipline: Ancient History\\n" + docs[0]["quote"]
    result = structured_answer(plan("О чём AISD?", "en"), docs, {"ready"}, course_title="AISD")
    assert not result["citations"] and "Уточните" in result["text"]
    assert not plan("Tell me about the research brief", "en").fields


def test_non_weight_tables_are_not_reported_as_partial_grades():
    for text in ("Minimum exam score | 35%", "Late assignment penalty | 18%",
                 "Final exam | 119%", "Quiz | 71%\\nLab | 41%", "A | 95%", "Quiz | 10 hours"):
        result = ask("Какова разбалловка?", rows(("table:2,row:1", text)))
        assert result["kind"] == "insufficient" and not result["citations"]
