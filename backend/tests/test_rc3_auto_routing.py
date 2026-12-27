"""RC3 offline regressions. All sources, identities and dispatches are synthetic."""
import pytest

from backend.app.routes.v2 import auto_turns
from backend.app.routes.v2.assistant import AssistantFailure
from backend.app.services.assistant import auto_broad_cf
from backend.app.services.assistant.local_natural_answer import broad_identity_clear
from backend.app.services.assistant.local_natural_intents import natural_intent
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_auto_compose import _history, _replace_source, _send, _source
from backend.tests.test_auto_natural import _cf_consent
from backend.tests.test_local_compound import ask
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


def paragraphs(*lines):
    return tuple((f"paragraph:{n}", line) for n, line in enumerate(lines, 1))


COVER = ("SYLLABUS", "Discipline: ENV1100 AQ/PM Monitoring", "Term: Autumn 2032",
         "General | AQ/PM Autumn 2032")
GOAL = "This course aims to teach students to measure fine particles in ambient air."


@pytest.mark.parametrize("q", [
    "Как расчитывается оценка?", "How is the final grade calculated?",
    "Из чего состоит итоговая оценка?", "Сколько процентов занимает экзамен?",
    "Explain the grading system in plain language.",
])
def test_general_policy_sentence_does_not_invalidate_current_table(monkeypatch, q):
    from backend.tests.test_local_compound import FRONT, TABLE
    policy = ("Grading, attendance and examination policies and procedures will be applied "
              "to the course in accordance with stated ABC rules of conduct and discipline.")
    result = ask(monkeypatch, q, rows=FRONT + TABLE + (("paragraph:8", policy),))
    assert result.result and "37%" in result.result["text"] and "63%" in result.result["text"]
    assert natural_intent(q).fields == ("grading",)


@pytest.mark.parametrize("q", [
    "Чем мне полезен этот курс?", "Зачем нам изучать эту дисциплину?",
    "Что я буду изучать?", "Расскажите немного про курс.", "How useful is this course?",
])
def test_current_description_answers_usefulness_without_inventing_benefits(monkeypatch, q):
    from backend.tests.test_local_compound import DESC
    result = ask(monkeypatch, q)
    assert result.result and DESC in result.result["text"]


def test_cover_date_is_not_course_code_but_real_foreign_code_is():
    cover = ("Approved", "On 12 .08.2032, protocol №4", "Syllabus", "Course title: Coastal Physics")
    assert broad_identity_clear(_source(cover), "Coastal Physics")
    assert not broad_identity_clear(_source((*cover, "MATH 202 Linear Algebra")), "Coastal Physics")
    assert not broad_identity_clear(_source(("Approved", "ON 12 Other course", *cover[2:])), "Coastal Physics")


@pytest.mark.parametrize("title", ["AQ PM", "Syllabus AQ PM 32", "AQ/PM Monitoring"])
def test_repeated_cover_acronym_local_only(monkeypatch, title):
    rows = paragraphs(*COVER, "GENERAL COURSE AIMS", GOAL)
    q = "Какова цель курса?"
    assert GOAL in ask(monkeypatch, q, "ru", rows, title).result["text"]
    for wrong in ("AQ", "Syllabus AQ PM 31", "AQ/PM Management"):
        assert not ask(monkeypatch, q, "ru", rows, wrong).result
    assert not ask(monkeypatch, q, "ru", rows + (("paragraph:9", "This objective was withdrawn."),), title).result


@pytest.mark.parametrize("other", [
    "Attendance of all lectures is strongly encouraged. No attendance record will be kept.",
    "When students are absent for 20% of the lessons or more, then their grade is F.",
    "Attendance must be more than 90%",
])
def test_conflicting_absence_rules_hold_before_publication_or_egress(monkeypatch, other):
    rule = "When students are absent for 30% of the lessons or more, then their grade is F."
    rows = paragraphs(*COVER, rule, other)
    result = ask(monkeypatch, "Что будет, если пропустить занятие?", "ru", rows, "AQ PM")
    assert result.outcome == "conflict" and result.result is None
    matched = paragraphs(*COVER, rule, "Attendance must be more than 70%")
    assert rule in ask(monkeypatch, "Какие правила посещаемости?", "ru", matched, "AQ PM").result["text"]


@pytest.mark.parametrize("question", [
    "Course aims and required coursework?",
    "How many credits? How are tidal experiments conducted?",
    "What is the grade breakdown?",
])
def test_native_incomplete_proof_pins_one_child_only_with_consent(monkeypatch, stage, question):
    from backend.app.data.assistant_auto_pin import auto_source_pin

    _replace_source(stage, ("SYLLABUS", "Discipline: Data", "GENERAL COURSE AIMS:",
                            "To study sea level changes in a tidal basin.", "Credits: 4"))
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF", "1")
    monkeypatch.setattr(auto_turns, "get_assistant_service", lambda *_: pytest.fail("optional sender"))
    calls = []

    def uncertain(_request, *, actor, key, thread_id, payload):
        pin = auto_source_pin.get()
        assert pin.broad_cf_only and pin.child == key and pin.document == stage[7]
        assert payload.question == question and payload.document_id == stage[7]
        calls.append(key)
        raise AssistantFailure("assistant_delivery_uncertain")

    monkeypatch.setattr(auto_broad_cf, "ask_auto_cf_only", uncertain)
    assert _send(stage, "en", question)["route"] != "external"
    _cf_consent(stage)
    assert _send(stage, "en", question, local_only=True)["route"] != "external"
    assert not calls
    prior = _history(stage)
    receipt = _send(stage, "en", question)  # also replays the same idempotency key
    assert len(calls) == 1 and receipt["state"] == "uncertain" and receipt["budget"] == "unknown"
    assert _history(stage) == prior


def test_later_lab_attendance_does_not_override_course_policy(monkeypatch):
    rows = paragraphs(*COVER, "Minimum attendance: 80%", "Lab 2", "Minimum attendance: 90%")
    result = ask(monkeypatch, "Attendance policy?", "en", rows, "AQ PM")
    assert "80%" in result.result["text"] and "90%" not in result.result["text"]


def test_native_mismatched_discipline_never_sends(monkeypatch, stage):
    import psycopg

    _replace_source(stage, ("SYLLABUS", "Discipline: Coastal Physics", "Required assignments: Wave report."))
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s", ("Induction Physics", stage[2]))
    _cf_consent(stage)
    monkeypatch.setenv("SMARTCAMPUS_AUTO_BROAD_CF", "1")
    monkeypatch.setattr(auto_broad_cf, "ask_auto_cf_only", lambda *_a, **_kw: pytest.fail("source hold"))
    receipt = _send(stage, "en", "Deliverables?")
    assert receipt["route"] == "none" and receipt["error_code"] == "auto_source_ambiguous"
    assert not _history(stage)


@pytest.mark.parametrize("question", ["What are the assessment criteria?",
                                      "Could you explain the assessment criteria in simple words?"])
def test_weights_alone_do_not_prove_rubric(monkeypatch, question):
    from backend.tests.test_local_assessment_excerpt import name, rows
    result = ask(monkeypatch, question, "en", rows, name)
    assert result.covered == ("grading",) and result.missing == ("criteria",)
    assert "detailed criteria" in result.result["text"]


def test_no_exam_share_from_internship_points(monkeypatch):
    rows = [
        ("page:1", "СИЛЛАБУС ПРАКТИКИ\nНаименование практики — производственная практика"),
        ("page:2", "Критерии оценки производственной практики\nНаименование Количество\nбаллов Примечание\n"
                   "Оформление отчёта\nпо практике\n35\nПосещаемость 19\nЗащита отчёта по практике 46\nИТОГО 100"),
    ]
    result = ask(monkeypatch, "Сколько процентов занимает экзамен?", "ru", rows, "Производственная практика")
    assert result.result is None and result.missing == ("exam_weight",)


def test_reopened_course_policy_and_survey_are_distinct(monkeypatch):
    rows = paragraphs(*COVER, "Attendance of all lectures is strongly encouraged. No attendance record will be kept.",
                      "Lab #2", "Grading policy:",
                      "When students are absent for 30% of the lessons or more, then their grade is F.")
    assert ask(monkeypatch, "Attendance policy?", "en", rows, "AQ PM").outcome == "conflict"
    survey = paragraphs(*COVER, "Minimum attendance: 80%",
                        "In a survey, students were absent for 40% of the lessons last year.")
    answer = ask(monkeypatch, "Attendance policy?", "en", survey, "AQ PM")
    assert "80%" in answer.result["text"] and "40%" not in answer.result["text"]
