"""Closed PDF layouts. Preserve the original text and offsets of wrapped rows."""

import re
from hashlib import sha256

from .grade_context import contradicted_grades
from .local_compound import _APPENDIX, _BOUNDARY, _CHANGE, _GRADE_HOLD
from .local_focus import _current_scope
from .validate import Citation, ValidatedAnswer

_TITLE = re.compile(r"Discipline: (?:([a-z]{2,8}\d{3,5}) )?([a-z][a-z -]{2,90})", re.IGNORECASE)
_LABEL = re.compile(
    r"(?:laboratory works?|quizzes|practice[s]?(?:, participation points)?|SIS|project|"
    r"midterm, end[ -]?term exams?|final exam|attendance|homework|assignments?)",
    re.IGNORECASE,
)
_UNITS = {"en": "points", "ru": "баллов", "kk": "ұпай"}
_NOTE = {
    "en": "Maximum points in the selected syllabus",
    "ru": "Максимум баллов по выбранному силлабусу",
    "kk": "Таңдалған силлабус бойынша ең жоғары ұпай",
}
_PRACTICE = {
    "en": "Internship assessment in points",
    "ru": "Оценка практики в баллах",
    "kk": "Практиканы ұпаймен бағалау",
}
_TABLE = {
    "en": "Assessment percentages in the selected syllabus",
    "ru": "Проценты по таблице выбранного силлабуса",
    "kk": "Таңдалған силлабустағы бағалау үлестері",
}


def _cited(source, title, locale, parts, lines):
    cites = []
    exact = []
    for span, t in parts:
        if not t or span.excerpt.count(t) != 1 or len(t) > 800:
            return None
        start = span.excerpt.index(t)
        digest = sha256((span.locator + "\0" + t).encode()).hexdigest()
        exact.append(Citation(span.chunk_id, span.locator, start, start + len(t), digest))
        cites.append(
            {
                "document_id": str(source.document_id),
                "chunk_id": str(span.chunk_id),
                "page_or_section": span.locator,
                "quote": t,
            }
        )
    text = "\n".join(lines)
    # Check the original physical intervals, even when a later unrelated
    # workload table is excluded by the document-wide OCR classifier.
    if contradicted_grades(source, title, ValidatedAnswer("partial", "grounded", text, tuple(exact))):
        return None
    return {"kind": "grounded", "locale": locale, "text": text, "citations": cites}


def _identity(source, title):
    text = source.full_text
    first = source.spans[0]
    labels = re.findall(
        r"^(?:discipline|course (?:name|title)|subject)\s*[:|].+$", text, re.MULTILINE | re.IGNORECASE
    )
    terms = re.findall(r"^Term: ((?:Fall|Spring|Summer|Winter) (\d{4}))$", text, re.MULTILINE | re.IGNORECASE)
    if (
        len(labels) != 1
        or len(terms) != 1
        or labels[0] not in first.excerpt
        or terms[0][0] not in first.excerpt
        or text.count("\nSYLLABUS\n") != 1
        or "\nSYLLABUS\n" + labels[0] not in first.excerpt
    ):
        return None
    m = _TITLE.fullmatch(labels[0])
    if not m:
        return None
    name = m[2]
    codes = re.findall(r"\bcourse code\s*[-–—:]\s*([a-z]{2,8}\d{3,5})\b", text, re.IGNORECASE)
    if m[1]:
        codes.append(m[1])
    if len(codes) != 1 or codes[0] not in first.excerpt:
        return None
    term, year = terms[0]
    names = {name, codes[0], codes[0] + " " + name, f"Syllabus {name} {year}", f"{name} {term}"}
    approved = re.fullmatch(re.escape(name) + r" - Approved Syllabus(?: \d+)?", title, re.IGNORECASE)
    # Short labels require an independently printed abbreviation in the
    # document plus a matching version. Never match title substrings.
    short = "".join(w[0] for w in name.split(" and ")[0].replace("-", " ").split())
    if len(short) >= 3 and re.search(rf"\b{re.escape(short)}\b", text, re.IGNORECASE):
        names.add(f"{short} {year}")
    if not approved and title.casefold() not in {n.casefold() for n in names}:
        return None
    return name, (first, labels[0])


def _other_percentage(line):
    return re.search(r"\d\s*%", line) and not re.search(
        r"(?:missed|missing|absent|misses).{0,64}\d+\s*% (?:of )?(?:attendance|lessons)", line, re.IGNORECASE
    )


def _wrapped(source, title, locale, identity, idx, scope):
    span = source.spans[idx]
    header = re.search(
        r"COURSE ASSESSMENT CRITERIA\nAssessment occurs continuously throughout the course\. "
        r"The evaluation will be based on the\s+levels of \(maximums in %\):\n"
        r"COURSE ASSESSMENT PARAMETERS\*\nType of activity Final scores$",
        span.excerpt,
        re.IGNORECASE,
    )
    if not header:
        return None
    parts = [identity, (span, header[0])]
    lines = [identity[1] + " [1]", _TABLE[locale] + " [2]"]
    seen = set()
    total = 0
    previous = None
    bonus = False
    for pos, block in enumerate(source.spans[idx + 1 : idx + 16], idx + 1):
        if block.end > scope:
            return None
        row = re.fullmatch(re.escape(span.locator) + r",row:(\d+)", block.locator)
        if row:
            if previous and int(row[1]) <= previous:
                return None
            previous = int(row[1])
        elif block.locator != span.locator:
            return None
        t = block.excerpt
        if t == "Bonus points" and not bonus:
            bonus = True
            parts.append((block, t))
            lines.append(f"«{t}» [{len(parts)}]")
            continue
        if re.fullmatch(r"Total 100\s*%", t, re.IGNORECASE):
            if (
                not row
                or total != 100
                or len(seen) < 3
                or "final exam" not in seen
                or pos + 1 >= len(source.spans)
            ):
                return None
            note = source.spans[pos + 1]
            qualifier = note.excerpt.splitlines()[0]
            if note.locator != span.locator or not re.fullmatch(
                r"\*Can be changed with prior announcement[.]?", qualifier, re.IGNORECASE
            ):
                return None
            parts.append((note, qualifier))
            lines.append(f"«{qualifier}» [{len(parts)}]")
            if any(_other_percentage(t) for b in source.spans[pos + 1 :] for t in b.excerpt.splitlines()):
                return None
            return _cited(source, title, locale, parts, lines)
        match = re.fullmatch(r"([A-Za-z, \n-]{2,64})\s+(\d{1,2})\s*%", t)
        if not match or bonus:
            return None
        label = " ".join(match[1].split())
        if not _LABEL.fullmatch(label) or label.casefold() in seen:
            return None
        seen.add(label.casefold())
        total += int(match[2])
        parts.append((block, t))
        lines.append(f"{label} — {match[2]}% [{len(parts)}]")
    return None


def _marks(source, title, locale, identity, idx, scope):
    # Require agreement of component marks, subtotals, total cells and a
    # separate prose policy. Never infer percentages from a 100-point grid.
    spans = source.spans
    head = spans[idx]
    rows = spans[idx + 1 : idx + 13]
    if (
        len(rows) != 12
        or rows[-1].end > scope
        or any(b.locator.startswith(head.locator + ",row:") for b in spans[idx + 13 :])
    ):
        return None
    if not all(s.locator == f"{head.locator},row:{j}" for j, s in enumerate(rows, 1)):
        return None
    cells = [[c.strip() for c in s.excerpt.split("|")] for s in rows]
    if any(len(row) != 7 for row in cells):
        return None
    parts = [identity, (head, head.excerpt.splitlines()[0]), (rows[0], rows[0].excerpt)]
    lines = [identity[1] + " [1]", _NOTE[locale] + " [2] [3]"]
    values = []
    for i in (0, 5):
        if cells[i] != ["Assessment", "Components", "Details", "Marks", "Assessment type", "Marks", "Total"]:
            return None
        group = cells[i + 1 : i + 5]
        label = group[1][0]
        event = re.fullmatch(r"Assessment[\]\d]* & (Midterm|End-term) Examination", label, re.IGNORECASE)
        if (
            not event
            or group[0][0] != "Continuous"
            or event[1].casefold() != ("midterm" if i == 0 else "end-term")
            or any(row[6] for n, row in enumerate(group) if n != 1)
        ):
            return None
        value = re.fullmatch(r"(\d{1,2}) Marks", group[1][-1])
        if not value:
            return None
        subs = []
        for pair in (group[:2], group[2:]):
            sub = [r[5] for r in pair if r[5]]
            if len(sub) != 1 or not re.fullmatch(r"\d{1,2} Marks", sub[0]):
                return None
            amounts = [int(n) for r in pair for n in re.findall(r"(\d{1,2}) Marks\b", r[3])]
            if not amounts or sum(amounts) != int(sub[0].split()[0]):
                return None
            subs.append(sum(amounts))
        if sum(subs) != int(value[1]):
            return None
        values.append(sum(subs))
        parts.extend([(rows[i + 1], "Continuous"), (rows[i + 2], rows[i + 2].excerpt)])
        lines.append(
            f"Continuous assessment & {event[1]} Examination — {values[-1]} {_UNITS[locale]} [{len(parts) - 1}] [{len(parts)}]"
        )
    final = cells[-2][-1]
    if (
        cells[-2][0] != "Final Examination"
        or not re.fullmatch(r"\d{1,2}", final)
        or cells[-1][-1] != "Marks"
        or cells[-1][-2] != final + " Marks"
        or sum(int(x) for row in cells[-2:] for x in re.findall(r"(\d+) Marks", row[3])) != int(final)
    ):
        return None
    policy = " ".join(source.full_text.split())
    limits = re.findall(r"\b(?:in|for) each attestation is (\d+) points\.", policy, re.IGNORECASE)
    finals = re.findall(
        r"\bfinal exam joins[^.]{1,240}\. The maximum number of points is (\d+)\.", policy, re.IGNORECASE
    )
    if (
        len(limits) != 1
        or values != [int(limits[0])] * 2
        or finals != [final]
        or re.findall(r"^Total \| (\d+)$", source.full_text, re.MULTILINE) != [str(sum(values) + int(final))]
        or policy.count("Grading policy:") != 1
        or any(_other_percentage(t) for t in source.full_text.splitlines())
    ):
        return None
    parts.extend([(rows[-2], rows[-2].excerpt), (rows[-1], rows[-1].excerpt)])
    lines.append(f"Final Examination — {final} {_UNITS[locale]} [{len(parts) - 1}] [{len(parts)}]")
    return _cited(source, title, locale, parts, lines)


def _practice(source, title, locale):
    first = source.spans[0]
    label = re.findall(r"^Наименование практики [—-] (.+)$", source.full_text, re.MULTILINE | re.IGNORECASE)
    if len(label) != 1 or label[0] not in first.excerpt or "СИЛЛАБУС ПРАКТИКИ\n" not in first.excerpt:
        return None
    programmes = re.findall(r"«([^»]+)»", first.excerpt.split("СИЛЛАБУС ПРАКТИКИ")[1])
    initials = ["".join(w if w.isupper() else w[0] for w in p.split()) for p in programmes]
    names = [label[0], "практика"]
    if len(initials) >= 2:
        names.append("Силлабус " + " ".join(initials))
    if title.casefold() not in {v.casefold() for v in names}:
        return None
    heading = "Критерии оценки производственной практики"
    text = source.full_text
    if (
        text.count(heading) != 1
        or label[0].casefold() != "производственная практика"
        or text.count("ИТОГО ") != 1
        or re.search(
            r"\d\s*%|(?:другая|чужая|иная) практика|пример расчёта|(?:вместо|заменяет) таблиц",
            text,
            re.IGNORECASE,
        )
    ):
        return None
    block = next((s for s in source.spans if s.excerpt.startswith(heading + "\n")), None)
    if not block or block.end > (_current_scope(source) or 0):
        return None
    match = re.match(
        re.escape(heading) + r"\nНаименование Количество\nбаллов Примечание\n(.+?)\nИТОГО 100(?:\n|$)",
        block.excerpt,
        re.DOTALL,
    )
    if not match:
        return None
    values = []
    lines = []
    pending = []
    for line in match[1].splitlines():
        m = re.fullmatch(r"(?:(.+?) )?(\d{1,2})", line)
        if not m:
            if len(pending) >= 2 or not re.fullmatch("[А-Яа-яЁё -]+", line):
                return None
            pending.append(line)
            continue
        key = " ".join(pending + ([m[1]] if m[1] else []))
        pending = []
        if not re.fullmatch(
            r"(?:Оформление|Выполнение|Освоение|Полнота|Посещаемость|Защита)(?: [а-яё -]+)?", key
        ):
            return None
        if key in lines:
            return None
        values.append(int(m[2]))
        lines.append(key)
    if pending or len(lines) < 3 or sum(values) != 100:
        return None
    parts = [(first, "Наименование практики — " + label[0]), (block, match[0].strip())]
    answer = [label[0] + " [1]", _PRACTICE[locale] + " [2]"] + [
        f"{key} — {value} {_UNITS[locale]} [2]" for key, value in zip(lines, values)
    ]
    result = _cited(source, title, locale, parts, answer)
    return (label[0], result) if result else None


def pdf_table(source, title, locale):
    if source.spans[0].locator != "page:1":
        return None
    text = source.full_text
    prose = " ".join(text.split())
    practice = "СИЛЛАБУС ПРАКТИКИ" in source.spans[0].excerpt
    if practice:
        prose = re.sub(r"(?:не )?зачтено \(не учитывается в GPA\)", "", prose, flags=re.IGNORECASE)
    if (
        _GRADE_HOLD.search(prose)
        or _CHANGE.search(prose)
        or re.search(
            r"\b(?:sample|illustrative|another course|other course|archived|foreign course|assignment grading|project assessment|изменена|отозвана|нагрузка|пример)\b",
            prose,
            re.IGNORECASE,
        )
        or any(_BOUNDARY.match(t.strip()) or _APPENDIX.match(t.strip()) for t in text.splitlines())
    ):
        return None
    if practice:
        return _practice(source, title, locale)
    who = _identity(source, title)
    if not who:
        return None
    name, identity = who
    indices = [
        j
        for j, s in enumerate(source.spans)
        if re.search(r"^course assessments? criteria$", s.excerpt, re.IGNORECASE | re.MULTILINE)
    ]
    scope = _current_scope(source, contact_column=True)
    if len(indices) != 1 or not scope:
        return None
    idx = indices[0]
    if idx == 0 or any(_other_percentage(x) for s in source.spans[:idx] for x in s.excerpt.splitlines()):
        return None
    header = source.spans[idx].excerpt
    if header.startswith("Course assessments Criteria\n") and header.endswith("\nCOURSE CALENDAR"):
        result = _marks(source, title, locale, identity, idx, scope)
    elif "COURSE ASSESSMENT PARAMETERS*" in header and not contradicted_grades(source, title):
        result = _wrapped(source, title, locale, identity, idx, scope)
    else:
        return None
    return (name, result) if result else None
