"""Closed selected-syllabus composition intents and first-party outline proof.

No model, transport, DB, credentials, or new source hierarchy parser.
Only the reviewed four-field outline gains automatic routing eligibility.
"""
from dataclasses import dataclass, field
import re

from .context import FullSyllabusContext
from .validate import (
    _FOCUSED_OUTLINE, _LOCAL_COURSE_LEVEL_HEADING, _LOCAL_OVERVIEW_TITLE, _LOCAL_OVERVIEW_COURSE_CODE,
    _LOCAL_SYLLABUS_ROOT, _OVERVIEW_ASSESSMENT_HEADER, _OVERVIEW_ASSESSMENT_ROW,
    _OVERVIEW_DELIVERABLE_CLAIM, _OVERVIEW_EXACT_DEADLINE, _OVERVIEW_OBJECTIVE_CLAIM, _coherent_overview_weights,
    _concrete_overview_deliverable, _flags, _focused_neighbors_clear, _locate,
    _require_conflicts, _values, _verified_outline_excerpts, ValidationError,
    known_prompt_directive, local_course_overview_scope_end,
    local_course_overview_scope_quote_safe,
)

FIELDS = ("objective", "grading", "deadline", "deliverable")
CANONICAL_OUTLINE_QUESTION = _FOCUSED_OUTLINE[0].upper() + _FOCUSED_OUTLINE[1:] + "."

# One complete natural request about the selected/current syllabus. No
# arbitrary title, arbitrary field, source alias, quoted prompt or free text.
_PREFIX = {
    "en": re.compile(
        r"(?:please +)?(?P<verb>summari[sz]e|outline|describe|explain) +"
        r"(?:(?:the|this|selected|current) +)?(?:syllabus|course)"
        r"(?: +briefly| +in (?:plain|simple) (?:language|words))?"
        r"(?: *: *| +including +)(?P<fields>.+)", re.I),
    "ru": re.compile(
        r"(?:пожалуйста,? +)?(?P<verb>(?:кратко +)?(?:опиши(?:те)?|изложи(?:те)?|объясни(?:те)?)"
        r"|(?:дай(?:те)?|составь(?:те)?|сделай(?:те)?) +(?:краткий обзор|краткое содержание|краткое резюме)"
        r"|расскажи(?:те)? +о содержании) +"
        r"(?:(?:этот|данный|выбранный|этого|данного|выбранного) +)?"
        r"(?:силлабус(?:а)?|курс(?:а)?|учебную программу)"
        r"(?: *: *|,? +включая +)(?P<fields>.+)", re.I),
    "kk": re.compile(
        r"(?:(?:осы|таңдалған|берілген) +)?"
        r"(?:силлабусты|пәнді|курсты|пәннің мазмұнын|курстың мазмұнын)"
        r" +(?P<verb>(?:қысқаша +)?(?:түсіндір(?:іңіз)?|сипатта(?:ңыз)?|қорытындыла(?:ңыз)?))"
        r" *: *(?P<fields>.+)", re.I),
}
_ALIASES = {
    "en": (
        ("course objective", "course objectives", "course aim", "course aims", "learning objectives"),
        ("grading breakdown", "grade breakdown", "assessment breakdown"),
        ("submission cutoff", "submission deadline"),
        ("closing deliverable", "final deliverable", "capstone deliverable"),
    ),
    "ru": (
        ("цель курса", "цели курса", "цель дисциплины", "цели дисциплины"),
        ("разбалловка", "распределение баллов"),
        ("срок сдачи", "дедлайн сдачи"),
        ("итоговое задание", "финальное задание"),
    ),
    "kk": (
        ("пәннің мақсаты", "курстың мақсаты", "оқу мақсаты"),
        ("ұпайлардың бөлінуі", "ұпайларды бөлу"),
        ("тапсыру мерзімі", "тапсырудың соңғы мерзімі"),
        ("қорытынды тапсырма", "соңғы тапсырма"),
    ),
}
_CONJ = {"en": "and", "ru": "и", "kk": "және"}
# P1's optional metadata is intentionally smaller than free-text R4
# metadata. Don't treat a second title embedded in a code as identification.
_CLOSED_TITLE_VALUE = re.compile(r"[^:;|\t\r\n\u2028\u2029]{1,120}")
_CLOSED_CODE_VALUE = re.compile(r"[A-Z0-9][A-Z0-9-]{0,19}(?: [0-9]{1,6}[A-Z]?)?", re.I)


@dataclass(frozen=True, slots=True)
class ComposeIntent:
    kind: str
    language: str
    valid: bool


def compose_intent(question: str) -> ComposeIntent | None:
    """Recognize only a complete four-field composition, never keyword decoys."""
    if "\n" in question or "\r" in question or "\t" in question:
        return None
    value = re.sub(r" +", " ", question.strip().casefold())
    if value.endswith((".", "?", "!")):
        value = value[:-1].rstrip()
    def parts(language, tail):
        words = re.split(rf" *[,;] *(?:{_CONJ[language]} +)?| +{_CONJ[language]} +", tail)
        fields = {alias: name for name, aliases in zip(FIELDS, _ALIASES[language]) for alias in aliases}
        return tuple(fields.get(word.strip()) for word in words)

    for language, prefix in _PREFIX.items():
        matched = prefix.fullmatch(value)
        if not matched:
            continue
        selected = parts(language, matched["fields"])
        verb = matched["verb"]
        explain = ("explain" in verb or "plain" in value[:matched.start("fields")] or "simple" in value[:matched.start("fields")]
                   or "объясни" in verb or "түсіндір" in verb)
        return ComposeIntent("explain" if explain else "summary", language,
                             len(selected) == len(FIELDS) and set(selected) == set(FIELDS)
                             and not known_prompt_directive(question))
    # A similarly shaped field-list about another course, or a prefixed
    # instruction followed by that list, must not silently become a
    # local answer about the currently selected syllabus.
    if ":" in value:
        tail = value.rsplit(":", 1)[1]
        for language in _PREFIX:
            if len({f for f in parts(language, tail) if f}) >= 2:
                return ComposeIntent("summary", language, False)
    return None


@dataclass(frozen=True, slots=True)
class OutlineFact:
    field: str
    span_index: int
    line: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class OutlineProof:
    state: str
    scope_end: int | None = None
    facts: tuple[OutlineFact, ...] = field(default=(), repr=False)
    complete: bool = False
    external_scope: bool = False


def _exact_line(snapshot, line, scope_end):
    if not local_course_overview_scope_quote_safe(line) or len(line) > 300 or _flags(line):
        return None
    try:
        found = _locate(line, snapshot, [span.start for span in snapshot.spans])
    except ValidationError:
        return None
    if len(found.ranges) != 1 or found.surrounding.strip() != line:
        return None
    index, start, end = found.ranges[0]
    if (snapshot.spans[index].start + end > scope_end
            or not _focused_neighbors_clear(snapshot, index, start, end)):
        return None
    return index


def _positive_course_prefix(snapshot, lines, scope_end, objectives):
    """Require actual source title and its immediately following objective.

    Only the existing R4 syllabus root/title/code labels may precede it.
    An arbitrary heading is never silently interpreted as current-course
    metadata, even when the negative R4 boundary did not recognize it.
    Stored paragraph breaks may separate these lines; each positive line
    must be unique, whole, safely scoped and exact in a manifested span.
    """
    if not lines:
        return None
    pos = 1 if _LOCAL_SYLLABUS_ROOT.fullmatch(lines[0]) else 0
    if pos >= len(lines):
        return None
    title = _LOCAL_OVERVIEW_TITLE.fullmatch(lines[pos])
    if not title or not _CLOSED_TITLE_VALUE.fullmatch(title["title"].strip()):
        return None
    pos += 1
    if pos < len(lines) and (code := _LOCAL_OVERVIEW_COURSE_CODE.fullmatch(lines[pos])):
        if not _CLOSED_CODE_VALUE.fullmatch(code["code"].strip()):
            return None
        pos += 1
    if (pos >= len(lines) or len(objectives) != 1 or lines[pos] != objectives[0]
            or not _LOCAL_COURSE_LEVEL_HEADING.match(lines[pos])):
        return None
    locations = tuple(_exact_line(snapshot, line, scope_end) for line in lines[:pos + 1])
    if any(index is None for index in locations):
        return None
    return pos + 1, OutlineFact("objective", locations[-1], lines[pos])


def _closed_course_tail(lines, offset, headers, weights, deadlines, deliverable_candidates):
    """Recognize a positive, closed source structure, not an unknown hierarchy.

    Every nonempty remaining line must be a known field within this single
    course: the existing exact grading header + coherent contiguous rows
    and optional explicit total, then optional exact cutoff/deliverable.
    A novel section/title, unrelated prose or stray table row is not proof.
    """
    expected = []
    if headers:
        if not weights:
            return False
        expected.extend((headers[0], *weights))
        if lines[offset:offset + len(expected)] != expected:
            return False
        following = offset + len(expected)
        if following < len(lines):
            total = _OVERVIEW_ASSESSMENT_ROW.fullmatch(lines[following])
            if total and total[1].strip().casefold() == "total":
                if int(total[2]) != 100:
                    return False
                expected.append(lines[following])
    elif weights:
        return False
    expected.extend(deadlines)
    expected.extend(deliverable_candidates)
    return lines[offset:] == expected


def local_outline_proof(snapshot: FullSyllabusContext) -> OutlineProof:
    """Exact current-course facts, or a conservative partial/abstention.

    R4 establishes only a negative front-matter boundary, not positive
    provenance for everything until it. Only an explicit title/objective
    prefix plus a closed course-field sequence proves the whole document.
    Unknown later headings permit at most the positive early objective;
    no new external dispatch or whole-outline completion on that basis.
    """
    if snapshot.coverage != "manifest_verified":
        return OutlineProof("legacy")
    scope_end = local_course_overview_scope_end(snapshot)
    if scope_end is None or known_prompt_directive(snapshot.full_text):
        return OutlineProof("conflict")
    # Count all Unicode line boundaries as possible headings, not only LF.
    # Individual citations must additionally match one exact stored LF line.
    lines = [line.strip() for line in snapshot.full_text.splitlines() if line.strip()]
    objectives = [line for line in lines if _OVERVIEW_OBJECTIVE_CLAIM.search(line)]
    deadlines = [line for line in lines if _OVERVIEW_EXACT_DEADLINE.search(line)]
    deliverable_candidates = [line for line in lines if _OVERVIEW_DELIVERABLE_CLAIM.search(line)]
    headers = [line for line in lines if _OVERVIEW_ASSESSMENT_HEADER.fullmatch(line)]
    if any(len(items) > 1 for items in (objectives, deadlines, deliverable_candidates, headers)):
        return OutlineProof("conflict")
    try:
        deliverables = [line for line in deliverable_candidates if _concrete_overview_deliverable(line)]
    except ValidationError:
        return OutlineProof("conflict")
    prefix = _positive_course_prefix(snapshot, lines, scope_end, objectives)
    if prefix is None:
        return OutlineProof("unproved", scope_end)
    offset, objective = prefix
    # A single root/title or objective line may hide an embedded foreign
    # scope irrespective of whether those lines are grouped into one native
    # chunk. On this exact assessment-heading proof, deny that ambiguity
    # before even returning the supposedly scoped objective. Preserve an
    # independently safe objective preceding a *separate* later boundary.
    from .local_explicit_paragraph_grade import (
        merged_explicit_grade_front_conflict,native_explicit_grade_prefix_conflict)
    title_line=lines[1 if _LOCAL_SYLLABUS_ROOT.fullmatch(lines[0]) else 0]
    if headers and merged_explicit_grade_front_conflict(title_line,objective.line):
        return OutlineProof("conflict")

    def early_only():
        # The actual title + immediately adjacent objective were positively
        # proved. Nothing else can be attributed through an unknown heading.
        try:
            _require_conflicts("partial", [objective.line], snapshot)
        except ValidationError:
            return OutlineProof("conflict")
        return OutlineProof("partial", scope_end, (objective,))

    weights = _coherent_overview_weights(lines, require_declared_total=False)
    if (scope_end != len(snapshot.full_text)
            or not _closed_course_tail(lines, offset, headers, weights, deadlines, deliverable_candidates)
            or len(deliverables) != len(deliverable_candidates)):
        return early_only()

    # The same native declared paragraph table may be read either by this
    # closed outline or the late-table rescue. Require its positive whole
    # root-to-table proof only before attributing the table. An earlier safe
    # objective was already independently proved above and remains local
    # partial when the later structure is separate, unknown or foreign.
    if headers and native_explicit_grade_prefix_conflict(snapshot):
        return OutlineProof("conflict")

    facts = [objective]
    if weights:
        located_weights = tuple(_exact_line(snapshot, line, scope_end) for line in weights)
        if any(index is None for index in located_weights):
            return early_only()
        facts.extend(OutlineFact("grading", index, line) for index, line in zip(located_weights, weights))
    if deadlines:
        line = deadlines[0]
        try:
            values = _values(line)
        except ValidationError:
            return early_only()
        index = _exact_line(snapshot, line, scope_end)
        if index is None or len(values) != 1 or values[0][1] != "date":
            return early_only()
        facts.append(OutlineFact("deadline", index, line))
    if deliverables:
        line = deliverables[0]
        index = _exact_line(snapshot, line, scope_end)
        if index is None:
            return early_only()
        facts.append(OutlineFact("deliverable", index, line))
    try:
        _require_conflicts("partial", [fact.line for fact in facts], snapshot)
        complete_lines = _verified_outline_excerpts(_FOCUSED_OUTLINE, snapshot, [])
    except ValidationError:
        return OutlineProof("conflict")
    complete = (bool(complete_lines) and {fact.field for fact in facts} == set(FIELDS)
                and tuple(fact.line for fact in facts) == complete_lines)
    # True only after every nonempty source line passed the positive grammar
    # and every present requested fact passed exact source validation.
    return OutlineProof("complete" if complete else "partial", scope_end, tuple(facts), complete, True)
