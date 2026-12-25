"""First-party literal excerpt search for a *partial* PDF OCR receipt.

Never construct FullSyllabusContext, ordinary chunks, deadline suggestions,
message receipts or AI prompts from these data. Missing pages remain missing.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
import time
from uuid import UUID

from .assistant import validate as v
from .assistant.local_natural_intents import natural_intent
from .course_overview import _matches

_HEX = re.compile(r"[a-f0-9]{64}")
_LOCATOR = re.compile(r"page:([1-9][0-9]{0,2})(?:,row:[1-9][0-9]{0,5})?")
_MAX_SCAN_BYTES=256*1024
_MAX_SECONDS=.35
_MAX_CITES=3
_MAX_QUOTE=500


def _digest(values):
    return sha256(json.dumps(values,ensure_ascii=False,separators=(",",":"),sort_keys=True).encode("utf-8")).hexdigest()


def _coverage(page_count,missing):
    return (type(page_count) is int and 2<=page_count<=500 and type(missing) is list
            and 1<=len(missing)<page_count and all(type(p) is int and 1<=p<=page_count for p in missing)
            and missing==sorted(set(missing)))


def receipt_version(document_id, intent_id, source_sha, page_count, missing, chunks_sha):
    """Opaque version of one worker-completed, *incomplete* PDF manifest.

    chunks_sha is computed in the same SQL read over the exact ordered JSONB
    chunks, not client-supplied. Native runtime cannot update the table and
    replacement/discard invalidates the old intent; additionally a same-header
    changed chunk list invalidates all old quote receipts. Not Ready proof.
    """
    if (not _coverage(page_count,missing) or any(type(pin) is not str or not _HEX.fullmatch(pin)
            or pin=="0"*64 for pin in (source_sha,chunks_sha))):
        raise ValueError("invalid_partial_source")
    try:
        doc=UUID(str(document_id)); intent=UUID(str(intent_id))
        if not doc.int or not intent.int:raise ValueError("invalid_partial_source")
    except (TypeError,ValueError,AttributeError):
        raise ValueError("invalid_partial_source") from None
    return _digest(["partial-pdf-ocr-v2",str(doc),str(intent),source_sha,page_count,missing,chunks_sha])


@dataclass(frozen=True,slots=True)
class PartialSource:
    document_id: str
    receipt: str
    page_count: int
    missing: tuple[int,...]
    chunks: tuple[tuple[str,str],...] = field(repr=False)
    utf8_bytes: int


def checked_partial_source(document_id,row):
    receipt=receipt_version(document_id,row["intent_id"],row["source_sha256"],row["page_count"],row["missing_pages"],row["chunks_sha"])
    count,missing=row["page_count"],tuple(row["missing_pages"])
    raw=row["chunks"]
    if type(raw) is not list or not 1<=len(raw)<=500:
        raise ValueError("invalid_partial_source")
    pages=set();previous=0;chunks=[];size=0
    for item in raw:
        if type(item) is not dict or set(item)!={"locator","excerpt"}:
            raise ValueError("invalid_partial_source")
        loc,text=item["locator"],item["excerpt"]
        if (not isinstance(loc,str) or not (match:=_LOCATOR.fullmatch(loc)) or type(text) is not str
                or not 1<=len(text)<=1200 or not text.strip() or "\x00" in text):
            raise ValueError("invalid_partial_source")
        page=int(match[1])
        if page<previous or page>count or page in missing:
            raise ValueError("invalid_partial_source")
        previous=page;pages.add(page);chunks.append((loc,text));size+=len(text.encode("utf-8"))
    if pages!=set(range(1,count+1))-set(missing) or size>2500000:
        raise ValueError("invalid_partial_source")
    return PartialSource(str(UUID(str(document_id))),receipt,count,missing,tuple(chunks),size)


_DUE = re.compile(r"\b(?:deadline\w*|submission cutoff|due(?!\s+to\b)(?: date| on| by)?|submit\w* (?:by|before|on)|must be submitted|"
                  r"дедлайн\w*|срок\w* сдачи|сдать|сдавать|представить до|сдача|тапсыру\w*|мерзім\w*|өткізілу\w*)\b",re.I)
_ROLE = {
    "project":re.compile(r"\b(?:projects?|проект\w*|жоба\w*)\b",re.I),
    "final_exam":re.compile(r"\b(?:final exam(?:ination)?|final examination|(?:итогов\w*|финальн\w*) экзамен\w*|қорытынды емтихан\w*)\b",re.I),
    "midterm":re.compile(r"\b(?:mid[ -]?term|мидтерм\w*|промежуточн\w* экзамен\w*|аралық емтихан\w*)\b",re.I),
    "exam":re.compile(r"\b(?:exam(?:ination)?s?|экзамен\w*|емтихан\w*)\b",re.I),
    "lab":re.compile(r"\b(?:labs?|laborator\w*|лабораторн\w*|лаб\w*|зертхан\w*)\b",re.I),
    "assignment":re.compile(r"\b(?:assignments?|homework|задани\w*|домашн\w* работ\w*|тапсырма\w*)\b",re.I),
}
_ROLE_PHRASE = (r"(?:the )?(?:project|final exam(?:ination)?|mid[ -]?term(?: exam)?|exam(?:ination)?|lab(?: work)?|assignment|homework|"
                r"(?:финальн\w*|итогов\w*|промежуточн\w*) экзамен\w*|экзамен\w*|мидтерм\w*|проект\w*|лабораторн\w* работ\w*|задани\w*|"
                r"(?:қорытынды|аралық) емтихан\w*|емтихан\w*|жоба\w*|тапсырма\w*|зертхан\w* жұмыс\w*)")
_WHEN = re.compile(
    rf"(?:when (?:is|are|will be) (?P<en>{_ROLE_PHRASE})(?: due| scheduled)?|"
    rf"when (?:do|must|should) (?:we|i|students) (?:submit|complete) (?P<en2>{_ROLE_PHRASE})|"
    rf"когда (?:(?:нужно|надо|необходимо) )?(?:сдавать|сдать|сдача|будет|состоится|пройд[её]т)?\s*(?P<ru>{_ROLE_PHRASE})|"
    rf"(?P<ru2>{_ROLE_PHRASE}) когда (?:сдавать|сдать|будет)|"
    rf"(?P<kk>{_ROLE_PHRASE}) қашан(?: тапсырамыз| тапсыру керек| өтеді| болады)?)",re.I)
_EXAM_SCHEDULE = re.compile(r"\b(?:scheduled|takes place|will be held|состоится|проводится|пройд[её]т|өтеді|болады)\b",re.I)
_OVERVIEW = re.compile(r"^(?:course (?:description|overview|objectives?|aims?|outcomes?)\s*[:—]|(?:the|this) course (?:covers|explores|introduces|focuses on)|"
                       r"(?:описание|цел[ьи]) (?:курса|дисциплины)\s*[:—]|курс (?:посвящ[её]н|охватывает|рассматривает|знакомит)|"
                       r"пәннің (?:сипаттамасы|мақсаты)\s*[:—]|(?:осы|бұл) пән\b)",re.I)
_OBJECTIVE_QUERY = re.compile(
    r"(?:what (?:is|are) (?:the |this )?course (?:objective|objectives|goal|goals|aim|aims)|"
    r"what (?:is|are) (?:the )?(?:objective|objectives|goal|goals|aim|aims) of (?:this|the) course|"
    r"(?:course|learning) (?:objective|objectives|goals|aims)|"
    r"(?:какая|каков[аы]?|какие) (?:цель|цели) (?:курса|дисциплины)|(?:цель|цели) (?:курса|дисциплины)|"
    r"(?:пәннің|курстың) (?:мақсаты|мақсаттары) (?:қандай|не)|(?:пәннің|курстың) (?:мақсаты|мақсаттары))",re.I)
_OBJECTIVE = re.compile(r"^(?:course (?:objectives?|goals?|aims?)|(?:цель|цели) (?:курса|дисциплины)|"
                        r"(?:пәннің|курстың) (?:мақсаты|мақсаттары))\s*[:—]\s*\S",re.I)
_TOPICS = re.compile(r"^(?:course topics|topics|темы(?: курса| дисциплины)?|тақырыптар|пәннің тақырыптары)\s*[:—]|^"
                     r"(?:week\s+[0-9]{1,2}|неделя\s+[0-9]{1,2}|[0-9]{1,2}[- ]?апта)\s*[:|—].*\b(?:topic|тема|тақырып)\b",re.I)
_ASSIGNMENTS = re.compile(r"^(?:assignments?|coursework|term project|final project|задания?|итогов\w* проект|курсов\w* работ\w*|тапсырма\w*|қорытынды жоба\w*)\s*[:—]\s*\S",re.I)
_GRADE = re.compile(r"^(?:labs?|laboratory work|project|final exam|midterm|quizzes?|homework|attendance|"
                    r"лабораторн\w* работ\w*|проект|финальн\w* экзамен|мидтерм|домашн\w* задан\w*|посещаемость|"
                    r"зертхан\w* жұмыс\w*|жоба|емтихан|қатысу)\s*[:|—–-]\s*[0-9]{1,3}(?:[.,][0-9]{1,2})?\s*%\s*[.]?$",re.I)
_ATTENDANCE = re.compile(r"^(?:attendance (?:policy|rules|requirements)|правила посещаемости|требования к посещаемости|қатысу ережелері)\s*[:—]\s*\S",re.I)
_VETO = re.compile(r"\b(?:example|sample|for reference only|prerequisite|previous course|other course|another course|"
                   r"old version|cancelled|canceled|obsolete|no longer|not (?:used|required|held|tested|due)|"
                   r"пример\w*|образец|для справки|пререквизит\w*|отмен\w*|не (?:провод\w*|сда[её]тся|применя\w*)|"
                   r"друг\w* курс\w*|алдыңғы пән|басқа пән|үлгі|күші жой\w*|өткізілмей\w*)\b",re.I)
_PRIVATE = re.compile(r"\b(?:password\w*|credential\w*|api keys?|secrets?|medical|health condition|e-?mail|phone|contact|"
                       r"парол\w*|секрет\w*|личные данные|медицин\w*|здоровь\w*|телефон\w*|почта|контакт\w*|"
                       r"құпиясөз\w*|дербес дерек\w*|денсаулық|телефон\w*|байланыс\w*)\b",re.I)


def _roles(text):
    roles={key for key,pattern in _ROLE.items() if pattern.search(text)}
    if roles&{"final_exam","midterm"}:roles.discard("exam")
    return roles


def _query(question,locale,course_title):
    if (locale not in {"en","ru","kk"} or type(question) is not str or not 1<=len(question)<=180
            or not v._safe_quote_for_text(question) or v.known_prompt_directive(question)
            or _PRIVATE.search(question) or _VETO.search(question) or re.search(r"[;\r\n]",question)):
        return None
    intent=natural_intent(question,course_title)
    if intent.blocked:return None
    clean=" ".join(question.casefold().strip().rstrip(".?!").split())
    if _OBJECTIVE_QUERY.fullmatch(clean):return "objective",None
    if match:=_WHEN.fullmatch(clean):
        role=next(value for value in match.groups() if value is not None)
        roles=_roles(role)
        if len(roles)==1:return "deadline",next(iter(roles))
        return None
    if intent.unknown or len(intent.fields)!=1:return None
    field=intent.fields[0]
    if field=="midterm":return "deadline","midterm"
    if field in {"deadlines","overview","topics","assignments","grading","attendance"}:
        return "deadline" if field=="deadlines" else field,None
    return None


def _time_literal(text):
    for date in v._DATE.finditer(text):
        try:v._date_key(date); return True
        except ValueError:continue
    return bool(v._weeks(text))


def _relevant(line,kind,role):
    if kind=="deadline":
        if not _time_literal(line):return False
        roles=_roles(line)
        if role is not None:
            wanted={"exam","final_exam","midterm"} if role=="exam" else {role}
            if len(roles)!=1 or not roles<=wanted:return False
        if _DUE.search(line):return True
        # Only an explicitly named exam event/date schedule, not unrelated
        # project date or a general date elsewhere on the same page.
        return bool(roles and roles<={"exam","final_exam","midterm"} and
                    (_EXAM_SCHEDULE.search(line) or re.search(r"[:|—–]",line)))
    return bool({"objective":_OBJECTIVE,"overview":_OVERVIEW,"topics":_TOPICS,"assignments":_ASSIGNMENTS,
                 "grading":_GRADE,"attendance":_ATTENDANCE}[kind].search(line))


def _safe_line(line):
    return (1<=len(line)<=_MAX_QUOTE and v._safe_quote_for_text(line) and not v.known_prompt_directive(line)
            and not _VETO.search(line) and not _PRIVATE.search(line) and not re.search(r"[@<>\[\]{}\\`\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]",line)
            and all(c.isprintable() for c in line))


def _proof(source,index,start,end):
    locator,text=source.chunks[index]
    quote=text[start:end]
    return dict(chunk_index=index,locator=locator,page=int(_LOCATOR.fullmatch(locator)[1]),quote_start=start,quote_end=end,quote=quote,
                quote_sha256=_digest([source.receipt,index,locator,start,end,quote]))


def _result(source,locale,status,citations=()):
    return dict(id=source.document_id,receipt=source.receipt,page_count=source.page_count,
                missing_pages=list(source.missing),locale=locale,status=status,mode="local_only",
                source_kind="partial_pdf_ocr",complete=False,saved=False,citations=list(citations))


def search(source,question,locale,course_title):
    """Return only original recovered PDF lines, never a derived answer."""
    lookup=_query(question,locale,course_title)
    if lookup is None:return _result(source,locale,"no_matching_excerpt")
    if source.utf8_bytes>_MAX_SCAN_BYTES:return _result(source,locale,"search_limited")
    end_at=time.monotonic()+_MAX_SECONDS
    # A retained source containing an active instruction, explicit competing
    # course identity or stale scope is not a safe basis for local matching.
    titles=set()
    lines=[]
    for index,(locator,text) in enumerate(source.chunks):
        if time.monotonic()>=end_at:return _result(source,locale,"search_limited")
        if v.known_prompt_directive(text):return _result(source,locale,"no_matching_excerpt")
        for m in re.finditer(r"[^\r\n]+",text):
            raw=m[0];line=raw.strip()
            if not line:continue
            if title:=v._LOCAL_OVERVIEW_TITLE.fullmatch(" ".join(line.casefold().split())):
                if not title["title"] or not _matches(title["title"],course_title):
                    return _result(source,locale,"no_matching_excerpt")
                titles.add(title["title"])
            if len(titles)>1:return _result(source,locale,"no_matching_excerpt")
            if v._LOCAL_OVERVIEW_ALTERNATE_COURSE.search(line) or v._LOCAL_OVERVIEW_OTHER_SYLLABUS.search(line):
                return _result(source,locale,"no_matching_excerpt")
            start=m.start()+len(raw)-len(raw.lstrip())
            lines.append((int(_LOCATOR.fullmatch(locator)[1]),index,start,line))
    kind,role=lookup; citations=[]; seen=set()
    for i,(page,index,start,line) in enumerate(lines):
        if time.monotonic()>=end_at:return _result(source,locale,"search_limited")
        if not _safe_line(line) or not _relevant(line,kind,role):continue
        # A separate statement on a missing page cannot be represented. On
        # a retained page, never trim a neighboring cancellation, example
        # or foreign/stale qualifier to make a line appear authoritative.
        context=" ".join(x[3] for x in lines[max(0,i-2):i+3] if x[0]==page)
        if _VETO.search(context):continue
        if line in seen:continue
        seen.add(line)
        citations.append(_proof(source,index,start,start+len(line)))
        if len(citations)>=_MAX_CITES:break
    return _result(source,locale,"partial_excerpt" if citations else "no_matching_excerpt",citations)


def open_citation(source,index,start,end,expected,*,question,locale,course_title):
    if (type(index) is not int or type(start) is not int or type(end) is not int
            or not 0<=index<len(source.chunks) or not 0<=start<end<=len(source.chunks[index][1])
            or end-start>_MAX_QUOTE or type(expected) is not str or not _HEX.fullmatch(expected)):
        raise ValueError("invalid_partial_citation")
    citation=_proof(source,index,start,end)
    if citation["quote_sha256"]!=expected or not _safe_line(citation["quote"]):
        raise ValueError("invalid_partial_citation")
    # Re-evaluate the original temporary question on the exact still-current
    # source. An unkeyed digest is a binding, NOT an issuance signature. A
    # forged offset/digest for an unrelated, cancelled or omitted line must
    # not masquerade as a result of the bounded selector.
    result=search(source,question,locale,course_title)
    if result["status"]!="partial_excerpt" or citation not in result["citations"]:
        raise ValueError("invalid_partial_citation")
    result.pop("citations")
    return dict(result,excerpt=citation["quote"],citation=citation)
