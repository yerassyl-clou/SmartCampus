"""First-party literal excerpt search for a *partial* PDF OCR receipt.

Never construct FullSyllabusContext, ordinary chunks, deadline suggestions,
message receipts or AI prompts from these data. Missing pages remain missing.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
import json
import re
import time
from uuid import UUID
from unicodedata import normalize

from .assistant import validate as v
from .assistant.grade_context import excluded_rows
from .assistant.local_natural_intents import natural_intent
from .assistant.local_focus import _code_header, _COURSE_CODE_LABEL, _TITLE_CELL, _APPENDIX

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
_GRADE = re.compile(r"^(?:labs?|laboratory work|practice|project|final exam|midterm|quizzes?|homework|attendance|"
                    r"лабораторн\w* работ\w*|проект|(?:итогов\w*|финальн\w*) экзамен|мидтерм|домашн\w* задан\w*|посещаемость|"
                    r"зертхан\w* жұмыс\w*|жоба|(?:қорытынды )?емтихан|қатысу)\s*[:|—–-]\s*[0-9]{1,3}(?:[.,][0-9]{1,2})?\s*%\s*[.]?$",re.I)
# One literal, explicitly labelled list. Do not extract a percentage
# substring from arbitrary prose or silently drop an explanatory suffix.
_ITEM = r"[^\W\d_]+(?:[ -][^\W\d_]+){0,6} +(?:100|[0-9]{1,2}) *%"
_GRADE_LIST = re.compile(rf"^(?:assessment|grading|оценивание|бағалау): +{_ITEM}(?:; +{_ITEM}){{1,5}}[.]?$",re.I)
_ATTENDANCE = re.compile(r"^(?:attendance (?:policy|rules|requirements)|правила посещаемости|требования к посещаемости|қатысу ережелері)\s*[:—]\s*\S",re.I)
_VETO = re.compile(r"\b(?:example|sample|(?:for )?reference only|(?:for )?illustration only|prerequisite|previous course|other course|another course|"
                   r"old version|cancelled|canceled|obsolete|superseded|archived|no longer|not (?:current|used|required|held|tested|due)|"
                   r"пример\w*|образец|для справки|справочно|устарев\w*|пререквизит\w*|отмен\w*|не (?:провод\w*|сда[её]тся|применя\w*)|"
                   r"друг\w* курс\w*|алдыңғы пән|басқа пән|үлгі|мысал|анықтама үшін|ескі нұсқа|күші жой\w*|өткізілмей\w*)\b",re.I)
_PRIVATE = re.compile(r"\b(?:password\w*|credential\w*|api keys?|secrets?|medical|health condition|e-?mail|phone|contact|"
                       r"парол\w*|секрет\w*|личные данные|медицин\w*|здоровь\w*|телефон\w*|почта|контакт\w*|"
                       r"құпиясөз\w*|дербес дерек\w*|денсаулық|телефон\w*|байланыс\w*)\b",re.I)


# Partial text cannot reconstruct the complete-source identity/scope proof.
# Recognize positive exact current-name roots and explicit competing bare
# catalogue identities without borrowing complete-manifest authority. The
# same title initials, a generic heading, or an unknown code do not establish
# a root. These known ordinary numbered teaching rows/dates are not codes.
_CURRENT_TITLE = re.compile(
    r"^(?:(?:current|selected) (?:course|subject|discipline)(?: title| name| syllabus)?|"
    r"(?:current|selected) syllabus|текущий силлабус|выбранный силлабус|ағымдағы силлабус|"
    r"(?:текущ(?:ий|ая|его|ей)|выбранн(?:ый|ая|ого|ой)) (?:курс\w*|дисциплин\w*)|"
    r"(?:осы|ағымдағы|таңдалған) (?:пән|курс)(?: атауы)?)\s*[:|–—-]\s*(?P<title>.*)$",re.I)
_CURRENT_ROOT = re.compile(r"^(?:current (?:course|subject|discipline) syllabus|current syllabus|"
                           r"текущий силлабус|силлабус текущего курса|ағымдағы силлабус)\s*[:.]?$",re.I)
_EXTRA_IDENTITY_LABEL = (
    r"subject(?: name| title)?|discipline (?:name|title)|subject of instruction|course identifier|course of study|"
    r"(?:course|subject|discipline) code\s*(?:(?:/|,|&)|and)\s*(?:title|name)|"
    r"код\s*(?:/|,|и)\s*название (?:курса|дисциплины|предмета)|пән коды\s*(?:/|,|мен)\s*атауы")
_EXTRA_TITLE = re.compile(rf"^(?:{_EXTRA_IDENTITY_LABEL})\s*[:|–—-]\s*(?P<title>.*)$",re.I)
_EXTRA_TITLE_CELL = re.compile(rf"^(?:{_EXTRA_IDENTITY_LABEL})[: ]*$",re.I)
# A bare 'Syllabus:' remains ordinary front matter; a labeled nonempty
# syllabus name is an explicit identity. These labels do not themselves
# say that an example/old syllabus is the *current* course.
_SYLLABUS_TITLE = re.compile(r"^(?:syllabus|course syllabus|силлабус|силлабус курса|пән силлабусы)"
                             r"\s*[:|–—-]\s*(?P<title>\S.*)$",re.I)
_NON_CODE_PREFIX = frozenset(("task tasks project projects test tests practical practicum prototype prototypes "
    "deadline deadlines submission submissions report reports presentation presentations defense defence "
    "assessment assessments homework coursework date dates due schedule week weeks "
    "january february march april may june july august september october november december "
    "jan feb mar apr jun jul aug sep sept oct nov dec "
    "неделя недели неделе недель курс курсы глава раздел модуль урок занятие занятия семинар семинары "
    "лекция лекции лаборатория лабораторная задание задания задача задачи проект проекты прототип прототипы "
    "тест тесты экзамен отчет отчёт презентация защита дедлайн сроки срок дата даты оценка баллы "
    "январь января февраль февраля март марта апрель апреля май мая июнь июня июль июля август августа "
    "сентябрь сентября октябрь октября ноябрь ноября декабрь декабря "
    "апта аптаның аптада сабақ сабақтар дәріс семинар бөлім тарау модуль тапсырма жоба жобаны прототип "
    "мерзім мерзімі емтихан күн күні балл ұпай қаңтар қаңтарда ақпан ақпанда наурыз наурызда сәуір сәуірде "
    "мамыр мамырда маусым маусымда шілде шілдеде тамыз тамызда қыркүйек қыркүйекте қазан қазанда қараша қарашада желтоқсан желтоқсанда").split())
# The shared complete-source helper recognises ASCII course codes up to four
# digits. Preserve its assessment-row exclusions for those same shapes; only
# handle non-ASCII letter codes or five-digit codes in this partial veto.
_EXTENDED_CODE = re.compile(r"^(?P<prefix>[^\W\d_]{2,10})[ \t|-]*(?P<num>[0-9]{2,5})(?P<suffix>[^\W\d_]?)"
                            r"(?:\s*(?:[|:–—-]\s*|\s+)(?P<title>[^\r\n]{1,100}))?$",re.I)
# Finite explicit heading forms rather than fuzzy matching. A plural or
# multilingual reference heading is just as qualifying as 'Example only'.
_QUALIFIER_HEADING = re.compile(
    r"^(?:examples?(?: only| for reference| for illustration)?|samples?(?: only| for reference)?|"
    r"for reference(?: only)?|reference materials?|historical syllabus|old syllabus|archived syllabus|"
    r"prerequisites?|previous courses?|prior courses?|previous semester|"
    r"примеры?|образец|образцы|для справки|справочн(?:ый материал|ые материалы)|исторический силлабус|старый силлабус|"
    r"пререквизиты?|предыдущи(?:й курс|е курсы)|прошлый курс|предыдущий семестр|"
    r"мысал|мысалдар|үлгі|үлгілер|анықтама үшін|анықтамалық материал(?:дар)?|тарихи силлабус|ескі силлабус|"
    r"пререквизит(?:тер)?|алдыңғы пән|алдыңғы курс|өткен пән|өткен курс|өткен семестр)"
    r"\s*(?:$|[:.|–—(;-])",re.I)


def _name_key(text):
    return " ".join(normalize("NFKC",text).casefold().split())


def _partial_code(text):
    text=normalize("NFKC",text).strip()
    parsed=_code_header(text)
    if parsed is None and (match:=_EXTENDED_CODE.fullmatch(text)):
        prefix=match["prefix"]
        if not prefix.isascii() or not match["suffix"].isascii() or len(match["num"])==5:
            parsed=(prefix.casefold()+match["num"]+match["suffix"].casefold(),
                    _name_key(match["title"] or ""))
    if parsed is None:return None
    prefix=re.match(r"^[^\W\d_]+",parsed[0])
    if prefix and (prefix[0] in _NON_CODE_PREFIX or _DUE.search(prefix[0]) or any(p.fullmatch(prefix[0]) for p in _ROLE.values())):
        return None
    return parsed


def _qualifying_line(line):
    return bool(_VETO.search(line) or _APPENDIX.match(line) or _QUALIFIER_HEADING.match(line))


def _scope_lines(lines, course_title, alive, *, grading):
    """Identify explicit foreign roots and quarantine qualified sections.

    Retained gaps are not new roots. A qualifier persists until a positively
    named *current* syllabus root on retained text, not merely any following
    heading or a same-title example. The original unqualified p1/p3 literal
    path remains partial: no claim on the unseen context/pages. A competing
    course identity is a source-wide veto, including one discovered later.
    """
    if type(course_title) is not str or not course_title.strip():return None
    target_name=_name_key(course_title)
    target_code=None
    if selected:=_partial_code(course_title.strip()):
        target_code,name=selected
        target_name=_name_key(name)
        if not target_name:return None  # code only cannot prove a named root
    known_code=target_code
    excluded = excluded_rows((row[3] for row in lines), target_name, alive=alive) if grading else set()
    blocked=False;epoch=0;current_marker_page=None;consumed=set();qualified=[]

    def exact_name(name):
        # Unlike general overview alias matching, an initialism or substring
        # is ambiguous here and cannot re-establish scope after a qualifier.
        return bool(name and _name_key(name)==target_name)

    for i,(page,index,start,line) in enumerate(lines):
        if not alive():return None
        if i in consumed:
            qualified.append((page,index,start,line,epoch,False));continue
        # A qualifier/root marker on an earlier physical page does not imply
        # an unseen continuation. Only blocked state survives missing gaps.
        if current_marker_page is not None and page!=current_marker_page:
            current_marker_page=None
        bad=_qualifying_line(line)
        if bad:
            blocked=True;current_marker_page=None
        if _CURRENT_ROOT.fullmatch(line) and not bad:
            current_marker_page=page
            qualified.append((page,index,start,line,epoch,False));continue
        named_current=_CURRENT_TITLE.fullmatch(line)
        title=named_current or v._LOCAL_OVERVIEW_TITLE.fullmatch(line) or _EXTRA_TITLE.fullmatch(line) or _SYLLABUS_TITLE.fullmatch(line)
        label=_COURSE_CODE_LABEL.fullmatch(line)
        root=False;name=None;code=None
        if title:
            name=title["title"]
            if not name:return None
            if parsed:=_partial_code(name):code,name=parsed
            if not name or not exact_name(name):return None
            root=True
        elif _TITLE_CELL.fullmatch(line) or _EXTRA_TITLE_CELL.fullmatch(line):
            # An unfinished explicit title label is not a generic teaching
            # heading. Do not guess the identity from later/gapped prose.
            return None
        elif current_marker_page==page and exact_name(line):
            # Adjacent bare exact full name after an explicit current-syllabus
            # root marker, on the same retained page, is positive identity.
            root=True
        elif label:
            value=label["value"]
            if not value:return None
            parsed=_partial_code(value)
            if parsed is None:return None
            code,name=parsed
        else:
            parsed=_partial_code(line)
            if parsed:code,name=parsed
        if code:
            if known_code is not None and code!=known_code:return None
            if name:
                if not exact_name(name):return None
                root=True
            elif i+1<len(lines) and lines[i+1][0]==page:
                # A split code + exact title is one same-page identity. Do
                # not infer it across a failed/missing page. The following
                # generic heading is not a title and cannot repair an unknown
                # code. A known selected code alone is not a named root.
                following=lines[i+1][3]
                named=_CURRENT_TITLE.fullmatch(following) or v._LOCAL_OVERVIEW_TITLE.fullmatch(following) or _EXTRA_TITLE.fullmatch(following) or _SYLLABUS_TITLE.fullmatch(following)
                next_name=named["title"] if named else following
                if exact_name(next_name) and not _qualifying_line(following):
                    root=True
                    # Explicit current label on the next line must be allowed
                    # to execute normally so it alone can clear quarantine.
                    if named is None:consumed.add(i+1)
            if not root:return None  # code-only/ambiguous title: no inferred identity
            known_code=code
        if root:
            # A title inside an example may itself be the example's title.
            # After a qualifier, only an explicit current-named title or a
            # same-retained-page current-syllabus marker + exact named title
            # clears quarantine. No ordinary objective/section/page reset.
            if (blocked and not bad and (named_current or current_marker_page==page)
                    and (known_code is None or code==known_code)):
                # If the selected/source identity includes a known code, a
                # same-name label alone is still ambiguous after quarantine.
                blocked=False;epoch+=1
            if current_marker_page is not None:current_marker_page=None
            qualified.append((page,index,start,line,epoch,False));continue
        if code or label:
            qualified.append((page,index,start,line,epoch,False));continue
        # A current-syllabus marker requires its immediately following
        # exact named title, not an unrelated passage followed much later.
        current_marker_page=None
        qualified.append((page,index,start,line,epoch,not blocked and i not in excluded))
    return qualified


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
    if _OBJECTIVE_QUERY.fullmatch(clean):return ("objective",),None
    if match:=_WHEN.fullmatch(clean):
        role=next(value for value in match.groups() if value is not None)
        roles=_roles(role)
        if len(roles)==1:return ("deadline",),next(iter(roles))
        return None
    if intent.unknown and clean.endswith("бағалау жүйесі қандай"):
        intent=natural_intent(clean.removesuffix(" қандай"),course_title)
        if intent.blocked:return None
    if intent.unknown:return None
    if set(intent.fields)=={"overview","grading"}:return intent.fields,None
    if len(intent.fields)!=1:return None
    field=intent.fields[0]
    if field=="midterm":return ("deadline",),"midterm"
    if field=="deadlines":return ("deadline",),None
    if field in {"overview","topics","assignments","grading","attendance"}:
        return intent.fields,None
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
    if kind=="grading" and _GRADE_LIST.fullmatch(line):return True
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


def _conflicting_weights(scoped, alive):
    """Check every eligible literal before the response citation cap."""
    values = {}
    total = Decimal(0)
    for _, _, _, line, _, allowed in scoped:
        if not alive():
            return True
        if not allowed:
            continue
        if _GRADE.fullmatch(line):
            items = (line,)
        elif _GRADE_LIST.fullmatch(line):
            items = line.split(":", 1)[1].split(";")
        else:
            continue
        for item in items:
            number = re.search(r"([0-9]+(?:[.,][0-9]+)?)\s*%", item)
            if number is None:
                return True
            key = _name_key(item[:number.start()].rstrip(" :|—–-"))
            value = Decimal(number[1].replace(",", "."))
            if key in values:
                if values[key] != value:
                    return True
                continue
            values[key] = value
            total += value
            if total > 100:
                return True
    return False


def search(source,question,locale,course_title):
    """Return only original recovered PDF lines, never a derived answer."""
    lookup=_query(question,locale,course_title)
    if lookup is None:return _result(source,locale,"no_matching_excerpt")
    if source.utf8_bytes>_MAX_SCAN_BYTES:return _result(source,locale,"search_limited")
    end_at=time.monotonic()+_MAX_SECONDS
    # A retained source containing an active instruction, explicit competing
    # course identity or stale scope is not a safe basis for local matching.
    def alive():return time.monotonic()<end_at
    lines=[]
    for index,(locator,text) in enumerate(source.chunks):
        if not alive():return _result(source,locale,"search_limited")
        if v.known_prompt_directive(text):return _result(source,locale,"no_matching_excerpt")
        for m in re.finditer(r"[^\r\n]+",text):
            if not alive():return _result(source,locale,"search_limited")
            raw=m[0];line=raw.strip()
            if not line:continue
            if v._LOCAL_OVERVIEW_ALTERNATE_COURSE.search(line) or v._LOCAL_OVERVIEW_OTHER_SYLLABUS.search(line):
                return _result(source,locale,"no_matching_excerpt")
            start=m.start()+len(raw)-len(raw.lstrip())
            lines.append((int(_LOCATOR.fullmatch(locator)[1]),index,start,line))
    kinds,role=lookup
    scoped=_scope_lines(lines,course_title,alive,grading="grading" in kinds)
    if not alive():return _result(source,locale,"search_limited")
    if scoped is None:return _result(source,locale,"no_matching_excerpt")
    if "grading" in kinds and _conflicting_weights(scoped,alive):
        return _result(source,locale,"no_matching_excerpt" if alive() else "search_limited")
    # Reserve one overview and two weights for the only permitted pair.
    # Repeated headings must not crowd out the other independently proven field.
    matches={kind:[] for kind in kinds}
    seen=set()
    for i,(page,index,start,line,epoch,allowed) in enumerate(scoped):
        if not alive():return _result(source,locale,"search_limited")
        if not allowed or line in seen or not _safe_line(line):continue
        kind=next((k for k in kinds if _relevant(line,k,role)),None)
        if kind is None:continue
        if len(kinds)>1:
            if kind=="overview" and line.endswith((":", "—")):continue
            if len(matches[kind])>=(1 if kind=="overview" else _MAX_CITES-1):continue
        # Never trim a nearby cancellation or qualifier in the same current
        # segment. Only a positively re-established named current root can
        # separate its context from an earlier quarantined example. A missing
        # page or arbitrary intervening lines cannot reset the epoch.
        context=" ".join(x[3] for x in scoped[max(0,i-2):i+3] if x[0]==page and x[4]==epoch)
        if _VETO.search(context) or any(_qualifying_line(x[3]) for x in scoped[max(0,i-2):i+3] if x[0]==page and x[4]==epoch):continue
        seen.add(line)
        matches[kind].append(_proof(source,index,start,start+len(line)))
        if len(seen)>=_MAX_CITES:break
    if not all(matches.values()):return _result(source,locale,"no_matching_excerpt")
    return _result(source,locale,"partial_excerpt",[cite for group in matches.values() for cite in group])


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
