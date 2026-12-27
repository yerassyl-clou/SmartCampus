"""Literal, field-specific evidence from a single named, locked syllabus."""

import re
from unicodedata import normalize

from .local_compound import _CHANGE, _MISSING, _NAMES, _quote, disputed_document
from .local_course_root import catalogue_identity_conflict
from .local_focus import _current_scope
from .local_natural_answer import source_conflict
from .validate import known_prompt_directive

_FLAGS = re.IGNORECASE | re.MULTILINE
_LABELS = {
    **_NAMES,
    "exam_date": (
        "Final exam schedule, exact date unverified",
        "План экзамена, точная дата не подтверждена",
        "Емтихан кестесі, нақты күні расталмады",
    ),
    "midterm": ("Midterm schedule", "Неделя мидтерма", "Межелік бақылау аптасы"),
    "guidance": ("advice for earning a high grade", "рекомендации для высокой оценки", "жоғары баға алу кеңестері"),
    "priorities": ("course priorities", "приоритеты курса", "курс басымдықтары"),
    "outcomes": ("Learning outcomes", "Результаты обучения", "Оқу нәтижелері"),
    "scale": (
        "Grade ranges only, other conditions may apply",
        "Диапазоны оценок, возможны дополнительные условия",
        "Баға аралықтары, қосымша шарттар болуы мүмкін",
    ),
    "assignments": (
        "Examples of coursework",
        "Примеры работ, список неполный",
        "Тапсырма мысалдары, толық тізім емес",
    ),
    "objective": ("Course aims", "Цели курса", "Курстың мақсаты"),
    "attendance": ("Attendance policy", "Посещаемость", "Сабаққа қатысу"),
}
_PARTIAL = (
    "Selected excerpts in the original wording",
    "Выдержки на языке оригинала",
    "Түпнұсқадағы үзінділер",
)
_DRAFT = ("Draft syllabus", "Проект силлабуса", "Силлабус жобасы")


def _cover_alias(source, title, name, front):
    """Local excerpts only. Verify a generated file label against the cover.

    Never do a substring match on a user folder. Require the exact printed
    subject and term, or a printed acronym repeated on the same cover.
    """
    from .local_assessment_excerpt import _identity
    from .local_natural_answer import broad_identity_clear

    identity = _identity(source, title)
    if identity and identity[2] and identity[0] == name:
        return True
    if not broad_identity_clear(source, title):
        return False
    label = re.sub(r"[ _]+", " ", title.casefold())
    if re.fullmatch(r"(?:fall|spring|summer|winter) semester, \d{4}[-–]\d{4}", front[1].casefold()):
        term = front[1].split()[-1]
        prefix = f"syllabus {name.casefold()} {term}"
        # Optional filename suffix is a printed instructor surname + initial.
        teacher = _unique(r"^Instructor: ([A-Za-z -]{3,90})(?:, [a-z ]+)?$", "\n".join(front[:12]))
        if teacher:
            parts = teacher[1].casefold().split()
            return len(parts) >= 2 and label in (prefix, f"{prefix} {parts[-1]}{parts[0][0]}")
        return label == prefix
    acronym = re.fullmatch(r"([A-Z]{2,5})/([A-Z]{2,5}) [A-Za-z]{3,30}", name)
    term = re.fullmatch(r"Term: (?:Autumn|Fall|Spring|Summer|Winter) (20\d{2})", front[1], re.I)
    if not (acronym and term):
        return False
    short = "/".join(acronym.groups())
    if not any(re.fullmatch(rf"General \| {short} (?:Autumn|Fall|Spring|Summer|Winter) {term[1]}", t)
               for t in front[:12]):
        return False
    return bool(re.fullmatch(
        rf"(?:syllabus )?{acronym[1]}[ /-]?{acronym[2]}(?: (?:20)?{term[1][-2:]})?", label, re.I))


def _scope(source, title):
    text = source.full_text
    if (
        not title
        or source.coverage != "manifest_verified"
        or catalogue_identity_conflict(source)
        or disputed_document(source)
        or known_prompt_directive(normalize("NFKC", text))
        or source_conflict(source, local_prefix=True)
    ):
        return None
    end = _current_scope(source, contact_column=True)
    if not end:
        return None
    # An explicit title is required even for a manually selected file.
    roots = list(re.finditer(r"^(?:syllabus|силлабус практики)\s*$", text, _FLAGS))
    labels = list(
        re.finditer(
            r"^(?:discipline|course title|course name|subject|наименование практики) *[:|—] *(.+)$",
            text,
            _FLAGS,
        )
    )
    if re.search(
        r"^(?:previous|old|revoked|withdrawn|superseded|obsolete|foreign|another) (?:syllabus|course|policy|assessment)\b",
        text,
        _FLAGS,
    ):
        return None
    if len(roots) != 1 or roots[0].start() > 900 or len(labels) > 1:
        return None
    front = text[roots[0].end() : end].strip().splitlines()
    if not front:
        return None
    if labels:
        if labels[0][0] != front[0] and not (
            len(front) >= 3
            and labels[0][0] == front[2]
            and re.fullmatch(r"Academic year: \d{4}/\d{4}", front[0])
            and re.fullmatch(r"Semester: (Fall|Spring|Summer|Winter) \d{4}", front[1])
        ):
            return None
        name = labels[0][1]
    else:
        if len(front) < 2 or not re.fullmatch(
            r"(?:Fall|Spring|Summer|Winter) Semester, \d{4}[-–]\d{4}",
            front[1],
            re.IGNORECASE,
        ):
            return None
        name = front[0]
    name = re.sub(r"^[A-Z]{2,8}\d{3,5} +", "", name)
    if title.casefold() != name.casefold() and not (
        len(front) > 1 and _cover_alias(source, title, name, front)
    ):
        return None
    return end, name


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
        cites.append(
            {
                "document_id": str(source.document_id),
                "chunk_id": str(span.chunk_id),
                "page_or_section": span.locator,
                "quote": quote,
            }
        )
        parts.append(f"«{quote}» [{len(cites)}]")
    return " ".join(parts), cites


def _unique(pattern, text):
    matches = list(re.finditer(pattern, text, _FLAGS))
    return matches[0] if len(matches) == 1 else None


def _goal(front, title):
    return (
        _unique(
            r"^GENERAL COURSE AIMS:? *(?:The course aims to)?\n(?:1\. |\(1\) )?"
            r"(?:To |This course aims to )[^.;]{20,500}?(?:\.|(?=\n\(2\)))",
            front,
        )
        or _unique(rf'^"{re.escape(title)}" course aims to [^.\n]{{20,500}}\.', front)
        or _unique(r"^Цели практики:\n– [^;]{20,300};", front)
        or _unique(
            r"^Course objectives?: (?:Learn|Understand|Develop|To) [^.\n]{12,400}\.",
            front,
        )
    )


def attendance_conflict(source):
    """Use the same scope and policy declarations as the local renderer."""
    end = _current_scope(source, contact_column=True)
    return end is None or _attendance(source.full_text, end) is None


def _attendance(text, end):
    prefix = text[:end]
    # A timetable's lab rows close the overview. A separate grading policy
    # can prove an absence consequence only with its own explicit header.
    if re.match(
        r"Lab #\d+\n", text[end:], re.IGNORECASE
    ) and not source_conflict_for_policy(text[end:]):
        policy = _unique(r"^Grading policy:$", text)
        if (
            policy
            and policy.start() > end
            and not re.search(
                r"^(?:lab(?:oratory)?|project|assignment|week)\b",
                text[policy.end() :],
                _FLAGS,
            )
        ):
            # Keep original offsets and exclude lab-local rules in the gap.
            prefix = text[:end] + " " * (policy.start() - end) + text[policy.start() :]
    policies = list(re.finditer(
        r"^(?:Attention!\n)?(?:1[.)] )?If ?(?:the )?student miss(?:ed|es) "
        r"(?:without plausible reason )?more than (\d{1,2})% of lessons"
        r"(?: without a plausible reason, then the)?\s+student\s+receives (?:an )?«F\s*\(Fail\)» grade[.;]",
        prefix, _FLAGS,
    ))
    rules = list(re.finditer(
        r"^(?:\d+\. \| )?(?:Attendance must be (more than|at least) |Minimum attendance: |"
        r"Минимальная посещаемость: |Қатысу талабы: )(100|[1-9]\d?) *%\.?$",
        prefix, _FLAGS,
    ))
    absences = list(re.finditer(
        r"^When students are absent for (\d{1,2})% of *the lessons or more"
        r"(?: \(without [A-Za-z ]{2,24}\))?, then their grade is F\.", prefix, _FLAGS,
    ))
    mandatory = _unique(r"^(?:- )?Attendance is mandatory\.", prefix)
    practice = _unique(
        r"^Посещаемость: Посещаемость [^.]{8,120} обязательна\. При\s+систематических пропусках [^.]{15,200}\.",
        prefix,
    )
    encouraged = _unique(
        r"^Attendance of [^.\n]{8,130} is strongly encouraged\. No attendance record will be kept\.",
        prefix,
    )
    # Compare equivalent thresholds in terms of permitted absences,
    # preserving the distinction between strict and inclusive limits.
    limits = {(100 - int(m[2]), (m[1] or "").casefold() != "more than") for m in rules}
    limits.update((int(m[1]), True) for m in policies)
    limits.update((int(m[1]), False) for m in absences)
    if len(limits) > 1 or ((limits or mandatory or practice)
                          and re.search(r"\bno attendance record will be kept\b", prefix, re.I)):
        return None
    matches = (rules[:1] + [mandatory, encouraged] + policies[:1] + [practice] + absences[:1])
    return [m for m in matches if m]


def source_conflict_for_policy(suffix):
    return re.search(
        r"^(?:appendix|example|sample|module|other course|project rubric|assignment rubric|"
        r"приложение|пример|модуль)\b",
        suffix,
        _FLAGS,
    )


def _assignments(prefix):
    # Only designated work lists and submission rows, never lecture topics.
    patterns = (
        (
            r"^TASKS \(laboratory works(?:/practice|, project)\)\nWeek TSIS Cost \(in points\)"
            r"(?:\n\d{1,2}(?:-\d{1,2})? (?:Lab\d+|Project [A-Z])(?: \([^\n]+\))? \d{1,2}){1,8}"
        ),
        r"^Week \| SIS \| Cost \(in points\)(?:\n\d{1,2} \| [^|\n]{2,70} \| \d{1,2}){1,8}",
        r"^SIS / TSIS [–-] comprises [^.:]{5,100} assignments [^:]{5,100}:\n[^.]{1,150}(?:\.[a-z]{2})?[^.]{1,180}\.",
        r"^представляет на кафедру следующие документы:\n– дневник [^;]{20,170};\n– отч[её]т [^;]{20,150};",
        r"^- [^\n]{1,65}participation in practical exercises\n- Study of [^\n]{5,90}\n- Homework$",
        (
            r"^(?:Required assignments|Deliverables|Обязательные задания|Тапсырмалар): "
            r"(?:[\w -]{1,32}(?:report|project|presentation|essay|отч[её]т|проект|жоба|есеп))[^.\n]{0,140}\.$"
        ),
    )
    matches = [_unique(pattern, prefix) for pattern in patterns]
    # Duplicate task names across several attestations describe the same
    # type of deliverable. Do not infer a count, deadline or course weight.
    for pattern in (
        r"^\| Research Report \| Research Report submission",
        r"^\| Project / [^|\n]+ \| PPT preparation Oral presentation",
    ):
        matches.append(re.search(pattern, prefix, _FLAGS))
    return [m for m in matches if m]


def _overview(front, title):
    return (
        _unique(
            r"^COURSE DESCRIPTION:?\n(?:This (?:[\w-]+ )?course|The [\w -]+ is )[^.]{12,350}\.",
            front,
        )
        or _unique(
            rf"^The \d{{1,2}}-week {re.escape(title)} course introduces [^.\n]{{10,360}}\.",
            front,
        )
        or _unique(
            r"^Введение\n[А-Яа-я -]+ является обязательным компонентом [^.]{10,350}\.",
            front,
        )
        or _goal(front, title)
    )


def _outcomes(front):
    # A colon followed by a separate paragraph is an introduction,
    # not an outcome. Include the following complete skill statements.
    listed = _unique(
        r"^COURSE OUTCOMES:?\n(?:Upon successful completion of this course, )?"
        r"students will be able to:(?:\n[A-Z][^.\n|]{12,135}\.){1,4}", front
    )
    return listed or _unique(
        r"^COURSE OUTCOMES:?\s+(?:(?:By the end of this course|After completing the course), )?"
        r"students will (?:be able to:?\s*(?:1\. )?|be exposed to )[^.;]{15,420}(?:\.\)\.|[.;])",
        front,
    )


def _scale(text, end):
    # A and A-minus must occur together under an explicit percentage scale.
    # Some PDF tables carry the second row over to the next physical page.
    header = _unique(
        r"^(?:Grade(?: \| | )Achievement\s+percentage(?: \| |\n)Assessment criterion"
        r"|Баллы в % Традиционная\s+оценка)$",
        text,
    )
    if not header:
        return []
    # After a quoted example require an independent top-level scale.
    if header.start() >= end and not (
        re.match(r"Example: [“\"].{1,100}[”\"]\.?$", text[end:], _FLAGS)
        and re.search(
            r"^\d+\. .*Generative AI Use\.", text[end : header.start()], _FLAGS
        )
        and not source_conflict_for_policy(text[end:].split("\n", 1)[-1])
    ):
        return []
    rows = []
    for sign in ("", r" *-"):
        row = _unique(
            r"^(?:«Excellent» \| )?[AА]" + sign + r" (?:\| |\d,\d{1,2} )?"
            r"(\d{1,3})[-–](\d{1,3})(?:%| Отлично)(?= \||$)",
            text,
        )
        if not row or not header.end() < row.start() < header.end() + 1600:
            return []
        if not 0 <= int(row[1]) <= int(row[2]) <= 100:
            return []
        rows.append(row)
    if rows[1].start() < rows[0].end() or int(rows[1][2]) >= int(rows[0][1]):
        return []
    return rows


def _schedule(field, text):
    if field == "deadlines":
        return [
            _unique(
                r"^Допускается самостоятельный поиск [^.]{30,280}не позднее чем за \d+ недели до начала практики\.",
                text,
            ),
            _unique(
                r"^В течение недели после окончания [^\n]{8,100} студент\nпредставляет на кафедру следующие документы:"
                r"\n– дневник [^;]{15,200};\n– отч[её]т [^;]{15,200};",
                text,
            ),
        ]
    event = "Midterm" if field == "midterm" else r"Final Exam(?:ination)?"
    week = r"(?:[1-9]|1\d|2[0-5])"
    if re.search(
        event + r"[^.\n]{0,35}(?:cancelled|TBD|postponed|\d{1,2}/\d{1,2}/)",
        text,
        re.IGNORECASE,
    ):
        return []
    matches = list(
        re.finditer(
            r"\b(?:The )?"
            + event
            + r" (?:is scheduled for|is held in|– conducted in) Week ("
            + week
            + r")\b",
            text,
            re.IGNORECASE,
        )
    )
    if matches and len({m[1] for m in matches}) == 1:
        return matches[:1]
    if matches or field != "exam_date":
        return []
    row = _unique(
        r"^("
        + week
        + r")-("
        + week
        + r") \| Final Examination \| Final Examination \|",
        text,
    )
    if (
        row
        and int(row[1]) < int(row[2])
        and re.search(
            r"^Session\n\(Day, Date\)[\s\S]{1,100}\bweek\b", text[: row.start()], _FLAGS
        )
    ):
        return [row]
    table = _unique(
        r"^Course assessment schedule\nNo \| Assessment criteria \| (?:\d+ \| )*\d+ \|$",
        text,
    )
    exam = _unique(r"^\d+ \| Final exam \| (?:\| |\* )+\d+%$", text)
    if table and exam and 0 < exam.start() - table.end() < 750:
        weeks = [x.strip() for x in table[0].splitlines()[-1].split("|")[2:-1]]
        cells = [x.strip() for x in exam[0].split("|")[2:-1]]
        if (
            weeks == list(map(str, range(1, len(weeks) + 1)))
            and len(cells) == len(weeks)
            and cells.count("*") == 1
            and all(v in ("", "*") for v in cells)
        ):
            return [table, exam]
    return []


def _staff(front):
    # End at the job title. Never include phone, handle or email columns.
    return _unique(
        r"^Inst(?:r)?uctor[’']s full name:\nPersonal Information\nabout the Instructor\n"
        r"Time and place of classes Contact information\nLessons Office Hours Telegram: e-mail\n"
        r"[A-Z][a-z-]+ [A-Z][a-z-]+,\n(?:Professor|Lecturer)\b",
        front,
    )


def _evidence(field, text, end, title):
    front = text[: min(end, 4000)]
    if field in {"objective", "overview", "outcomes"}:
        front = re.split(
            r"^(?:\d+\. )?(?:lab(?:oratory)?|module|week|assignment|project|задание|лабораторная)\b",
            front,
            maxsplit=1,
            flags=_FLAGS,
        )[0]
    if field == "instructor":
        return [_staff(front)]
    if field in {"scale", "midterm", "exam_date", "deadlines"}:
        if _CHANGE.search(text) or re.search(
            r"(?im)^(?:assignment rubric|workload|previous|revoked|draft|example syllabus)\b",
            text,
        ):
            return []
        if field == "scale":
            return _scale(text, end)
        return _schedule(field, text[:end])
    if field == "objective":
        return [
            _goal(front, title),
            _unique(
                r"^COURSE OBJECTIVES\nThe main objective of the course is to [^.]{15,400}\.",
                front,
            ),
        ]
    if field == "outcomes":
        return [_outcomes(front) or _unique(
            r"^At the end o *f this course a student must (?:to )?know:\n"
            r"- [^.;\n]{12,125};\n- [^.;\n]{12,140}\. be able:\n- to [^.;\n]{12,140};", front
        )]
    if field == "overview":
        return [_overview(front, title), _outcomes(front)]
    if field == "attendance":
        return _attendance(text, end)
    if field == "assignments":
        return _assignments(text[:end])
    return []


def student_answer(source, title, fields, locale, *, excerpt=None):
    if "attendance" in fields and attendance_conflict(source):
        return None
    if excerpt and not set(fields).intersection({"exam_weight", "grading"}):
        return None
    if not fields or (
        len(fields) == 1
        and fields[0]
        not in {
            "objective",
            "outcomes",
            "attendance",
            "assignments",
            "overview",
            "instructor",
            "exam_date",
            "midterm",
            "deadlines",
            "scale",
        }
    ):
        return None
    scope = _scope(source, title)
    if not scope:
        return None
    end, subject = scope
    lang = ("en", "ru", "kk").index(locale)
    items, blocks, covered = [], [], []
    # Preserve the validated table atomically, including its identity quote.
    # Another field may not replace a non-adjacent quote in the same chunk.
    if excerpt:
        grade = _quote((excerpt["text"], excerpt["citations"]), source, items)
        if grade and "grading" in fields:
            covered.append("grading")
        if (
            grade
            and "exam_weight" in fields
            and re.search(
                r"(?im)^«?(?:final exam(?:ination)?|итоговый экзамен|қорытынды емтихан) *(?:[|—:-] *)?"
                r"\d+(?:[,.]\d+)? *(?:%|балл|points?|ұпай)",
                excerpt["text"],
            )
        ):
            covered.append("exam_weight")
        if not covered:
            items.clear()
            excerpt = None
    used = set()
    for field in fields:
        if field in {"grading", "exam_weight"}:
            if excerpt and grade not in blocks:
                blocks.append(grade)
            continue
        facts = []
        evidence = _evidence(field, source.full_text, end, subject)
        previous = list(items)
        for m in evidence:
            if not m or m.span() in used:
                continue
            if block := _quote(_interval(source, m), source, items):
                facts.append(block)
                used.add(m.span())
                if field == "objective" or (field == "overview" and len(fields) > 1):
                    break
        if field in {"scale", "exam_date"} and len(facts) != len(evidence):
            items[:] = previous
            continue
        if facts:
            if field == "exam_date" and len(evidence) == 2:
                week = [v.strip() for v in evidence[1][0].split("|")[2:-1]].index("*")
                facts.insert(
                    0,
                    ("Week ", "Неделя ", "Апта ")[lang]
                    + str(week + 1)
                    + " "
                    + " ".join(re.findall(r"\[\d+\]", " ".join(facts))),
                )
            blocks.append(_LABELS[field][lang] + "\n" + "\n".join(facts))
            covered.append(field)
    if not blocks:
        return None
    missing = tuple(f for f in fields if f not in covered)
    if missing:
        blocks.append(
            _MISSING[lang] + " — " + ", ".join(_LABELS[f][lang] for f in missing) + "."
        )
    from .local_assessment_excerpt import _identity

    identity = _identity(source, title)
    intro = _DRAFT[lang] + " · " if identity and identity[2] else ""
    result = {
        "kind": "grounded",
        "locale": locale,
        "text": "\n\n".join([intro + _PARTIAL[lang], *blocks]),
        "citations": items,
    }
    if len(result["text"]) <= 9000:
        return fields, tuple(covered), missing, result
    return None


def restricted_student_source(source, title, fields):
    if fields in (("exam_date",), ("midterm",)):
        event = r"final exam(?:ination)?" if fields == ("exam_date",) else "midterm"
        weeks = re.findall(
            r"\b"
            + event
            + r" (?:is scheduled for|is held in|– conducted in) Week (\d+)\b",
            source.full_text,
            re.IGNORECASE,
        )
        if len(set(weeks)) > 1:
            return True
        # A flattened marks-only calendar can otherwise fall through to
        # a generic sentence match and masquerade as a date.
        if not weeks and re.search(
            r"\| " + event + r" (?:\| *){5,}\d+ \| \d+$", source.full_text, _FLAGS
        ):
            return not re.search(
                event + r".{0,20}\d{4}\b", source.full_text, re.IGNORECASE
            )
    # Do not let lexical fallback revive an unverified named syllabus.
    return (
        bool(set(fields) & {"attendance", "scale", "assignments", "objective"})
        and re.search(r"^(?:syllabus|силлабус практики)\s*$", source.full_text, _FLAGS)
        and re.search(
            r"^(?:discipline|наименование практики) *[:|—]", source.full_text, _FLAGS
        )
        and not _scope(source, title)
    )
