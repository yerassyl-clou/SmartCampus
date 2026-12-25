"""No-network regressions for the compact-CF quote-only recovery boundary."""
from hashlib import sha256
import logging
from uuid import uuid4

import pytest

from backend.app.services.assistant import cf_quote_delivery as cf, diagnostics
from backend.app.services.assistant import validate
from backend.app.data.assistant_auto_pin import AutoSourcePin, bind_auto_source
from backend.app.services.assistant.validate import AnswerRejection, QuoteDetail, ValidationError
from backend.tests.test_assistant_cf_quote_delivery import CLAIM, DOC, Q, claim, lane, packet, run
from backend.tests.test_assistant_cf_compact_layout import FACT, QUESTION, source


@pytest.mark.parametrize("absent_first", [True, False])
def test_partial_subset_keeps_original_restored_whitespace_and_exact_digest(absent_first):
    prefix="Synthetic.  "
    exact="The  final   exam is worth 40%."
    doc=source("Earlier      synthetic text.",prefix+exact)
    items=[claim("The lab is worth 98%."),claim(FACT,FACT)]
    if not absent_first:items.reverse()
    checked=run(lane(packet(*items),q=QUESTION,doc=doc)); body=checked.body
    assert body.status=="partial" and body.kind=="grounded" and body.withheld is AnswerRejection.QUOTE
    assert "40%" in body.text and "98%" not in body.text and cf.PARTIAL["en"] in body.text
    assert (checked.input_tokens,checked.output_tokens)==(1300,453)
    cite,=body.citations
    span=doc.spans[1]
    assert (cite.chunk_id,cite.locator,cite.quote_start,cite.quote_end)==(
        span.chunk_id,span.locator,len(prefix),len(prefix)+len(exact))
    assert span.excerpt[cite.quote_start:cite.quote_end]==exact
    assert cite.digest==sha256((span.locator+"\0"+exact).encode()).hexdigest()


@pytest.mark.parametrize(("lines","quote"), [
    (("The  final exam is worth 40%.", "The\tfinal exam is worth 40%."),FACT),
    (("The  final exam is worth 40%.",),"The final exam is worth 40"),
    (("The  final exam is", "worth 40%."),FACT),
    (("The  final exam is worth 40%.",),"The final exam is worth 99%."),
])
def test_partial_subset_does_not_sanitize_ambiguity_boundary_or_value(lines,quote):
    with pytest.raises(ValidationError):
        run(lane(packet(claim("The lab is worth 98%."),claim(FACT,quote)),q=QUESTION,doc=source(*lines)))


@pytest.mark.parametrize("header", [
    "Topics not covered by this course:", "Prerequisites:", "Required prior knowledge:",
    "Темы не входят в программу:", "Пәнде қарастырылмайтын тақырыптар:", "Subsection B",
])
def test_unknown_or_noncurrent_section_never_supplies_draft_topic(header):
    doc=source("Course title: Academic Reading",header,"Topics: prototyping.")
    assert not cf._glossary(doc)
    with pytest.raises(ValidationError):
        run(lane(packet(claim("The course covers prototyping.")),doc=doc))


def test_topic_repeated_or_qualified_elsewhere_is_not_a_draft():
    for tail in ("Topics: algorithms.","Prototyping is not covered in this course.",
                 "prototyping is a prerequisite.", "Other topics are excluded."):
        doc=source("Course title: Academic Reading","Topics: prototyping.",tail)
        assert not cf._glossary(doc)


@pytest.mark.parametrize("description", [
    "An example syllabus has the following.",
    "The previous course covered these topics.",
    "A sample course covers the subjects below.",
    "A sample\ncourse covers the subjects below.",
    "Пример другого курса приведён ниже.",
    "Бұл басқа пән туралы тақырыптар.",
])
def test_even_root_label_cannot_make_embedded_noncurrent_material_a_course_overview(description):
    doc=source("Course description: "+description,"Topics: prototyping.")
    assert not cf._glossary(doc)
    with pytest.raises(ValidationError):
        run(lane(packet(claim("The course covers prototyping.")),doc=doc))


@pytest.mark.parametrize("vendor_text",["Academic reading.","This module studies texts.","The course covers academic reading."])
def test_unlisted_ordinary_academic_subject_gets_independent_local_excerpt(caplog,vendor_text):
    doc=source("Course title: Academic Reading\nCourse objective: Analyze basic English texts.",
               "Topics: academic reading.")
    raw=packet(claim(vendor_text))
    with caplog.at_level(logging.WARNING), diagnostics.capture_production_cloudflare_diagnostics():
        checked=run(lane(raw,doc=doc));body=checked.body
    assert body.status=="partial" and body.kind=="grounded" and body.withheld is AnswerRejection.QUOTE
    assert body.text.startswith(cf.LOCAL["en"]+"\n")
    assert "Analyze basic English texts" in body.text and vendor_text not in body.text
    cite,=body.citations
    span=doc.spans[0];quote=span.excerpt[cite.quote_start:cite.quote_end]
    assert cite.chunk_id==span.chunk_id and "Analyze basic English texts" in quote
    assert cite.digest==sha256((cite.locator+"\0"+quote).encode()).hexdigest()
    assert (checked.input_tokens,checked.output_tokens)==(1300,453)
    assert "stage=quote_delivery reason=local_source_excerpt" in caplog.text
    assert "reason=verified_subset" not in caplog.text and quote not in caplog.text


def test_prefer_cited_local_answer_even_if_topic_glossary_would_allow_draft():
    assert cf._glossary(DOC)
    body=run(lane(packet(claim(CLAIM)),doc=DOC)).body
    assert body.status=="partial" and body.citations and body.text.startswith(cf.LOCAL["en"])
    assert CLAIM not in body.text and cf.WARNING["en"] not in body.text


@pytest.mark.parametrize("qualification",[
    "We will study all listed topics except prototyping.",
    "The preceding list is provided for reference only.",
    "The course excludes prototyping.",
    "Prototyping was removed from the curriculum.",
    "We will not study prototyping.",
])
def test_distant_qualifier_never_creates_affirmative_course_coverage(qualification):
    doc=source("Course title: Typography", "Topics: prototyping.", "Materials are digital.",
               "The handouts are in English.", "Study sessions take place online.", qualification)
    statement="The course covers prototyping."
    try:
        body=run(lane(packet(claim(statement)),doc=doc)).body
    except ValidationError:
        return
    assert body.status=="unverified" and not body.citations
    assert body.text==cf.WARNING["en"]+"\n"+cf.DRAFT_TERMS["en"]+" prototyping."
    assert statement not in body.text


OUTLINE=("Course: Fictional Rainfall Mapping", "Course objective: Compare rainfall maps in a fictional valley.",
         "Grading breakdown", "Labs | 20%", "Project | 35%", "Final exam | 45%", "Total | 100%",
         "Submission cutoff: 18 May 2027.", "Closing deliverable: a folded paper atlas.")


def test_auto_common_quote_replay_keeps_mapped_validation_question(monkeypatch):
    doc=source(*OUTLINE)
    q="How is the course graded?"
    args=lane(packet(claim("An unconfirmed observation."),claim("Project | 35%","Project | 35%")),doc=doc,q=q)
    prepared,_,_=args
    pin=AutoSourcePin(*(uuid4() for _ in range(4)),doc.document_id,doc.fingerprint,prepared.request_fingerprint)
    seen=[]; original=validate._validate
    def observe(*args,**kwargs):
        seen.append((kwargs["question"],kwargs["delivery"]))
        return original(*args,**kwargs)
    monkeypatch.setattr(validate,"_validate",observe)
    with bind_auto_source(pin):
        body=run(args).body
    assert seen==[("What is the grading breakdown?",True),("What is the grading breakdown?",False)]
    assert body.status=="partial" and "35%" in body.text and cf.PARTIAL["en"] in body.text


@pytest.mark.parametrize(("question","vendor_text","exact"),[
    ("What are the deadlines?","Submission cutoff: 22 May 2027.",(OUTLINE[7],)),
    ("Explain the grading criteria.","Labs are worth 98%.",OUTLINE[3:6]),
])
def test_local_recovery_uses_only_closed_grade_or_deadline_proof(question,vendor_text,exact):
    doc=source(*OUTLINE)
    body=run(lane(packet(claim(vendor_text)),doc=doc,q=question)).body
    assert body.status=="partial" and body.text.startswith(cf.LOCAL["en"]) and vendor_text not in body.text
    assert len(body.citations)==len(exact)
    for cite,want in zip(body.citations,exact,strict=True):
        span=next(s for s in doc.spans if s.chunk_id==cite.chunk_id)
        assert span.excerpt[cite.quote_start:cite.quote_end]==want
        assert cite.digest==sha256((cite.locator+"\0"+want).encode()).hexdigest()


@pytest.mark.parametrize(("question","tail"),[
    ("What are the deadlines?","Submission cutoff: 24 May 2027."),
    ("Explain the grading criteria.","Labs | 60%"),
])
def test_no_local_grade_or_deadline_inferred_from_conflicting_source(question,tail):
    with pytest.raises(ValidationError):
        run(lane(packet(claim("See the published syllabus.")),doc=source(*OUTLINE,tail),q=question))


def test_without_local_evidence_or_with_unsafe_later_quote_keep_typed_rejection():
    text="The course covers academic reading."
    with pytest.raises(ValidationError) as exc:
        run(lane(packet(claim(text)),doc=source("Course title: Academic Reading")))
    assert exc.value.reason is AnswerRejection.QUOTE and exc.value.quote_detail is QuoteDetail.ABSENT
    doc=source("Course title: Academic Reading\nCourse objective: Analyze basic English texts.")
    with pytest.raises(ValidationError):
        run(lane(packet(claim(text),claim("Another model claim.","https://invalid.example")),doc=doc,q=Q))
