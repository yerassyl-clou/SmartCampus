"""Auto conversation boundaries with a disposable PG16 database and a blocked sender."""
import psycopg

from backend.app.routes.v2.assistant import AssistantFailure
from backend.app.services.assistant import auto_broad_cf
from backend.tests.test_auto_chat_turns import stage  # noqa: F401
from backend.tests.test_auto_compose import _empty_wire, _history, _replace_source, _send
from backend.tests.test_auto_natural import _cf_consent
from backend.tests.test_compact_syllabus import LINES
from backend.tests.test_d4_prereq_grade import _verify_history_citations
from backend.tests.test_p0_prototype_followups import _configure
from backend.tests.test_pg_chat import synthetic_chat_cluster  # noqa: F401


def _load(stage, lines):
    _replace_source(stage, lines)
    with psycopg.connect(stage[0]) as db:
        db.execute("UPDATE public.courses SET title=%s WHERE owner_key=%s", (lines[0], stage[2]))


def test_auto_explicit_followups_reverify_each_fact(stage, monkeypatch):
    _configure(monkeypatch)
    _cf_consent(stage)
    _load(stage, LINES)
    for lang, query, expected in [
        ("en", "What is the deadline for field notes?", [LINES[4]]),
        ("ru", "А сколько весит итоговый экзамен?", [LINES[9]]),
        ("kk", "Қорытынды емтихан қашан болады?", [LINES[5]]),
        ("en", "When is the final exam and how much is it worth?", [LINES[5], LINES[9]]),
    ]:
        receipt = _send(stage, "ru" if lang == "en" else "en", query, include_recent_context=True)
        assert (receipt["state"], receipt["route"], receipt["budget"]) == ("completed", "local", "local_zero")
        answer = _history(stage)[-1]
        assert answer["locale"] == lang
        assert [c["quote"] for c in answer["citations"]] == expected
    items = _history(stage)
    _verify_history_citations(stage, items)
    _empty_wire(stage)


def test_auto_does_not_guess_a_referent_in_local_only_mode(stage, monkeypatch):
    _configure(monkeypatch)
    _load(stage, LINES)
    assert _send(stage, "en", "What is the grading breakdown?", local_only=True)["assistant_message_id"]
    items = _history(stage)
    for question in ("And when is it due?", "А сколько он весит?", "Ол қашан?"):
        receipt = _send(stage, "en", question, local_only=True)
        assert receipt["assistant_message_id"] is None
    assert _history(stage) == items
    _empty_wire(stage)


def test_auto_missing_week_respects_existing_route_and_consent(stage, monkeypatch):
    _configure(monkeypatch)
    _load(stage, ["Coastal Research", *LINES[1:]])
    calls = []

    def limit(request, *, actor, key, thread_id, payload):
        calls.append((thread_id, payload.question, payload.locale))
        raise AssistantFailure("assistant_provider_limit")

    monkeypatch.setattr(auto_broad_cf, "ask_auto_cf_only", limit)
    query = "Что будем изучать на 4-й неделе?"
    assert not _send(stage, "en", query)["assistant_message_id"]
    assert not calls
    _cf_consent(stage)
    assert not _send(stage, "en", query, local_only=True)["assistant_message_id"]
    assert not calls
    assert not _send(stage, "en", query)["assistant_message_id"]
    assert calls == [(stage[5], query, "ru")]
    assert not _history(stage)
    _empty_wire(stage)
