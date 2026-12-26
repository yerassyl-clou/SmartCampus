"""Find coherent grade breakdowns, keeping table rows and policy spans."""
from decimal import Decimal
from itertools import groupby
import re

from .syllabus_evidence import Fact, lines

NUMBER = r"\d{1,3}(?:[.,]\d{1,2})?"
WEIGHT = re.compile(
    rf"^([^|\n]{{2,105}}?)(?:\s*\|\s*[»—–-]?\s*|\s+[-–—:]?\s*)"
    rf"({NUMBER})\s*(%|points?|балл\w*)?\s*[.*]?$", re.I)
TOTAL = re.compile(r"^(?:total|overall|итого|всего)\b", re.I)
PERCENT_CONTEXT = re.compile(r"(?:maximums?|scores?|weights?|grading|максимум)[^\n]{0,20}%", re.I)
CATEGORY = re.compile(
    r"exam|assess|quiz|particip|activit|attendance|practice|labs?\b|assignment|project|term|"
    r"\bt?sis\b|homework|test|coursework|presentation|essay|report|экзам|работ|посещ|контрол|проект|^\s*лабораторные\s*:?[ \t]*$", re.I)
EACH = re.compile(
    r"\b(?:two\s+(?:intermediate\s+)?attestations|(?:intermediate\s+)?attestations\s*"
    r"\(\s*(?:on\s+)?\d{1,2}(?:\s*th|st|nd|rd|[\"”']{1,2})?\s+and\s+"
    r"\d{1,2}(?:\s*th|st|nd|rd|[\"”']{1,2})?\s+weeks?\))"
    rf".{{0,380}}?\beach\s+attestation\s+(?:is|worth|carries)\s+({NUMBER})\s+points?", re.I | re.S)
# "Worth" must predicate the exam itself. A separate maximum can follow
# one exam description, never another grade, activity or sentence.
EXAM = re.compile(
    r"\bfinal exam(?:ination)?\b(?:"
    rf"\s+(?:(?:is|will be)\s+)?worth\s+({NUMBER})\s+points?\b|"
    r"(?:(?!\b(?:worth|mid[ -]?term|assignment|quiz|participation|project|test|points?|exam)\b)"
    r"[^.!?;%]){0,180}[.:]?\s*maximum\s+number\s+of\s+points\s+is\s+"
    rf"({NUMBER})(?=\s*(?:[.,;)](?!\d)|$)))", re.I)
PRIOR = re.compile(rf"out of ({NUMBER}) cumulative prior (?:to )?(?:the )?final exam(?:ination)?", re.I)
# A score may appear in a grade-band rule instead of a weight table.
# Do not borrow a denominator from a different assessment.
EXAM_TOTAL = re.compile(
    r"\bfinal exam(?:ination)?\b(?:\s+is)?(?:\s+(?:graded|marked|scored)|"
    r"(?P<band>,\s*[A-F][+-]?\s+grade\s+is\s+awarded\.\s*(?:in case of|for)\s+"
    rf"{NUMBER}\s*[–—-]\s*{NUMBER}\s+points?))?\s+out of (?P<value>{NUMBER})"
    r"(?(band)(?=\s*(?:[.,;)](?!\d)|$))|\s+(?:points?|marks?)\b)", re.I)
MIDTERM = re.compile(rf"mid[\s-]?term assessment\s*\(({NUMBER}) points? maximum\)", re.I)
FINAL_LABEL = re.compile(r"final exam(?:ination)?(?:\s*:\s*(?:project|essay))?", re.I)


def numeric(s):
    return Decimal(s.replace(",", "."))


def category(name, ru):
    name = name.strip(" .*:—-")
    if not ru:
        return name
    normalized = re.sub(r"[-\s./]+", " ", name.lower()).strip()
    labels = {
        "attendance": "Посещение", "attendance participation": "Посещение и участие",
        "attendance and participation": "Посещение и участие",
        "attendance and activity on lessons": "Посещение и активность на занятиях",
        "practice": "Практика", "activity on lessons": "Активность на занятиях",
        "in class activity": "Активность на занятиях", "participation": "Участие",
        "exam": "Экзамен", "project": "Проект", "assignments": "Задания",
        "lab": "Лабораторная работа", "labs": "Лабораторные работы", "homework": "Домашняя работа",
        "quiz": "Квиз", "quizzes": "Квизы", "midterm endterm": "Midterm/Endterm",
        "final exam": "Итоговый экзамен", "final examination": "Итоговый экзамен",
        "final exam: project": "Итоговый экзамен (проект)",
        "final examination: project": "Итоговый экзамен (проект)",
        "final exam: essay": "Итоговый экзамен (эссе)",
        "final examination: essay": "Итоговый экзамен (эссе)",
        "midterm project defense": "Защита проекта Midterm",
        "endterm project defense": "Защита проекта Endterm",
        "mid term test": "Тест Midterm", "end term test": "Тест Endterm",
    }
    if re.fullmatch(r"quiz+es and midterm endterm", normalized):
        return "Квизы и Midterm/Endterm"
    numbered = re.fullmatch(r"(assignment|mid of term test|endterm test|test)(?: mid term)? (\d+)", normalized)
    if numbered:
        return ("Задание " if numbered[1] == "assignment" else "Тест ") + numbered[2]
    return labels.get(normalized, name)


def _section(row):
    return row.locator.split(",row:")[0]


def _vertical(rows, ru, *, final_only=False):
    pending = []
    context = None
    section = None
    for index, row in enumerate(rows):
        current = _section(row)
        if current != section:
            pending = []
            # Word places a table title in the preceding paragraph.
            if not (section and section.startswith("paragraph:") and current.startswith("table:")):
                context = None
            section = current
        match = PERCENT_CONTEXT.search(row.text)
        if match:
            context = index, row.excerpt(*match.span())
        pair = WEIGHT.fullmatch(row.text)
        if not pair or not any(ch.isalpha() for ch in pair[1]) or numeric(pair[2]) > 100:
            pending = []
            continue
        label, value, unit = pair.groups()
        if not TOTAL.search(label):
            if not unit and "|" not in row.text:
                pending = []
                continue
            pending.append((row, label, value, unit))
            continue
        if (2 <= len(pending) <= 14 and sum(numeric(item[2]) for item in pending) == numeric(value)
                and any(CATEGORY.search(item[1]) for item in pending)):
            # Do not convert points to percentages just because they sum
            # to 100. A bare cell needs a cited unit from this same table.
            heading = context[1] if context and index - context[0] <= len(pending) + 6 else None
            units = {"percent" if u == "%" else "points" for u in [unit, *(item[3] for item in pending)] if u}
            if heading:
                units.add("percent")
            basis = row if unit else heading
            if (len(units) != 1 or ("percent" in units and numeric(value) != 100)
                    or (not basis and not all(item[3] for item in pending))):
                pending = []
                continue
            suffix = "%" if "percent" in units else " балл." if ru else " points"
            facts = [Fact(f"{category(label, ru)} — {value}{suffix}",
                          (evidence,) if explicit else (evidence, basis))
                     for evidence, label, value, explicit in pending
                     if not final_only or FINAL_LABEL.fullmatch(label)]
            if facts:
                return facts
        pending = []
    # Some tables omit the total row. Only accept a complete contiguous
    # run of explicitly percentage-labelled assessment rows in that case.
    for run in _percentages(rows):
        if (2 <= len(run) <= 14 and sum(numeric(item[2]) for item in run) == 100
                and all(CATEGORY.search(item[1]) for item in run)):
            facts = [Fact(f"{category(name, ru)} — {value}%", (source,)) for source, name, value in run
                     if not final_only or FINAL_LABEL.fullmatch(name)]
            if facts:
                return facts
    return []


def _percentages(rows):
    group = []
    section = None
    for row in rows:
        current = _section(row)
        if current != section and group:
            yield group
            group = []
        section = current
        pair = WEIGHT.fullmatch(row.text)
        if TOTAL.search(row.text):
            # An explicit but inconsistent total is not a missing total.
            group = []
        elif pair and pair[3] == "%":
            group.append((row, pair[1], pair[2]))
        elif group:
            yield group
            group = []
    if group:
        yield group


def _columns(rows, ru, *, final_only=False):
    for index, row in enumerate(rows):
        cells = [v.strip() for v in row.text.split("|")]
        if not 4 <= len(cells) <= 10 or not re.search(r"\btotal\b", cells[0], re.I):
            continue
        if not all(re.fullmatch(NUMBER + r"\s*%", val) for val in cells[1:]):
            continue
        values = [s.rstrip("% ") for s in cells[1:]]
        if numeric(values[-1]) != 100 or sum(map(numeric, values[:-1])) != 100:
            continue
        for start in range(index - 1, max(-1, index - 11), -1):
            heading = rows[start]
            if _section(heading) != _section(row):
                break
            labels = [v.strip() for v in heading.text.split("|")]
            if (len(labels) != len(cells) or not TOTAL.search(labels[-1]) or
                    not all(labels[1:-1]) or not any(CATEGORY.search(c) for c in labels[1:-1])):
                continue
            facts = []
            for col, (label, value) in enumerate(zip(labels[1:-1], values[:-1]), 1):
                if final_only and not FINAL_LABEL.fullmatch(label):
                    continue
                if re.search(r"\d.+valuation", label, re.I):
                    number = re.search(r"\d+", label)[0]
                    label = ("Оценивание " if ru else "Evaluation ") + number
                evidence = [heading, row]
                if re.search("exam", label, re.I):
                    for detail in rows[start + 1:index]:
                        parts = detail.text.split("|")
                        if len(parts) == len(cells) and re.search(r"\bessay\b", parts[col], re.I):
                            evidence.append(detail)
                            label = "Экзамен (эссе)" if ru else "Final exam (essay)"
                            break
                facts.append(Fact(f"{category(label, ru)} — {value}%", tuple(evidence)))
            if facts:
                return facts
    return []


def _calculation(blocks, ru):
    # "Both attestations" is an aggregate. Never assume equal shares.
    for index, row in enumerate(blocks):
        each = EACH.search(row.text)
        if not each:
            continue
        for part in blocks[index:index + 3]:
            exam = EXAM.search(part.text, each.end() if part is row else 0)
            if exam:
                a, b = each[1], exam[1] or exam[2]
                total = numeric(a) * 2 + numeric(b)
                label = "Две аттестации и экзамен" if ru else "Two attestations and the exam"
                units = "баллов" if ru else "points"
                return Fact(f"{label} — {a} + {a} + {b} = {total} {units}.",
                            (row.excerpt(*each.span()), part.excerpt(*exam.span())))
    return None


def _partial(blocks, ru):
    facts = []
    for pattern, label in [
        (PRIOR, "До экзамена" if ru else "Before the final"),
        (EXAM_TOTAL, "Экзамен" if ru else "Final exam"),
        (MIDTERM, "В том числе Midterm" if ru else "Midterm"),
    ]:
        for part in blocks:
            found = pattern.search(part.text)
            if found:
                units = "баллов" if ru else "points"
                value = found["value"] if pattern is EXAM_TOTAL else found[1]
                facts.append(Fact(f"{label} — до {value} {units}.", (part.excerpt(*found.span()),)))
                break
    return facts


def _partial_table(rows, ru):
    """Report explicit rows from a single incomplete table, never infer the remainder."""
    known = []
    sections = set()
    units = set()
    for row in rows:
        if "|" not in row.text:
            continue
        pair = WEIGHT.fullmatch(row.text)
        if not pair:
            continue
        label, value, unit = pair.groups()
        if TOTAL.search(label):
            return []
        if not unit or not CATEGORY.search(label) or re.search(
                r"\b(?:minimum|maximum|penalty|missed|late|at least|pass|fail|threshold)\b", label, re.IGNORECASE):
            continue
        sections.add(_section(row))
        units.add("%" if unit == "%" else "points")
        known.append((row, label, value))
    if len(sections) != 1 or len(units) != 1 or len(known) > 14:
        return []
    if "%" in units and sum(numeric(value) for _, _, value in known) > 100:
        return []
    suffix = "%" if "%" in units else " балл." if ru else " points"
    return [Fact(f"{category(label, ru)} — {value}{suffix}", (row,)) for row, label, value in known]


# Word paragraphs do not imply a table, and arbitrary PDF prose does not
# imply a grade breakdown. Recognize only these two explicitly marked forms.
_PARAGRAPH_GRADE_HEADINGS = {
    "assessment breakdown", "grading breakdown", "распределение баллов",
}
_INLINE_GRADE = re.compile(
    r"^(?:assessment|assessment breakdown|grading breakdown|распределение баллов)"
    r":[ \t]+(?P<body>[^.\r\n][^\r\n]{0,319})\.$", re.I,
)
_INLINE_GRADE_HEAD = re.compile(
    r"^(?:assessment|assessment breakdown|grading breakdown|распределение баллов):", re.I,
)
_GRADE_PARAGRAPH = re.compile(r"paragraph:([1-9]\d{0,5})")
_GRADE_LOCATOR = re.compile(r"(?:page|paragraph):[1-9]\d{0,5}")
_PARAGRAPH_PERCENT = re.compile(rf"([^|\r\n]{{2,45}})[ \t]*\|[ \t]*({NUMBER})[ \t]*%")
_INLINE_PERCENT = re.compile(rf"[ \t]*([^|;\r\n]{{2,45}}?)[ \t]+({NUMBER})[ \t]*%[ \t]*")
_GRADE_TOTAL_LABELS = {"total", "итого"}
_GRADE_LABELS = {
    "lab": "lab", "labs": "lab", "laboratory work": "lab", "лабораторные работы": "lab",
    "лабораторная работа": "lab", "лабораторные": "lab",
    "project": "project", "проект": "project",
    "final exam": "exam", "final examination": "exam", "итоговый экзамен": "exam",
    "midterm exam": "midterm", "промежуточный экзамен": "midterm",
    "assignment": "assignment", "assignments": "assignment", "задания": "assignment",
    "quiz": "quiz", "quizzes": "quiz", "квиз": "quiz", "квизы": "quiz",
    "attendance": "attendance", "посещение": "attendance",
    "participation": "participation", "участие": "participation",
    "map exercise": "map", "field notebook": "notebook", "final review": "review",
}


def _grade_label(text):
    return re.sub(r"[ \t]+", " ", text.strip()).casefold()


def _positive_grade_rows(rows, ru):
    if not 2 <= len(rows) <= 14:
        return []
    labels = [_GRADE_LABELS.get(_grade_label(label)) for _, label, _ in rows]
    if None in labels or len(set(labels)) != len(labels):
        return []
    weights = [numeric(value) for _, _, value in rows]
    if any(not 0 < value < 100 for value in weights) or sum(weights) != 100:
        return []
    return [Fact(f"{category(label, ru)} — {value}%", (evidence,)) for evidence, label, value in rows]


_GRADE_CONTEXT = re.compile(
    r"\b(?:assessment|grading|grades?|marks?|scores?|weight(?:s|ing)?|breakdown|"
    r"оцен\w*|балл\w*|разбал+\w*)\b", re.I,
)
_NONCURRENT_GRADE_CONTEXT = re.compile(
    r"\b(?:examples?|samples?|obsolete|archived|superseded|historical|hypothetical|"
    r"former|previous|old|not in force|not current|not valid|not applicable|"
    r"пример\w*|образец|устарев\w*|архив\w*|прежн\w*|бывш\w*|"
    r"не действу\w*|не актуальн\w*|недействительн\w*|черновик\w*)\b", re.I,
)
_NONCURRENT_STANDALONE = re.compile(
    r"(?:examples?|samples?|obsolete|archived|superseded|not in force|"
    r"пример|образец|архив|не действует|устаревшее)\s*[:.]?", re.I,
)


def _adjacent_noncurrent(near, anchor):
    if len(near.refs) != 1 or len(anchor.refs) != 1:
        return False
    if near.refs[0]["document_id"] != anchor.refs[0]["document_id"]:
        return False
    first = re.fullmatch(r"(page|paragraph):([1-9]\d{0,5})", near.locator)
    second = re.fullmatch(r"(page|paragraph):([1-9]\d{0,5})", anchor.locator)
    if (not first or not second or first[1] != second[1]
            or abs(int(first[2]) - int(second[2])) > 1):
        return False
    text = near.text.strip()
    return bool(_NONCURRENT_STANDALONE.fullmatch(text) or (
        _GRADE_CONTEXT.search(text) and _NONCURRENT_GRADE_CONTEXT.search(text)))


def _near_noncurrent(rows, start):
    return ((start > 0 and _adjacent_noncurrent(rows[start - 1], rows[start]))
            or (start + 1 < len(rows) and _adjacent_noncurrent(rows[start + 1], rows[start])))


def _paragraph_grade_weights(blocks, start, ru):
    heading = blocks[start]
    head = _GRADE_PARAGRAPH.fullmatch(heading.locator)
    if not head or len(heading.refs) != 1 or "\n" in heading.text or "\r" in heading.text:
        return []
    if _near_noncurrent(blocks, start):
        return []
    doc = heading.refs[0]["document_id"]
    rows = []
    for offset, block in enumerate(blocks[start + 1:start + 16], 1):
        adjacent = _GRADE_PARAGRAPH.fullmatch(block.locator)
        if (not adjacent or int(adjacent[1]) != int(head[1]) + offset or len(block.refs) != 1
                or block.refs[0]["document_id"] != doc):
            return []
        part = _PARAGRAPH_PERCENT.fullmatch(block.text.strip(" \t"))
        if not part:
            return []
        label, value = part.groups()
        if _grade_label(label) in _GRADE_TOTAL_LABELS:
            if numeric(value) != 100:
                return []
            # A trailing pipe-percentage row before another heading would
            # leave an ambiguous boundary; never silently omit it.
            end = start + offset + 1
            if end < len(blocks):
                tail = blocks[end]
                after = _GRADE_PARAGRAPH.fullmatch(tail.locator)
                if (after and int(after[1]) == int(adjacent[1]) + 1
                        and tail.refs[0]["document_id"] == doc
                        and _PARAGRAPH_PERCENT.fullmatch(tail.text.strip(" \t"))):
                    return []
                if _adjacent_noncurrent(tail, block):
                    return []
            return _positive_grade_rows(rows, ru)
        rows.append((block, label, value))
    return []


def _inline_grade_weights(row, ru):
    if len(row.refs) != 1 or not _GRADE_LOCATOR.fullmatch(row.locator):
        return []
    line = _INLINE_GRADE.fullmatch(row.text)
    if not line:
        return []
    rows = []
    offset = line.start("body")
    for text in line["body"].split(";"):
        part = _INLINE_PERCENT.fullmatch(text)
        if not part:
            return []
        rows.append((row.excerpt(offset, offset + len(text)), *part.groups()))
        offset += len(text) + 1
    return _positive_grade_rows(rows, ru)


def _explicit_non_table_weights(blocks, rows, ru):
    # One declared grading source only, even if a competing declaration
    # is incomplete, malformed, or disagrees with the first one. Old-only
    # documents retain the pre-existing behavior if no explicit form is valid.
    if len({ref["document_id"] for block in blocks for ref in block.refs}) != 1:
        return [], False
    candidates = [
        _paragraph_grade_weights(blocks, idx, ru)
        for idx, block in enumerate(blocks)
        if _GRADE_PARAGRAPH.fullmatch(block.locator)
        and _grade_label(block.text) in _PARAGRAPH_GRADE_HEADINGS
    ]
    candidates.extend(
        [] if _near_noncurrent(rows, idx) else _inline_grade_weights(row, ru)
        for idx, row in enumerate(rows) if _INLINE_GRADE_HEAD.match(row.text)
    )
    if len(candidates) != 1:
        return [], any(candidates)
    return candidates[0], False


def _grade_signature(facts):
    """Exact Decimal values, labelled category and unit, never a semantic guess."""
    result = []
    for fact in facts:
        label, sep, value = fact.text.rpartition(" — ")
        number = re.fullmatch(rf"({NUMBER})\s*(%|points|балл\.)", value)
        if not sep or not number:
            return None
        label = _grade_label(label)
        result.append((_GRADE_LABELS.get(label, label), number[2], numeric(number[1])))
    return tuple(sorted(result))


def _legacy_complete_candidates(rows, ru):
    """Compare existing complete grammars; do not change legacy-only selection."""
    for parser in (_vertical, _columns):
        facts = parser(rows, ru)
        if facts:
            yield facts
    previous = []
    for _, group in groupby(rows, _section):
        section = list(group)
        # Preserve Word's preceding percent table heading as _vertical does.
        prefix = previous if (previous and previous[0].locator.startswith("paragraph:")
                               and section[0].locator.startswith("table:")) else []
        scope = prefix + section
        start = 0
        for idx, row in enumerate(scope):
            first = row.text.split("|", 1)[0]
            if not (TOTAL.search(first) or re.search(r"\btotal\b", first, re.I)):
                continue
            part = scope[start:idx + 1]
            start = idx + 1
            for parser in (_vertical, _columns):
                facts = parser(part, ru)
                if facts:
                    yield facts
        for parser in (_vertical, _columns):
            facts = parser(scope[start:], ru)
            if facts:
                yield facts
        # A PDF page can contain more than one contiguous percentage run
        # without a total. The existing grammar independently defines these.
        for run in _percentages(scope):
            facts = _vertical([source for source, _, _ in run], ru)
            if facts:
                yield facts
        previous = section


def grades(blocks, ru, *, calculation):
    rows = list(lines(blocks))
    legacy = _vertical(rows, ru) or _columns(rows, ru)
    explicit, ambiguous = _explicit_non_table_weights(blocks, rows, ru)
    if ambiguous:
        return [], False
    if explicit:
        signature = _grade_signature(explicit)
        if signature is None or any(_grade_signature(facts) != signature
                                    for facts in _legacy_complete_candidates(rows, ru)):
            return [], False
    weights = legacy or explicit
    formula = _calculation(blocks, ru) if calculation or not weights else None
    if weights or formula:
        return ([formula] if formula else []) + weights, bool(weights)
    return _partial_table(rows, ru) or _partial(blocks, ru), False


def exam_weight(blocks, ru, midterm=False):
    """An explicitly labelled exam row is useful even without a total."""
    kind = r"mid[ -]?term\s+exam(?:ination)?" if midterm else FINAL_LABEL.pattern
    label = re.compile(rf"({kind})(?:\s+(?:is )?worth)?", re.I)
    rows = list(lines(blocks))
    for row in rows:
        match = WEIGHT.fullmatch(row.text)
        if not match or not match[3]:
            continue
        name_match = label.fullmatch(match[1])
        if not name_match:
            continue
        if match[3] == "%" and numeric(match[2]) > 100:
            continue
        suffix = "%" if match[3] == "%" else " балл." if ru else " points"
        name = "Промежуточный экзамен" if ru and midterm else category(name_match[1], ru)
        return [Fact(f"{name} — {match[2]}{suffix}", (row,))]
    if not midterm:
        # A validated percentage heading or a transposed table can also
        # establish the weight without a percent sign in the exam cell.
        facts = _vertical(rows, ru, final_only=True) or _columns(rows, ru, final_only=True)
        if facts:
            return facts
        for block in blocks:
            maximum = EXAM_TOTAL.search(block.text)
            if maximum:
                name = "Итоговый экзамен" if ru else "Final exam"
                units = "балл." if ru else "points"
                return [Fact(f"{name} — {maximum['value']} {units}", (block.excerpt(*maximum.span()),))]
    return []
