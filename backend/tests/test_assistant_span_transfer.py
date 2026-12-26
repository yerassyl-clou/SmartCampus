"""Metamorphic controls: independently vary evidence, layout and requested relation."""
from itertools import product

import pytest

from backend.app.services.assistant import claim_binding as binding
from backend.app.services.assistant.source_veto import source_veto
from backend.tests.test_assistant_claim_binding import deliver
from backend.tests.test_auto_compose import _source


@pytest.mark.parametrize("locale,question,first,last,prose", [
    ("en", "Compare the project and final exam.", "Project", "Final exam",
     "The project accounts for {}% and the final exam counts for {}%."),
    ("ru", "Сравните проект и итоговый экзамен.", "Проект", "Итоговый экзамен",
     "Проект даёт {}%, итоговый экзамен — {}%."),
    ("kk", "Жоба мен қорытынды емтиханды салыстыр.", "Жоба", "Қорытынды емтихан",
     "Жобаның үлесі {}%, ал қорытынды емтиханның үлесі {}%."),
])
@pytest.mark.parametrize("separator,heading,reverse,a", tuple(product(
    (" | ", ": ", " — "), ("Module information", "Evaluation matrix"), (False, True), (32, 63))))
def test_table_invariants(locale, question, first, last, prose, separator, heading, reverse, a):
    b = 100 - a
    evidence = (f"{first}{separator}{a}%", f"{last}{separator}{b}%")
    notes = ("Practical sessions", "Bring pencils to the studio.")
    table = (heading, *evidence[::(-1 if reverse else 1)], f"Total{separator}100%")
    rows = ("Stone carving", *(table + notes if reverse else notes + table))
    answer = prose.format(a, b)
    assert not source_veto(_source(rows), question)
    response = deliver(question, answer, evidence, source=rows, locale=locale)
    assert response.status == "grounded" and answer in response.text
    wrong = prose.format(b, a)
    assert wrong not in deliver(question, wrong, evidence, source=rows, locale=locale).text


@pytest.mark.parametrize("label", ("Print portfolio", "Research journal", "Studio file"))
@pytest.mark.parametrize("adverse", ("conflict", "negation", "condition"))
def test_uncited_qualifier_blocks_both_stages(label, adverse):
    row = label + " deadline: 19 August 2032."
    question = f"When is the {label.lower()} due?"
    original = ("Material design", "Field notes", row, "Reading", "Bring your notebook.")
    correction = {
        "conflict": f"The {label.lower()} must be submitted by 24 August 2032.",
        "negation": f"{label} is not due on 19 August 2032.",
        "condition": f"{label} is due on 19 August 2032 if approved.",
    }[adverse]
    claim = f"The {label.lower()} is due on 19 August 2032."
    assert not source_veto(_source(original), question)
    assert deliver(question, claim, [row], source=original).status == "grounded"
    changed = (*original, correction)
    assert source_veto(_source(changed), question)
    result = deliver(question, claim, [row], source=changed)
    assert not result.citations and claim not in result.text


@pytest.mark.parametrize("subject", ("Water study", "Layer drawing", "Colour chart"))
def test_projection_keeps_the_entire_subject(subject):
    names = (subject, "Preliminary " + subject)
    rows = ("Landscape painting", "Assessment", f"{names[0]}: 29%", f"{names[1]}: 71%")
    facts = binding.inventory(_source(rows))
    assert {f.subject.casefold() for f in facts.values()} == {n.casefold() for n in names}
    question = f"How much is the {subject} worth?"
    claim = f"The {subject} is worth 71%."
    assert claim not in deliver(question, claim, [rows[-1]], source=rows).text
