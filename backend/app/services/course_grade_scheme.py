"""Conservative, provider-free grade plan suggestions from one selected source.

The result is a proposed worksheet, never an asserted grade. Only complete
schemes are offered. Unknown/disputed structures use the manual worksheet.
No source text or inferred learner scores are stored.
"""
from decimal import Decimal, InvalidOperation
import re

from . import grading
from .syllabus_evidence import passages, lines

NUM = r"\d{1,4}(?:[.,]\d{1,4})?"
VALUE = re.compile(rf"^({NUM})\s*(%|points?|балл\w*|ұпай\w*)$", re.I)
ROW = re.compile(rf"^(.{{2,100}}?)\s*(?:\|\s*|[-—:]\s*|\s+)({NUM})\s*(%|points?|балл\w*|ұпай\w*)$", re.I)
TOTAL = re.compile(r"(?:total|overall|итого|всего|барлығы|жиыны)\s*[:.]?", re.I)
GRADE_HEADER = re.compile(r"(?:course grading|assessment breakdown|grading scheme|assessment criteria|grade distribution|grading|assessment|разбалловка(?: по дисциплине)?|распределение баллов|система оценивания|критерии оценивания|бағалау жүйесі|бағалау критерийлері|бағалау|қорытынды бағалау)\s*[:.]?", re.I)
OBSOLETE = re.compile(r"\b(?:obsolete|superseded|archived|previous (?:year|semester|grading)|old grading|not (?:current|valid|in force)|устарев\w*|прежняя система|прошл[а-я]* семестр|не действу\w*|алдыңғы семестр|ескі бағалау)\b", re.I)
UNSAFE_LABEL = re.compile(r"[@\\;|\x00-\x1f]|https?://|www\.|\b(?:penalty|deduction|example|sample|bonus|late fee|absence policy|credits?|ect[s]?|штраф\w*|пример\w*|бонус\w*|кредит\w*|айыппұл\w*|мысал)\b", re.I)
CATEGORY = re.compile(
    r"\b(?:exam\w*|assessment\w*|attest\w*|quiz\w*|particip\w*|activit\w*|attendance|"
    r"practic\w*|lab\w*|assignment\w*|project\w*|mid[ -]?term|end[ -]?term|"
    r"t?sis|homework|test\w*|coursework|presentation\w*|essay|report\w*|review|exercise\w*|"
    r"map exercise|field notebook|экзам\w*|аттеста\w*|работ\w*|практи\w*|"
    r"посещ\w*|контрол\w*|проект\w*|задан\w*|тест\w*|"
    r"емтихан\w*|аттестация\w*|бақылау\w*|тапсырма\w*|тәжірибе\w*|"
    r"практика\w*|жоба\w*|қатысу\w*|зертхан\w*)\b", re.I)
EXPLICIT_EACH_WORTH = re.compile(
    rf"\btwo\s+(?:intermediate\s+)?attestations\b[^\n]{{0,380}}?\beach\s+attestation"
    rf"\s+is\s+worth\s+({NUM})\s+points?\b", re.I)
GROUP_ONE = re.compile(r"(?:attestation|assessment|аттестация|аттестациясы|аралық бақылау)\s*1|1\s*(?:-\s*)?(?:attestation|assessment|аттестация|аттестациясы|аралық бақылау)", re.I)
GROUP_TWO = re.compile(r"(?:attestation|assessment|аттестация|аттестациясы|аралық бақылау)\s*2|2\s*(?:-\s*)?(?:attestation|assessment|аттестация|аттестациясы|аралық бақылау)", re.I)
FINAL = re.compile(r"(?:final(?: exam(?:ination)?| assessment)?|итоговый экзамен|финальный экзамен|қорытынды емтихан)\s*(?::\s*(?:project|essay))?", re.I)
DETAIL_HEADER = re.compile(r"(?:period|assessment period|attestation|аттестация|период|бақылау)\s*\|\s*(?:activity|assessment|task|assignment|задание|работа|тапсырма)\s*\|\s*(?:max(?:imum)?(?: points)?|максимум(?: баллов)?|макс\.? балл\w*|ең көп ұпай)", re.I)
DETAIL_VALUE = re.compile(rf"({NUM})(?:\s*(?:points?|балл\w*|ұпай\w*))?", re.I)


def number(value):
    return Decimal(value.replace(",", "."))


def decimal_text(value):
    return format(value.normalize(), "f")


def kind(label):
    label = label.strip()
    if GROUP_ONE.fullmatch(label):
        return "a1"
    if GROUP_TWO.fullmatch(label):
        return "a2"
    if FINAL.fullmatch(label):
        return "final"
    return None


def safe_label(label):
    return (2 <= len(label) <= 80 and not UNSAFE_LABEL.search(label)
            and bool(CATEGORY.search(label) or kind(label)))


def signature(candidate):
    return tuple(sorted((kind(label) or label.casefold(), value, unit) for label, value, unit, _ in candidate))


def valid(candidate):
    labels = [kind(label) or label.casefold() for label, *_ in candidate]
    return (2 <= len(candidate) <= 24 and len(set(labels)) == len(labels)
            and all(safe_label(label) and 0 < value <= 100 for label, value, _, _ in candidate)
            and len({unit for _, _, unit, _ in candidate}) == 1
            and sum(value for _, value, _, _ in candidate) == 100)


def fact_candidate(facts):
    result = []
    for fact in facts:
        label, sep, value = fact.text.rpartition(" — ")
        match = VALUE.fullmatch(value) if sep else None
        if not match or not fact.evidence:
            return []
        if not all(part.refs for part in fact.evidence):
            return []
        result.append((label.strip(), number(match[1]), "%" if match[2] == "%" else "points",
                       tuple(dict.fromkeys(part.locator for part in fact.evidence))))
    return result if valid(result) else []


def scope(locator):
    return locator.split(",row:")[0]


def adjacent(previous, current):
    """Adjacent lines, rows or sequential DOCX paragraphs only."""
    if scope(previous.locator) == scope(current.locator):
        return True
    a = re.fullmatch(r"paragraph:(\d+)", previous.locator)
    b = re.fullmatch(r"paragraph:(\d+)", current.locator)
    return bool(a and b and int(b[1]) == int(a[1]) + 1)


DISCLAIMER = re.compile(
    r"\b(?:sample\s+only|example\s+(?:marking|grading|assessment)\s+scheme|"
    r"(?:actual|official)\s+(?:assessment|grading)\s+(?:has\s+)?(?:not\s+been\s+decided|not\s+decided)|"
    r"not\s+(?:an?\s+)?official\s+(?:assessment|grading|marking)|"
    r"proposed\s+draft|not\s+approved|hypothetical\s+(?:assessment|grading)|(?:graded|assessment|grading)[^.;\n]{0,60}\bhypothetical|"
    r"учебный\s+пример|пример\s+схемы\s+оценивания|не\s+является\s+схемой\s+(?:этого\s+)?курса|"
    r"(?:схема|проект)\s+оценивания\s+не\s+утвержд\w*|"
    r"бағалау\s+мысалы|бағалау\s+үлгісі|бекітілмеген\s+бағалау|мысал\s+ғана)\b", re.I)
GRADE_CONTEXT = re.compile(
    r"\b(?:grading|assessment|marks?|grade|points?|weights?|аттеста\w*|"
    r"оцен\w*|балл\w*|разбаллов\w*|бағалау|бақылау|ұпай\w*)\b", re.I)


def connected(rows, left, right):
    """Locality only: same physical page/table, adjacent Word paragraphs,
    or immediate Word paragraph before native table. No skipped blocks."""
    return all(adjacent(a, b) or (a.locator.startswith("paragraph:") and
                                  b.locator.startswith("table:"))
               for a, b in zip(rows[left:right], rows[left+1:right+1]))


def disclaimed(rows, candidate):
    """An explicitly disclaimed example near candidate evidence is not a plan.

    Do not reject an unrelated pedagogical example elsewhere in a syllabus.
    The guard is local to the heading or candidate-bearing rows.
    """
    locators = {loc for _, _, _, locs in candidate for loc in locs}
    labels = {kind(label) or label.casefold() for label, *_ in candidate}
    anchors = set()
    for i, row in enumerate(rows):
        if row.locator not in locators:
            continue
        match = ROW.fullmatch(row.text.strip())
        if (match and (kind(match[1]) or match[1].casefold()) in labels
                or GRADE_HEADER.fullmatch(row.text.strip())
                or grading.EACH.search(row.text) or EXPLICIT_EACH_WORTH.search(row.text)
                or grading.EXAM.search(row.text)
                or GRADE_CONTEXT.search(row.text)):
            anchors.add(i)
    for i, row in enumerate(rows):
        if not DISCLAIMER.search(row.text):
            continue
        # A same-line disclaimer bearing the heading/grade declaration is
        # enough. Otherwise only consider nearby connected grade anchors.
        if i in anchors:
            return True
        if any(abs(j - i) <= 3 and connected(rows, min(i, j), max(i, j)) for j in anchors):
            return True
    return False


def titled_candidates(rows):
    """Explicit current heading + bounded, consecutive rows + literal total."""
    for idx, head in enumerate(rows):
        if not GRADE_HEADER.fullmatch(head.text.strip()):
            continue
        candidate = []
        prev = head
        for row in rows[idx + 1:idx + 26]:
            if not adjacent(prev, row) and not (prev is head and head.locator.startswith("paragraph:")
                                                    and row.locator.startswith("table:")):
                break
            prev = row
            match = ROW.fullmatch(row.text.strip())
            if not match:
                break
            label, raw, unit_raw = match.groups()
            label = label.strip()
            unit = "%" if unit_raw == "%" else "points"
            value = number(raw)
            if TOTAL.fullmatch(label):
                if value == 100 and all(x[2] == unit for x in candidate) and valid(candidate):
                    yield candidate
                break
            candidate.append((label, value, unit, (row.locator,)))


def details(rows, candidate):
    """Use an explicit three-column table only if item maxima match a proven group max.

    Bare values are points only under this exact points header. Never use dates,
    numbered weeks, blank group cells, or a course-wide practice total as items.
    """
    stage = {kind(label): (value, unit) for label, value, unit, _ in candidate if kind(label)}
    if set(stage) != {"a1", "a2", "final"}:
        return {}
    solutions = []
    for idx, head in enumerate(rows):
        if not DETAIL_HEADER.fullmatch(head.text.strip()) or not head.locator.startswith("table:"):
            continue
        groups = {"a1": [], "a2": [], "final": []}
        totals = {}
        malformed = False
        for row in rows[idx + 1:idx + 202]:
            if scope(row.locator) != scope(head.locator):
                break
            cells = [part.strip() for part in row.text.split("|")]
            if len(cells) != 3:
                malformed = True
                break
            name, label, raw = cells
            group = kind(name)
            match = DETAIL_VALUE.fullmatch(raw)
            if not group or not match:
                malformed = True
                break
            value = number(match[1])
            if TOTAL.fullmatch(label):
                if (group in totals or value <= 0 or value > 10000
                        or (stage[group][1] == "points" and value != stage[group][0])):
                    malformed = True
                    break
                totals[group] = value
                continue
            if (group in totals or not safe_label(label) or value <= 0 or value > 10000
                    or any(item[0].casefold() == label.casefold() for item in groups[group])):
                malformed = True
                break
            groups[group].append((label, value, row.locator))
        if malformed:
            return {}
        # Require stage totals in the detailed table as well; detail rows
        # must exactly reconcile. Incomplete groups remain aggregate inputs.
        complete = {group: entries for group, entries in groups.items()
                    if entries and group in totals and sum(x[1] for x in entries) == totals[group]}
        if any(entries and group not in complete for group, entries in groups.items()):
            return {}
        if complete:
            solutions.append(complete)
    if len(solutions) != 1:
        return {}
    return solutions[0]


MATRIX_FIRST = re.compile(
    r"(?:assessment(?: activity| type)?|activity(?: type)?|type of (?:assessment|work)|"
    r"form of control|task|assignment|вид(?: контроля| работ)?|вид деятельности|задание|"
    r"практические задания|тапсырма|жұмыс түрі)"
    r"(?:\s*\(?(?:max(?:imum)?\s+)?(?:points?|балл\w*|ұпай\w*)\)?)?", re.I)
MATRIX_UNIT_SUFFIX = re.compile(r"\s*\(?(?:max(?:imum)?\s+)?(?:points?|балл\w*|ұпай\w*)\)?\s*$", re.I)
MATRIX_POINT_CELL = re.compile(rf"({NUM})\s*(?:points?|балл\w*|ұпай\w*)", re.I)


PLAIN_CELL = re.compile(rf"^([^|\n]{{2,100}}?)\s*\|\s*({NUM})$")
UNIT_HEADER = re.compile(
    r"\b(?:max(?:imum)?|weight(?:ing)?|scores?|marks?|grading|assessment|"
    r"максимум|балл\w*|вес|оцен\w*|бағалау|ұпай\w*)\b", re.I)
POINT_HEADER = re.compile(r"\b(?:points?|балл\w*|ұпай\w*)\b", re.I)


def canonical_label(label):
    return kind(label) or grading._GRADE_LABELS.get(grading._grade_label(label), grading._grade_label(label))


def literal_row(row, unit):
    text = row.text.strip()
    explicit = ROW.fullmatch(text) if text.count("|") <= 1 else None
    if explicit:
        label, raw, u = explicit.groups()
        return label.strip(), number(raw), "%" if u == "%" else "points"
    if unit and row.locator.startswith("table:"):
        plain = PLAIN_CELL.fullmatch(text)
        if plain:
            return plain[1].strip(), number(plain[2]), unit
    return None


def header_unit(text):
    if not UNIT_HEADER.search(text):
        return None
    if "%" in text and not POINT_HEADER.search(text):
        return "%"
    if "%" not in text and POINT_HEADER.search(text):
        return "points"
    return None


FINAL_COLUMN_HEADER = re.compile(
    r"(?:total|overall|weight(?:ing)?|grade weight|итого|всего|вес|барлығы|жиыны)"
    r"(?:\s*\(?\s*(?:%|points?|балл\w*|ұпай\w*)\s*\)?)?", re.I)
ORDINAL_CELL = re.compile(r"(?:[0-9]{1,3}[.)]?|№\s*[0-9]{1,3})")


def project_native_row(row):
    """Only a secondary contradiction detector, never a suggestion source.

    A native activity-by-week table may have 18 physical cells. Project the
    explicit final grade-weight cell only if its width and primary label
    position are intact. Intermediate schedule/score cells are not interpreted.
    """
    if not row.locator.startswith("table:"):
        return None
    cells = [c.strip() for c in row.text.split("|")]
    if not 3 <= len(cells) <= 32:
        return None
    first, second = cells[:2]
    if not first or ORDINAL_CELL.fullmatch(first):
        label = second
    elif not second or ORDINAL_CELL.fullmatch(second):
        label = first
    else:
        return None
    match = VALUE.fullmatch(cells[-1])
    if not label or not match:
        return None
    return len(cells), canonical_label(label), number(match[1]), (
        "%" if match[2] == "%" else "points"), safe_label(label), bool(TOTAL.fullmatch(label))


def projected_conflict(section, expected):
    if not section[0].locator.startswith("table:"):
        return False
    width = None
    entries = []
    headed = False
    for row in section:
        projection = project_native_row(row)
        if projection is None:
            cells = [c.strip() for c in row.text.split("|")]
            # A matching terminal grade header can also qualify a partial
            # table, but its shape cannot be borrowed from a different table.
            if 3 <= len(cells) <= 32 and FINAL_COLUMN_HEADER.fullmatch(cells[-1]):
                if entries:
                    break
                headed = True
                width = len(cells)
            elif entries:
                break
            continue
        n, key, value, unit, recognized, total = projection
        if width is not None and n != width:
            return False
        width = n
        if total:
            comparable = [e for e in entries if e[0] in expected or e[3]]
            if (len(entries) >= 2 and len(comparable) >= 2 and value == 100
                    and sum(e[1] for e in entries) == 100 and all(e[2] == unit for e in entries)):
                seen = {k: (v, u) for k, v, u, _ in entries}
                if len(seen) != len(entries) or seen != expected:
                    return True
            break
        entries.append((key, value, unit, recognized))
    return headed and sum(e[0] in expected or e[3] for e in entries) >= 2 and any(
        key in expected and expected[key] != (value, unit)
        for key, value, unit, _ in entries)


def literal_conflict(rows, chosen):
    """Veto contradictory second literal schemes, even if a legacy
    extractor selected only its first valid table.

    The scan is per physical native table/page; it never stitches a total
    from a different location or uses a bare number without an explicit
    neighboring table heading naming its unit. This is a veto only, not a
    second grade-answer generator.
    """
    expected = {canonical_label(label): (value, unit) for label, value, unit, _ in chosen}
    from itertools import groupby
    previous = None
    for _, group in groupby(rows, lambda row: scope(row.locator)):
        section = list(group)
        if not section:
            continue
        trusted = section[0].locator.startswith(("table:", "page:"))
        if not trusted:
            previous = section[-1]
            continue
        if projected_conflict(section, expected):
            return True
        table_unit = header_unit(previous.text) if (
            previous is not None and section[0].locator.startswith("table:")
            and previous.locator.startswith("paragraph:")) else None
        headed = table_unit is not None
        runs = []
        run = []
        for row in section:
            parsed = literal_row(row, table_unit)
            if parsed is None:
                if run:
                    runs.append((run, None, headed))
                    run = []
                selected_unit = header_unit(row.text)
                if selected_unit:
                    table_unit = selected_unit
                    headed = True
                if GRADE_HEADER.fullmatch(row.text.strip()):
                    headed = True
                continue
            label, val, unit = parsed
            if TOTAL.fullmatch(label):
                if run:
                    runs.append((run, (val, unit), True))
                run = []
                continue
            run.append((canonical_label(label), val, unit, safe_label(label)))
        if run:
            runs.append((run, None, headed))
        for entries, total, explicitly_scoped in runs:
            valid_entries = [entry for entry in entries if entry[3] or entry[0] in expected]
            if not valid_entries:
                continue
            # A known category in a second scoped partial table contradicts
            # a proposed value. A distinct incomplete table with no shared
            # categories can be a separate assessment level; do not combine.
            if explicitly_scoped and any(
                key in expected and expected[key] != (val, unit)
                for key, val, unit, _ in valid_entries):
                return True
            if (len(valid_entries) >= 2 and total and total[0] == 100 and sum(x[1] for x in entries) == 100
                    and all(x[2] == total[1] for x in entries)):
                observed = {key: (val, unit) for key, val, unit, _ in entries}
                if len(observed) != len(entries) or observed != expected:
                    return True
        previous = section[-1]
    return False


def matrix_cell(text, allow_bare):
    """Explicit zero/dash/empty means no contribution to that proven column."""
    text = text.strip()
    if text in ("", "-", "—", "–", "0"):
        return Decimal(0)
    match = MATRIX_POINT_CELL.fullmatch(text)
    if match:
        return number(match[1])
    if allow_bare and re.fullmatch(NUM, text):
        return number(text)
    return None


def matrix_candidates(rows):
    """Recognize a complete five-cell native table with period point maxima.

    Never reconstruct columns from spaces, merged-away cells, surrounding
    prose or PDF extraction. Each original row must preserve all five
    positions; every positive number needs a point unit unless the header
    itself designates a points scale.
    """
    found = []
    for index, header in enumerate(rows):
        if not header.locator.startswith("table:"):
            continue
        cells = [c.strip() for c in header.text.split("|")]
        if len(cells) != 5 or not MATRIX_FIRST.fullmatch(cells[0]):
            continue
        headings = [MATRIX_UNIT_SUFFIX.sub("", cell).strip() for cell in cells]
        if [kind(cell) for cell in headings[1:4]] != ["a1", "a2", "final"] or not TOTAL.fullmatch(headings[4]):
            continue
        bare = bool(MATRIX_UNIT_SUFFIX.search(cells[0])) or all(
            MATRIX_UNIT_SUFFIX.search(cell) for cell in cells[1:])
        parts = {"a1": [], "a2": [], "final": []}
        names = set()
        total_row = None
        stage_sums = [Decimal(0)] * 3
        for row in rows[index + 1:index + 202]:
            if scope(row.locator) != scope(header.locator):
                break
            columns = [c.strip() for c in row.text.split("|")]
            if len(columns) != 5 or total_row is not None:
                return [], {}, True
            label = columns[0]
            values = [matrix_cell(cell, bare) for cell in columns[1:]]
            if (any(v is None for v in values) or any(v > 100 for v in values)
                    or sum(values[:3]) != values[3]):
                return [], {}, True
            if TOTAL.fullmatch(label):
                if values[:3] != stage_sums or values[3] != 100:
                    return [], {}, True
                total_row = row
                continue
            if (not safe_label(label) or label.casefold() in names or values[3] <= 0):
                return [], {}, True
            names.add(label.casefold())
            for i, (group, val) in enumerate(zip(parts, values[:3])):
                stage_sums[i] += val
                if val > 0:
                    parts[group].append((label, val, row.locator))
        if not total_row or not names or any(not group for group in parts.values()):
            return [], {}, True
        candidate = [(label, maximum, "points", (header.locator, total_row.locator))
                     for label, maximum in zip(headings[1:4], stage_sums)]
        if not valid(candidate):
            return [], {}, True
        found.append((candidate, parts))
    if len(found) > 1:
        return [], {}, True
    if found:
        candidate, parts = found[0]
        return candidate, parts, False
    return [], {}, False


def manual(reason):
    return {"status": "manual", "reason": reason, "groups": [], "finalGroupId": None, "sources": []}


def suggest_grade_scheme(source_rows):
    """Rows: chunk_id, document_id, page_or_section, quote (strings).

    The API verifies Ready, manifest and ownership before calling this pure
    helper. Offline callers must distinguish native text from verified ingest.
    Every suggestion requires explicit student review/confirmation.
    """
    try:
        if not source_rows or len(source_rows) > 500:
            return manual("scheme_unavailable")
        if len({str(row["document_id"]) for row in source_rows}) != 1:
            return manual("scheme_ambiguous")
        if len({row["chunk_id"] for row in source_rows}) != len(source_rows):
            return manual("scheme_ambiguous")
        if any(not isinstance(row["quote"], str) or len(row["quote"]) > 1200
               for row in source_rows):
            return manual("scheme_unavailable")
        blocks = list(passages(source_rows))
        if any(OBSOLETE.search(block.text) for block in blocks):
            return manual("scheme_ambiguous")
        row_lines = list(lines(blocks))
        if len(row_lines) > 4000:
            return manual("scheme_unavailable")
        candidates = list(titled_candidates(row_lines))
        matrix, matrix_details, matrix_ambiguous = matrix_candidates(row_lines)
        if matrix_ambiguous:
            return manual("scheme_ambiguous")
        if matrix:
            candidates.append(matrix)
        # Existing grounded parsers supply independently validated units and
        # provenance. Compare all complete schemes, not the first match.
        facts, complete = grading.grades(blocks, False, calculation=False)
        if complete:
            candidate = fact_candidate(facts)
            if candidate:
                candidates.append(candidate)
        if complete:
            for facts in grading._legacy_complete_candidates(row_lines, False):
                candidate = fact_candidate(facts)
                if candidate:
                    candidates.append(candidate)
        # Exactly one explicit "each attestation ... points" statement plus
        # one linked exam maximum can establish 30/30/40 (or another 100
        # point total). An aggregate "both = 60" never implies equal shares.
        attestations = [(i, m) for i, block in enumerate(blocks)
                        for pattern in (grading.EACH, EXPLICIT_EACH_WORTH)
                        for m in pattern.finditer(block.text)]
        formulas = []
        for i, each in attestations:
            exams = [(block, exam) for index, block in enumerate(blocks[i:i+3])
                     if connected(blocks, i, i + index)
                     for exam in grading.EXAM.finditer(block.text, each.end() if index == 0 else 0)]
            if len(exams) == 1:
                block, exam = exams[0]
                a, b = number(each[1]), number(exam[1] or exam[2])
                formula = [("Attestation 1", a, "points", (blocks[i].locator,)),
                           ("Attestation 2", a, "points", (blocks[i].locator,)),
                           ("Final exam", b, "points", (block.locator,))]
                if valid(formula):
                    formulas.append(formula)
        if len({signature(f) for f in formulas}) > 1:
            return manual("scheme_ambiguous")
        if not candidates and formulas:
            candidates.append(formulas[0])
        elif formulas:
            expected_periods = {kind(label): value for label, value, _, _ in formulas[0]}
            # A work-category table and a period formula may both be valid
            # decompositions. Compare only explicit overlapping periods;
            # never combine them or count both sets of scores.
            for cand in candidates:
                if any(kind(label) in expected_periods and value != expected_periods[kind(label)]
                       for label, value, _, _ in cand):
                    return manual("scheme_ambiguous")
        # An explicitly conflicting/invalid paragraph declaration must not be
        # overridden by a coincidentally summing unrelated table.
        _, ambiguous = grading._explicit_non_table_weights(blocks, row_lines, False)
        if ambiguous:
            return manual("scheme_ambiguous")
        if not candidates:
            return manual("scheme_unavailable")
        if len({signature(c) for c in candidates}) != 1:
            return manual("scheme_ambiguous")
        candidate = candidates[0]
        if disclaimed(row_lines, candidate) or literal_conflict(row_lines, candidate):
            return manual("scheme_ambiguous")
        detailed = details(row_lines, candidate)
        if matrix_details:
            # The matrix reconciles all three maxima and its original cell
            # positions are known. A contradictory second item table is not
            # a license to merge or add assignments.
            if any(group in detailed and
                   [(n.casefold(), v) for n, v, _ in detailed[group]] !=
                   [(n.casefold(), v) for n, v, _ in matrix_details[group]]
                   for group in matrix_details):
                return manual("scheme_ambiguous")
            detailed = matrix_details
        groups, sources = [], []
        final_group = None
        for i, (label, weight, unit, locators) in enumerate(candidate, 1):
            group_kind = kind(label)
            group_id = group_kind or f"g{i}"
            if group_kind == "final":
                final_group = group_id
            # With a direct percentage only the weight is known. Use a 100%
            # entry scale, not fabricated raw task points.
            entries = detailed.get(group_kind)
            group = {"id": group_id, "label": label, "weight": decimal_text(weight),
                     "mode": "items" if entries else "total",
                     "max": decimal_text(sum(x[1] for x in entries)) if entries else (
                         decimal_text(weight) if unit == "points" else "100"),
                     "score": None, "items": []}
            for locator in locators:
                sources.append({"groupId": group_id, "locator": locator})
            if entries:
                for j, (item_label, maximum, locator) in enumerate(entries, 1):
                    group["items"].append({"id": f"{group_id}-item{j}", "label": item_label,
                                           "max": decimal_text(maximum), "score": None})
                    sources.append({"groupId": group_id, "locator": locator})
            groups.append(group)
        return {"status": "suggested", "reason": None, "groups": groups,
                "finalGroupId": final_group, "sources": sources}
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return manual("scheme_unavailable")
