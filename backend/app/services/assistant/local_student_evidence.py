"""Literal, field-specific evidence from a single named, locked syllabus."""
import re
from unicodedata import normalize

from .local_compound import _quote, disputed_document
from .local_course_root import catalogue_identity_conflict
from .local_focus import _current_scope
from .local_natural_answer import source_conflict
from .validate import known_prompt_directive

_FLAGS = re.I | re.M
_LABELS = {
    "assignments": ("Examples of coursework", "Примеры работ, список неполный", "Тапсырма мысалдары, толық тізім емес"),
    "objective": ("Course aims", "Цели курса", "Курстың мақсаты"),
    "attendance": ("Attendance policy", "Посещаемость", "Сабаққа қатысу"),
}
_PARTIAL = ("Selected excerpts in the original wording", "Выдержки на языке оригинала", "Түпнұсқадағы үзінділер")
_DRAFT = ("Draft syllabus", "Проект силлабуса", "Силлабус жобасы")


def _scope(source, title):
    text = source.full_text
    if (not title or source.coverage != "manifest_verified"
            or catalogue_identity_conflict(source) or disputed_document(source)
            or known_prompt_directive(normalize("NFKC", text))
            or source_conflict(source, local_prefix=True)):
        return None
    end = _current_scope(source, contact_column=True)
    if not end:
        return None
    # An explicit title is required even for a manually selected file.
    roots = list(re.finditer(r"^(?:syllabus|силлабус практики)\s*$", text, _FLAGS))
    labels = list(re.finditer(
        r"^(?:discipline|course title|course name|subject|наименование практики) *[:|—] *(.+)$", text, _FLAGS))
    if len(roots) != 1 or roots[0].start() > 900 or len(labels) > 1:
        return None
    front = text[roots[0].end():end].strip().splitlines()
    if not front:
        return None
    if labels:
        if (labels[0][0] != front[0] and not (len(front) >= 3 and labels[0][0] == front[2]
                and re.fullmatch(r"Academic year: \d{4}/\d{4}", front[0])
                and re.fullmatch(r"Semester: (Fall|Spring|Summer|Winter) \d{4}", front[1]))):
            return None
        name = labels[0][1]
    else:
        if len(front)<2 or not re.fullmatch(r"(?:Fall|Spring|Summer|Winter) Semester, \d{4}[-–]\d{4}",front[1],re.I):
            return None
        name = front[0]
    if title.casefold() != re.sub(r"^[A-Z]{2,8}\d{3,5} +", "", name).casefold():
        return None
    return end


def _interval(source, match):
    """Split only on actual span boundaries. _quote checks uniqueness and safety."""
    cites, parts = [], []
    for span in source.spans:
        start = max(0, match.start() - span.start)
        end = min(len(span.excerpt), match.end() - span.start)
        if start >= end:
            continue
        quote = span.excerpt[start:end].strip()
        if not quote:
            continue
        cites.append(dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),
                          page_or_section=span.locator,quote=quote))
        parts.append(f"«{quote}» [{len(cites)}]")
    return " ".join(parts), cites


def _unique(pattern, text):
    matches = list(re.finditer(pattern,text,_FLAGS))
    return matches[0] if len(matches)==1 else None


def _goal(front, title):
    # Stop before labs, modules and weekly topics, even if they repeat a heading.
    front = re.split(r"^(?:lab(?:oratory)?|module|week|assignment|project|задание|лабораторная)\b",
                     front, maxsplit=1, flags=_FLAGS)[0]
    return (_unique(r"^GENERAL COURSE AIMS:? *(?:The course aims to)?\n(?:1\. |\(1\) )?"
                    r"(?:To |This course aims to )[^.;]{20,500}(?:\.|(?=\n\(2\)))",front)
            or _unique(rf'^"{re.escape(title)}" course aims to [^.\n]{{20,500}}\.',front)
            or _unique(r"^Цели практики:\n– [^;]{20,300};",front)
            or _unique(r"^Course objectives?: (?:Learn|Understand|Develop|To) [^.\n]{12,400}\.",front))


def _attendance(text, end):
    prefix = text[:end]
    # A timetable's lab rows close the overview. A separate grading policy
    # can prove an absence consequence only with its own explicit header.
    if re.match(r"Lab #\d+\n", text[end:],re.I) and not source_conflict_for_policy(text[end:]):
        policy = _unique(r"^Grading policy:$",text)
        if policy and policy.start()>end:
            prefix = text
    policy = _unique(r"^Attention!\n(?:1[.)] )?If ?(?:the )?student miss(?:ed|es) "
                     r"(?:without plausible reason )?more than \d{1,2}% of lessons"
                     r"(?: without a plausible reason, then the)?\s+student\s+receives (?:an )?«F\s*\(Fail\)» grade[.;]",prefix)
    rule = _unique(r"^(?:\d+\. \| )?Attendance must be more than \d{1,2}%",prefix)
    mandatory = _unique(r"^(?:- )?Attendance is mandatory\.",prefix)
    practice = _unique(r"^Посещаемость: Посещаемость [^.]{8,120} обязательна\. При\s+систематических пропусках [^.]{15,200}\.",prefix)
    encouraged = _unique(r"^Attendance of [^.\n]{8,130} is strongly encouraged\. No attendance record will be kept\.",prefix)
    return [m for m in (rule,mandatory,encouraged,policy,practice) if m]


def source_conflict_for_policy(suffix):
    return re.search(r"^(?:appendix|example|sample|module|other course|project rubric|assignment rubric|"
                     r"приложение|пример|модуль)\b",suffix,_FLAGS)


def _assignments(prefix):
    # Only designated work lists and submission rows, never lecture topics.
    patterns = (
        r"^TASKS \(laboratory works(?:/practice|, project)\)\nWeek TSIS Cost \(in points\)"
        r"(?:\n\d{1,2}(?:-\d{1,2})? (?:Lab\d+|Project [A-Z])(?: \([^\n]+\))? \d{1,2}){1,8}",
        r"^Week \| SIS \| Cost \(in points\)(?:\n\d{1,2} \| [^|\n]{2,70} \| \d{1,2}){1,8}",
        r"^SIS / TSIS [–-] comprises [^.:]{5,100} assignments [^:]{5,100}:\n[^.]{1,150}(?:\.[a-z]{2})?[^.]{1,180}\.",
        r"^представляет на кафедру следующие документы:\n– дневник [^;]{20,170};\n– отч[её]т [^;]{20,150};",
        r"^- Active and productive participation in practical exercises\n- Study of [^\n]{5,90}\n- Homework$",
    )
    matches = [_unique(pattern,prefix) for pattern in patterns]
    # Duplicate task names across several attestations describe the same
    # type of deliverable. Do not infer a count, deadline or course weight.
    for pattern in (r"^\| Research Report \| Research Report submission",
                    r"^\| Project / [^|\n]+ \| PPT preparation Oral presentation"):
        matches.append(re.search(pattern,prefix,_FLAGS))
    return [m for m in matches if m]


def student_answer(source, title, fields, locale):
    if fields not in (("objective",),("attendance",),("assignments",)):
        return None
    end = _scope(source,title)
    if not end:
        return None
    lang = ("en","ru","kk").index(locale)
    text = source.full_text
    matches = [_goal(text[:min(end,4000)],title)] if fields[0]=="objective" else _attendance(text,end)
    if fields == ("assignments",):
        matches = _assignments(text[:end])
    items, blocks = [], []
    for match in matches:
        if match and (block:=_quote(_interval(source,match),source,items)):
            blocks.append(block)
    if not blocks:
        return None
    from .local_assessment_excerpt import _identity
    identity = _identity(source,title)
    intro = _DRAFT[lang]+" · " if identity and identity[2] else ""
    heading = intro + _LABELS[fields[0]][lang]+" · "+_PARTIAL[lang]
    result = dict(kind="grounded",locale=locale,text="\n".join([heading,*blocks]),citations=items)
    return fields,fields,(),result


def restricted_student_source(source, title, fields):
    # Do not let lexical fallback revive an unverified named syllabus.
    return (bool(set(fields) & {"attendance", "scale", "assignments", "objective"})
            and re.search(r"^(?:syllabus|силлабус практики)\s*$",source.full_text,_FLAGS)
            and re.search(r"^(?:discipline|наименование практики) *[:|—]",source.full_text,_FLAGS)
            and not _scope(source,title))
