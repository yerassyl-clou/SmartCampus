"""Verified local evidence for independent natural clause fields.

Reuses exact P0 R2 local_focus and P1 R2 closed outline proof, not lexical
scoring. No external routing or writer. Each block retains exact citations
and its own localized caveats; unsafe/missing fields never contaminate
another independently proved field.
"""
from hashlib import sha256
import re
from unicodedata import normalize

from .auto_compose import local_outline_proof
from .validate import (
    Citation, ValidatedAnswer, _safe_quote_for_text, known_prompt_directive,
    _focused_stale_section, _LOCAL_OVERVIEW_OTHER_SYLLABUS, _LOCAL_OVERVIEW_TITLE,
    local_course_overview_scope_quote_safe,
)

_FOCUS = {
 "en":{"overview":"what is this course about","topics":"what topics are covered in this course",
       "attendance":"what are the attendance rules and are there points for attendance","midterm":"which week is the midterm"},
 "ru":{"overview":"что проходит этот предмет","topics":"какие темы изучает предмет",
       "attendance":"какие правила посещения и есть ли за это баллы","midterm":"на какой неделе будет мидтерм"},
 "kk":{"overview":"осы пән туралы қысқаша айтып бер","topics":"осы пәнде қандай тақырыптар оқытылады",
       "attendance":"қатысу ережелері қандай және ол үшін балл бар ма","midterm":"мидтерм қай аптада болады"},
}
_LABEL={
 "en":{"overview":"Confirmed course objective excerpt:","grading":"Confirmed assessment excerpts:","deadlines":"Confirmed submission cutoff (not an exhaustive schedule):",
       "assignments":"Confirmed final deliverable (not a complete assignment list):",
       "week":"Confirmed topic for requested week:","missing":"Other requested details could not be verified from this selected source."},
 "ru":{"overview":"Подтверждённая выдержка о цели курса:","grading":"Подтверждённые выдержки об оценивании:","deadlines":"Подтверждённый срок сдачи (не полный календарь):",
       "assignments":"Подтверждённое итоговое задание (не полный список заданий):",
       "week":"Подтверждённая тема запрошенной недели:","missing":"Остальные запрошенные сведения не удалось подтвердить по выбранному источнику."},
 "kk":{"overview":"Пәннің мақсаты туралы расталған үзінді:","grading":"Бағалау туралы расталған үзінділер:","deadlines":"Расталған тапсыру мерзімі (толық күнтізбе емес):",
       "assignments":"Расталған қорытынды тапсырма (тапсырмалардың толық тізімі емес):",
       "week":"Сұралған аптаның расталған тақырыбы:","missing":"Қалған сұралған мәліметтер таңдалған дереккөзден расталмады."},
}
_BARE_COURSE_HEADING=re.compile(r"^(?P<code>[A-Z]{2,8})\s*\d{2,5}[A-Z]?\s*(?:[:|—–-]\s*|\s+)[^\n]{2,120}$")
_STRUCTURAL_CODE={"WEEK","UNIT","TOPIC","MODULE","LAB","PART","CHAPTER","SECTION","PAGE","TABLE",
                  "LESSON","LECTURE","EXAM","ECTS","COURSE","SESSION"}
_SUBORDINATE=re.compile(
    r"^(?:appendix|annex|supplement|example|sample|illustration|reference schedule|prior semester|previous semester|"
    r"previous term|draft schedule|old schedule|пример|приложение|образец|предыдущий семестр|қосымша|үлгі)\b|"
    r"^(?:week|unit|module|section|chapter|lab|недел\w*|модул\w*|раздел\w*|апта)\b.{0,80}"
    r"\b(?:example|sample|supplemental|obsolete|foreign|prerequisite|reference|пример|образец|пререквизит\w*|үлгі)\b",re.I)



_NEUTRAL_APPENDIX = re.compile(r"^(?:appendix|annex|приложение|қосымша)\s*[:.]?$",re.I)
# A clearly headed example is excluded, not interpreted as normative.
# This exception is prefix-local only and never permits a whole-source send.
_LOCAL_EXAMPLE_HEADING = re.compile(r"^(?:example|illustration|пример|үлгі)(?:\s*[:.]?|\s*[:.–—-]\s*[^\r\n|;]{1,75}|\s+[^\r\n|;]{1,75}[:.]?)$",re.I)


_BENIGN_GRADE_SUFFIX = re.compile(
    r"(?:(?:sample|example|illustration)\s+(?:exercise|activity|problem|task)"
    r"(?:\s*[:–—-]\s*[^\r\n|;]{1,75})?|"
    r"(?:appendix|annex)\s+[a-z0-9]{1,3}\s*[:–—-]\s*(?:reference reading|reading notes|teaching notes|practice exercises)|"
    r"(?:week|unit|module|lesson|lab(?:oratory)?|assignment|exercise)\s*\d{1,3}"
    r"(?:\s*[:–—-]\s*[^\r\n|;]{1,75}|\s+prerequisite review)?)\s*[.]?",re.I)


def _benign_grade_suffix_heading(text):
    return bool(_BENIGN_GRADE_SUFFIX.fullmatch(" ".join(normalize("NFKC",text).split())))


def source_conflict(source,*,local_prefix=False):
    # Ordinary and broad callers retain the original hard veto.
    return _source_conflict(source,local_prefix=local_prefix)


def _source_conflict(source,*,local_prefix=False,benign_suffix_start=None):
    """Explicit prompt/stale/other-syllabus or multiple title veto.

    A recognizable new bare course-code/title after an actual current
    title is not ordinary section evidence (Astra mixed-MATH 201 repro).
    This is a conservative negative, not positive whole-course authority.
    """
    if known_prompt_directive(source.full_text) or _focused_stale_section(source.full_text):
        return True
    title_seen=False; titles=set();previous="";nonempty=0;neutral_appendix=False
    offset=0
    for raw in source.full_text.splitlines(keepends=True):
        start=offset;offset+=len(raw)
        line=" ".join(normalize("NFKC",raw).split())
        if not line:
            continue
        nonempty+=1
        lower=line.casefold()
        if _SUBORDINATE.search(line):
            # Private, independently proved suffix exemption only. A
            # similarly named heading before the grade stays a hard veto.
            benign=(benign_suffix_start is not None and start>=benign_suffix_start
                    and _benign_grade_suffix_heading(line))
            if not (local_prefix and (_NEUTRAL_APPENDIX.fullmatch(line) or _LOCAL_EXAMPLE_HEADING.fullmatch(line) or benign)):
                return True
            # Example headings explicitly mentioning another course or an
            # old/foreign version remain hard vetoes, not just cutoffs.
            from .validate import _LOCAL_OVERVIEW_ALTERNATE_COURSE
            if (_LOCAL_OVERVIEW_ALTERNATE_COURSE.search(line) or
                    re.search(r"\b(?:another|other|foreign|unrelated|obsolete|prior|previous|draft|different)\s+(?:course|subject|syllabus|version)\b",line,re.I)):
                return True
            neutral_appendix=True
        # The explicit neutral Appendix heading only bounds the local
        # prefix; continue scanning the entire source for actual foreign
        # titles/codes, stale versions and injection. The default/broad
        # external check remains unchanged and denies even neutral Appendix.
        if _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(lower) or previous and _LOCAL_OVERVIEW_OTHER_SYLLABUS.match(previous+" "+lower):
            return True
        if neutral_appendix:
            # The bounded local prefix is safe only if an explicit later
            # competing course identity is absent. A title in an unnamed
            # root's appendix/example is not the current course. Inspect
            # embedded/split labels as well as normalized code+title forms.
            from .local_focus import _TITLE_CELL,_code_header
            if (_LOCAL_OVERVIEW_TITLE.fullmatch(lower) or _TITLE_CELL.fullmatch(lower)
                    or re.search(r"\b(?:course (?:name|title)|subject (?:name|title)|discipline (?:name|title))\s*[:|–—]\s*\S",lower,re.I)):
                return True
            code=_code_header(lower)
            if not code and previous and re.fullmatch(r"[a-z]{2,10}",previous) and re.match(r"^\d{2,4}",lower):
                code=_code_header(previous+" "+lower)
            if code and code[1] and len(re.findall(r"[^\W\d_]+",code[1]))>=2:
                return True
        previous=lower
        if title:=_LOCAL_OVERVIEW_TITLE.fullmatch(lower):
            if title["title"]:
                titles.add(title["title"].strip())
                title_seen=True
            if len(titles)>1:
                return True
        elif (title_seen or nonempty>1) and (heading:=_BARE_COURSE_HEADING.fullmatch(line)):
            if heading["code"] not in _STRUCTURAL_CODE:
                return True
    if neutral_appendix:
        # Include the existing split-cell title/code and whole-manifest
        # boundary check, not only the single-line negative classifier.
        from .local_focus import _current_scope
        return _current_scope(source) is None
    return False


def broad_identity_clear(source,course_title):
    """Hard actual source-identity veto, independent of local section layout.

    An owner-selected Ready manifested syllabus can have a user-created
    folder label, ordinary schedule/assessment sections and repeated course
    description headings. These do not themselves identify another course.
    Explicit competing titles/codes, late new identity, embedded foreign
    scope and unproved subordinate roots still deny external broad routing.
    This is a negative precheck; native consent/release/admission remain.
    """
    from .local_focus import (
        _code_header,_COURSE_CODE_LABEL,_TITLE_CELL,_FOCUSED_HEADING_FORMAT,
        _COURSE_HEADER,_SUBORDINATE_HEAD,_NOT_COURSE_CODE,
    )
    from .validate import _LOCAL_OVERVIEW_TITLE
    from .local_course_root import _embedded_structure,_different_assessment_target

    def root_key(text):
        return " ".join(_FOCUSED_HEADING_FORMAT.sub("",normalize("NFKC",text)).casefold().split())

    raw_lines=[raw for raw in source.full_text.splitlines() if root_key(raw)]
    lines=[root_key(raw) for raw in raw_lines]
    active=root_key(course_title)
    names={active} if active else set()
    explicit_names=set()
    codes=set()
    if active_header:=_code_header(active):
        codes.add(active_header[0])
        if active_header[1]:
            names.add(active_header[1])
    # Actual bare title in the source is meaningful, but a generic document
    # label such as "Syllabus ..." is not the course's formal identity.
    bare_root=bool(lines and active and lines[0]==active and not
                  re.match(r"^(?:syllabus|course syllabus|силлабус|пән силлабусы)\b",active,re.I))

    def same_current_name(name):
        header=_code_header(name)
        return name in names or bool(header and (header[0] in codes or header[1] and header[1] in names))

    inline_title=re.compile(r"\b(?:course(?: name| title)?|subject|discipline|название курса|дисциплина|пәннің атауы)\s*[:|—–]\s*\S",re.I)
    inline_code=re.compile(r"(?<!\w)([A-Z]{2,10})[ \t]*([0-9]{2,5})(?:[A-Z])?(?!\w)")
    foreign_link=re.compile(r"\b(?:assessment|grading|grade|weights?|table)\b.{0,100}\b(?:belongs? to|belonging to|for another|for other|for a different)\b",re.I)
    structural_labels=set(_NOT_COURSE_CODE)|{"task","tasks","project","projects","test","tests","practical","practicum"}
    previous=""; pending_label=None; pending_title=False; content_seen=False; actual_root=False
    for i,line in enumerate(lines):
        raw=normalize("NFKC",raw_lines[i]).strip()
        joined=(previous+" "+line).strip()
        # Reuse the reviewed structural checks before any metadata/code
        # early continue, including implicit root text with a second title
        # inside a cell or sentence. Generic self-reference is not a
        # different named course even when no formal title is present.
        observed_name=next(iter(explicit_names)) if explicit_names else active if bare_root else "this course"
        if _embedded_structure(raw,observed_name) or _different_assessment_target(raw,observed_name):
            return False
        if previous and _SUBORDINATE.search(joined):
            return False
        if pending_title:
            if bare_root and not same_current_name(line):
                return False
            names.add(line);explicit_names.add(line);actual_root=True
            if header:=_code_header(line):
                if codes and header[0] not in codes:
                    return False
                codes.add(header[0])
                if header[1]:
                    names.add(header[1])
            pending_title=False;pending_label=None;previous=line
            continue
        title=_LOCAL_OVERVIEW_TITLE.fullmatch(line)
        if title or _TITLE_CELL.fullmatch(line):
            name=title["title"] if title else ""
            if name:
                if "|" in name or ";" in name or re.search(r"\b[a-z]{2,}\.\s+\w+",name):
                    return False
                if bare_root and not same_current_name(name):
                    return False
                if explicit_names and name not in explicit_names:
                    return False
                names.add(name);explicit_names.add(name);actual_root=True
                if header:=_code_header(name):
                    if codes and header[0] not in codes:
                        return False
                    codes.add(header[0])
                    if header[1]:
                        names.add(header[1])
            else:
                pending_title=True
            pending_label=None;previous=line
            continue
        if label:=(_COURSE_CODE_LABEL.fullmatch(line) or _COURSE_CODE_LABEL.fullmatch(line.rstrip(" :|—–-"))):
            value=label["value"] or ""
            if content_seen and not codes:
                return False
            if header:=_code_header(value):
                if codes and header[0] not in codes:
                    return False
                if header[1] and explicit_names and header[1] not in explicit_names:
                    return False
                codes.add(header[0]);actual_root=True
            pending_label=i if not value else None
            previous=line
            continue
        course_heading=_COURSE_HEADER.fullmatch(line)
        if course_heading:
            content_seen=True
            body=course_heading["body"] or ""
            if inline_title.search(body) or foreign_link.search(body):
                return False
            if any(m[1].casefold() not in structural_labels and m[1].casefold()+m[2] not in codes for m in inline_code.finditer(raw)):
                return False
        elif inline_title.search(line) or foreign_link.search(line):
            # A title/foreign attribution embedded in otherwise non-title
            # prose is not a second root we may silently ignore.
            return False
        elif re.match(r"^(?:department|programme|program|faculty|school|кафедра|факультет)\s*[:|—–]",line):
            # Only an actual initial course-code field establishes that
            # identity. A department/programme value embedding another
            # apparent course identifier cannot be flattened into ordinary
            # metadata (including one merged extracted chunk).
            if any(m[1].casefold() not in structural_labels and m[1].casefold()+m[2] not in codes
                   for m in inline_code.finditer(raw)):
                return False
        if (_SUBORDINATE_HEAD.fullmatch(line) or previous and _SUBORDINATE_HEAD.fullmatch(joined)) and not (actual_root or content_seen):
            return False
        # A signed cover sheet can precede the syllabus title. A date such
        # as "On 12.06.2031, protocol №2" is not a competing course ON12.
        protocol = (i < 12 and not (content_seen or actual_root or codes)
                    and pending_label is None and re.fullmatch(
                        r"on (?:0?[1-9]|[12]\d|3[01]) *\. *(?:0?[1-9]|1[0-2]) *\. *20\d{2}, "
                        r"protocol (?:no\.?|#) *\d{1,5}\.?", line))
        direct=None if protocol else _code_header(line)
        split=(_code_header(previous+" "+line) if not direct and previous and
               re.fullmatch(r"[a-z]{2,10}",previous) and re.match(r"^\d{2,4}",line) else None)
        header=direct or split; start=i if direct else i-1
        if header:
            code,name=header
            labelled=pending_label is not None and start==pending_label+1
            # A normal numbered task/project is layout, not a new course
            # identifier. Existing bare arbitrary letter/number codes still
            # require actual same identity or an explicit initial label.
            if ((prefix:=re.match(r"^[a-z]+",code)) and prefix[0] in structural_labels
                    and not name and re.fullmatch(r"[a-z]+\s+[0-9]{1,3}",line)
                    and (actual_root or content_seen)):
                pending_label=None;previous=line;continue
            if codes and code not in codes:
                return False
            if labelled and content_seen and not codes:
                return False
            if not (start==0 or labelled or code in codes or name and name in names):
                return False
            codes.add(code);actual_root=True
            if name:
                names.add(name)
            pending_label=None
        elif not (pending_label==i-1 and re.fullmatch(r"[a-z]{2,10}",line)):
            pending_label=None
        previous=line
    return not pending_title


def _citation(span,start,end):
    quote=span.excerpt[start:end]
    return Citation(span.chunk_id,span.locator,start,end,sha256((span.locator+"\0"+quote).encode()).hexdigest())


def _outline_block(source,field,locale):
    # Only P1 positive closed-source proof may establish later grade/cutoff
    # fields. Unknown heading can prove at most its early adjacent objective.
    proof=local_outline_proof(source)
    if field!="overview" and not proof.external_scope:
        return None
    target={"overview":"objective","deadlines":"deadline","assignments":"deliverable"}.get(field,field)
    selected=[fact for fact in proof.facts if fact.field==target]
    if not selected:
        return None
    used={};count=0;out=[_LABEL[locale][field]]
    for fact in selected:
        span=source.spans[fact.span_index]
        start=span.excerpt.index(fact.line);end=start+len(fact.line)
        if fact.span_index not in used:
            count+=1;used[fact.span_index]=(count,start,end)
        else:
            ordinal,a,b=used[fact.span_index]
            used[fact.span_index]=(ordinal,min(a,start),max(b,end))
        out.append(f"«{fact.line}» [{used[fact.span_index][0]}]")
    citations=tuple(_citation(source.spans[i],start,end) for i,(_,start,end) in used.items())
    return ValidatedAnswer("partial","grounded","\n".join(out),citations)


# Explicit local-only current grade section, e.g. a manifested PDF whose
# second physical page is exactly "Assessment weights\nLabel: N%; ...".
# This is a narrower first-party grammar than a general model or prose
# classifier. No external prompt or optional-provider admission changes.
_EXPLICIT_WEIGHT_HEADING=re.compile(
    r"^(?:assessment weights|grading weights|assessment breakdown|grading breakdown|"
    r"распределение баллов|веса оценивания|бағалау салмақтары)\s*:?[ \t]*$",re.I)
_WEIGHT_LINE=re.compile(r"^([^:;\r\n]{2,60})\s*:\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*%$",re.I)
_FIRST_COURSE_HEADING=re.compile(
    r"^(?:course (?:objectives?|description|overview|aims?|outcomes?)|"
    r"описание (?:курса|дисциплины)|цел[ьи] курса|пәннің (?:сипаттамасы|мақсаты|оқу нәтижелері))\s*:?[ \t]*$",re.I)
_TITLEISH=re.compile(r"^[A-ZА-ЯЁ][a-zа-яё]+(?:[ -][A-ZА-ЯЁ][a-zа-яё]+){0,7}$")
# The narrow adjacent-page proof requires a positive current-course prose
# continuation, not merely the absence of a known code/title. These are
# explicit course objective sentence starts, not topic assertions.
_OBJECTIVE_START=re.compile(
    r"^(?:(?:build|learn|calibrate|compare|analy[sz]e|evaluate|develop|understand|apply|design|create|"
    r"explore|study|identify|describe|use|model|investigate|interpret|assess|test|simulate|explain|"
    r"practice|practise|perform|acquire|demonstrate|provide|introduce|determine|recognize|recognise)\b"
    r"|students?\s+(?:will|should|can|learn|are expected to)\b"
    r"|(?:the|this) course\s+(?:aims|covers|introduces|provides|is designed)\b"
    r"|by the end of (?:this|the) course\b"
    r"|(?:изучить|сформировать|научиться|развить|получить|освоить|проанализировать|"
    r"применять|понять|оценивать|познакомить|исследовать|сравнивать)\b"
    r"|(?:студенты|обучающиеся)\s+(?:будут|научатся|смогут|должны)\b"
    r"|(?:этот|данный)?\s*курс\s+(?:направлен|предназначен|знакомит|охватывает)\b"
    r"|(?:студенттер|білім алушылар)\b|(?:бұл|осы) пән\b)",re.I)

# Existing grammar's reviewed exact categories plus the explicit public
# syllabus assessment labels independently observed in the current QA shape.
_EXTRA_WEIGHT_LABELS={
    "readings":"readings", "literature critique":"literature-critique",
    "homework assignments":"homework", "homework":"homework",
    "term project":"project", "participation":"participation",
}
_WEIGHT_COPY={
    "en":"Explicit assessment weights in the selected syllabus (total 100%):",
    "ru":"В выбранном силлабусе указаны веса оценивания (суммарно 100%):",
    "kk":"Таңдалған силлабуста бағалау үлестері көрсетілген (жалпы 100%):",
}
_RU_LABELS={
    "participation":"Участие","readings":"Чтение учебных материалов","quiz":"Квизы",
    "literature-critique":"Критический анализ литературы","homework":"Домашние задания",
    "project":"Проект","lab":"Лабораторные работы","exam":"Итоговый экзамен",
    "midterm":"Промежуточный экзамен","assignment":"Задания","attendance":"Посещение",
}
_KK_LABELS={
    "participation":"Қатысу","readings":"Оқу материалдарын оқу","quiz":"Квиздер",
    "literature-critique":"Әдебиетті сыни талдау","homework":"Үй тапсырмалары",
    "project":"Жоба","lab":"Зертханалық жұмыстар","exam":"Қорытынды емтихан",
    "midterm":"Аралық емтихан","assignment":"Тапсырмалар","attendance":"Сабаққа қатысу",
}


def _scoped_weight_block(source,locale):
    """Only adjacent first-course-front-matter + exact declared weight page.

    The owner-bound text manifest and R3 source boundary must cover both
    adjacent physical spans. The existing P0 focus helper independently
    confirms the initial course-level front matter, not a later unrelated
    heading. A full explicit same-span percentage list, unique recognized
    assessment categories and total 100 are required. No inference of exam
    points, arithmetic conversion or completeness of general question.
    """
    from decimal import Decimal
    from .local_focus import _current_scope,_code_header,_SUBORDINATE_HEAD,_APPENDIX,local_focused_answer
    from ..grading import _GRADE_LABELS,grades
    from ..syllabus_evidence import passages

    if source.coverage!="manifest_verified" or len(source.spans)<2 or source_conflict(source):
        return None
    scope=_current_scope(source)
    front,grade=source.spans[:2]
    first=re.fullmatch(r"(page|paragraph):1",front.locator)
    if (scope is None or not first or grade.locator!=first[1]+":2"
            or front.start!=0 or grade.end>scope):
        return None
    # First physical span must actually carry the root course section.
    # Requiring the already reviewed P0 exact first-span original body
    # disallows a mere nearby label, later objective, or named other course.
    root_lines=front.excerpt.splitlines()
    if len(root_lines)<2 or not _FIRST_COURSE_HEADING.fullmatch(root_lines[0].strip()):
        return None
    prior=local_focused_answer(source,question="what is this course about",locale="en")
    if prior is None or not prior.citations:
        return None
    body_start=len(root_lines[0])+1
    while body_start<len(front.excerpt) and front.excerpt[body_start].isspace():
        body_start+=1
    body_end=len(front.excerpt.rstrip())
    anchored=any(c.chunk_id==front.chunk_id and c.locator==front.locator and c.quote_start==body_start
                 and c.quote_end==body_end and _citation(front,body_start,body_end).digest==c.digest
                 for c in prior.citations)
    if not anchored:
        return None
    prior_text=front.excerpt[body_start:body_end]
    if (not prior_text.endswith((".","!","?")) or not local_course_overview_scope_quote_safe(prior_text)):
        return None
    previous=""; previous_original=""
    for raw in root_lines[1:]:
        line=" ".join(normalize("NFKC",raw).split())
        if not line:
            continue
        low=line.casefold(); joined=(previous+" "+low).strip()
        # A new objective sentence must positively begin as course-level
        # prose. A standalone lower-case or capitalized unknown title
        # between two objective sentences must not establish scope for a
        # later grade page. Wrapped PDF lines may continue an incomplete
        # sentence, not start a disconnected capitalized paragraph.
        if not previous_original or previous_original.endswith((".","!","?")):
            if not _OBJECTIVE_START.match(line) or len(re.findall(r"[^\W\d_]+",line))<4:
                return None
        elif (line[0].isupper() and not previous_original.endswith((",",";",":","-","–","—"))):
            return None
        # Neither a bare course code/title nor a subordinate/example
        # heading can be smuggled between the positive root and the grade.
        if (_code_header(low) or (previous and re.fullmatch(r"[a-z]{2,10}",previous) and
                re.match(r"^\d{2,4}",low) and _code_header(joined))
                or _SUBORDINATE_HEAD.fullmatch(low) or _APPENDIX.match(low)
                or _LOCAL_OVERVIEW_TITLE.fullmatch(low) or _TITLEISH.fullmatch(line)):
            return None
        previous=low;previous_original=line
    # A single declared weight block, no competing marked declaration anywhere.
    headings=[(span,line.strip()) for span in source.spans for line in span.excerpt.splitlines()
              if _EXPLICIT_WEIGHT_HEADING.fullmatch(line.strip())]
    if len(headings)!=1 or headings[0][0].chunk_id!=grade.chunk_id:
        return None
    grade_lines=grade.excerpt.splitlines()
    if len(grade_lines)<2 or not _EXPLICIT_WEIGHT_HEADING.fullmatch(grade_lines[0].strip()):
        return None
    quote=grade.excerpt.strip()
    if (len(quote)>800 or grade.excerpt.count(quote)!=1
            or not local_course_overview_scope_quote_safe(quote)):
        return None
    data=" ".join(" ".join(grade_lines[1:]).split())
    if not data.endswith("."):
        return None
    parsed=data[:-1].split(";")
    if not 2<=len(parsed)<=14:
        return None
    labels={**_GRADE_LABELS,**_EXTRA_WEIGHT_LABELS};seen=set();fields=[];total=Decimal(0)
    for part in parsed:
        row=_WEIGHT_LINE.fullmatch(part.strip())
        if row is None:
            return None
        label=" ".join(row[1].split()); key=labels.get(label.casefold())
        weight=Decimal(row[2].replace(",","."))
        if key is None or key in seen or not 0<weight<100:
            return None
        seen.add(key);total+=weight
        localized=(_RU_LABELS if locale=="ru" else _KK_LABELS if locale=="kk" else {}).get(key,label)
        if label.casefold()=="term project":
            localized={"ru":"Семестровый проект","kk":"Семестрлік жоба"}.get(locale,label)
        fields.append(f"{localized} — {row[2]}%")
    if total!=100:
        return None
    # Do not introduce a new grade version alongside an already parsed
    # complete or partial native assessment table/formula elsewhere.
    rows=[dict(document_id=str(source.document_id),chunk_id=str(s.chunk_id),
               page_or_section=s.locator,quote=s.excerpt) for s in source.spans]
    if grades(list(passages(rows)),False,calculation=True)[0]:
        return None
    begin=grade.excerpt.index(quote)
    cite=_citation(grade,begin,begin+len(quote))
    # Exact source values and only known category translations. This gives
    # a useful concise local response without assuming a scoring formula.
    answer=_WEIGHT_COPY[locale]+"\n"+"\n".join("- "+v for v in fields)+" [1]"
    return ValidatedAnswer("partial","grounded",answer,(cite,))


def _week_block(source,field,locale):
    """Requested numeric week via the existing reviewed P0 schedule evidence
    primitives, not the generic first-three-topics rendering or a guess.
    One independent exact topic fact only; ambiguous duplicate topics deny.
    """
    from .local_focus import _current_scope,_rows,_safe_ref,_schedule_ref_clear
    from ..course_facts import week_topics
    from ..syllabus_evidence import passages
    scope=_current_scope(source)
    if scope is None:
        return None
    requested=int(field.split(":")[1])
    by_id={str(span.chunk_id):(i,span) for i,span in enumerate(source.spans)}
    facts=week_topics(list(passages(_rows(source))),requested)
    if len(facts)!=1:
        return None
    fact=facts[0]
    refs=[r for evidence in fact.evidence for r in evidence.refs]
    # Same actual week/table source proof as P0, with its schedule
    # cancellation/example-neighbor check applied to every requested row.
    if not refs or any(_safe_ref(source,r,by_id,scope) is None
                       or not _schedule_ref_clear(source,r,by_id) for r in refs):
        return None
    used={}
    for ref in refs:
        i,a,b=_safe_ref(source,ref,by_id,scope)
        if i in used:
            pa,pb=used[i];a,b=min(pa,a),max(pb,b)
        quote=source.spans[i].excerpt[a:b]
        if len(quote)>800 or not local_course_overview_scope_quote_safe(quote) or source.spans[i].excerpt.count(quote)!=1:
            return None
        used[i]=(a,b)
    citations=tuple(_citation(source.spans[i],a,b) for i,(a,b) in used.items())
    # week_topics' existing checked value is not a free-form new claim.
    if not citations or not _safe_quote_for_text(fact.text):
        return None
    text=_LABEL[locale]["week"]+f"\n{requested}: «{fact.text}» "+"".join(f"[{i+1}]" for i in range(len(citations)))
    return ValidatedAnswer("partial","grounded",text,citations)


def _grading_block(source,locale,course_title,*,allow_partial=False,incomplete_fields=None,complete_percent_fields=None):
    from .grade_context import contradicted_grades
    answer=_outline_block(source,"grading",locale)
    if answer is None:
        answer=_scoped_weight_block(source,locale)
    if answer is None:
        from .local_explicit_paragraph_grade import explicit_paragraph_grade_answer
        answer=explicit_paragraph_grade_answer(source,locale)
    if answer is not None and contradicted_grades(source,course_title,answer):return None
    if answer is None and course_title:
        from .local_course_root import local_table_grade_answer
        answer=local_table_grade_answer(source,locale,course_title,incomplete_fields=incomplete_fields,
                                        complete_percent_fields=complete_percent_fields)
    if answer is None and course_title:
        from .local_current_percentage import local_current_percent_answer
        answer=local_current_percent_answer(source,locale,course_title,allow_partial=allow_partial,
                                            incomplete_fields=incomplete_fields,
                                            complete_percent_fields=complete_percent_fields)
    return answer


def _assignment_block(source,locale,course_title):
    # The selected syllabus may explicitly name a deliverable; do not
    # derive actual assignments or invent deadlines from assessment weights.
    answer=_outline_block(source,"assignments",locale)
    if answer is not None:
        return answer
    assessed=_grading_block(source,locale,course_title)
    if assessed is None:
        return None
    # Assessment categories (including exams/attendance) are relevant to a
    # question about coursework, but do not establish an exhaustive list
    # or instructions for the assignments. Preserve exact cited values.
    from dataclasses import replace
    note={
        "en":"The syllabus confirms these assessment components. This is not a full assignment list or instructions.",
        "ru":"В силлабусе подтверждены следующие компоненты оценивания. Это не полный список заданий и не инструкции к ним.",
        "kk":"Силлабуста мына бағалау құрамдастары расталған. Бұл тапсырмалардың толық тізімі немесе нұсқаулығы емес.",
    }[locale]
    return replace(assessed,text=note+"\n"+assessed.text)


def local_natural_answer(source,intent,locale,*,course_title="",incomplete_fields=None,complete_percent_fields=None):
    """Return (history shape, evidence fields); optional private caller-owned
    sets identify incomplete fields and positively proved percentage sums.
    A proved sum is not a whole grading policy. No metadata enters history.
    """
    if source.coverage!="manifest_verified" or intent.blocked or source_conflict(source,local_prefix=True):
        return None,()
    from .local_focus import local_focused_answer
    by_id={span.chunk_id:span for span in source.spans}
    out=[];items=[];used={};covered=[]
    focused={}
    for field in intent.fields:
        incomplete=set(); complete_percent=set()
        if field=="grading":
            answer=_grading_block(source,locale,course_title,allow_partial=True,incomplete_fields=incomplete,
                                  complete_percent_fields=complete_percent)
        elif field=="deadlines":
            answer=_outline_block(source,field,locale)
        elif field=="assignments":
            answer=_assignment_block(source,locale,course_title)
        elif field.startswith("week:"):
            answer=_week_block(source,field,locale)
        elif field in _FOCUS[locale]:
            kind=field
            if kind not in focused:
                focused[kind]=local_focused_answer(source,question=_FOCUS[locale][kind],locale=locale)
            answer=focused[kind]
            if answer is None and field in {"overview","topics"}:
                answer=_outline_block(source,"overview",locale)
                if answer is None and course_title:
                    from .local_course_root import local_root_overview_answer
                    answer=local_root_overview_answer(source,locale,course_title)
                if answer is not None and field=="topics":
                    from dataclasses import replace
                    caveat={"en":"Full topic list not verified; here is the relevant course description.",
                            "ru":"Полный список тем не подтверждён; ниже сведения о содержании курса.",
                            "kk":"Тақырыптардың толық тізімі расталмады; төменде пәннің сипаттамасы."}[locale]
                    answer=replace(answer,text=caveat+"\n"+answer.text)
        else:
            continue
        if (type(answer) is not ValidatedAnswer or answer.status!="partial" or
                answer.kind!="grounded" or not answer.citations or
                not _safe_quote_for_text(re.sub(r"\[\d+\]","",answer.text))):
            continue
        # Existing history schema permits one exact quote per message/chunk.
        # Never join disjoint independent claims across unknown intervening
        # text. An already valid enclosing quote can cover the other claim;
        # otherwise omit that independent field, keeping the first safely.
        trial=[dict(row) for row in items]; allocated=dict(used); mapping={}
        for ordinal,cite in enumerate(answer.citations,1):
            span=by_id.get(cite.chunk_id)
            if (span is None or span.locator!=cite.locator or
                    not 0<=cite.quote_start<cite.quote_end<=len(span.excerpt) or
                    _citation(span,cite.quote_start,cite.quote_end).digest!=cite.digest):
                break
            quote=span.excerpt[cite.quote_start:cite.quote_end]
            if (not local_course_overview_scope_quote_safe(quote) or span.excerpt.count(quote)!=1):
                break
            row=dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),
                     page_or_section=span.locator,quote=quote)
            if span.chunk_id in allocated:
                index=allocated[span.chunk_id]
                old=trial[index-1]["quote"]
                if quote not in old:
                    if old in quote:
                        trial[index-1]=row
                    else:
                        break
            else:
                index=len(trial)+1;allocated[span.chunk_id]=index;trial.append(row)
            mapping[ordinal]=index
        else:
            markers=[int(v) for v in re.findall(r"\[(\d+)\]",answer.text)]
            if not markers or set(markers)!=set(mapping) or len(trial)>32:
                continue
            text=re.sub(r"\[(\d+)\]",lambda m:f"[{mapping[int(m[1])]}]",answer.text)
            if sum(len(v) for v in out)+len(text)>9000:
                continue
            items,used=trial,allocated
            out.append(text);covered.append(field)
            if incomplete_fields is not None:
                incomplete_fields.update(incomplete)
            if complete_percent_fields is not None:
                complete_percent_fields.update(complete_percent)
    if not out:
        return None,()
    if intent.unknown or len(covered)!=len(intent.fields):
        out.append(_LABEL[locale]["missing"])
    return dict(kind="grounded",locale=locale,text="\n\n".join(out),citations=items),tuple(covered)
