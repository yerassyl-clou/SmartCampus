"""Integrated local supplement after a known metered CF completion, no wire."""
from dataclasses import replace
from hashlib import sha256

from backend.app.data.assistant_publish_pg import validate_delivery
from backend.tests.test_assistant_cf_quote_delivery import lane, packet, claim
from backend.tests.test_assistant_cf_compact_layout import source

QUESTION = 'Как в этом курсе проверяют удобство прототипа?'
FACT = ('Students conduct exploratory interviews, develop information architecture, create interactive '
        'prototypes and evaluate usability and accessibility through observation and task-based testing.')
ATLAS = 'The library collection includes several atlases of ancient Greece and Rome.'
DOC = source('Course title: Accessible Civic Interfaces', FACT, ATLAS)


def check(raw, *, doc=DOC, question=QUESTION, budget=lambda: 1500, consent=True):
    prepared, payload, result = lane(raw, q=question, loc='ru', doc=doc)
    if not consent:
        prepared = replace(prepared, consent_epoch=None)
    return validate_delivery(prepared, payload, result, allow_compact_quote_overflow=True,
                             general_source_budget=budget).body


def assert_relevant_local(body, doc=DOC):
    assert body.status == 'partial' and body.kind == 'grounded'
    assert 'локальный поиск' in body.text and FACT in body.text
    assert ATLAS not in body.text
    cite, = body.citations
    span = next(s for s in doc.spans if s.chunk_id == cite.chunk_id)
    assert span.excerpt[cite.quote_start:cite.quote_end] == FACT
    assert cite.digest == sha256((cite.locator+'\0'+FACT).encode()).hexdigest()


def test_excess_irrelevant_claims_recover_same_source_with_no_unsourced_ai_prose():
    raw = packet(*[claim(ATLAS, ATLAS)]*25)
    assert_relevant_local(check(raw))


def test_complete_missing_can_use_deterministic_exact_source_when_budget_remains():
    raw = packet(status='missing')
    assert_relevant_local(check(raw))
    assert check(raw, budget=lambda: 200).status == 'missing'
    assert check(raw, budget=None).status == 'missing'
    assert check(raw, consent=False).status == 'missing'


def test_foreign_and_numeric_questions_do_not_receive_arbitrary_local_supplement():
    raw = packet(status='missing')
    body = check(raw, doc=source('Course title: Accessible Civic Interfaces', ATLAS))
    assert body.status == 'missing' and not body.citations
    body = check(raw, question='Сколько баллов дают за прототип?')
    assert not body.citations
