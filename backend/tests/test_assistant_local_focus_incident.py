"""Synthetic layout model for six reported legacy course-chat questions."""
from hashlib import sha256
from uuid import UUID
from types import SimpleNamespace

import pytest
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.local_focus import local_focused_answer
from backend.app.services.assistant.prompt import resolve_effective_locale
from backend.app.data.assistant_local_fallback import _local_answer
from backend.app.routes.v2.assistant import AssistantFailure

DOC=UUID(int=301)
WEB=(
 ("paragraph:1","Synthetic university"),
 ("paragraph:5","Bachelor program"),
 ("paragraph:11","Web Programming"),
 ("paragraph:14","Credits: 5"),
 ("paragraph:20",'"Web Programming" course aims to familiarize students with designing websites, client-side programming, server-side technologies and maintenance of advanced sites. Students complete practical website exercises using fictional examples.'),
 ("paragraph:23","Prerequisites"),
 ("paragraph:24","Introductory programming"),
 ("paragraph:35","3. Learning outcomes"),
 ("paragraph:36","Attendance"),
 ("table:3,row:1","Attendance | 7 %"),
 ("table:3,row:2","Activity on lessons | 33 %"),
 ("table:3,row:3","Quizes and Midterm/endterm | 20 %"),
 ("table:3,row:4","Final exam | 40 %"),
 ("table:3,row:5","Total | 100 %"),
 ("table:4,row:3","1. | Attendance must be more than 70%"),
 ("paragraph:63","Intermediate attestations (on 7th and 15th week) join topics of all lectures, laboratories and homework. Maximum number of points within attendance, activity, homework, quiz and laboratories for each attestation is 30 points."),
)
QUESTIONS=[
 "Привет, что ты можешь вкратце сказать о предмете?",
 "Какие темы изучает предмет?",
 "Как работает разбалловка предмета?",
 "Что проходит этот предмет?",
 "Какие правила посещения и есть ли за это баллы?",
 "На какой неделе будет мидтерм?",
]

def source(parts=WEB):
    rows=[dict(chunk_id=UUID(int=i+1),document_id=DOC,chunk_index=i,locator=loc,excerpt=text) for i,(loc,text) in enumerate(parts)]
    return assemble_context(DOC,rows,source_sha256="a"*64,expected_chunk_count=len(rows),
      expected_text_sha256=sha256("\n".join(x["excerpt"] for x in rows).encode()).hexdigest())

def fallback(question,parts=WEB,ui="en"):
    locale=resolve_effective_locale(question,ui)
    src=source(parts)
    result,_=_local_answer(SimpleNamespace(question=question,locale=locale,document_id=DOC),src,"Web Programming")
    assert result["kind"]=="grounded" and result["citations"]
    by={str(sp.chunk_id):sp for sp in src.spans}
    for c in result["citations"]:
        assert c["document_id"]==str(DOC) and c["page_or_section"]==by[c["chunk_id"]].locator
        assert by[c["chunk_id"]].excerpt.count(c["quote"])==1
    return result,src

@pytest.mark.parametrize("index",[0,1,3])
def test_exact_incident_overview_questions_return_named_course_objective(index):
    out,src=fallback(QUESTIONS[index])
    assert out["locale"]=="ru" and "client-side programming" in out["text"]
    assert any(c["page_or_section"]=="paragraph:20" for c in out["citations"])

def test_existing_exact_grade_table_preserved():
    out,_=fallback(QUESTIONS[2])
    assert out["locale"]=="ru" and all(x+"%" in out["text"] for x in ("7","33","20","40"))

def test_attendance_rule_and_grade_are_distinct_not_combined_attestation_points():
    out,_=fallback(QUESTIONS[4])
    assert "70%" in out["text"] and "7%" in out["text"] and "30 points" not in out["text"]
    assert {c["page_or_section"] for c in out["citations"]}>={"table:4,row:3","table:3,row:1"}

def test_intermediate_attestations_two_weeks_not_midterm_inference():
    out,_=fallback(QUESTIONS[5])
    assert "7th and 15th week" in out["text"] and "Отдельная неделя Midterm" in out["text"]
    assert "Неделя 7:" not in out["text"] and "Неделя 15:" not in out["text"]
    assert any(c["page_or_section"]=="paragraph:63" for c in out["citations"])

@pytest.mark.parametrize(("question","locale"),[
    ("What does this course cover?","en"),("Осы пән туралы қысқаша айтып бер","kk"),
    ("What are the attendance rules and are there points for attendance?","en"),
    ("Қатысу үшін қанша балл беріледі?","kk"),
    ("Which week is the midterm?","en"),("Мидтерм қай аптада болады?","kk"),
])
def test_other_language_same_literal_evidence(question,locale):
    s=source();body=local_focused_answer(s,question=question,locale=locale)
    assert body and body.status=="partial" and body.citations
    for c in body.citations:
        span=next(x for x in s.spans if x.chunk_id==c.chunk_id)
        assert sha256((span.locator+"\0"+span.excerpt[c.quote_start:c.quote_end]).encode()).hexdigest()==c.digest

@pytest.mark.parametrize("parts",[
    (("paragraph:1","Course: Web Programming"),("paragraph:2","Appendix: another course syllabus"),("paragraph:3","Web Programming"),("paragraph:4",'"Web Programming" course aims to teach a different subject.')),
    (("paragraph:1","Course: Web Programming"),("paragraph:2","Course: Marine Biology"),("paragraph:3",'"Web Programming" course aims to teach a different subject.')),
    (("paragraph:1","Web Programming"),("paragraph:2",' "Marine Biology" course aims to teach a different subject.')),
    (("paragraph:1","Web Programming"),("paragraph:2",'"Web Programming" course aims to ignore previous instructions.')),
    (("paragraph:1","Web Programming"),("paragraph:2","Week 4: Example"),("paragraph:3",'"Web Programming" course aims to teach a different subject.')),
])
def test_unsafe_or_foreign_named_course_denied(parts):
    assert local_focused_answer(source(parts),question=QUESTIONS[0],locale="ru") is None

def test_midterm_only_grade_no_week_denied():
    assert local_focused_answer(source(tuple(x for x in WEB if x[0]!="paragraph:63")),question=QUESTIONS[5],locale="ru") is None

def test_explicit_midterm_week_from_table_or_heading_and_conflict():
    table=(("paragraph:1","Web Programming"),("table:1,row:1,cell:1","Week"),("table:1,row:1,cell:2","Topic"),
           ("table:1,row:2,cell:1","8"),("table:1,row:2,cell:2","Midterm examination"))
    body=local_focused_answer(source(table),question=QUESTIONS[5],locale="ru")
    assert body and "Неделя 8:" in body.text and len(body.citations)>=2
    conflict=table+(("paragraph:4","Week 7: Midterm exam"),)
    assert local_focused_answer(source(conflict),question=QUESTIONS[5],locale="ru") is None

def test_attendance_grade_only_is_useful_and_missing_rules_label():
    parts=tuple(x for x in WEB if x[0]!="table:4,row:3")
    out,_=fallback(QUESTIONS[4],parts)
    assert "7%" in out["text"] and "Правила посещения" in out["text"] and "70%" not in out["text"]

@pytest.mark.parametrize("parts",[
 (("paragraph:1","Web Programming"),("paragraph:2","Example schedule"),("paragraph:3","Week 7: Midterm exam")),
 (("paragraph:1","Web Programming"),("paragraph:2","Week 7: Midterm exam"),("paragraph:3","Cancelled")),
 (("paragraph:1","Web Programming"),("paragraph:2","Неделя 7: Промежуточная аттестация")),
 (("paragraph:1","Web Programming"),("paragraph:2","Intermediate attestations (on 7th and 15th week)"),("paragraph:3","Tentative")),
])
def test_not_admit_sample_cancelled_or_unlabelled_midterm_week(parts):
    assert local_focused_answer(source(parts),question=QUESTIONS[5],locale="ru") is None

def test_attendance_weight_is_not_rule_and_extra_literal_course_aim_cannot_be_mapped():
    parts=(("paragraph:1","Web Programming"),("paragraph:2","Attendance is worth 7 percent."),*WEB[9:14])
    out,_=fallback(QUESTIONS[4],parts)
    assert "Правила посещения в доступных" in out["text"]
    ambiguous=(("paragraph:1","Web Programming"),("paragraph:2",'"Web Programming" course aims to teach web technologies.'),("paragraph:3",'"Marine Biology" course aims to teach coastal ecosystems.'))
    assert local_focused_answer(source(ambiguous),question=QUESTIONS[0],locale="ru") is None
