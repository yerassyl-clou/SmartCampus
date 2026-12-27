"""Narrow first-party exact-source answers for common selected-syllabus questions.

No inference, translation, external routing, billing, or persistence here.
Callers must have a freshly assembled owner-bound, complete text manifest.
The output contains only literal verified source snippets or the existing
structured table parser's evidence-bound value, honestly labelled partial.
"""
from dataclasses import dataclass
from hashlib import sha256
import re
from unicodedata import normalize

from .context import FullSyllabusContext
from .validate import (
    Citation, ValidatedAnswer, _focused_stale_section, _FOCUSED_SCOPE_VETO,
    _FOCUSED_HEADING_FORMAT, _LOCAL_OVERVIEW_ALTERNATE_COURSE,
    _LOCAL_OVERVIEW_OTHER_SYLLABUS, _LOCAL_OVERVIEW_TITLE,
    _safe_quote_for_text, local_course_overview_scope_end, local_course_overview_excerpt,
    local_course_overview_scope_quote_safe,
)
from ..course_facts import week_topics
from ..course_overview import overview as structured_overview
from ..grading import grades
from ..syllabus_evidence import passages

# Finite selected-course intents. No named courses, arbitrary compound
# questions, scoring of a student, translation, or inferred assessment week.
_REQUESTS = {
    "ru": {
        "overview": ("привет, что ты можешь вкратце сказать о предмете", "что ты можешь вкратце сказать о предмете",
                     "что проходит этот предмет", "что изучается в этом предмете", "о чем этот предмет",
                     "о чём этот предмет", "расскажи об этом предмете", "кратко расскажи о предмете",
                     "расскажи о содержании курса", "расскажите о содержании курса", "о чём этот курс", "о чем этот курс",
                     "привет, о чём этот курс", "привет, о чем этот курс", "сделай краткое содержание силлабуса"),
        "topics": ("какие темы изучает предмет", "какие темы изучаются в этом предмете", "какие темы изучаются на этом курсе",
                   "какие темы проходят на этом курсе", "какие темы проходит этот предмет", "какие темы в этом курсе"),
        "attendance": ("какие правила посещения и есть ли за это баллы", "какие правила посещения и сколько за это баллов",
                       "какие правила посещаемости и сколько за это баллов", "как оценивается посещаемость",
                       "сколько баллов за посещение", "сколько баллов за посещаемость",
                       "правила посещения и баллы", "правила посещаемости", "какие правила посещения"),
        "midterm": ("на какой неделе будет мидтерм", "на какой неделе мидтерм",
                    "на какой неделе будет midterm", "на какой неделе midterm",
                    "на какой неделе проводится мидтерм", "на какой неделе будет промежуточный экзамен"),
    },
    "en": {
        "overview": ("what is this course about","what is the course about","what is covered in this course",
                     "tell me about the content of this course","summarize this course","summarize the syllabus",
                     "what can you briefly tell me about this course","hi, what can you briefly tell me about this course",
                     "what does this course cover", "briefly describe this course"),
        "topics": ("what topics does this course cover","what topics are covered in this course","what topics are taught in this course",
                   "what topics are studied in this subject"),
        "attendance": ("what are the attendance rules and are there points for attendance",
                       "what are the attendance rules and are there points for it",
                       "what are the attendance rules and how many points are awarded",
                       "attendance rules and points","how is attendance graded","how many points for attendance","what are the attendance rules"),
        "midterm": ("which week is the midterm","what week is the midterm","which week will the midterm be",
                    "which week is the midterm exam","what week is the midterm exam"),
    },
    "kk": {
        "overview": ("бұл пән не туралы","бұл курс не туралы","бұл пәннің мазмұнын айтып бер","пән не туралы",
                     "осы пән туралы қысқаша айтып бер","осы пәнде не оқытылады","бұл пәнде не оқытылады"),
        "topics": ("осы пәнде қандай тақырыптар оқытылады","бұл пән қандай тақырыптарды қамтиды","пәнде қандай тақырыптар бар"),
        "attendance": ("қатысу ережелері қандай және ол үшін балл бар ма","сабаққа қатысу ережелері қандай және ол үшін балл бар ма",
                       "қатысу үшін қанша балл беріледі","қатысу ережелері мен баллдар","сабаққа қатысу ережелері қандай"),
        "midterm": ("мидтерм қай аптада болады","midterm қай аптада болады","аралық бақылау қай аптада болады","қай аптада мидтерм болады"),
    },
}

def focused_kind(question: str, locale: str) -> str | None:
    key = " ".join(question.casefold().split()).rstrip(".?!")
    return next((kind for kind, forms in _REQUESTS.get(locale, {}).items() if key in forms), None)


# Root-scope metadata gate. Week/module sections may occur in a valid course
# schedule; foreign/obsolete syllabus and appendices cannot provide course
# evidence. In addition to the prior overview scope proof, check all explicit
# document titles and stop before general appendices/examples for policies.
_APPENDIX = re.compile(r"^(?:appendix|annex|supplement|example|sample|illustration|reference schedule|prior semester|previous semester|previous term|draft schedule|old schedule|пример|приложение|образец|предыдущий семестр|қосымша|үлгі)\b", re.I)
# A compact/unlabelled course identifier is itself a scope boundary once
# a different current course has been established. Recognize both merged
# title lines and split code/title cells; never let the next page silently
# reopen the root course. Ordinary numbered week rows are not course codes.
_COURSE_CODE_HEAD = re.compile(
    r"^(?P<letters>[a-z]{2,10})[ \t|-]*(?P<num>\d{2,4})(?P<suffix>[a-z]?)"
    r"(?:\s*(?:[|:–—-]\s*|\s+)(?P<title>[^\r\n]{1,100}))?$", re.I)
_COURSE_CODE_LABEL = re.compile(
    r"^(?:course code|subject code|discipline code|код (?:курса|дисциплины|предмета)|пән коды)\s*"
    r"(?:(?:[:|–—-])\s*(?P<value>[^\r\n]+))?$",re.I)
_NOT_COURSE_CODE = frozenset(("lab","lesson","week","unit","module","chapter","section","page","lecture",
                              "table","row","assignment","exercise","tutorial","ects","credits","year","term",
                              "semester","grade","class","group","room","office","building","topic","total","sum","overall","maximum","minimum","result","marks","percent","percentage","pass",
                              "attendance","activity","quiz","quizzes","midterm","endterm","final","exam","score","weight","point","points","course","subject","labs"))
_SUBORDINATE_HEAD = re.compile(
    r"^(?:lab(?:oratory)?|module|lesson|unit|assignment|exercise|tutorial|семинар|модуль|"
    r"задани[ея]|лабораторн\w*|зертхан\w*|тапсырма)\s*[-#№|:]?\s*\d{1,3}"
    r"(?:[.)]|\s*(?:[|:–—-]|\s)\s*[^\r\n]{0,120})?$",re.I)

def _code_header(line):
    # Native assessment cells may flatten to "Project | 35". The
    # existing course-code regex treats that as PROJECT35, cutting off
    # otherwise verified adjacent grade rows. A known exact assessment
    # label + pipe + numeric value is not a course identifier. Existing
    # exact academic-category labels (e.g. Essay, Homework) may be a row
    # of hours/activities rather than assessment percentages. This is
    # identity-only, not permission to infer the unit or grading. Unknown
    # labels and any trailing title still pass the original code scanner.
    from ..grading import CATEGORY,_GRADE_LABELS
    if row:=re.fullmatch(r"([^|]+)\s*\|\s*[0-9]+(?:[.,][0-9]+)?\s*%?",line):
        label=row[1].strip().casefold()
        if (label in _GRADE_LABELS
                or re.fullmatch(r"[^\W\d_]+",label) and CATEGORY.fullmatch(label)
                or re.fullmatch(r"(?:lectures?|seminars?|tutorials?|practicals?)",label)):
            return None
    m=_COURSE_CODE_HEAD.fullmatch(line)
    if not m or m["letters"].casefold() in _NOT_COURSE_CODE:
        return None
    name=(m["title"] or "").strip().casefold()
    if name and not re.search(r"[^\W\d_]",name):return None
    return (m["letters"].casefold()+m["num"]+m["suffix"].casefold(),name)

_TITLE_CELL = re.compile(r"^(?:course (?:name|title)|discipline name|subject (?:name|title)|название (?:курса|дисциплины|предмета)|(?:пәннің|курстың) атауы)[: ]*$", re.I)
_COURSE_HEADER = re.compile(
    r"^(?P<label>(?:course|subject|discipline) (?:description|overview|objective(?:s)?|aim(?:s)?(?: and objectives)?|outcomes?)"
    r"|(?:short|brief) description of (?:the )?(?:course|subject|discipline)"
    r"|(?:aim|objective(?:s)?|description) of (?:the )?(?:course|subject|discipline)"
    r"|(?:краткое )?описание (?:курса|дисциплины|предмета)|цел[ьи] (?:курса|дисциплины|предмета)"
    r"|(?:пәннің|курстың) (?:қысқаша )?(?:сипаттамасы|мақсаты|оқу нәтижелері))"
    r"\s*(?:(?:[:–—|])\s*(?P<body>.*))?$", re.I)
_ATTENDANCE = r"(?:attendance(?: and participation)?|посещение(?: занятий)?|посещаемость|сабаққа қатысу|қатысу)"
_ATTENDANCE_GRADE = re.compile(rf"^{_ATTENDANCE}\s*[|:—–-]\s*(\d{{1,3}}(?:[.,]\d{{1,3}})?)(?:\s*(?:%|points?|балл\w*|ұпай\w*))?\s*$",re.I)
_ATTENDANCE_FACT = re.compile(rf"^{_ATTENDANCE}\s+—\s+([0-9]+(?:[.,][0-9]+)?)(?:%|\s+points?)$",re.I)
_ATTENDANCE_POLICY = re.compile(rf"^(?:\d{{1,3}}[.)]?\s*\|\s*)?(?:{_ATTENDANCE}\s+(?:policy|rules?|requirements?)\s*[:–—]|(?:правила|требования)\s+(?:посещения|посещаемости)\s*[:–—]|"
                                r"(?:сабаққа қатысу|қатысу)\s+(?:ережелері|талаптары)\s*[:–—]|"
                                rf"{_ATTENDANCE}\s+(?:is\s+(?:mandatory|required|compulsory|obligatory)|must be|requires|mandatory|required|обязательно|обязательн\w*|міндетті)\b)",re.I)
# Explicit named current-course objective in front matter. A repeated
# standalone title in the SAME initial selected source is independently
# required; a foreign named course, unlike a label, is never guessed.
_NAMED_OVERVIEW = re.compile(r'^(?P<name>["“«][^"“”«»\r\n]{2,100}["”»])\s+(?:course|subject)\s+(?:aims? to|is designed to|introduces|covers)\s+[^\r\n]{14,}$',re.I)
_ATTESTATIONS = re.compile(r"^Intermediate attestations?\s*\(\s*on\s+([1-9]\d?)(?:st|nd|rd|th)\s+and\s+([1-9]\d?)(?:st|nd|rd|th)\s+weeks?\s*\)",re.I)
_MIDTERM_COMBINED = re.compile(r"^(?:quiz+es\s+and\s+)?mid[ -]?term\s*[/&]\s*end[ -]?term\s*\|\s*\d{1,3}\s*%$",re.I)
_MIDTERM = re.compile(r"^(?:mid[ -]?term(?:\s+(?:exam(?:ination)?|assessment|test))?|мидтерм)\s*[.!]?$",re.I)
# Explicit independent week+event statement; no numeric implication from a
# quota, term schedule, exam weight, nearby arbitrary week or date.
_EXPLICIT_MIDTERM = re.compile(r"^(?:week\s*(\d{1,2})|недел[яи]\s*(\d{1,2})|(\d{1,2})[- ]?апта)\s*[:.–—-]\s*(.+)$",re.I)

def _rows(source):
    return [dict(document_id=str(source.document_id),chunk_id=str(s.chunk_id),page_or_section=s.locator,quote=s.excerpt)
            for s in source.spans]

def _current_scope(source,*,contact_column=False):
    if not isinstance(source,FullSyllabusContext) or source.coverage!="manifest_verified" or _focused_stale_section(source.full_text):
        return None
    previous=""; previous_start=0; titles=set(); codes=set(); pending=False
    pending_code=None; established=False; content_seen=False; boundary=len(source.full_text); offset=0
    for raw in source.full_text.splitlines(keepends=True):
        start=offset; offset+=len(raw)
        # Normalize only for structural veto, never output transformed bytes.
        line=" ".join(_FOCUSED_HEADING_FORMAT.sub("",normalize("NFKC",raw)).casefold().split())
        if not line: continue
        joined=(previous+" "+line).strip()
        if (_LOCAL_OVERVIEW_OTHER_SYLLABUS.match(line)
                or previous and _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(joined)):
            return None
        if _APPENDIX.match(line) or _SUBORDINATE_HEAD.fullmatch(line):
            boundary=min(boundary,start)
        elif previous and _SUBORDINATE_HEAD.fullmatch(joined):
            boundary=min(boundary,previous_start)
        # Split code/title rows can have the acronym and digits in separate
        # original chunks; recognize the joined structural identifier while
        # retaining the first line's actual boundary offset.
        standalone=_code_header(line)
        # An instructor handle in the contact column can resemble a second
        # course code. Only the explicit PDF grade proof uses this distinction.
        if (contact_column and standalone and not standalone[1] and start<1200
                and line.islower() and re.fullmatch(r"[a-z]{4,10}\d{2,4}",raw.strip())
                and "contact information" in source.full_text[:start].casefold()
                and re.match(r"contact me\s+here 24/7\s+[\w.+-]+@[\w.-]+\.[a-z]{2,}\s+course duration:",
                             source.full_text[offset:],re.I)):
            standalone=None
        split=(_code_header(joined) if not standalone and previous and
               re.fullmatch(r"[a-z]{2,10}",previous) and re.match(r"^\d{2,4}",line) else None)
        h=standalone or split; code_start=start if standalone else previous_start
        previous,previous_start=line,start
        title=_LOCAL_OVERVIEW_TITLE.fullmatch(line)
        code_label=_COURSE_CODE_LABEL.fullmatch(line)
        code_value=(code_label["value"] or "") if code_label else None
        if pending:
            if title or _COURSE_HEADER.fullmatch(line) or not local_course_overview_scope_quote_safe(raw):
                return None
            titles.add(line);pending=False;established=True
            if named_code:=_code_header(line):codes.add(named_code[0])
            continue
        if title:
            if title["title"]:
                name=title["title"];titles.add(name);established=True
                if named_code:=_code_header(name):codes.add(named_code[0])
            else: pending=True
        elif _TITLE_CELL.fullmatch(line):
            pending=True
        elif code_label:
            if not code_value:pending_code=start
            elif explicit_code:=_code_header(code_value):
                if (codes and explicit_code[0] not in codes
                        or not codes and content_seen):boundary=min(boundary,start)
                else:codes.add(explicit_code[0])
            elif content_seen:
                boundary=min(boundary,start)
        elif pending_code is not None:
            if h:
                if (codes and h[0] not in codes
                        or not codes and content_seen):boundary=min(boundary,pending_code,code_start)
                else:codes.add(h[0])
            elif content_seen:
                boundary=min(boundary,pending_code)
            # A root metadata label followed by numeric or non-code ID
            # supplies no positive title/identity proof, and no later scope
            # reopening. It is not a fabricated course code.
            pending_code=None
        elif h:
            code,name=h
            named_titles={t for t in titles if _code_header(t) is None}
            if (codes and code not in codes
                or not codes and established and (not name or name not in named_titles)
                or name and named_titles and name not in named_titles):
                boundary=min(boundary,code_start)
            else:codes.add(code)
        if len(titles)>1:return None
        if len(codes)>1:return None
        if (_COURSE_HEADER.fullmatch(line) or _NAMED_OVERVIEW.fullmatch(line)
                or _ATTENDANCE_GRADE.fullmatch(line) or _ATTENDANCE_POLICY.match(line)
                or _EXPLICIT_MIDTERM.fullmatch(line) or _ATTESTATIONS.match(line)):
            established=True;content_seen=True
    return None if pending else boundary


@dataclass(frozen=True)
class _Candidate:
    text: str
    refs: tuple[dict,...]
    field: str

def _safe_ref(source, ref, by_id, end):
    try:
        i,span=by_id[ref["chunk_id"]];quote=ref["quote"]
        if (ref["document_id"]!=str(source.document_id) or ref["page_or_section"]!=span.locator
                or not 1<=len(quote)<=800 or span.excerpt.count(quote)!=1
                or not local_course_overview_scope_quote_safe(quote)
                or _FOCUSED_HEADING_FORMAT.search(quote)):
            return None
        start=span.excerpt.index(quote);stop=start+len(quote)
        if span.start+stop>end:return None
        return i,start,stop
    except (KeyError,TypeError,ValueError):
        return None

def _overview(source,blocks,scope):
    boundary=local_course_overview_scope_end(source)
    if boundary is None:return []
    end=min(boundary,scope)
    by_id={str(s.chunk_id):(i,s) for i,s in enumerate(source.spans)}
    # Keep exactly the previously reviewed structured and first-span
    # literal proofs; do not allow an unscoped singular objective on a
    # later page or after an arbitrary lab/example heading.
    old=[]
    for fact in structured_overview(blocks,"","",False):
        refs=tuple(ref for evidence in fact.evidence for ref in evidence.refs)
        if refs and all(_safe_ref(source,r,by_id,end) is not None for r in refs):
            old.append(_Candidate(fact.text,refs,"overview"))
    if old:return old[:2]
    literal=local_course_overview_excerpt(source)
    if literal:
        i,quote=literal; ref=dict(_rows(source)[i],quote=quote)
        if _safe_ref(source,ref,by_id,end) is not None:
            return [_Candidate("«"+quote+"»",(ref,),"overview")]

    # The observed real Web syllabus has a NAMED course aim in an ordinary
    # early paragraph rather than a header. Repeated matching standalone
    # title in the SAME current source is positive identification. This is
    # narrowly different from accepting an arbitrary later Course objective.
    named=[]; named_titles=set();flat=[]
    subordinate=re.compile(r"^(?:purpose|objective|overview|description|context|title) of (?:the )?(?:lab|laboratory|module|assignment|lesson|week)\b",re.I)
    offset=0
    for raw in source.full_text.splitlines(keepends=True):
        if subordinate.match(_FOCUSED_HEADING_FORMAT.sub("",normalize("NFKC",raw.strip()))):
            end=min(end,offset)
        offset+=len(raw)
    for part in blocks:
        for mm in re.finditer(r"[^\r\n]+",part.text):
            line=mm[0].strip()
            refs=tuple(part.excerpt(*mm.span()).refs)
            if not line or not refs or any(_safe_ref(source,r,by_id,end) is None for r in refs):continue
            h=_NAMED_OVERVIEW.fullmatch(line)
            if h:
                name=h["name"][1:-1].strip().casefold()
                named_titles.add(name)
                observed=[(prior,prior_refs) for prior,prior_refs in flat if prior.casefold()==name]
                explicit=[title["title"].casefold() for prior,_ in flat if (title:=_LOCAL_OVERVIEW_TITLE.fullmatch(prior)) and title["title"]]
                if observed and (not explicit or set(explicit)=={name}) and len(line)<=600:
                    named.append((name,_Candidate("«"+line+"»",observed[0][1]+refs,"overview")))
            if len(flat)<30:flat.append((line,refs))
    if len(named)==1 and len(named_titles)==1:return [named[0][1]]
    return []

def _table_grade(source,blocks,scope):
    facts,_=grades(blocks,False,calculation=False)
    selected=[(f,m) for f in facts if (m:=_ATTENDANCE_FACT.fullmatch(f.text))]
    if len(selected)!=1:return []
    fact,match=selected[0]
    # A second distinct explicitly labelled row is not reconciled silently.
    value=match[1].replace(",",".")
    for part in blocks:
        for raw in part.text.splitlines():
            if (m:=_ATTENDANCE_GRADE.fullmatch(raw.strip())) and m[1].replace(",",".")!=value:
                return []
    refs=tuple(ref for evidence in fact.evidence for ref in evidence.refs)
    by_id={str(s.chunk_id):(i,s) for i,s in enumerate(source.spans)}
    if not refs or any(_safe_ref(source,r,by_id,scope) is None for r in refs):return []
    return [_Candidate(fact.text,refs,"points")]

def _attendance_policy(source,blocks,scope):
    by_id={str(s.chunk_id):(i,s) for i,s in enumerate(source.spans)}
    found=[]
    for part in blocks:
        for m in re.finditer(r"[^\r\n]+",part.text):
            line=m[0].strip()
            if not _ATTENDANCE_POLICY.match(line) or not 24<=len(line)<=600:continue
            if not local_course_overview_scope_quote_safe(line):continue
            passage=part.excerpt(*m.span())
            refs=tuple(passage.refs)
            if refs and all(_safe_ref(source,r,by_id,scope) is not None for r in refs):
                found.append(_Candidate("«"+line+"»",refs,"rules"))
    # One positively located rule. Do not silently select conflicting policies.
    return found if len(found)==1 else []

_SCHEDULE_VETO = re.compile(r"\b(?:cancel(?:led|ed)|postponed|rescheduled|tentative|provisional|may change|sample|example|mock|preparation|review only|"
                            r"отмен[её]н\w*|перенес[её]н\w*|предварительн\w*|может измениться|пример|образец|жобалық|үлгі)\b",re.I)

def _schedule_ref_clear(source,ref,by_id):
    i,span=by_id[ref["chunk_id"]]; quote=ref["quote"]; a=span.start+span.excerpt.index(quote);b=a+len(quote)
    text=source.full_text
    start=text.rfind("\n",0,a)+1;end=text.find("\n",b)
    if end<0:end=len(text)
    # Inspect whole matching line plus immediately adjacent stored lines;
    # a separate cancellation or example heading is not a valid schedule.
    before_start=text.rfind("\n",0,max(0,start-1))+1
    after_end=text.find("\n",end+1)
    if after_end<0:after_end=len(text)
    nearby=normalize("NFKC",text[before_start:after_end])
    return _safe_quote_for_text(nearby) and not (_SCHEDULE_VETO.search(nearby) or _FOCUSED_SCOPE_VETO.search(" ".join(nearby.casefold().split())))

def _week_rows(source,blocks,scope,*,midterm):
    by_id={str(s.chunk_id):(i,s) for i,s in enumerate(source.spans)}
    found=[]
    # Reuse the same-table header/row proof, including per-cell DOCX
    # locators. A grade row with no week header can never supply a week.
    for week in range(1,53):
        facts=week_topics(blocks,week)
        # A repeated/conflicting topic is not one verified schedule row.
        if len(facts)!=1:continue
        for fact in facts:
            if midterm and not _MIDTERM.fullmatch(fact.text):continue
            refs=tuple(ref for evidence in fact.evidence for ref in evidence.refs)
            if not refs or any(_safe_ref(source,r,by_id,scope) is None or not _schedule_ref_clear(source,r,by_id) for r in refs):continue
            found.append((week,_Candidate(f"{week}: «{fact.text}»",refs,"midterm" if midterm else "topics")))
            if not midterm and len(found)>=3:return [c for _,c in found]
    if midterm:
        # Also accept a literal explicit week+midterm heading in RU/KK or
        # EN. Distinct weeks deny the answer rather than guessing the first.
        for part in blocks:
            for m in re.finditer(r"[^\r\n]+",part.text):
                if not (h:=_EXPLICIT_MIDTERM.fullmatch(m[0].strip())) or not _MIDTERM.fullmatch(h[4]):continue
                week=int(h[1] or h[2] or h[3])
                if not 1<=week<=52:continue
                refs=tuple(part.excerpt(*m.span()).refs)
                if refs and all(_safe_ref(source,r,by_id,scope) is not None and _schedule_ref_clear(source,r,by_id) for r in refs):
                    found.append((week,_Candidate(f"{week}: «{h[4]}»",refs,"midterm")))
        if len({w for w,_ in found})!=1:return []
        return [found[0][1]]
    return [c for _,c in found]


def _intermediate_schedule(source,blocks,scope):
    by_id={str(s.chunk_id):(i,s) for i,s in enumerate(source.spans)}
    schedule=[];combined=[]
    for part in blocks:
        for m in re.finditer(r"[^\r\n]+",part.text):
            line=m[0].strip()
            if h:=_ATTESTATIONS.match(line):
                if not 1<=int(h[1])<int(h[2])<=52 or not local_course_overview_scope_quote_safe(line):continue
                start=m.start()+len(m[0])-len(m[0].lstrip())
                snippet=part.excerpt(start,start+len(h[0]))
                refs=tuple(snippet.refs)
                if (refs and local_course_overview_scope_quote_safe(h[0])
                        and all(_safe_ref(source,r,by_id,scope) is not None and _schedule_ref_clear(source,r,by_id) for r in refs)):
                    schedule.append(_Candidate("«"+h[0]+"»",refs,"intermediate"))
            elif _MIDTERM_COMBINED.fullmatch(line):
                refs=tuple(part.excerpt(*m.span()).refs)
                if refs and all(_safe_ref(source,r,by_id,scope) is not None for r in refs):
                    combined.append(_Candidate("«"+line+"»",refs,"combined"))
    # We can report the named attestations, never map first attestation to
    # Midterm without an explicit source. The combined grade row is optional
    # separate information, not a week or standalone exam percentage.
    if len(schedule)==1:return schedule+(combined if len(combined)==1 else [])
    return []


_COPY={
 "ru":dict(overview="О содержании курса — точные выдержки:",topics="Темы, которые удалось подтвердить:",attendance="Сведения о посещении из силлабуса:",midterm="Подтверждённая неделя Midterm:",week="Неделя",rules="Правила посещения в доступных подтверждённых фрагментах не найдены.",points="Баллы за посещение в доступных подтверждённых фрагментах не найдены."),
 "en":dict(overview="Exact excerpts about the course:",topics="Topics confirmed in the syllabus:",attendance="Attendance information from the syllabus:",midterm="Confirmed midterm week:",week="Week",rules="Attendance rules could not be confirmed in the available evidence.",points="Attendance points could not be confirmed in the available evidence."),
 "kk":dict(overview="Пән туралы нақты үзінділер:",topics="Силлабуста расталған тақырыптар:",attendance="Силлабустағы қатысу туралы мәліметтер:",midterm="Аралық бақылаудың расталған аптасы:",week="Апта",rules="Қолжетімді үзінділерден қатысу ережелері расталмады.",points="Қолжетімді үзінділерден қатысу балдары расталмады."),
}

def local_focused_answer(source: FullSyllabusContext, *, question: str, locale: str) -> ValidatedAnswer | None:
    kind=focused_kind(question,locale)
    if kind is None or not _safe_quote_for_text(question):return None
    scope=_current_scope(source)
    if scope is None:return None
    rows=_rows(source);blocks=list(passages(rows))
    if kind=="overview": candidates=_overview(source,blocks,scope)
    elif kind=="topics": candidates=_week_rows(source,blocks,scope,midterm=False) or _overview(source,blocks,scope)
    elif kind=="attendance": candidates=_attendance_policy(source,blocks,scope)+_table_grade(source,blocks,scope)
    else:candidates=_week_rows(source,blocks,scope,midterm=True) or _intermediate_schedule(source,blocks,scope)
    if not candidates:return None
    by_id={str(s.chunk_id):(i,s) for i,s in enumerate(source.spans)}
    used={}; output=[];fields=set();copy=_COPY[locale]
    for candidate in candidates:
        ranges=[_safe_ref(source,r,by_id,scope) for r in candidate.refs]
        if not ranges or any(r is None for r in ranges):continue
        trial=dict(used)
        indexes=[]
        for i,start,end in ranges:
            if i in trial:
                ordinal,a,b=trial[i]; start=min(a,start);end=max(b,end)
            else:ordinal=len(trial)+1
            quote=source.spans[i].excerpt[start:end]
            if len(quote)>800 or not local_course_overview_scope_quote_safe(quote) or source.spans[i].excerpt.count(quote)!=1:break
            trial[i]=(ordinal,start,end)
            if ordinal not in indexes:indexes.append(ordinal)
        else:
            if len(trial)>8:continue
            used=trial;fields.add(candidate.field)
            prefix=copy["week"]+" " if candidate.field in ("topics","midterm") else ""
            output.append(prefix+candidate.text+" "+"".join(f"[{n}]" for n in indexes))
    if not output:return None
    if kind=="midterm" and "midterm" not in fields:
        if "intermediate" not in fields:return None
        output.append({
          "ru":"Это недели промежуточных аттестаций. Отдельная неделя Midterm в подтверждённом тексте не указана; нельзя автоматически отождествить первую аттестацию с Midterm.",
          "en":"These are intermediate assessment weeks. The quoted evidence does not name a separate Midterm week; do not assume the first assessment is Midterm.",
          "kk":"Бұл аралық аттестация апталары. Midterm аптасы бөлек көрсетілмеген; бірінші аттестацияны Midterm деп автоматты түрде есептей алмаймыз.",
        }[locale])
        copy=dict(copy,midterm={"ru":"Что удалось подтвердить о промежуточных аттестациях:","en":"What the syllabus confirms about intermediate assessments:","kk":"Аралық аттестациялар туралы расталған мәлімет:"}[locale])
    if kind=="topics":
        # An objective excerpt can help, but is not a verified list of
        # schedule topics. A bounded schedule sample is not exhaustive.
        if "topics" not in fields:
            copy=dict(copy,topics={
                "en":"Relevant course description (full topic list not verified):",
                "ru":"Сведения о содержании курса (полный список тем не подтверждён):",
                "kk":"Пәннің мазмұны туралы үзінді (тақырыптардың толық тізімі расталмады):",
            }[locale])
        else:
            output.append({"en":"These are confirmed examples from the schedule, not a complete list.",
                           "ru":"Это подтверждённые примеры из расписания, а не полный список.",
                           "kk":"Бұл кестедегі расталған мысалдар, толық тізім емес."}[locale])
    if kind=="attendance":
        for field in ("rules","points"):
            if field not in fields:output.append(copy[field])
    citations=[]
    for i,(_,start,end) in used.items():
        span=source.spans[i];quote=span.excerpt[start:end]
        citations.append(Citation(span.chunk_id,span.locator,start,end,sha256((span.locator+"\0"+quote).encode()).hexdigest()))
    return ValidatedAnswer("partial","grounded",copy[kind]+"\n"+"\n".join(output),tuple(citations))
