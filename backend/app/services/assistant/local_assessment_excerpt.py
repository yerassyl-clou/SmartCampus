"""Literal excerpts from a formally identified, explicitly selected syllabus.

A weekly calendar is not a second set of grade weights. Never infer a
conversion from points, or transfer a calendar value to an assessment label.
"""

import re
from unicodedata import normalize

from .grade_context import contradicted_grades
from .local_compound import (
    _APPENDIX,
    _BOUNDARY,
    _CHANGE,
    _GRADE_HOLD,
    disputed_document,
)
from .local_course_root import (
    _current_root,
    _safe_component_label,
    catalogue_identity_conflict,
)
from .local_focus import _current_scope
from .local_natural_answer import local_natural_answer, source_conflict
from .local_natural_intents import NaturalIntent
from .validate import known_prompt_directive

_HEADING = re.compile(r"COURSE ASSESSMENT (?:PARAMETERS|CRITERIA)", re.IGNORECASE)
_ROW = re.compile(r"((page|table):[1-9]\d*),row:([1-9]\d*)")
_TERM = re.compile(r"(?:Semester|Term): ((?:Fall|Spring|Summer|Winter) \d{4})", re.IGNORECASE)
_CAUTION = {
    "en": "The weekly schedule uses different labels. The percentages below are quoted only from the assessment table. Check the final calculation with your instructor.",
    "ru": "В недельном плане другие названия. Проценты приведены только по таблице оценивания. Итоговый расчёт уточните у преподавателя.",
    "kk": "Апталық жоспарда атаулар өзгеше. Пайыздар тек бағалау кестесінен алынды. Қорытынды есепті оқытушыдан нақтылаңыз.",
}
_DRAFT = {
    "en": "Excerpt from the selected syllabus. The final grading policy is unconfirmed.",
    "ru": "Выдержка из выбранного силлабуса. Окончательная схема оценивания не подтверждена.",
    "kk": "Таңдалған силлабустан үзінді. Бағалаудың соңғы тәртібі расталмаған.",
}


def _identity(source, title):
    lines = [(s, t.strip()) for s in source.spans for t in s.excerpt.splitlines() if t.strip()]
    labels = [
        (i, t)
        for i, (_, t) in enumerate(lines)
        if re.match(r"(?:discipline|course (?:name|title)|subject)\s*[:|]", t, re.IGNORECASE)
    ]
    terms = [m[1] for _, t in lines if (m := _TERM.fullmatch(t))]
    headers = [i for i, (_, t) in enumerate(lines) if t.casefold() == "syllabus"]
    if len(labels) != 1 or len(terms) != 1 or len(headers) != 1 or not headers[0] < labels[0][0] < 16:
        return None
    idx, label = labels[0]
    match = re.fullmatch(r"Discipline: ([A-Za-z][A-Za-z -]{2,90})", label, re.IGNORECASE)
    if not match or not any(_TERM.fullmatch(t) for _, t in lines[:16]):
        return None
    name = match[1]
    if title.casefold() in {name.casefold(), f"Syllabus {name} {terms[0]}".casefold()}:
        root = _current_root(source, name)
        if root and root.name and root.name.casefold() == name.casefold():
            return name, lines[idx], False
    # Explicitly marked draft file. Require a unique curriculum code and
    # matching version, quote the literal discipline, never infer a final policy.
    words = name.split()
    if len(words) < 3 or words[-1] not in ("I", "II", "III", "IV"):
        return None
    code = re.findall(r"\bcourse code\s*[-:]\s*[a-z]{2,8}\d{3,5}\b", source.full_text, re.IGNORECASE)
    alias = "".join(w[0] for w in words[:-1]) + str(("I", "II", "III", "IV").index(words[-1]) + 1)
    if (
        len(code) == 1
        and code[0] in lines[idx][0].excerpt
        and title.casefold()
        in {name.casefold(), alias.casefold(), f"{alias} Syllabus {terms[0]} - Draft".casefold()}
    ):
        return name, lines[idx], True
    return None


def _weekly(tail, weights):
    if not tail or not re.fullmatch(
        r"№ \| Assessment criteria \| Weeks \| Total", tail[0].excerpt, re.IGNORECASE
    ):
        return []
    head = _ROW.fullmatch(tail[0].locator)
    if not head or head[2] != "table":
        return []
    rows = []
    for s in tail:
        if not s.locator.startswith(head[1] + ",row:"):
            break
        if s.locator != f"{head[1]},row:{len(rows) + 1}":
            return []
        rows.append(s)
    if len(rows) != len(weights) + 4 or not re.fullmatch(
        r"№ \| Assessment criteria (?:\| \d+ ){2,24}\| Total", rows[1].excerpt
    ):
        return []
    if not re.fullmatch(r"\d+\. \| Attendance must be more than \d{1,2}%", rows[2].excerpt, re.IGNORECASE):
        return []
    if not re.fullmatch(r"\| Total (?:\| \d+ )+\| 100", rows[-1].excerpt):
        return []
    labels = []
    for s, value in zip(rows[3:-1], weights):
        cells = [t.strip() for t in s.excerpt.split("|")]
        if (
            len(cells) < 4
            or not re.fullmatch(r"\d+\.", cells[0])
            or cells[-1] != str(value)
            or not re.fullmatch(r"[A-Za-z /-]{3,75}", cells[1])
            or any(t and not re.fullmatch(r"\d+(?:\.\d+)?", t) for t in cells[2:-1])
        ):
            return []
        labels.append((s, cells[1]))
    return labels


def _repeat_calendar(rows, tail):
    # PDF line wraps may leave a label on the text immediately above
    # its row. Order alone cannot establish that a schedule is a repeat.
    def compact(t):
        return re.sub(r"[\s*/-]+", "", t.casefold())

    series = [(i, s) for i, s in enumerate(tail) if _ROW.fullmatch(s.locator) and "%" in s.excerpt]
    if len(series) != len(rows):
        return False
    values = []
    for ordinal, (primary, (idx, s)) in enumerate(zip(rows, series), 1):
        m = re.fullmatch(r"([^%\d]+?) (\d{1,3}) ?%", primary.excerpt)
        if not m or not s.locator.startswith("page:"):
            return False
        target = compact(m[1]) + m[2] + "%"
        if ordinal < len(rows):
            target = str(ordinal) + target
        printed = compact(s.excerpt)
        if printed != target and (
            not idx
            or not s.excerpt.startswith("*")
            or not compact(tail[idx - 1].excerpt + printed).endswith(target)
        ):
            return False
        values.append(int(m[2]))
    return sum(values[:-1]) == 100 and values[-1] == 100


def _competing_evidence(source):
    """Reject an additional declaration, displaced numeric row or changed owner.

    A points calendar can be repeated, but its explicit total cannot change.
    Only the nested marks layout can contain a separate marks column.
    """
    practice = False
    marks_page = None
    schedule_final = None
    for n, span in enumerate(source.spans):
        for raw in span.excerpt.splitlines():
            line = " ".join(normalize("NFKC", raw).split()).casefold()
            if n == 0 and line == "силлабус практики":
                practice = True
            if (
                n
                and re.search(r"\bcourse code\s*[-:—]|\bнаименование практики\b", line)
                or practice
                and re.match(
                    r"(?:term|semester|discipline|course title|course name|предмет|дисциплина)\s*[:|]", line
                )
            ):
                return True
            if line == "course assessments criteria":
                marks_page = span.locator
            if re.search(r"\d+\s*marks\b", line) and (
                not marks_page or not span.locator.startswith(marks_page + ",row:")
            ):
                return True
            if re.match(r"^(?:total|итого)\s*\|", line) and not re.fullmatch(
                r"(?:total|итого)\s*\|\s*100\s*%?", line
            ):
                return True
            if (
                marks_page
                and line.startswith("final exam ")
                and span.excerpt.startswith("Course assessment schedule\n")
            ):
                if schedule_final or not re.fullmatch(r"final exam \d{1,2}", line):
                    return True
                schedule_final = line.split()[-1]
                continue
            if re.search(
                r"^(?:final exam(?:ination)?|midterm|project|attendance|итоговый экзамен|проект)\s*(?:[|:–—-]\s*)?\d+\s*(?:points?|балл\w*)?$",
                line,
            ):
                return True
            if re.search(r"(?:защита отч[ёе]та|содержание отч[ёе]та|посещаемость).{0,35}\d+$", line) and (
                not practice or not span.excerpt.startswith("Критерии оценки производственной практики")
            ):
                return True
    if schedule_final and not re.search(
        r"^Final Examination \|.*\| " + schedule_final + r"$", source.full_text, re.MULTILINE
    ):
        return True
    text = " ".join(normalize("NFKC", source.full_text).casefold().split())
    return bool(
        re.search(
            r"\b(?:вес[аы]?|балл\w*|оценк\w*|таблиц\w*|критери\w*|процент\w*)\b[^.!?]{0,68}"
            r"\b(?:друг\w*|изменен\w*|изменён\w*|иной|не за|не для|за задание|не примен\w*|принадлеж\w*|аннулир\w*|недействительн\w*)\b|"
            r"\b(?:weights?|table|figures|breakdown|marks|percentages?|assessment)\b[^.!?]{0,45}"
            r"\b(?:not this|not applicable|not current|not valid|another|different|retracted|rescinded|void|for the assignment)\b",
            text,
        )
    )


def assessment_excerpt(source, title, locale):
    if (
        not title
        or source.coverage != "manifest_verified"
        or source_conflict(source, local_prefix=True)
        or disputed_document(source)
        or catalogue_identity_conflict(source)
        or known_prompt_directive(normalize("NFKC", source.full_text))
        or _competing_evidence(source)
    ):
        return None
    from .local_pdf_assessment import pdf_table

    if pdf := pdf_table(source, title, locale):
        return pdf
    if contradicted_grades(source, title):
        return None
    identity = _identity(source, title)
    if not identity:
        return None
    name, discipline, draft = identity
    spans = source.spans
    headings = [
        (i, t.strip())
        for i, s in enumerate(spans)
        for t in s.excerpt.splitlines()
        if _HEADING.fullmatch(t.strip())
    ]
    if len(headings) != 1:
        return None
    i, heading = headings[0]
    prefix = source.full_text[: spans[i].end]
    prose = " ".join(normalize("NFKC", source.full_text).split())
    if known_prompt_directive(prose):
        return None
    # Only a later task-specific bonus can be independent of a signed
    # assessment section. No global rule or text in the source is removed.
    for match in _GRADE_HOLD.finditer(prose):
        before = prose[max(0, match.start() - 90) : match.start()]
        if (
            draft
            and match[0].casefold() == "rubric"
            and heading in prose[: match.start()]
            and re.search(r"\bbonus\b[^.?!%]{0,65}\bassignment $", before, re.IGNORECASE)
        ):
            continue
        return None
    if (
        any(_BOUNDARY.match(t.strip()) or _APPENDIX.match(t.strip()) for t in prefix.splitlines())
        or _CHANGE.search(prose)
        or re.search(
            r"\b(?:sample|illustrative|another course|other course|archived|previous semester|foreign course|assignment grading|project assessment)\b",
            prose,
            re.IGNORECASE,
        )
        or discipline[0].start >= spans[i].start
        or len(spans) <= i + 3
    ):
        return None
    first = _ROW.fullmatch(spans[i + 1].locator)
    if not first or (first[2] == "page") != draft:
        return None
    scope = _current_scope(source)
    rows = []
    for s in spans[i + 1 :]:
        if not s.locator.startswith(first[1] + ",row:"):
            break
        if s.locator != f"{first[1]},row:{int(first[3]) + len(rows)}" or not scope or s.end > scope:
            return None
        rows.append(s)
    if not 3 <= len(rows) <= 12 or not re.fullmatch(r"Total (?:\| )?100 ?%", rows[-1].excerpt, re.IGNORECASE):
        return None
    if any(re.search(r"\d\s*%", v.excerpt) for v in spans[: i + 1]):
        return None
    parts = [discipline, (spans[i], heading)]
    tail = spans[i + 1 + len(rows) :]
    if draft:
        answer, _ = local_natural_answer(source, NaturalIntent(("grading",)), locale, course_title=title)
        if not answer or [(c["chunk_id"], c["quote"]) for c in answer["citations"]] != [
            (str(s.chunk_id), s.excerpt) for s in rows[:-1]
        ]:
            return None
        if not _repeat_calendar(rows, tail):
            return None
        warning = _DRAFT[locale]
    else:
        if spans[i].excerpt.strip() != heading or first[3] != "1":
            return None
        labels = []
        weights = []
        for s in rows[:-1]:
            m = re.fullmatch(r"([^|%]+) \| (\d{1,2}) ?%", s.excerpt)
            if not m or not _safe_component_label(m[1], False):
                return None
            labels.append(m[1].casefold())
            weights.append(int(m[2]))
        weekly = _weekly(tail, weights)
        if (
            not weekly
            or "final exam" not in labels
            or len(set(labels)) != len(labels)
            or sum(weights) != 100
            or labels == [t.casefold() for _, t in weekly]
            or any(re.search(r"\|\s*\d+\s*%?\s*$", s.excerpt) for s in tail[len(weekly) + 4 :])
        ):
            return None
        parts.extend([(tail[0], tail[0].excerpt), *weekly])
        warning = _CAUTION[locale]
    # Non-tabular grade changes may be written after a calendar.
    for s in tail:
        if _ROW.fullmatch(s.locator):
            continue
        if any(
            re.search(r"\d\s*%", t)
            and not re.search(
                r"\d\s*[-–]\s*\d|(?:missed|absent|mastered|attendance|less than|more than)", t, re.IGNORECASE
            )
            for t in s.excerpt.splitlines()
        ):
            return None
    parts.extend((s, s.excerpt) for s in rows[:-1])
    cites = [
        {
            "document_id": str(source.document_id),
            "chunk_id": str(s.chunk_id),
            "page_or_section": s.locator,
            "quote": t,
        }
        for s, t in parts
    ]
    lines = [f"«{t}» [{n}]" for n, (_, t) in enumerate(parts, 1)]
    if not draft:
        lines.insert(2, "")
        lines.insert(len(lines) - len(rows) + 1, "")
    return name, {
        "kind": "grounded",
        "locale": locale,
        "text": "\n".join([warning, *lines]),
        "citations": cites,
    }
