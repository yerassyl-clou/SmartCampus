from datetime import datetime, timezone
import json

import pytest

from app.services.assistant import budget, prompt


def test_entire_course_kept_as_one_string_with_final_fact_and_almaty_date():
    full = ("Силлабус\nБаға | 25%\nEnglish \"quote\" \\ path\n" * 1500) + "Соңғы жол — 40%"
    at = datetime(2026, 12, 21, 19, 1, tzinfo=timezone.utc)
    system, payload = prompt.render(full_text=full, question="Курс туралы?", locale="kk", now=at)
    assert full not in system
    assert json.loads(payload) == {
        "locale": "kk", "today_almaty": "2026-12-22",
        "syllabus_text": full, "question": "Курс туралы?",
    }


@pytest.mark.parametrize(("question", "ui", "expected"), [
    ("Привет, какая разбалловка по дисциплине?", "en", "ru"),
    ("Сколько баллов за Final Exam?", "kk", "ru"),
    ("О чём курс IT Project Management?", "kk", "ru"),
    ("Осы пәнде емтиханға қанша балл беріледі?", "ru", "kk"),
    ("Сәлеметсіз бе!", "en", "kk"),
    ("Бағалау тәртібі", "en", "kk"),
    ("How much is the final exam worth?", "ru", "en"),
    ("What’s the grading for «Курстың сипаттамасы»?", "kk", "en"),
    ("Какая разбалловка? How much is the final worth?", "kk", "kk"),
    ("Қанша балл? Сколько баллов за финал?", "en", "en"),
    ("Қаныш Сәтбаев", "en", "en"),
    ("Пётр Чайковский?", "en", "en"),
    ("What Is Love?", "ru", "ru"),
    ("IT Project Management", "kk", "kk"),
    ("А финал?", "kk", "kk"),
    ("?? 40%", "ru", "ru"),
    ("Разбалловка?", "en", "ru"),
])
def test_effective_locale_uses_clear_syntax_or_keeps_ui_for_mixed_and_names(question, ui, expected):
    assert prompt.resolve_effective_locale(question, ui) == expected


def test_only_effective_locale_and_explicit_bounded_history_serialize():
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    original = "  Финал | 40%\nҚорытынды\r\n  "
    system, payload = prompt.render(full_text=original, question="  Как оценивается финал?  ",
                                    locale="ru", now=now,
                                    recent_context=(("О каком экзамене?", "Об итоговом."),))
    assert "locale field is the required language" in system
    assert json.loads(payload) == {
        "locale": "ru", "today_almaty": "2026-12-22", "syllabus_text": original,
        "question": "Как оценивается финал?",
        "recent_context": [{"question": "О каком экзамене?", "answer": "Об итоговом."}],
    }
    # Rendering is not a second language detector: the service passes its one decision.
    _, selected_locale = prompt.render(full_text=original, question="Сколько баллов?",
                                       locale="en", now=now)
    assert json.loads(selected_locale)["locale"] == "en"


@pytest.mark.parametrize("bad_history", [
    None, [], [["one", "two"]], (("one",),), (("one", "two"),) * 3,
    (("one", " "),), (("one", "\ud800"),), (("one", "\u202e"),),
    (("ө" * 1000, "a"),), ((1, "one"),),
])
def test_only_two_strict_pairs_with_a_cumulative_utf8_cap(bad_history):
    with pytest.raises(ValueError, match="^recent_context_unavailable$"):
        prompt.render(full_text="Final exam | 40%", question="What is assessed?", locale="en",
                      now=datetime(2026, 12, 22, tzinfo=timezone.utc), recent_context=bad_history)


def test_history_cap_is_inclusive_and_counts_utf8_bytes():
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    question, answer = "ө" * 500, "я" * 500
    _, payload = prompt.render(full_text="Final exam | 40%", question="What is assessed?", locale="en",
                               now=now, recent_context=((question, answer),))
    assert json.loads(payload)["recent_context"] == [{"question": question, "answer": answer}]


@pytest.mark.parametrize("question", [" ", "a" * 601, "q\x00", "q\r", "q\u2068", "q\ud800"])
def test_both_bounded_entrypoints_reject_invalid_question(question):
    with pytest.raises(ValueError, match="^invalid_request$"):
        prompt.resolve_effective_locale(question, "en")
    with pytest.raises(ValueError, match="^invalid_request$"):
        prompt.render(full_text="Final exam | 40%", question=question, locale="en",
                      now=datetime(2026, 12, 22, tzinfo=timezone.utc))


@pytest.mark.parametrize("full", [" ", "abc\x00", "abc\ud800", "a" * (prompt.FULL_TEXT_LIMIT + 1)])
def test_invalid_text_is_not_trimmed_or_transferred(full):
    with pytest.raises(ValueError, match="^text_incomplete$"):
        prompt.render(full_text=full, question="What is assessed?", locale="en",
                      now=datetime(2026, 12, 22, tzinfo=timezone.utc))


def test_naive_time_and_invalid_locale_fail_before_any_payload():
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    for given_locale, given_time in (("de", now), ([], now), ("en", now.replace(tzinfo=None))):
        with pytest.raises(ValueError, match="^invalid_request$"):
            prompt.render(full_text="Final exam | 40%", question="What is assessed?",
                          locale=given_locale, now=given_time)


@pytest.mark.parametrize(("i", "o", "estimate"), [(11000, 1000, 97), (21000, 2000, 189), (24000, 2000, 205)])
def test_cloudflare_rounds_up_each_reservation(i, o, estimate):
    assert budget.cloudflare_neurons(i, o) == estimate


def test_groq_keeps_existing_single_attempt_ceiling():
    assert budget.groq_short_reservation(1100, 400) == 1500
    with pytest.raises(ValueError, match="skipped_limit"):
        budget.groq_short_reservation(21_000, 2_000)


def test_distinct_windows_include_gemini_daylight_savings():
    when = datetime(2026, 3, 8, 18, 0, tzinfo=timezone.utc)
    almaty, _ = budget.window(provider="assistant", when=when)
    cloud, _ = budget.window(provider="cloudflare", when=when)
    google, google_end = budget.window(provider="gemini", when=when)
    assert (almaty.hour, cloud.hour, google.hour, google_end.hour) == (19, 0, 8, 7)
    _, router_end = budget.window(provider="openrouter", when=when)
    assert router_end == when
