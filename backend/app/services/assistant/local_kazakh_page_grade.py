"""Bounded, local-only literal assessment proof for Kazakh page text.

This is deliberately not a shared grading lexicon, a named-course/overview
classifier or native PDF extraction proof. It accepts only an explicitly
identified current course, its original typed aim, and a contiguous declared
course-grade block with independently coherent explicit percentages. It
never returns provider authority or a whole-syllabus completeness claim.
"""
from decimal import Decimal
from hashlib import sha256
import re
import time
from unicodedata import normalize

from .context import FullSyllabusContext
from .validate import (Citation, ValidatedAnswer, known_prompt_directive,
                       local_course_overview_scope_quote_safe)

_TITLE = re.compile(r"Пәннің атауы\s*:\s*(?P<title>[^:|;\r\n]{3,120})", re.I)
_OBJECTIVE = re.compile(r"Пәннің мақсаты\s*:\s*(?P<body>[^:|;\r\n]{12,180})", re.I)
_SYLLABUS = re.compile(r"Пән силлабусы\s*[:.]?", re.I)
_GRADE_HEAD = re.compile(r"(?:Пәнді бағалау|Пәннің бағалау жүйесі|Пәннің бағалау салмақтары)\s*[:.]?", re.I)
_WORD = r"[^\W\d_]+"
_TITLE_WORDS = re.compile(rf"{_WORD}(?:[ -]{_WORD}){{1,11}}", re.UNICODE)
_AIM = re.compile(rf"{_WORD}(?:\s+{_WORD}){{2,15}}\.", re.UNICODE)
_ACTIONS = frozenset(("салыстыру", "үйрену", "меңгеру", "талдау", "дамыту", "қалыптастыру",
                      "түсіну", "түсіндіру", "зерттеу", "қолдану", "жасау"))
# The source's role must be explicit; no blanket acceptance of arbitrary
# percentage words, local-language totals, or attendance as a weight.
_LABELS = {"зертханалық жұмыс":"lab", "зертханалық жұмыстар":"lab",
           "жоба":"project", "қорытынды емтихан":"exam"}
_TOTALS = frozenset(("барлығы", "жалпы", "жиыны"))
_THRESHOLD = frozenset(("қатысу талабы", "сабаққа қатысу талабы"))
_PERCENT_ROW = re.compile(r"(?P<label>[^\d%|:;\r\n]{2,70}?)\s+(?P<value>[0-9]{1,3}(?:[.,][0-9]{1,2})?)\s*%")
# Later/embedded role and identity statements cannot be passed off as inert
# front matter. In addition to the existing scope/identity/role guards we
# accept only short alphabetic front-matter literals, not numeric records,
# arbitrary secondary headings or instruction-like/negative statements.
_FRONT_ROLE = re.compile(
    r"\b(?:пән\w*|курс\w*|бағала\w*|баға\w*|балл\w*|ұпай\w*|кесте\w*|"
    r"жоба\w*|емтихан\w*|тапсырма\w*|зертхан\w*|қатысу\w*|талап\w*|"
    r"басқа|өзге|бөлек|алдыңғы|бұрын\w*|өткен|ескі|үлгі\w*|мысал\w*|"
    r"тек|ғана|емес|жой\w*|ауыстыр\w*|өзгер\w*|кейін\w*|жоғарыда|төменде|"
    r"бөлім\w*|қосымша\w*|модуль\w*|жаттығу\w*|архив\w*|анықтама\w*|"
    r"кредит\w*|семестр\w*|нұсқа\w*|қате\w*|жарамсыз\w*|"
    r"course|subject|syllabus|assessment|grading|grade|weights?|table|exam|project|"
    r"example|sample|other|another|previous|old|obsolete|only|not|"
    r"курс\w*|дисциплин\w*|силлабус\w*|оцен\w*|балл\w*|таблиц\w*|"
    r"экзамен\w*|проект\w*|пример\w*|друг\w*|предыдущ\w*|устарев\w*|не|только)\b", re.I)
_FRONT_CHARACTERS = re.compile(rf"{_WORD}(?:[\s,:.\-–—]+{_WORD}){{2,23}}[.]?")
_COPY = {
    "en":"Verified course assessment components in the original syllabus wording. The full grading policy is not established:",
    "ru":"Подтверждённые компоненты оценивания курса в формулировках оригинала. Полная система оценивания не подтверждена:",
    "kk":"Силлабустағы расталған бағалау компоненттері, түпнұсқа мәтінінде. Толық бағалау жүйесі расталмады:",
}


def _key(value):
    return " ".join(normalize("NFKC",value).casefold().split())


def _lines(span):
    for hit in re.finditer(r"[^\r\n]+",span.excerpt):
        raw=hit[0]; text=raw.strip()
        if text:
            start=hit.start()+len(raw)-len(raw.lstrip())
            yield text,start,start+len(text)


def _adjacent(span,lines):
    return all(re.fullmatch(r"[ \t]*\r?\n[ \t]*",span.excerpt[a[2]:b[1]])
               for a,b in zip(lines,lines[1:]))


def _inert_front(text):
    # Positive title and aim are proved separately. These bounded lines can
    # never serve as positive course/grade evidence or introduce a role.
    if (not 3<=len(text)<=180 or not _FRONT_CHARACTERS.fullmatch(text)
            or _FRONT_ROLE.search(text) or not local_course_overview_scope_quote_safe(text)):
        return False
    if ":" in text:
        head,sep,body=text.partition(":")
        return bool(sep and ":" not in body and 1<=len(head.split())<=4 and len(body.split())>=2)
    return text.endswith(".")


def local_kazakh_page_grade_answer(source,locale,course_title,*,scope,incomplete_fields=None):
    # One/two whole-page blocks, or the exact two-page native parser layout
    # with a single grade heading and consecutive percentage row chunks.
    # Never coalesce original chunks, stitch missing pages or infer a role
    # from row locators alone.
    from .local_focus import _current_scope
    from .local_natural_answer import source_conflict,broad_identity_clear
    from .local_course_root import (catalogue_identity_conflict,_blocked_grade_section,
        _adjacent_grade_role_conflict,_task_table_role,_NEGATED_GRADE_DECLARATION,_grade_heading)
    from .local_noncurrent_section import noncurrent_section_end
    from .local_legacy_grade_shape import recognizable_legacy_grade_layout
    if (type(source) is not FullSyllabusContext or source.coverage!="manifest_verified"
            or locale not in _COPY or type(course_title) is not str
            or source.utf8_bytes>8_000 or scope!=len(source.full_text)):
        return None
    spans=source.spans
    whole_pages=(len(spans) in (1,2)
                 and all(span.locator==f"page:{i+1}" for i,span in enumerate(spans)))
    # pdf_worker.native_units emits all percentage-ending lines as their
    # physical row locators, and the preceding nonnumeric heading as page:2.
    # Accept only this complete short shape: 2–3 weights, a total, optional
    # threshold. No skipped/duplicate/out-of-order rows or trailing records.
    native_rows=(5<=len(spans)<=7 and spans[0].locator=="page:1"
                 and spans[1].locator=="page:2"
                 and all(span.locator==f"page:2,row:{i}" for i,span in enumerate(spans[2:],2)))
    if not whole_pages and not native_rows:return None
    # Fail fast on the exact typed Kazakh root before additional scope work;
    # other language/layout readers retain their original path.
    front=source.spans[0]; first=tuple(_lines(front))
    prefix=1 if first and _SYLLABUS.fullmatch(first[0][0]) else 0
    if len(first)<prefix+2:return None
    title=_TITLE.fullmatch(first[prefix][0]); objective=_OBJECTIVE.fullmatch(first[prefix+1][0])
    if (not title or not objective or not _adjacent(front,first[:prefix+2])
            or not _TITLE_WORDS.fullmatch(title["title"].strip())
            or _FRONT_ROLE.search(title["title"]) or _key(title["title"])!=_key(course_title)
            or not _AIM.fullmatch(objective["body"].strip())
            or _key(objective["body"].strip().rstrip(".").split()[-1]) not in _ACTIONS
            or _FRONT_ROLE.search(objective["body"])
            or not all(local_course_overview_scope_quote_safe(line[0]) for line in first[:prefix+2])):
        return None
    if (_current_scope(source)!=scope or known_prompt_directive(source.full_text)
            or known_prompt_directive(normalize("NFKC",source.full_text))
            or catalogue_identity_conflict(source) or source_conflict(source)
            or not broad_identity_clear(source,course_title) or recognizable_legacy_grade_layout(source)
            or _blocked_grade_section(source.full_text)):
        return None
    deadline=time.monotonic()+.3
    if noncurrent_section_end(source,len(source.full_text),lambda:time.monotonic()<deadline)!=len(source.full_text):
        return None
    original=tuple(line.strip() for line in source.full_text.splitlines() if line.strip())
    if any(_task_table_role(line) or _NEGATED_GRADE_DECLARATION.match(_grade_heading(line))
           for line in (*original,*(a+" "+b for a,b in zip(original,original[1:])))):
        return None
    # A unique declared grade block must be in the first page after the
    # positive front matter, or start the immediately following page.
    if native_rows:
        prior=first[prefix+2:]; grade=spans[1]
        # The original normalized parser emits a one-line heading and each
        # full one-line percentage chunk, not a multi-line row or a fragment.
        if (grade.excerpt!=" ".join(grade.excerpt.split())
                or not _GRADE_HEAD.fullmatch(grade.excerpt)):return None
        if any(len(span.excerpt)>=160 or span.excerpt!=" ".join(span.excerpt.split())
               or not _PERCENT_ROW.fullmatch(span.excerpt) for span in spans[2:]):
            return None
        block=((grade,grade.excerpt,0,len(grade.excerpt)),
               *((span,span.excerpt,0,len(span.excerpt)) for span in spans[2:]))
    else:
        if len(spans)==2:
            prior=first[prefix+2:]; grade=spans[1]; lines=tuple(_lines(grade))
        else:
            grade=front; tail=first[prefix+2:]
            heads=[i for i,line in enumerate(tail) if _GRADE_HEAD.fullmatch(line[0])]
            if len(heads)!=1:return None
            prior=tail[:heads[0]]; lines=tail[heads[0]:]
        if not _adjacent(grade,lines):return None
        block=tuple((grade,*line) for line in lines)
    if (len(prior)>8 or any(not _inert_front(line[0]) for line in prior)
            or len(block)<4 or not _GRADE_HEAD.fullmatch(block[0][1])):
        return None
    # Exactly one original total after 2+ distinct current categories. A
    # following single attendance *threshold* is separate policy evidence;
    # it cannot be used as a component or fill a missing percentage.
    seen=set(); components=[]; total=Decimal(0); declared=False; policy=False
    for span,text,start,end in block[1:]:
        m=_PERCENT_ROW.fullmatch(text)
        if not m or not local_course_overview_scope_quote_safe(text):return None
        label=_key(m["label"]); value=Decimal(m["value"].replace(",","."))
        if label in _LABELS:
            key=_LABELS[label]
            if declared or policy or key in seen or not 0<value<100:return None
            seen.add(key); total+=value; components.append((m["label"].strip(),m["value"],span,start,end))
        elif label in _TOTALS:
            if declared or policy or len(components)<2 or total!=value or value!=100:return None
            declared=True
        elif label in _THRESHOLD:
            if not declared or policy or not 0<=value<=100:return None
            policy=True
        else:return None
    if not declared or total!=100 or not 2<=len(components)<=len(_LABELS):return None
    last_span,last_end=components[-1][2],components[-1][4]
    if last_span.start+last_end>scope or _adjacent_grade_role_conflict(source,last_span.start+last_end):
        return None
    # Native rows retain independent original chunk IDs, locators, offsets
    # and hashes. Whole-page proof retains its original single literal quote.
    bounds=(tuple((span,start,end) for _,_,span,start,end in components)
            if native_rows else ((grade,block[0][2],last_end),))
    citations=[]
    for span,begin,end in bounds:
        quote=span.excerpt[begin:end]
        if (not local_course_overview_scope_quote_safe(quote) or span.excerpt.count(quote)!=1
                or span.start+end>scope):
            return None
        citations.append(Citation(span.chunk_id,span.locator,begin,end,
                                  sha256((span.locator+"\0"+quote).encode()).hexdigest()))
    rows=[f"{label} — {value}% [{i if native_rows else 1}]"
          for i,(label,value,_,_,_) in enumerate(components,1)]
    # A literal explicit sum is proved here, not complete course-policy
    # authority. Preserve the existing conservative partial semantics.
    if incomplete_fields is not None:incomplete_fields.add("grading")
    return ValidatedAnswer("partial","grounded",_COPY[locale]+"\n"+"\n".join(rows),tuple(citations))
