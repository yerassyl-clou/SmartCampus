"""Positive, exact selected-course front matter and assessment-table extraction.

The caller owns authentication, selection and manifest assembly. This module
never supplies external eligibility, rewrites a document, or calls a model.
A later foreign appendix cannot erase a previously proved root-local quote;
it also cannot contribute facts to the root. Unknown headings never reopen
scope. Only explicit observed identity + original course-level headings or
coherent assessment rows are used. Outputs remain partial.
"""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import re
from unicodedata import normalize

from .context import FullSyllabusContext
from .local_focus import (_rows, _safe_ref, _code_header, _COURSE_CODE_LABEL, _APPENDIX,
                          _SUBORDINATE_HEAD, _FOCUSED_HEADING_FORMAT, _LOCAL_OVERVIEW_TITLE,
                          _LOCAL_OVERVIEW_OTHER_SYLLABUS, _LOCAL_OVERVIEW_ALTERNATE_COURSE, _focused_stale_section)
from .validate import (Citation, ValidatedAnswer, known_prompt_directive, local_course_overview_scope_quote_safe,
                       _LOCAL_NO_PREREQ_METADATA)
from ..grading import (CATEGORY, TOTAL, NUMBER, WEIGHT, category, _legacy_complete_candidates,
                       _grade_signature, _grade_label, _GRADE_LABELS, _NONCURRENT_GRADE_CONTEXT)
from ..syllabus_evidence import Passage, Fact, passages, lines

_TITLE = re.compile(r"^(?:course (?:name|title)|(?:name|title) of (?:the )?(?:course|discipline|subject)|"
                    r"discipline(?: name| title)?|subject(?: name| title)?|"
                    r"название (?:курса|дисциплины|предмета)|наименование дисциплины|пәннің атауы)"
                    r"\s*(?:(?:[:|–—-])\s*(?P<title>[^\r\n]+))?\s*$", re.I)
_DESCRIPTION = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2})*\.?\s+)?"
    r"(?:course (?:description|overview|objectives?|aims?|purpose)|(?:brief|short|general) (?:course|discipline|subject) (?:description|overview)|(?:general|overall|main) (?:course|discipline|subject) (?:aims?|objectives?|purpose)|"
    r"(?:brief |short )?(?:description|purpose|aim|objectives?) of (?:the )?(?:course|discipline|subject)|"
    r"(?:discipline|subject) (?:description|overview|objectives?|aims?)|"
    r"(?:краткое )?описание (?:дисциплины|курса|предмета)|цел[ьи] (?:дисциплины|курса)|пәннің (?:сипаттамасы|мақсаты))"
    r"\s*(?:(?:[:|–—-])\s*(?P<body>.*))?$", re.I)
_BODY = re.compile(r"^(?:(?:the|this) (?:course|discipline|subject)\s+(?:aims?|introduces|covers|provides|explores|focuses on|is (?:designed|aimed|intended))\b|"
    r"(?:the )?(?:aim|purpose|objective) of (?:the )?(?:course|discipline|subject) is\b|"
    r"students? (?:will|learn|should|can|are expected to)\b|by the end of (?:this|the) course\b|"
    r"(?:to\s+)?(?:learn|build|develop|understand|apply|design|create|study|explore|analy[sz]e|compare|evaluate|"
    r"introduce|acquire|demonstrate|practice|practise|investigate|interpret|identify|explain)\b|"
    r"(?:курс|дисциплина)\s+(?:направлен\w*|предназначен\w*|знакомит|охватывает)|"
    r"(?:студенты|обучающиеся)\s+(?:будут|научатся|смогут|освоят|изучат)\b|"
    r"(?:изучить|освоить|развить|научиться|сформировать)|(?:бұл|осы) пән\b)",re.I)
_DIRECT_COURSE_SUBJECT = re.compile(r"^(?:(?:the|this) (?:course|discipline|subject)\s+(?P<body>.+)|"
                                    r"(?:the )?(?:aim|purpose|objective) of (?:this|the) (?:course|discipline|subject) is\s+(?P<aim>.+))$",re.I)
_COURSE_GRADE_DECLARATION = re.compile(r"^(?:the )?(?:final|overall) course grade\b[^\r\n]{0,160}\b(?:assessment components?|grading|weights)\b[^\r\n]{0,100}\b(?:following|next) table\b",re.I)
_UNTITLED_SYLLABUS = re.compile(r"^(?:syllabus|course syllabus|силлабус|пән силлабусы)\s*[:.]?$",re.I)
_UNTITLED_GRADE = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2})*\.?\s+)?(?:course (?:assessment|grading|evaluation)|"
                            r"(?:assessment|grading) (?:breakdown|weights)|распределение баллов|бағалау салмақтары)\s*[:.]?$",re.I)
_PLAIN_PREREQUISITE = re.compile(r"^(?:course )?prerequisites?\s*[:.]?$",re.I)
_BACKGROUND_PREPARATION = re.compile(
    r"^(?:a )?(?:basic|foundational|introductory) (?:understanding|knowledge|familiarity|experience)\b"
    r"[^.!?\r\n]{3,160}\b(?:is|are) (?:sufficient|required|recommended|adequate)(?: (?:preparation|background))?\."
    r"(?: No [^.!?\r\n]{2,95} is required\.)?$",re.I)
_BACKGROUND_FOREIGN = re.compile(
    r"\b(?:another|other|different|prerequisite) (?:course|subject|discipline)|"
    r"\b(?:course|subject|discipline) (?:named|titled|called)\b|(?<!\w)[A-Z]{2,10}[ -]?\d{2,5}(?!\w)",re.I)
_NO_PREREQUISITE = re.compile(r"^(?:none|n/?a|no|not required|no prerequisites?|no prior (?:coursework|study|knowledge|experience) is required|нет|не требуется|жоқ)\s*[.!]?$",re.I)
_WORKLOAD_LABEL = re.compile(r"^(?:lectures?|lecture hours?|practical sessions?|practical hours?|seminars?|contact hours?|independent work|self study|laboratory hours?)$",re.I)
_EARLY_MODULE_CODE = re.compile(r"^(?:module|course|discipline|subject) code\s*[:|–—-]?\s*(?P<code>[A-Z]{2,10}[- ]?\d{2,5}[A-Z]?)$",re.I)
_EARLY_METADATA = re.compile(r"^(?:instructor|lecturer|contact|teacher|преподаватель|оқытушы)\b",re.I)
_NAMED = re.compile(r'["“«]([^"”»\r\n]+)["”»]\s+(?:course|subject|discipline)\s+(?:aims? to|is designed to|introduces|covers|focuses on)\s+[^\r\n]+',re.I)
_TABLE = re.compile(r"^table:(\d+),row:(\d+)$")
_PARAGRAPH = re.compile(r"^paragraph:(\d+)$")
_LABEL_HEAD = re.compile(r"^(?:(?:course )?(?:assessment|grading|evaluation)(?: component| components| criteria| criterion| type| item| items| activity| activities)?|"
                         r"component|components|activity|activities|type of (?:assessment|work)|criteria|assessment methods?|компонент(?:ы)?(?: оценивания)?|вид(?:ы)? (?:работ|оценивания|контроля))$",re.I)
_PERCENT_HEAD = re.compile(r"^(?:%|percentage|percent|процент(?:ы)?|(?:grade |assessment )?weight(?:s)?\s*[,(:]?\s*%\s*\)?|share\s*\(\s*%\s*\)|(?:вес|доля)\s*\(\s*%\s*\))$",re.I)
_BARE_WEIGHT_HEAD = re.compile(r"^(?:weight|weights)$",re.I)
_STRONG_COMPONENT_HEAD = re.compile(r"^(?:course )?(?:assessment components?|assessment methods?|type of assessment|evaluation criteria)$",re.I)
_POINTS_HEAD = re.compile(r"^(?:points?|marks?|max(?:imum)?\s+(?:(?:number of|score in)\s+)?(?:points?|marks?))$",re.I)
_SUBORDINATE_CONTEXT = re.compile(
    r"^(?:week|section|chapter|unit|module|lab(?:oratory)?|lesson|assignment|prerequisite|недел\w*|раздел\w*|модул\w*|апта)\b"
    r".{0,100}\b(?:example|sample|supplemental|obsolete|foreign|prerequisite|reference|other course|another course|пример|образец|пререквизит\w*|үлгі)\b",re.I)
_SUBORDINATE_GRADE = re.compile(
    r"^(?:(?:final|term|coursework)\s+)?(?:project|assignment|lab(?:oratory)?|exercise|practicum|tutorial|lesson|module|homework)"
    r"\s+(?:assessment|grading|evaluation|rubric|scoring|marks)\b",re.I)
# Course identity and arithmetic are independent of the table's role.
# A whole original heading immediately before a native table must name
# the course grade; an assignment/credits section cannot lend that scope.
_COURSE_LEVEL_GRADE_MARKER = re.compile(
    r"^(?:(?:course|overall course|final course) (?:assessment|grading|evaluation)(?: (?:criteria|parameters|breakdown|components?|weights?|system|policy))?|"
    r"(?:final|overall) course grade(?: (?:calculation|breakdown|weights?))?|"
    r"распределение баллов(?: курса)?|веса оценивания(?: курса)?|система оценивания(?: курса)?|(?:пәннің )?бағалау салмақтары|пәннің бағалау жүйесі)\s*[:.]?$",re.I)
_SUBGRADE_INVERSE = re.compile(
    r"^(?:grading|assessment|evaluation|scoring|marking|rubric|weights?) (?:of|for) "
    r"(?:(?:the|a|an|this|final|term|individual|separate) )*"
    r"(?:project|lab(?:oratory)?|assignment|exercise|exam(?:ination)?|lesson|module|homework|practicum|tutorial)\b",re.I)
_SUBGRADE_REQUIREMENTS = re.compile(
    r"^(?:(?:final|term|individual) )?(?:project|lab(?:oratory)?|assignment|exercise) "
    r"(?:requirements?|instructions?|deliverables?)\s*[:.]?$",re.I)
# Standalone task headings establish a subordinate region even when a
# later generic "assessment" or local-language "distribution" follows.
# Explicit percentage-bearing component rows are not headings.
_BARE_TASK_GRADE_SECTION = re.compile(
    r"^(?:(?:(?:final|term|individual|coursework) )?(?:project|lab(?:oratory)?(?: work)?|assignment|exercise|exam(?:ination)?|homework|practicum|tutorial)|"
    r"(?:(?:итоговый|финальный|курсовой|индивидуальный) )?(?:проект|задание|экзамен)|"
    r"лабораторная работа|лабораторные работы|"
    r"(?:(?:қорытынды|аралық|жеке) )?(?:жоба|зертханалық жұмыс|тапсырма|емтихан))\s*[:.]?$",re.I)
_SUBGRADE_LOCAL_SECTION = re.compile(
    r"^(?:(?:оценивани[ея]|оценка|критерии (?:оценки|оценивания)|баллы за|требования к|инструкции к) "
    r"(?:(?:итогов\w+|финальн\w+|курсов\w+|индивидуальн\w+) )?"
    r"(?:проект\w*|лабораторн\w+ работ\w*|задани\w*|экзамен\w*|упражнени\w*)|"
    r"(?:(?:қорытынды|аралық|жеке) )?(?:жоба|зертханалық жұмыс|тапсырма|емтихан) (?:талаптары|нұсқаулары|нұсқаулығы|бағасы|бағалау)|"
    r"(?:(?:қорытынды|аралық|жеке) )?(?:жобаны|зертханалық жұмысты|тапсырманы|емтиханды) бағалау|"
    r"(?:жобаға|зертханалық жұмысқа|тапсырмаға) қойылатын талаптар)\s*[:.]?$",re.I)
# Recognize task-scoped heading language compositionally rather than
# enumerating every word order, suffix or inflection. Only header-like
# nonnumeric lines, not real percentage-bearing component rows or
# explicitly labelled current-course descriptions, enter this veto.
_GRADE_TASK_WORD = re.compile(
    r"\b(?:labs?|laborator\w*|project\w*|assignment\w*|exercise\w*|exam\w*|homework|"
    r"лабораторн\w*|проект\w*|задани\w*|экзамен\w*|упражнени\w*|"
    r"зертханал\w*|жоба\w*|тапсырма\w*|емтихан\w*)\b",re.I)
_GRADE_TASK_ROLE = re.compile(
    r"\b(?:only|grading|assessment|evaluation|scoring|marking|rubric\w*|criterion|criteria|requirements?|instructions?|"
    r"только|оцениван\w*|оценк\w*|критери\w*|требован\w*|инструкц\w*|"
    r"тек|бағала\w*|талап\w*|нұсқа\w*)\b",re.I)
_TABLE_ROLE_WORD = re.compile(r"\b(?:table\w*|таблиц\w*|кесте\w*)\b",re.I)
# Typed course-description metadata can still carry an explicit conflicting
# table role. No metadata label may waive that contradiction. A table
# associated with an individual task is not proved course-level.
def _task_table_role(text):
    return bool(_TABLE_ROLE_WORD.search(text) and _GRADE_TASK_WORD.search(text)
                and _GRADE_TASK_ROLE.search(text))


_CREDIT_METADATA = re.compile(
    r"^(?:(?:course|academic|ects) credits?|credits?|кредиты курса|академические кредиты|пәннің кредиттері)"
    r"\s*[:|–—-]\s*\d{1,3}(?:[.,]\d+)?(?:\s*(?:ects|credits?|кредит\w*))?\s*[.]?$",re.I)


# A sentence applying institutional policy to the entire course is not an
# exam rubric. Keep this narrow and anchored: a table qualification, a task
# name, an exception or a second sentence must still go through the veto.
_COURSE_POLICY = re.compile(
    r"grading, attendance and examination policies(?: and procedures)? "
    r"(?:will be|are) applied to (?:the|this) course in accordance with "
    r"(?:stated )?(?:[A-Z]{2,10} )?rules of conduct(?: and discipline)?\.", re.I)


def _task_scoped_heading(text):
    return (2<=len(text)<=160 and not any(ch.isdigit() or ch in "%|" for ch in text)
            and not _COURSE_POLICY.fullmatch(text)
            and not _DESCRIPTION.fullmatch(text) and not _TITLE.fullmatch(text)
            and _GRADE_TASK_WORD.search(text) and _GRADE_TASK_ROLE.search(text))


_POSITIVE_GRADE_DECLARATION = re.compile(
    r"^(?:the )?(?:final|overall) course grade (?:combines|uses|is calculated from|is based on) "
    r"(?:the )?(?:assessment components?|grading weights?|weights?) (?:in|of) the following table[.:]?$",re.I)
_NEGATED_GRADE_DECLARATION = re.compile(
    r"^(?:(?:the )?(?:final|overall) course grade\b[^\r\n]{0,100}\b(?:not|never|unrelated|except)\b|"
    r"(?:оценка (?:курса|по курсу)|(?:итоговая|общая) оценка(?: курса)?)\b[^\r\n]{0,100}\b(?:не|никогда)\b|"
    r"(?:пәннің (?:жалпы |қорытынды )?бағасы|(?:жалпы|қорытынды) баға)\b[^\r\n]{0,100}\b(?:есептелмейді|анықталмайды|қолданылмайды|емес)\b)",re.I)
_CREDIT_SECTION = re.compile(
    r"^(?:(?:course|academic|ects) credits?|credits?|кредиты курса|академические кредиты|пәннің кредиттері)"
    r"\s*[.:]?$",re.I)
_GRADE_SECTION_NUMBER = re.compile(r"^\s*\d{1,2}(?:\.\d{1,2})*\s*[.)-]?\s+")


def _grade_heading(text):
    return _GRADE_SECTION_NUMBER.sub("",normalize("NFKC",text)).strip()


def _course_grade_marker(text):
    # A nested heading does not positively establish course-level scope.
    if re.match(r"^\s*\d{1,2}\.\d",normalize("NFKC",text)):return False
    text=_grade_heading(text)
    return bool(_COURSE_LEVEL_GRADE_MARKER.fullmatch(text)
                or _POSITIVE_GRADE_DECLARATION.fullmatch(text))


def _course_named_grade_marker(text):
    # A generic grade heading cannot reopen an explicitly credits-only
    # section; require direct course-level semantics.
    return _course_grade_marker(text) and bool(re.match(
        r"^(?:course |(?:the )?(?:overall|final) course |пәннің )|"
        r"^(?:распределение баллов|веса оценивания|система оценивания) курса\b",
        _grade_heading(text),re.I))


def _positive_grade_prefix(prefix,course_name):
    # Completion requires a positively identified front-matter/grade
    # path, not just the absence of a known bad heading. Unknown
    # intervening sections stay partial even if the later table sums to
    # 100. Current root, typed course metadata and exact grade markers
    # are sufficient for the deliberately narrow F1 proof.
    if not prefix.strip():return False
    for raw in prefix.splitlines():
        line=raw.strip()
        if not line:continue
        if (_course_grade_marker(line) or _TITLE.fullmatch(line)
                or _DESCRIPTION.fullmatch(line) or _UNTITLED_SYLLABUS.fullmatch(line)
                or _LOCAL_NO_PREREQ_METADATA.fullmatch(line) or _CREDIT_METADATA.fullmatch(line)
                or _CREDIT_SECTION.fullmatch(line) or _EARLY_MODULE_CODE.fullmatch(line)
                or course_name and _key(line)==_key(course_name)):
            continue
        return False
    return True


def _adjacent_grade_role_conflict(source,end):
    # A note immediately after the same table can contradict an earlier
    # grade marker. Check bounded original suffix, never traverse another
    # table or borrow a later unrelated assignment section.
    for raw in tuple(t.strip() for t in source.full_text[end:end+600].splitlines()
                     if t.strip())[:3]:
        if _task_table_role(raw) or (_TABLE_ROLE_WORD.search(raw) and _NEGATED_GRADE_DECLARATION.match(raw)):
            return True
        if ("|" in raw or _course_grade_marker(raw) or _BARE_TASK_GRADE_SECTION.fullmatch(raw)
                or _SUBGRADE_REQUIREMENTS.fullmatch(raw) or _SUBGRADE_LOCAL_SECTION.fullmatch(raw)):
            break
    return False


def _blocked_grade_section(prefix):
    credits=False
    for line in prefix.splitlines():
        heading=_grade_heading(line)
        if (_SUBORDINATE_GRADE.match(heading) or _SUBGRADE_INVERSE.match(heading)
                or _SUBGRADE_REQUIREMENTS.fullmatch(heading) or _BARE_TASK_GRADE_SECTION.fullmatch(heading)
                or _SUBGRADE_LOCAL_SECTION.fullmatch(heading) or _task_scoped_heading(heading)
                or _task_table_role(heading) or _NEGATED_GRADE_DECLARATION.match(heading)):
            return True
        if _CREDIT_SECTION.fullmatch(heading):
            credits=True
        elif _course_named_grade_marker(line):
            credits=False
    return credits


_ASSESSMENT_FOR = re.compile(r"^(?:the|this) (?:next |following )?(?:assessment|grading|evaluation) table "
                             r"(?:is for|applies to) (?P<name>[^.!?]{2,120})[.!?]?$",re.I)
_STRUCTURAL_TAIL = re.compile(r"(?:[.!?;]\s+|\|\s*)(?=\S)")
_OVERVIEW_SUBSECTION = re.compile(r"^(?:week|section|chapter|unit|module|lab(?:oratory)?|lesson|assignment|(?:course )?prerequisites?|недел\w*|раздел\w*|модул\w*|апта)\b",re.I)
_GRADE_ROW_BAD = re.compile(r"\b(?:penalt\w*|minimum|threshold|bonus|late|missed|at least|pass|fail|example|sample|obsolete|old|"
    r"минимум|порог\w*|не менее|не более|выше|больше|должн\w*|обязательн\w*|штраф\w*|пропуск\w*)\b|[<>≥≤]",re.I)
_SCOPE_STOP = re.compile(r"^(?:prerequisite|co-requisite|course schedule|calendar|weekly plan|assessment|grading|evaluation|"
                         r"learning outcomes|attendance policy|references|literature|contact|instructor)\b",re.I)


def _key(value):
    return " ".join(_FOCUSED_HEADING_FORMAT.sub("", normalize("NFKC",value)).casefold().strip(' \t"«»“”').split())


def _same(a,b):
    return bool(a and b and _key(a)==_key(b))


def _different_assessment_target(value,name):
    marker=_ASSESSMENT_FOR.fullmatch(value.strip())
    if marker is None:return False
    target=marker["name"].strip()
    return not (name and (_same(target,name) or _key(target) in ("this course","the course","the current course")))


def _embedded_structure(value,name):
    """Reject structural second title/code masked inside a stored paragraph.

    Do not search ordinary course-code mentions within prose. Only an
    unmistakable labelled metadata tail or identifier immediately following
    a sentence/semicolon or cell delimiter is a scope boundary. A single
    explicit label/value metadata pair is its own allowed role.
    """
    for raw in normalize("NFKC",value).splitlines():
        for split in _STRUCTURAL_TAIL.finditer(raw):
            tail=raw[split.end():].strip(); left=raw[:split.start()].strip()
            if (_TITLE.fullmatch(tail) or _LOCAL_OVERVIEW_TITLE.fullmatch(tail)
                    or _COURSE_CODE_LABEL.fullmatch(tail) or _different_assessment_target(tail,name)):
                return True
            if _code_header(_key(tail)):
                plain_pair=(split.group().startswith("|") and "|" not in tail and
                         (_TITLE.fullmatch(left) or _LOCAL_OVERVIEW_TITLE.fullmatch(left) or _COURSE_CODE_LABEL.fullmatch(left)))
                # A typed calendar metadata value is not a course code.
                calendar_pair=(split.group().startswith("|") and re.fullmatch(r"(?:semester|term|academic year|year)",left,re.I)
                               and re.fullmatch(r"(?:fall|autumn|spring|summer|winter) 20\d{2}",tail,re.I))
                if not plain_pair and not calendar_pair:return True
    return False


def _refs_before(source, block, end, by_id=None):
    if by_id is None:by_id={str(span.chunk_id):(idx,span) for idx,span in enumerate(source.spans)}
    return bool(block.refs and all(_safe_ref(source,ref,by_id,end) is not None for ref in block.refs))


def _inside_root(source,block,scope,by_id):
    """Physical root boundary only for unquoted material traversed to a table.

    Every emitted literal still passes _safe_ref/quote safety. A harmless
    unrelated sentence that itself is not displayable cannot truncate a
    later current course table; foreign scope already stops _current_root.
    """
    for ref in block.refs:
        item=by_id.get(ref["chunk_id"])
        if item is None:return False
        _,span=item
        if (ref["document_id"]!=str(source.document_id) or ref["page_or_section"]!=span.locator
                or ref["quote"]!=span.excerpt or span.end>scope):return False
    return bool(block.refs)


@dataclass(frozen=True)
class _Root:
    name: str | None
    anchor: Passage | None
    index: int
    scope: int
    blocks: tuple[Passage,...]


def _current_root(source,course_title,*,allow_untitled=False,start_at=0):
    if (type(source) is not FullSyllabusContext or source.coverage!="manifest_verified"
            or known_prompt_directive(source.full_text) or known_prompt_directive(normalize("NFKC",source.full_text))):
        return None
    blocks=tuple(passages(_rows(source))); by_id={str(s.chunk_id):s for s in source.spans}
    name=None; anchor=None; anchor_index=-1; pending_title=None; known_code=None; pending_code=False
    content=False; explicit_course_content=False; explicit_course_body=False; previous=""; scope=len(source.full_text); early_bare={}
    provisional_code_title=None
    table_starts={}; table_rows=set()
    for i,block in enumerate(blocks):
        # Stored block rows are used only for matching. Native per-cell refs
        # remain separate and every displayed quote must map to one span.
        start=min(by_id[r["chunk_id"]].start for r in block.refs)
        # Private local recovery may provide the exact verified later
        # standalone Syllabus boundary after positive approval metadata.
        # Default callers always scan the entire original source.
        if start<start_at:continue
        if table:=_TABLE.fullmatch(block.locator):
            identity=(int(table[1]),int(table[2]))
            table_starts.setdefault(identity[0],start)
            locations=[r["page_or_section"] for r in block.refs]
            # The actual stored DOCX row may be one complete native row,
            # or the legacy ordered individual cells. Repeated/gapped or
            # mixed row/cell ordinals do not prove a coherent table.
            shape=(locations==[block.locator] or locations==[
                f"{block.locator},cell:{j}" for j in range(1,len(locations)+1)])
            if not shape or identity in table_rows:
                scope=min(scope,table_starts[identity[0]]);break
            table_rows.add(identity)
        row=" ".join(block.text.split())
        if _embedded_structure(block.text,name):
            scope=min(scope,start);break
        block_stop=False
        # Explicit current-course identity is positive evidence. After it
        # a different name/code or subordinate appendix never reopens scope.
        title=(_TITLE.fullmatch(row) or _LOCAL_OVERVIEW_TITLE.fullmatch(row)) if "\n" not in block.text else None
        if pending_title is not None:
            candidate=row
            label,label_start=pending_title
            if (title or not 2<=len(candidate)<=120 or "|" in candidate or ";" in candidate
                    or not local_course_overview_scope_quote_safe(candidate)
                    or (name and not _same(candidate,name))
                    or (provisional_code_title and not _same(candidate,provisional_code_title))):
                # A late split metadata label cannot retroactively erase
                # an independently verified early named course. Retain
                # only the prefix before that ambiguous label, never its
                # proposed title/body or anything later.
                if name is None:return None
                scope=min(scope,label_start);pending_title=None;break
            pending_title=None
            if name is None:
                name=candidate; anchor=Passage(label.text+"\n"+block.text,label.refs+block.refs);anchor_index=i
            previous="";continue
        if title:
            if name is None and explicit_course_content:
                # A first formal title after earlier explicitly scoped course
                # prose is not proof that later material belongs to it.
                scope=min(scope,start);break
            candidate=(title["title"] or "").strip()
            if not candidate:
                if i>40 and not name: return None
                pending_title=(block,start); previous="";continue
            if not 2<=len(candidate)<=120 or "|" in candidate or ";" in candidate or not local_course_overview_scope_quote_safe(candidate):return None
            if provisional_code_title and not _same(candidate,provisional_code_title):
                return None
            if name and not _same(candidate,name):
                return _Root(name,anchor,anchor_index,min(scope,start),blocks)
            if name is None:
                if i>40:return None
                name=candidate;anchor=block;anchor_index=i
            if code:=_code_header(_key(candidate)):
                known_code=code[0]
            previous="";continue
        # Some genuine syllabi use a standalone title followed by a named
        # course description rather than a labelled title cell. Require
        # exact repeated identity, never infer it from the user's folder name.
        if named:=_NAMED.fullmatch(block.text.strip()):
            candidate=named[1].strip()
            if name and not _same(candidate,name):
                scope=min(scope,start);break
            if name is None:
                prior=early_bare.get(_key(candidate))
                # A standalone course description heading followed by the
                # matching named body is the same positive course root, not
                # an earlier substantive course. Permit it only in the
                # private, positively established later-Syllabus scan.
                if prior is not None and (not explicit_course_content or start_at>0 and not explicit_course_body):
                    name=candidate;anchor_index,anchor=prior
                else:
                    # Do not silently turn an unmatched named course into a
                    # titleless selected-source anchor.
                    scope=min(scope,start);break
        if name is None and i<=40 and 2<=len(row)<=100 and "\n" not in block.text and "|" not in row and "@" not in row and not re.search(r"[.!?]$",row):
            early_bare.setdefault(_key(row),(i,block))
        for raw in block.text.splitlines():
            line=_key(raw)
            if not line:continue
            if (_APPENDIX.match(line) or _SUBORDINATE_HEAD.fullmatch(line) or _SUBORDINATE_CONTEXT.match(line) or _SUBORDINATE_GRADE.match(line)
                    or _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(line)
                    or previous and _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(previous+" "+line)
                    or _LOCAL_OVERVIEW_ALTERNATE_COURSE.search(line)
                    or _different_assessment_target(raw,name) or _focused_stale_section(raw)):
                block_stop=True;break
            if typed_code:=_EARLY_MODULE_CODE.fullmatch(raw.strip()):
                # A typed code is structural identity, whether Word used a
                # space or hyphen. Never silently cross a second distinct
                # labelled code, including in the titleless front matter.
                code_key=re.sub(r"[- ]","",typed_code["code"]).casefold()
                if (known_code and code_key!=known_code) or (content and not known_code):
                    block_stop=True;break
                known_code=code_key;pending_code=False
                previous=line;continue
            if label:=_COURSE_CODE_LABEL.fullmatch(line):
                value=(label["value"] or "").strip()
                code=_code_header(value) if value else None
                if code and (known_code and code[0]!=known_code or content and not known_code):
                    block_stop=True;break
                if code:known_code=code[0]
                pending_code=not value
                previous=line;continue
            code=_code_header(line)
            if not code and previous and re.fullmatch(r"[a-z]{2,10}",previous) and re.match(r"^\d{2,4}",line):
                code=_code_header(previous+" "+line)
            # Assessment row numeric labels are not course codes; no arbitrary
            # relaxation of an unknown plain MATH/CS identifier.
            if code and _TABLE.fullmatch(block.locator) and (pair:=WEIGHT.fullmatch(row)):
                # Exact two-cell teaching workload labels are not course
                # identities or assessment facts. Keep this exception local
                # to native table rows with no explicit grading unit.
                workload=bool("|" in row and pair[3] is None and _WORKLOAD_LABEL.fullmatch(pair[1].strip()))
                if CATEGORY.search(pair[1]) or workload:
                    code=None
            if code:
                same_name=bool(code[1] and _same(code[1],name or course_title))
                if known_code and code[0]!=known_code:
                    block_stop=True;break
                if provisional_code_title and code[1] and not _same(code[1],provisional_code_title):
                    block_stop=True;break
                if not known_code and not pending_code and not same_name:
                    # An initial compact "CODE1234 Course title" may be
                    # genuine front matter before its named course aims.
                    # Never infer identity from a user's folder name, a
                    # late heading, an arbitrary table cell or a bare code.
                    # Keep only a provisional literal anchor; the later
                    # exact same independently named/labelled course must
                    # positively complete the root or all local proof fails.
                    if (name is None and not content and i<=10 and code[1] and
                            _PARAGRAPH.fullmatch(block.locator) and "\n" not in block.text and "|" not in row
                            and local_course_overview_scope_quote_safe(block.text) and _refs_before(source,block,scope)):
                        provisional_code_title=code[1]
                        early_bare[code[1]]=(i,block)
                    else:
                        block_stop=True;break
                known_code=code[0]
            pending_code=False
            desc=_DESCRIPTION.fullmatch(raw.strip())
            direct=_direct_course_prose(raw.strip())
            if desc or direct:
                explicit_course_content=True;content=True
                explicit_course_body|=bool(direct or desc and desc['body'])
            elif _SCOPE_STOP.match(line):content=True
            previous=line
        if block_stop:
            scope=min(scope,start)
            break
    if pending_title is not None:
        if name is None:return None
        scope=min(scope,pending_title[1])
    if name is None:
        if provisional_code_title is not None:return None
        # This result is a bounded local source prefix only. A caller may
        # display independently positive course-level literal passages or
        # typed assessment evidence, but it is NEVER a named identity or
        # external eligibility proof.
        return _Root(None,None,-1,scope,blocks) if allow_untitled and scope>0 else None
    if anchor is None or not _refs_before(source,anchor,scope):return None
    return _Root(name,anchor,anchor_index,scope,blocks)


def positive_root_title(source,course_title=""):
    """Prove an actual observed formal title over the whole selected source.

    A prefix-local result cannot grant this whole-source identity. This is
    not an external routing authorization; caller still owns all privacy,
    content and native consent/budget guards.
    """
    root=_current_root(source,course_title)
    return root.name if root is not None and root.scope==len(source.full_text) else None


def _direct_course_prose(value):
    # A genuine declarative course subject is positive literal scope, not
    # a finite list of verbs. Keep the entire short original paragraph;
    # no paraphrase, foreign qualifier, prompt instruction or invented fact.
    m=_DIRECT_COURSE_SUBJECT.fullmatch(value.strip())
    return (bool(m) and 24<=len(value)<=800 and value.rstrip().endswith(".")
            and len(re.findall(r"[^\W\d_]+",m["body"] or m["aim"]))>=5
            and "|" not in value and local_course_overview_scope_quote_safe(value))


def _plain_body(value):
    value=value.strip()
    return (24<=len(value)<=800 and bool(_BODY.match(value) or _direct_course_prose(value)) and bool(re.search(r"[.!?]$",value))
            and "|" not in value and not _DESCRIPTION.fullmatch(value)
            and local_course_overview_scope_quote_safe(value))


def _emit(source,locale,heading,rows,scope):
    by_id={str(s.chunk_id):(i,s) for i,s in enumerate(source.spans)}
    used={}; out=[]
    for text,refs in rows:
        trial=dict(used); ordinals=[]
        for ref in refs:
            interval=_safe_ref(source,ref,by_id,scope)
            if interval is None:break
            i,start,end=interval
            if i in trial:
                ordinal,a,b=trial[i]
                if not (a<=start<=end<=b or start<=a<=b<=end):break
                start,end=min(a,start),max(b,end)
            else:ordinal=len(trial)+1
            quote=source.spans[i].excerpt[start:end]
            if len(quote)>800 or not local_course_overview_scope_quote_safe(quote) or source.spans[i].excerpt.count(quote)!=1:break
            trial[i]=(ordinal,start,end)
            if ordinal not in ordinals:ordinals.append(ordinal)
        else:
            if not ordinals or len(trial)>32:return None
            used=trial;out.append(text+" "+"".join(f"[{v}]" for v in ordinals));continue
        return None
    if not out:return None
    cites=tuple(Citation(source.spans[i].chunk_id,source.spans[i].locator,start,end,
                  sha256((source.spans[i].locator+"\0"+source.spans[i].excerpt[start:end]).encode()).hexdigest())
                for i,(_,start,end) in used.items())
    return ValidatedAnswer("partial","grounded",heading+"\n"+"\n".join(out),cites)


def _after_plain_prerequisites(source,root,index,by_id):
    """Re-enter only an explicit early course-level description, not a lab.

    Ordinary prerequisites are front matter, not a different course. A
    bounded skip never emits prerequisite text, and must encounter a short
    exact course-level heading followed immediately by declarative course
    prose in consecutive original paragraphs inside the verified source prefix.
    The optional preceding field must explicitly say no prerequisite or
    describe generic educational preparation without another course/code.
    An immediately adjacent direct course-subject paragraph may itself prove
    its role. Named or ambiguous prerequisites leave this rescue closed.
    """
    observed_preparation=None
    for j in range(index+1,min(index+5,len(root.blocks)-1)):
        heading=root.blocks[j]
        if not _inside_root(source,heading,root.scope,by_id):return None
        raw=heading.text.strip()
        if observed_preparation is not None and _direct_course_prose(raw):
            # Positive self-reference immediately after an independently
            # typed generic background/no-prerequisite paragraph; no bare
            # prerequisite course title, no inferred title, no skipped
            # intervening section. Only the actual course prose is quoted.
            a,b=_PARAGRAPH.fullmatch(observed_preparation.locator),_PARAGRAPH.fullmatch(heading.locator)
            if (a and b and int(b[1])==int(a[1])+1 and _refs_before(source,heading,root.scope,by_id)):
                return raw,heading.refs
            return None
        if _DESCRIPTION.fullmatch(raw):
            following=root.blocks[j+1]
            a,b=_PARAGRAPH.fullmatch(heading.locator),_PARAGRAPH.fullmatch(following.locator)
            if (a and b and int(b[1])==int(a[1])+1
                    and _refs_before(source,heading,root.scope,by_id)
                    and _refs_before(source,following,root.scope,by_id)
                    and _direct_course_prose(following.text.strip())):
                return (following.text.strip(),heading.refs+following.refs)
            return None
        # Do not cross another substantive section or use arbitrary
        # prerequisite prose to manufacture a new course-level identity.
        if (not _PARAGRAPH.fullmatch(heading.locator)
                or observed_preparation is not None
                or not _refs_before(source,heading,root.scope,by_id)
                or not (_NO_PREREQUISITE.fullmatch(raw)
                        or (_BACKGROUND_PREPARATION.fullmatch(raw) and not _BACKGROUND_FOREIGN.search(raw)))):
            # A named prerequisite can be a different course. Do not
            # cross its prose to publish a later possibly foreign aim.
            return None
        observed_preparation=heading
    return None




_CATALOGUE_COVER = re.compile(r"(?P<code>[A-Z]{2,10}[ -]?\d{2,5}[A-Z]?)\s*[,–—]\s*(?P<name>[^\W\d_][^|;\n]{2,100})")
_CATALOGUE_CAPTION = "(code, name of the discipline)"
_CATALOGUE_SECTION = "course description, objectives and learning outcomes"
_CATALOGUE_SUBJECT = re.compile(r"^(?:subject of instruction|course identifier|course of study)\s*(?:[:|–—]\s*(?P<title>.+))?$",re.I)


def catalogue_identity_conflict(source):
    """Negative identity check only; never supplies a remote scope or answer."""
    # The tagged cover is early. All unrelated layouts retain their existing policy.
    if not any(_key(span.excerpt)==_CATALOGUE_CAPTION for span in source.spans[:24]):return False
    blocks=tuple(passages(_rows(source)))
    anchors=[i for i,b in enumerate(blocks[:24]) if _key(b.text)==_CATALOGUE_CAPTION]
    if len(anchors)!=1 or anchors[0]<2:return True
    i=anchors[0]
    cover,code,caption=blocks[i-2:i+1]
    identity=_CATALOGUE_COVER.fullmatch(code.text.strip())
    if identity is None or not _UNTITLED_SYLLABUS.fullmatch(cover.text.strip()):return True
    locs=[_PARAGRAPH.fullmatch(b.locator) for b in (cover,code,caption)]
    if not all(locs) or [int(x[1]) for x in locs]!=list(range(int(locs[0][1]),int(locs[0][1])+3)):return True
    def same_code(val):
        return re.sub(r"[ -]","",val.strip()).casefold()==re.sub(r"[ -]","",identity["code"]).casefold()
    def same_title(val):
        if not val:return False
        coded=_CATALOGUE_COVER.fullmatch(val.strip())
        return (_same(coded["name"],identity["name"]) and same_code(coded["code"])) if coded else _same(val,identity["name"])
    for j,b in enumerate(blocks[:i+24]):
        if j in (i-2,i-1,i):continue
        raw=b.text.strip()
        if j>i and _key(raw)==_CATALOGUE_SECTION:break
        if _UNTITLED_SYLLABUS.fullmatch(raw):return True
        cells=[c.strip() for c in raw.split("|")]
        if len(cells)==2 and _key(cells[0]) in {"prerequisite discipline","prerequisites"}:
            # A prerequisite need not be this course. It is not a target.
            continue
        for text in (raw,*cells):
            if other:=_CATALOGUE_COVER.fullmatch(text):
                if not same_title(text):return True
        lhs=cells[0]
        for pattern in (_TITLE,_LOCAL_OVERVIEW_TITLE,_CATALOGUE_SUBJECT,_COURSE_CODE_LABEL):
            match=pattern.fullmatch(raw) or pattern.fullmatch(lhs)
            if not match:continue
            field="value" if pattern is _COURSE_CODE_LABEL else "title"
            val=match.groupdict().get(field) or (cells[1] if len(cells)==2 else "")
            if not (same_code(val) if field=="value" else same_title(val)):return True
    return False

def _catalogue_description(source,root,by_id):
    """Identify the coded university cover, metadata tables and section as a unit.

    This selected-document fallback is local only. Do not traverse free-form
    prerequisite text or infer that the rest of the document is safe to send.
    """
    blocks=root.blocks
    label=_CATALOGUE_CAPTION
    first=_CATALOGUE_SECTION
    formal=re.compile(r"(?:brief|short) course description(?: \(in accordance with the educational program(?:me)? passport\))?[:.]?",re.I)
    coded=_CATALOGUE_COVER
    valid=[]
    for i in range(2,min(len(blocks),13)):
        caption,cover,code=blocks[i],blocks[i-2],blocks[i-1]
        identity=coded.fullmatch(code.text.strip())
        if (identity is None or (root.name is not None and not _same(root.name,identity["name"]))
                or _key(caption.text)!=label or not _UNTITLED_SYLLABUS.fullmatch(cover.text.strip())
                or not all(_PARAGRAPH.fullmatch(b.locator) and _refs_before(source,b,root.scope,by_id)
                           for b in (cover,code,caption))):
            continue
        nums=[int(_PARAGRAPH.fullmatch(b.locator)[1]) for b in (cover,code,caption)]
        if nums!=list(range(nums[0],nums[0]+3)):continue
        if any(coded.fullmatch(block.text.strip()) or _TITLE.fullmatch(block.text.strip())
               or _LOCAL_OVERVIEW_TITLE.fullmatch(block.text.strip()) or _COURSE_CODE_LABEL.fullmatch(block.text.strip())
               or _UNTITLED_SYLLABUS.fullmatch(block.text.strip()) or _DESCRIPTION.match(block.text.strip())
               or _APPENDIX.match(_key(block.text)) or _direct_course_prose(block.text.strip())
               for block in blocks[:i-2]):continue
        # Original contiguous metadata tables only. A named prerequisite is
        # a field VALUE; it is never eligible as a quotation or a course title.
        prior=None; groups=0; table_role=None
        for j in range(i+1,min(i+21,len(blocks)-2)):
            b=blocks[j]
            if not _inside_root(source,b,root.scope,by_id):break
            table=_TABLE.fullmatch(b.locator)
            if table:
                k,row=map(int,table.groups())
                lhs=_key(b.text.split("|",1)[0])
                if prior is None or k!=prior[0]:
                    if row!=1 or groups>=2 or (prior and k!=prior[0]+1):break
                    groups+=1
                    if groups==1 and lhs in {"semester / year of study","semester","term"}:table_role="course"
                    elif groups==2 and lhs in {"information on the instructor","instructor information"}:table_role="instructor"
                    else:break
                elif row!=prior[1]+1:break
                if table_role=="course" and lhs not in {"semester / year of study","semester","term","educational programme","educational program","number of credits","prerequisite discipline","prerequisites"}:break
                prior=(k,row);continue
            h,body=blocks[j+1:j+3]
            if (groups and _key(b.text)==first and formal.fullmatch(h.text.strip())
                    and _PARAGRAPH.fullmatch(b.locator) and (p:=_PARAGRAPH.fullmatch(h.locator))
                    and (q:=_PARAGRAPH.fullmatch(body.locator)) and int(q[1])==int(p[1])+1
                    and all(_refs_before(source,v,root.scope,by_id) for v in (b,h,body))
                    and _direct_course_prose(body.text.strip())):
                # A second standalone description in the same block would
                # be ambiguous. Do not choose between adjacent alternatives.
                for other in blocks[j+3:j+12]:
                    if not _inside_root(source,other,root.scope,by_id):break
                    raw=other.text.strip()
                    if formal.fullmatch(raw) or _key(raw)==first:return None
                    if _DESCRIPTION.fullmatch(raw) or _SCOPE_STOP.match(_key(raw)) or _TABLE.fullmatch(other.locator):break
                valid.append((body.text.strip(),h.refs+body.refs))
            break
    return valid[0] if len(valid)==1 else None

def local_root_overview_answer(source,locale,course_title):
    """Explicit early current-course heading + exact original prose only."""
    if locale not in ("en","ru","kk"):return None
    if catalogue_identity_conflict(source):return None
    root=_current_root(source,course_title,allow_untitled=True)
    if root is None:return None
    candidates=[]; direct=[]; by_id={str(span.chunk_id):(idx,span) for idx,span in enumerate(source.spans)}
    for i,block in enumerate(root.blocks[root.index+1: min(len(root.blocks),root.index+32)],root.index+1):
        if not _refs_before(source,block,root.scope,by_id):break
        # A numbered course heading and its immediate body may be merged
        # inside one stored paragraph/page, or consecutive Word paragraphs.
        if (_SCOPE_STOP.match(_key(block.text)) or _OVERVIEW_SUBSECTION.match(_key(block.text))) and not _DESCRIPTION.match(block.text.strip()):
            # Ordinary leading metadata is not a sibling course, and is not
            # included in the answer. Never step over a substantive section.
            if root.name is None and not candidates and not direct:
                if _EARLY_METADATA.match(_key(block.text)):continue
                # Explicit early code-label front matter, not an arbitrary
                # Module/Week heading. Do not infer or display a title.
                if i<12 and _EARLY_MODULE_CODE.fullmatch(block.text.strip()):continue
            if not candidates and not direct and _PLAIN_PREREQUISITE.fullmatch(block.text.strip()):
                if adjacent:=_after_plain_prerequisites(source,root,i,by_id):
                    candidates.append(adjacent)
            break
        raw=block.text.strip(); pieces=raw.splitlines()
        hit=_DESCRIPTION.fullmatch(pieces[0]) if pieces else None
        if hit is None:
            # Explicit named current course prose, not an arbitrary later
            # subject. The independently observed title is the scope pin.
            named=_NAMED.fullmatch(raw)
            if root.name and named and _same(named[1],root.name) and 30<=len(raw)<=800 and raw.endswith((".","!","?")) and local_course_overview_scope_quote_safe(raw):
                candidates.append((raw,block.refs));continue
            if _direct_course_prose(raw):
                direct.append((raw,block.refs))
            continue
        body=(hit["body"] or "").strip()
        if len(pieces)>1:
            body="\n".join(([body] if body else [])+pieces[1:]).strip()
        if body:
            if _plain_body(body):candidates.append((body,block.refs))
        elif i+1<len(root.blocks):
            following=root.blocks[i+1]
            a,b=_PARAGRAPH.fullmatch(block.locator),_PARAGRAPH.fullmatch(following.locator)
            if (a and b and int(b[1])==int(a[1])+1 and _refs_before(source,following,root.scope,by_id)
                    and _plain_body(following.text)):
                candidates.append((following.text.strip(),block.refs+following.refs))
        # Root has a positive course description. Keep scanning until the
        # next top-level context to reject contradictory duplicate headings.
    if candidates:
        if len({text for text,_ in candidates})!=1:return None
        excerpts=candidates[:1]
    else:
        # Independent ordinary course-prose paragraphs can legitimately
        # describe different aspects. Quote at most two in original order,
        # rather than treating different literal sentences as conflicting
        # duplicate formal headings. No merged/artificial claim.
        excerpts=[]; seen=set()
        for text,refs in direct:
            if text not in seen:excerpts.append((text,refs));seen.add(text)
            if len(excerpts)==2:break
        if not excerpts:
            form=_catalogue_description(source,root,by_id)
            if form is None:return None
            excerpts=[form]
    heading={"en":"Confirmed description from the selected course document:","ru":"Подтверждённое описание из выбранного документа курса:",
             "kk":"Таңдалған пән құжатындағы расталған сипаттама:"}[locale]
    title_label={"en":"Course named in the document","ru":"Название курса в документе","kk":"Құжаттағы пән атауы"}[locale]
    rows=[("«"+text+"»",refs) for text,refs in excerpts]
    if root.name is not None:rows.insert(0,(title_label+": «"+root.name+"»",root.anchor.refs))
    return _emit(source,locale,heading,rows,root.scope)


def _safe_component_label(label,strong):
    # A genuinely declared assessment-component column establishes the
    # role of arbitrary course-specific labels. Keep exact source text;
    # never infer a category or treat any generic numerical table as grades.
    return (2<=len(label)<=105 and any(ch.isalpha() for ch in label)
            and not _GRADE_ROW_BAD.search(label) and local_course_overview_scope_quote_safe(label)
            and (strong or bool(CATEGORY.search(label))))


def _explicit_table(group):
    header=group[0]; cells=[v.strip() for v in header.text.split("|")]
    if not 2<=len(cells)<=3 or not _LABEL_HEAD.fullmatch(cells[0]):return []
    strong=bool(_STRONG_COMPONENT_HEAD.fullmatch(cells[0]))
    bare=len(cells)==2 and bool(_BARE_WEIGHT_HEAD.fullmatch(cells[1]))
    choices=[(i,"%" if _PERCENT_HEAD.fullmatch(v) else "points") for i,v in enumerate(cells[1:],1)
             if _PERCENT_HEAD.fullmatch(v) or _POINTS_HEAD.fullmatch(v)]
    if bare:
        # A bare Weight heading alone does not specify units. Every actual
        # component row and any total must state the same unit explicitly.
        explicit=[]
        for row in group[1:]:
            parts=[v.strip() for v in row.text.split("|")]
            if len(parts)!=2:return []
            unit_match=re.fullmatch("("+NUMBER+r")\s*(%|points?|marks?)",parts[1],re.I)
            if unit_match is None:return []
            explicit.append("%" if unit_match[2]=="%" else "points")
        if not explicit or len(set(explicit))!=1:return []
        choices=[(1,explicit[0])]
    if len(choices)!=len(cells)-1 or len({unit for _,unit in choices})!=len(choices):return []
    idx,unit=next(((i,u) for i,u in choices if u=="%"),choices[0])
    facts=[]; names=set(); total=Decimal(0); explicit_total=None
    for row in group[1:]:
        parts=[v.strip() for v in row.text.split("|")]
        if len(parts)!=len(cells):return []
        label=parts[0]
        numbers=[]
        for j,u in choices:
            suffix=r"\s*%?" if u=="%" else r"(?:\s+(?:points?|marks?))?"
            m=re.fullmatch("("+NUMBER+")"+suffix,parts[j],re.I)
            if not m:return []
            numbers.append((j,m[1]))
        value=dict(numbers)[idx]; n=Decimal(value.replace(",","."))
        if TOTAL.fullmatch(label):
            if explicit_total is not None or row is not group[-1]:return []
            explicit_total=n; continue
        key=_grade_label(label)
        if (key in names or not _safe_component_label(label,strong) or not n>0
                or unit=="%" and n>=100):return []
        names.add(key);total+=n;facts.append(Fact(f"{label} — {value}{'%' if unit=='%' else ' points'}",(header,row)))
    if len(facts)<2 or explicit_total is not None and explicit_total!=total:return []
    # An exact unit-bearing table with missing total may still establish
    # individually published values; never infer the omitted assessment.
    if unit=="%" and (total>100 or explicit_total is not None and total!=100):return []
    if explicit_total is not None:
        facts[-1]=Fact(facts[-1].text, facts[-1].evidence+(group[-1],))
    return facts


_MATRIX_ORDINAL = re.compile(r"^(?:no\.?|number|№|#)$",re.I)
_MATRIX_CATEGORY = re.compile(r"^(?:course )?(?:assessment|grading)(?: (?:components?|criteria|type|activity|methods))?$",re.I)


def _matrix_declared(cells):
    return len(cells)>=4 and bool(_MATRIX_ORDINAL.fullmatch(cells[0]) and _MATRIX_CATEGORY.fullmatch(cells[1]))


def _weekly_assessment_matrix(group):
    """Exact native course assessment matrix with explicit final weights.

    Empty calendar cells are structural. Preserve them and the exact row
    locator, require a complete contiguous course-grade table, sequential
    week numbers and row ordinals, a single explicit percentage column,
    no other percentage, and components and stated total exactly 100%.
    No converted point values or inferred assessment from an arbitrary
    timetable. Legacy split-cell extraction cannot preserve empty columns.
    """
    if not 4<=len(group)<=16 or any(len(row.refs)!=1 or row.refs[0]["page_or_section"]!=row.locator for row in group):
        return []
    header=group[0]; heads=[v.strip() for v in header.text.split("|")]
    if not _matrix_declared(heads) or not 4<=len(heads[2:-1])<=20:return []
    if heads[2:-1]!=[str(i) for i in range(1,len(heads)-2)]:return []
    if heads[-1] and not _PERCENT_HEAD.fullmatch(heads[-1]):return []
    facts=[]; names=set(); total=Decimal(0); explicit_total=None
    for i,row in enumerate(group[1:],1):
        cols=[v.strip() for v in row.text.split("|")]
        if len(cols)!=len(heads):return []
        label=cols[1]
        if any(x not in ("","*") for x in cols[2:-1]):return []
        match=re.fullmatch("("+NUMBER+r")\s*%",cols[-1],re.I)
        if match is None:return []
        value=Decimal(match[1].replace(",","."))
        if TOTAL.fullmatch(label):
            if i!=len(group)-1 or cols[0] or any(cols[2:-1]) or explicit_total is not None:return []
            explicit_total=value;continue
        key=_grade_label(label)
        if cols[0]!=str(i) or key in names or not _safe_component_label(label,True) or not 0<value<100:return []
        names.add(key);total+=value;facts.append(Fact(f"{label} — {match[1]}%",(header,row)))
    if len(facts)<2 or total!=100 or explicit_total!=100:return []
    facts[-1]=Fact(facts[-1].text,facts[-1].evidence+(group[-1],))
    return facts


_NEUTRAL_ASSESSMENT = re.compile(r"(?:assessment|grading|evaluation|оценивание|бағалау)\s*[:.]?",re.I)
_HEADERLESS_PERCENT = re.compile(rf"({NUMBER})\s*%")
_HEADERLESS_TOTAL = re.compile(r"(?:жалпы|жиыны)",re.I)
# Explicit table provenance is not a neutral later topic. For the new
# weakly headed literal proof, an unproved named/historical origin must
# deny even at a distance; do not infer that it describes this course.
_HEADERLESS_PRIOR_USE = re.compile(
    r"\b(?:used|adopted|applied|awarded|issued)\s+(?:in|during|for)\s+(?:19|20)\d{2}\b|"
    r"\b(?:использован\w*|принят\w*|применявш\w*)\s+в\s+(?:19|20)\d{2}\b",re.I)
_HEADERLESS_TABLE_STATUS = re.compile(
    r"\b(?:replac(?:ed|ement)|withdrawn|revoked|cancelled|canceled|discarded|illustrative|"
    r"замен[её]н\w*|отмен[её]н\w*|аннулирован\w*|иллюстративн\w*|"
    r"ауыстырыл\w*|алмастырыл\w*|жойыл\w*)\b",re.I)
_HEADERLESS_ORIGIN = re.compile(
    r"\b(?:this|that|the preceding|the above|the next|the following|the)\s+(?:(?:assessment|grading)\s+)?table\s+"
    r"(?:is|was|belongs|applies)\s+(?:from|for|to)\s+(?!(?:this|the current|our)\s+course\b)\S",re.I)
_PLACEHOLDER_TITLE = re.compile(r"(?:selected|uploaded|current|my|untitled|synthetic)?\s*(?:course|syllabus|document|file)|(?:выбранный|текущий|мой)?\s*(?:курс|силлабус|документ)|(?:таңдалған|осы)?\s*(?:пән|силлабус|құжат)",re.I)


def _headerless_category(label):
    key=_grade_label(label)
    return _GRADE_LABELS.get(key,"exam" if key=="финальный экзамен" else None)


def _headerless_percent_table(group):
    """All original native DOCX rows; no implicit units/cell repair."""
    if not 2<=len(group)<=15:return []
    table=_TABLE.fullmatch(group[0].locator)[1]
    facts=[];seen=set();total=Decimal(0)
    for n,row in enumerate(group,1):
        if (row.locator!=f"table:{table},row:{n}" or len(row.refs)!=1
                or row.refs[0]["page_or_section"]!=row.locator):return []
        cells=[cell.strip() for cell in row.text.split("|")]
        if len(cells)!=2:return []
        label,value=cells
        m=_HEADERLESS_PERCENT.fullmatch(value)
        if not m:return []
        weight=Decimal(m[1].replace(",","."))
        if TOTAL.fullmatch(label) or _HEADERLESS_TOTAL.fullmatch(label):
            if n!=len(group) or len(facts)<2 or weight!=total:return []
            fact=facts[-1];facts[-1]=Fact(fact.text,fact.evidence+(row,))
            continue
        key=_headerless_category(label)
        if (key is None or key in seen or not _safe_component_label(label,False)
                or not 0<weight<100):return []
        seen.add(key);total+=weight
        facts.append(Fact(f"{label} — {m[1]}%",(row,)))
    return facts if 2<=len(facts)<=14 and total<=100 else []


def _bare_headerless_title(block,source,scope,by_id):
    if (not _PARAGRAPH.fullmatch(block.locator) or len(block.refs)!=1
            or not _refs_before(source,block,scope,by_id)):return False
    text=block.text.strip()
    return (3<=len(text)<=120 and len(re.findall(r"[^\W\d_]+",text))>=2
            and all(ch not in text for ch in "\n|;:") and not re.search(r"[.!?]$",text)
            and local_course_overview_scope_quote_safe(text)
            and not _PLACEHOLDER_TITLE.fullmatch(text) and not _NONCURRENT_GRADE_CONTEXT.search(text)
            and not _BACKGROUND_FOREIGN.search(text) and not _SCOPE_STOP.match(text)
            and not _UNTITLED_SYLLABUS.fullmatch(text) and not _course_grade_marker(text)
            and not _NEUTRAL_ASSESSMENT.fullmatch(text) and not _BARE_TASK_GRADE_SECTION.fullmatch(text))


def _headerless_root_witness(source,root,before,group_index,course_title,by_id):
    # Named root already proved by existing structural reader. A titleless
    # document does not get a fabricated name: explicit Syllabus + bare
    # title, or exact non-placeholder selected title, permits bounded local
    # partial only. Keep this narrow to the original direct front matter.
    if root.name is not None:return ()
    prior=root.blocks[:group_index-1]
    if (len(prior)==2 and _PARAGRAPH.fullmatch(prior[0].locator) and len(prior[0].refs)==1
            and _UNTITLED_SYLLABUS.fullmatch(prior[0].text.strip())
            and _refs_before(source,prior[0],root.scope,by_id)
            and _bare_headerless_title(prior[1],source,root.scope,by_id)):
        return (prior[0],)
    if (len(prior)==1 and course_title and _bare_headerless_title(prior[0],source,root.scope,by_id)
            and _same(prior[0].text,course_title) and not _PLACEHOLDER_TITLE.fullmatch(course_title.strip())):
        return (prior[0],)
    return None


def _headerless_scope_clear(source,root,group,start,end,course_title):
    import time
    from .local_focus import _current_scope
    from .local_natural_answer import source_conflict,broad_identity_clear
    from .local_noncurrent_section import noncurrent_section_end,_PAST,_PERIOD_OR_RESOURCE
    scope=_current_scope(source)
    if (scope is None or end>scope or source_conflict(source,local_prefix=True)
            or not broad_identity_clear(source,course_title)):return False
    # Entire table, not a current-prefix fragment or a repeated table id.
    table=_TABLE.fullmatch(group[0].locator)[1]
    if tuple(group)!=tuple(b for b in root.blocks if (m:=_TABLE.fullmatch(b.locator)) and m[1]==table):return False
    # Shared persistent section veto plus whole-source direct role/status
    # contradictions. A later ordinary Lab/Credits heading is not by itself
    # a contradiction of an independently proved table.
    deadline=time.monotonic()+.3
    if noncurrent_section_end(source,len(source.full_text),lambda:time.monotonic()<deadline)!=len(source.full_text):return False
    literal=tuple(x.strip() for x in source.full_text.splitlines() if x.strip())
    for line in (*literal,*(a+" "+b for a,b in zip(literal,literal[1:]))):
        if _task_table_role(line) or _NEGATED_GRADE_DECLARATION.match(_grade_heading(line)):return False
        if _TABLE_ROLE_WORD.search(line):
            words=re.findall(r"[^\W\d_]+",line)
            if (_NONCURRENT_GRADE_CONTEXT.search(line) or _HEADERLESS_PRIOR_USE.search(line)
                    or _HEADERLESS_ORIGIN.search(line) or _HEADERLESS_TABLE_STATUS.search(line)
                    or (any(_PAST.fullmatch(w) for w in words)
                        and any(_PERIOD_OR_RESOURCE.fullmatch(w) for w in words))):
                return False
    # Don't choose a convenient table when another percentage table or
    # explicit known assessment row competes anywhere in the source.
    for span in source.spans:
        if start<=span.start and span.end<=end:continue
        if _TABLE.fullmatch(span.locator) and re.search(r"[%٪]",normalize("NFKC",span.excerpt)):return False
        for line in span.excerpt.splitlines():
            m=WEIGHT.fullmatch(line.strip())
            if m and m[3]=="%" and _headerless_category(m[1]):return False
    return True


def local_table_grade_answer(source,locale,course_title=None,*,incomplete_fields=None,complete_percent_fields=None):
    """Coherent current assessment table, no guessed points-to-% conversion.

    Exact selected-document identity and root scope stop on foreign material.
    Prefer existing verified table grammar and additionally accept exact
    explicit header units in two/three-column DOCX tables. Conflicting
    complete tables deny rather than selecting a convenient one.
    """
    if locale not in ("en","ru","kk"):return None
    root=_current_root(source,course_title,allow_untitled=True)
    if root is None:return None
    groups=[]; current=[]; previous=None
    by_id={str(span.chunk_id):(idx,span) for idx,span in enumerate(source.spans)}
    # For a titleless selected document require independent course-level
    # provenance BEFORE the grade table, not merely a numeric rubric.
    untitled_course_end=None; grade_markers=[]
    if root.name is None:
        overview=local_root_overview_answer(source,locale,course_title)
        if overview:
            span_by_uuid={span.chunk_id:span for span in source.spans}
            untitled_course_end=max(span_by_uuid[c.chunk_id].start+c.quote_end for c in overview.citations)
        for i,block in enumerate(root.blocks):
            if not _inside_root(source,block,root.scope,by_id):break
            if not _refs_before(source,block,root.scope,by_id):continue
            end=max(by_id[r["chunk_id"]][1].end for r in block.refs)
            if i<12 and _UNTITLED_SYLLABUS.fullmatch(block.text.strip()):
                untitled_course_end=min(untitled_course_end or end,end)
            if (_UNTITLED_GRADE.fullmatch(block.text.strip()) or _COURSE_GRADE_DECLARATION.match(block.text.strip())):
                grade_markers.append(end)
    for block in root.blocks[root.index+1:]:
        if not _inside_root(source,block,root.scope,by_id):break
        m=_TABLE.fullmatch(block.locator)
        key=(int(m[1]),int(m[2])) if m else None
        if current and (key is None or key!=(previous[0],previous[1]+1)):
            groups.append(current);current=[]
        if key is not None:current.append(block)
        previous=key
    if current:groups.append(current)
    candidates={}
    for group in groups:
        first=group[0]
        group_index=root.blocks.index(first)
        start=min(by_id[r["chunk_id"]][1].start for r in first.refs)
        root_start=(max(by_id[r["chunk_id"]][1].end for r in root.anchor.refs)
                    if root.anchor is not None else 0)
        # Scan the original interval, not only citable headings: a buried
        # subordinate grading heading is still a boundary. An unrelated
        # credits section is not the grade even if its rows add to 100.
        prefix=source.full_text[root_start:start]
        group_end=max(by_id[r["chunk_id"]][1].end for row in group for r in row.refs)
        if _blocked_grade_section(prefix) or _adjacent_grade_role_conflict(source,group_end):continue
        before=(root.blocks[group_index-1] if group_index>root.index+1 else None)
        marker=(before if (before is not None and _TABLE.fullmatch(first.locator)[2]=="1"
                           and "\n" not in before.text and _PARAGRAPH.fullmatch(before.locator)
                           and _course_grade_marker(before.text)
                           and _refs_before(source,before,root.scope,by_id)
                           and len(before.refs)==1
                           and by_id[before.refs[0]["chunk_id"]][1].end<=start
                           and not source.full_text[by_id[before.refs[0]["chunk_id"]][1].end:start].strip()
                           and _positive_grade_prefix(prefix,root.name)) else None)
        cells=[v.strip() for v in first.text.split("|")]
        matrix=_matrix_declared(cells)
        declared=(matrix or (len(cells)>=2 and bool(_LABEL_HEAD.fullmatch(cells[0])) and
                  any(_PERCENT_HEAD.fullmatch(v) or _POINTS_HEAD.fullmatch(v) or _BARE_WEIGHT_HEAD.fullmatch(v) for v in cells[1:])))
        # A direct original neutral or positive assessment declaration can
        # give headerless native rows a local role. Unknown/malformed rows
        # cannot disappear into the old complete-candidate parser.
        direct=(before if (before is not None and _TABLE.fullmatch(first.locator)[2]=="1"
                and "\n" not in before.text and _PARAGRAPH.fullmatch(before.locator)
                and len(before.refs)==1 and _refs_before(source,before,root.scope,by_id)
                and by_id[before.refs[0]["chunk_id"]][1].end<=start
                and not source.full_text[by_id[before.refs[0]["chunk_id"]][1].end:start].strip()
                and (_NEUTRAL_ASSESSMENT.fullmatch(before.text.strip()) or _course_grade_marker(before.text))) else None)
        headerless=bool(direct is not None and not declared and len(first.refs)==1
                        and first.refs[0]["page_or_section"]==first.locator)
        if root.name is None and not headerless:
            start=min(by_id[r["chunk_id"]][1].start for r in group[0].refs)
            preceding_grade=any(end<=start for end in grade_markers)
            course_proof=untitled_course_end is not None and untitled_course_end<=start
            # Explicit typed assessment table or a coherent existing grade
            # table in an independently labelled course-grade section.
            if not (preceding_grade or course_proof and (declared or bool(_LABEL_HEAD.fullmatch(cells[0])))):
                if declared:return None
                continue
        if len(group)<2 or len(group)>16 or any(_NONCURRENT_GRADE_CONTEXT.search(row.text) for row in group):
            if declared or headerless:return None
            continue
        # A second declared current table is real competing evidence even if
        # incomplete/malformed. Do not silently pick the convenient complete
        # one. Unrelated resources/other tables do not have this declaration.
        if headerless:
            witness=_headerless_root_witness(source,root,direct,group_index,course_title,by_id)
            if witness is None or not _headerless_scope_clear(source,root,group,start,group_end,course_title):return None
            exact=_headerless_percent_table(group)
            if not exact:return None
            # The direct neutral label and independently proved source
            # marker are literal evidence, not proof of completeness.
            fact=exact[0];exact[0]=Fact(fact.text,(*witness,direct,*fact.evidence))
            versions=[exact]
        elif declared:
            exact=_weekly_assessment_matrix(group) if matrix else _explicit_table(group)
            if not exact:return None
            versions=[exact]
        else:
            # Existing parser operates on one physically contiguous table.
            versions=list(_legacy_complete_candidates(list(lines(group)),False))
        for facts in versions:
            if not facts or len(facts)<2:continue
            signature=_grade_signature(facts)
            if signature is None or any(not _safe_component_label(f.text.rpartition(" — ")[0],
                    declared and (matrix or bool(_STRONG_COMPONENT_HEAD.fullmatch(cells[0])))) for f in facts):continue
            if len({v[0] for v in signature})!=len(signature):continue
            candidates.setdefault(signature,(facts,marker))
    if len(candidates)!=1:return None
    facts,marker=next(iter(candidates.values())); output=[]
    for i,fact in enumerate(facts):
        label,_,value=fact.text.rpartition(" — ")
        refs=tuple(r for evidence in fact.evidence for r in evidence.refs)
        if i==0:
            if marker is not None:refs=marker.refs+refs
            if root.anchor is not None:refs=root.anchor.refs+refs
        output.append((f"{category(label,locale=='ru')} — {value}",refs))
    signature=_grade_signature(facts)
    full_percent=bool(signature and all(unit=="%" for _,unit,_ in signature)
                      and sum(value for _,_,value in signature)==Decimal(100))
    course_percent=full_percent and marker is not None
    # Summing the published weights alone does not prove their course role.
    heading=({"en":"Confirmed assessment values in the selected document (sum 100%):",
              "ru":"Подтверждённые доли оценивания из выбранного документа (сумма 100%):",
              "kk":"Таңдалған құжаттағы расталған бағалау үлестері (жалпы 100%):"} if course_percent else
             {"en":"Confirmed values in an assessment table (not verified as the overall course grade):",
              "ru":"Подтверждённые значения из таблицы оценивания (не подтверждены как общая оценка курса):",
              "kk":"Бағалау кестесіндегі расталған мәндер (пәннің жалпы бағасы екені расталмады):"} if full_percent else
             {"en":"Confirmed values from an assessment table in the selected document (may be incomplete):",
              "ru":"Подтверждённые значения из таблицы оценивания в выбранном документе (возможно, не все компоненты):",
              "kk":"Таңдалған құжаттағы бағалау кестесінің расталған мәндері (толық болмауы мүмкін):"})[locale]
    title_label={"en":"Course named in the document","ru":"Название курса в документе","kk":"Құжаттағы пән атауы"}[locale]
    if root.name is not None:output.insert(0,(title_label+": «"+root.name+"»",root.anchor.refs))
    answer=_emit(source,locale,heading,output,root.scope)
    from .grade_context import contradicted_grades
    if answer is not None and contradicted_grades(source,course_title,answer):return None
    if answer is not None and course_percent and complete_percent_fields is not None:
        complete_percent_fields.add("grading")
    if (answer is not None and incomplete_fields is not None and signature
            and all(unit=="%" for _,unit,_ in signature) and not course_percent):
        incomplete_fields.add("grading")
    return answer

def local_root_evidence(source,field,locale,course_title):
    """Only separately verified root-local overview/grade, never external scope."""
    if field=="overview":return local_root_overview_answer(source,locale,course_title)
    if field=="grading":return local_table_grade_answer(source,locale,course_title)
    return None
