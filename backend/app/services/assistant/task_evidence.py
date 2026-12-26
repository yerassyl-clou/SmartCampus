"""Independent task checks on final Auto evidence, including recovered excerpts.

Validation proves a claim against its quote. Here the original question,
never a provider-supplied task or status, determines the obligations.
"""
from dataclasses import dataclass, replace
import re

from . import validate as v


@dataclass(frozen=True)
class Task:
    subjects: frozenset[str]
    weeks: frozenset[str]
    measures: frozenset[str]
    comparison: bool


def _roles(value):
    # A denominator is not an assessment. A modifier and its noun form
    # a single entity, including when two assessments share a modifier.
    clean = re.sub(r"\b(?:final grade|итогов\w* оценк\w*|қорытынды баға\w*)\b", "", value, flags=re.I)
    paired = v._ALIASES["final"].pattern + r"\s+" + v._ALIASES["project"].pattern
    clean, count = re.subn(paired, "", clean, flags=re.I)
    labels = v._labels(clean) & v._ASSESSMENTS
    return labels | {"final_project"} if count else labels


def task(question):
    subjects = _roles(question)
    measures = set(v._requested_fields(question)[1])
    if re.search(r"\b(?:dates?|day|дат\w*|день|числ[оа]|күн(?:ге|і|дері|дерін|ін|де|нен|ді)?)\b", question, re.I):
        measures.add("date")
    if re.search(r"\b(?:weights?|percent\w*|процент\w*|пайыз\w*|worth|counts? towards?|дол(?:я|и|ей|ю|е)|үлес\w*)\b|%", question, re.I):
        measures.add("percent")
    comparison = bool(re.search(r"\b(?:сопостав\w*|compar\w*|differ\w*|versus|vs|contrast\w*|сравн\w*|"
                                r"отлич\w*|разниц\w*|салыстыр\w*|айырмашыл\w*)\b", question, re.I))
    return Task(subjects, frozenset(v._weeks(question)), frozenset(measures), comparison)


def _subjects(text):
    labels = _roles(text)
    return labels | {"exam"} if v._ALIASES["exam"].search(text) else labels


def _measurements(text):
    try:
        return {(value, unit) for value, unit in v._values(text) if unit in v._MEASUREMENTS}
    except v._Unsupported:
        return set()


def _units(text):
    return {unit for _, unit in _measurements(text)}


def _visible(row, statements):
    """A merged citation span does not itself communicate a fact."""
    values = _measurements(row)
    roles = v._labels(row) & v._ASSESSMENTS
    for statement in statements:
        if row in statement:
            return True
        if not values <= _measurements(statement):
            continue
        if roles:
            if _roles(row) == _roles(statement):
                return True
        elif v._words(row) & v._words(statement):
            return True
    return False


def _inventory_coverage(question, source, quotes, statements):
    """Use the same closed source index as local search when available.

    A name, date or percentage elsewhere in the file is not evidence for
    this field. Match the cited range, including shorter exact quotes.
    """
    from .local_compact_syllabus import _classify, ConflictingExamDates
    if source.utf8_bytes > 8192:
        return None
    lines = [line.strip() for line in source.full_text.splitlines() if line.strip()]
    if not 2 <= len(lines) <= 32:
        return None
    try:
        parsed = _classify(lines[1:])
    except ConflictingExamDates:
        return False
    if not parsed:
        return None
    facts, assignments = parsed
    plan = compact_plan(question, assignments)
    if not plan:
        return None
    fields, name = plan
    if name:
        facts["due"] = [assignments[name]]
    requested = {row for key in fields for row in facts.get(key, ())}
    if not requested:
        return False
    cited = {row for row in requested if any(quote in row or row in quote for quote in quotes)}
    if not cited or any(not any(quote in row or row in quote for row in cited) for quote in quotes):
        return False
    if any(not _visible(row, statements) for row in cited):
        return False
    complete = all(key in facts for key in fields) and cited == requested
    return True if complete else "partial"


def _named_rows(question, source):
    """Bind unfamiliar labels from the actual source, independently of roles.

    Only use complete table labels attached to a measured value. Never
    infer identity from a fuzzy prefix or treat a heading as an entity.
    """
    from .claim_binding import _subject
    matches = set()
    query = " ".join(question.casefold().split())
    for line in source.full_text.splitlines():
        label = re.split(r"[|:—–]", line, maxsplit=1)
        if len(label) != 2:
            continue
        key = " ".join(label[0].casefold().split())
        if (3 <= len(key) <= 60 and key in query and not _subjects(key)
                and key != "жалпы" and "total" not in v._labels(key) and _units(label[1])):
            matches.update((m.start(), m.end(), key) for m in
                           re.finditer(r"(?<!\w)" + _subject(key) + r"(?!\w)", query))
    # A shorter label embedded in a qualified subject is not a second
    # reference. Independent mentions at different offsets remain valid.
    return {key for a, b, key in matches if not any(
        start <= a and b <= end and (a, b) != (start, end) for start, end, _ in matches)}


def _coverage(question, source, locale, text, quotes):
    from .local_question_excerpt import _matches_subject, _query

    request = task(question)
    from .claim_binding import visible_parts
    statements = []
    for line in re.sub(r"\[\d+\]", "", text).splitlines():
        try:
            statements.extend(visible_parts(line.strip()))
        except v.ValidationError:
            return False
    subjects = request.subjects
    if request.weeks and not request.weeks <= set().union(*(v._weeks(q) for q in quotes)):
        return False
    topic = _query(question, locale, "")
    if topic and not any(_matches_subject(q, topic[1]) for q in quotes):
        return False
    # An explicit quoted name is a binding, not optional decoration.
    for name in re.findall(r'[«“"]([^»”"]+)[»”"]', question):
        if not any(name.casefold() in q.casefold() for q in quotes):
            return False
    # The four-part outline has its own strict completeness validator.
    # A surviving component is useful partial evidence. "Final deliverable"
    # is not an assessment role and a policy need not contain a date.
    from .auto_compose import compose_intent
    outline = compose_intent(question)
    fields = {key for key, pattern in v._EXPLICIT_OVERVIEW_FIELDS.items() if pattern.search(question)}
    if (outline and outline.valid) or (fields and v._BREAKDOWN.search(question) and v._OVERVIEW_QUERY.search(question)):
        if outline and outline.valid:
            fields = set(v._EXPLICIT_OVERVIEW_FIELDS)
        found = set()
        for quote in quotes:
            for line in quote.splitlines():
                if not _visible(line, statements):
                    continue
                if v._OVERVIEW_OBJECTIVE_CLAIM.search(line):
                    found.add("objective")
                if v._ALIASES["deadline"].search(line) and ("date" in _units(line) or v._weeks(line)):
                    found.add("deadline")
                if v._concrete_overview_deliverable(line):
                    found.add("deliverable")
                if _units(line) & {"percent", "points"}:
                    found.add("grading")
        if not found.intersection(fields | {"grading"}):
            return False
        return True if fields | {"grading"} <= found else "partial"
    indexed = _inventory_coverage(question, source, quotes, statements)
    if indexed is not None:
        return indexed
    # Independently check the answer and evidence. Neither the displayed
    # markers nor an exact but unrelated citation can cover a subject.
    names = _named_rows(question, source)

    def mentioned(value):
        named = _named_rows(value, source) & names if names else set()
        return (_subjects(value) & subjects) | named

    targets = subjects | names
    dimensions = {subject: set() for subject in targets}
    displayed = [(statement, mentioned(statement), _measurements(statement)) for statement in statements]
    units = set()
    for quote in quotes:
        if request.comparison and targets and not mentioned(quote):
            return False
        for line in quote.splitlines():
            named = mentioned(line)
            values = _measurements(line)
            if (not targets and v._BREAKDOWN.search(question)
                    and any(unit in {"percent", "points"} for _, unit in values)
                    and "total" not in v._labels(line) and not _visible(line, statements)):
                return False
            for statement, labels, shown in displayed:
                # Bind a value to exactly one named side in both the
                # source row and the displayed claim. Never pool values
                # across rows, even under a shared citation marker.
                if targets and (len(named) != 1 or named != labels):
                    continue
                if values and not shown.intersection(values):
                    continue
                if not values and (shown or not _visible(line, [statement])):
                    continue
                matched = {unit for _, unit in values & shown}
                units.update(matched)
                for subject in named:
                    dimensions[subject].update(matched or {"qualitative"})
    supported = {key for key, values in dimensions.items() if values}
    if targets and not supported:
        return False
    if request.comparison and len(targets) > 1:
        common = set.intersection(*dimensions.values())
        if not targets <= supported or not common:
            return False
        if request.measures and not common & request.measures:
            return False
    # Alternative units (points/percent) are one obligation. A date AND
    # a weight are two. Missing one cannot yield a complete answer.
    required = [group for group in ({"date"}, {"percent", "points"}, {"hour", "minute"},
                {"credits", "ects"}) if group & request.measures]
    if v._qualitative_policy_requested(question, request.measures):
        required = []
    if required and not request.weeks and not any(group & units for group in required):
        return False
    if not targets <= supported or any(not group & units for group in required):
        return "partial"
    if not targets and not required and not request.weeks and not topic:
        # A topic may have no known role or local grammar. When two or
        # more content terms occur together in the source, reject evidence
        # entirely disconnected from them. Absence of lexical overlap
        # across languages alone cannot veto an answer.
        terms = v._words(question)
        if len(terms) >= 2:
            anchors = set()
            for line in source.full_text.splitlines():
                shared = terms & v._words(line)
                if len(shared) >= 2:
                    anchors.update(shared)
            if anchors and not anchors & v._words(" ".join(quotes)):
                return False
        # Qualitative requests cannot be answered by a bare numerical row.
        if (_OBJECTIVE.search(question) or _TOPICS.search(question)) and all(_units(q) for q in quotes):
            return False
    return True


def check_delivery(body, source, question, locale):
    if body.kind != "grounded":
        return body
    by_id = {span.chunk_id: span.excerpt for span in source.spans}
    quotes = [by_id[c.chunk_id][c.quote_start:c.quote_end] for c in body.citations]
    # A true quotation from one row cannot settle a disputed date.
    # Repeat this check after all provider and excerpt recovery paths.
    from .source_veto import assess_source
    facts, veto = assess_source(source, question, for_answer=True)
    if body.status != "conflict" and veto:
        coverage = False
    else:
        from .assessment_sections import supported
        coverage = _coverage(question, source, locale, body.text, quotes)
        if facts and not supported(facts, body.text, quotes):
            coverage = False
    if coverage == "partial" and body.status == "grounded":
        return replace(body, status="partial", text=body.text + "\n" + v._NOTES[locale]["partial"])
    if coverage:
        return body
    return v.ValidatedAnswer("missing", "insufficient", v._NOTES[locale]["missing"], (),
                             v.AnswerRejection.SEMANTIC)


# Property signals are deliberately independent of the document's values.
# A signal is never proof, nor is it permission to choose a source.
_OBJECTIVE = re.compile(r"\b(?:objectives?|goals?|skills?|learn|цель|навык\w*|науч\w*|мақсат\w*|меңгер\w*|істей ала\w*|үйрен\w*)\b", re.I)
_TOPICS = re.compile(r"\b(?:topics?|subjects|covers?|overview|тем[ыау]|тақырып\w*|мазмұн\w*)\b", re.I)
_JOIN = re.compile(r"\s+(?:and|и|және)\s+|[?;]+", re.I)


def compact_plan(question, assignments):
    """Project each clause onto a unique subject/property in a closed inventory.

    Unknown clauses, multiple competing entities and unbound measurements
    leave the whole question to normal routing. Resolve same-turn ellipsis
    only after a single explicit exam, never using prior messages.
    """
    # Kazakh interrogative "не" is homographic with Russian negation.
    flags_text = re.sub(r"\bне (?=үйрен|оқи|өтем)", "", question, flags=re.I)
    if (len(question) > 300 or task(question).comparison or v._flags(flags_text) - {"before", "mandatory"}
            or re.search(r"\b(?:not|except|instead|retake|не надо|кроме|пересда\w*|емес|қайта)\b", question, re.I)):
        return None
    # An unmatched scope modifier can denote a different course, cohort
    # or item. Strip only complete source labels before inspecting scope.
    scope = question.casefold().replace("ё", "е")
    for key in sorted(assignments, key=len, reverse=True):
        scope = re.sub(r"(?<!\w)" + re.escape(key) + r"(?!\w)", " ", scope)
    if (re.search(r"\b(?:in|for|по|для)\s+(?!(?:(?:this|our|the) (?:course|class)|week [0-9]{1,2}|"
                  r"(?:этом|нашем) курсе|(?:этому |нашему )?курсу)\b)\w", scope)
            or re.search(r"\b(?:groups?|section|групп\w*|топтағы|points?|балл\w*|ұпай\w*)\b", scope)
            or re.search(r"\bpercent\w* of (?:the |our )?(?:final )?exam\b", scope)):
        return None
    # Two explicit subjects and a single shared calendar property can
    # be bound without carrying a pronoun or inferring a missing date.
    request = task(question)
    if (request.measures == {"date"} and "final" in request.subjects
            and request.subjects <= {"project", "assignment", "final"}
            and v._ALIASES["exam"].search(question)):
        matches = [key for key in assignments if re.search(
            r"(?<!\w)" + re.escape(key) + r"(?!\w)", question.casefold().replace("ё", "е"))]
        if len(matches) == 1:
            return ["due", "date"], matches[0]
    fields = []
    name = None
    for clause in filter(str.strip, _JOIN.split(question.casefold().replace("ё", "е"))):
        item = task(clause)
        names = [key for key in assignments if re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", clause)]
        if len(names) > 1 or (names and name) or item.measures - {"date", "points", "percent"}:
            return None
        if names:
            name, = names
            if (item.subjects - {"project", "assignment"} or "percent" in item.measures
                    or not ("date" in item.measures or re.search(r"\b(?:сда\w*|submit|тапсыр\w*)\b", clause))):
                return None
            fields.append("due")
        elif item.subjects in ({"final"}, {"exam"}) or (not item.subjects and
                {"date", "weight"}.intersection(fields) and not name):
            if not item.measures or (item.subjects and not v._ALIASES["exam"].search(clause)):
                return None
            if "date" in item.measures:
                fields.append("date")
            if "percent" in item.measures:
                fields.append("weight")
            elif "points" in item.measures:
                return None
        elif item.subjects or "date" in item.measures:
            return None
        elif item.weeks and _TOPICS.search(clause):
            fields.extend("week:" + n for n in sorted(item.weeks))
        elif item.measures == {"percent"} or v._BREAKDOWN.search(clause):
            fields.append("grading")
        elif _OBJECTIVE.search(clause):
            fields.append("objective")
        elif _TOPICS.search(clause):
            fields.append("overview")
        else:
            return None
    if 1 <= len(fields) <= 3 and len(set(fields)) == len(fields):
        return fields, name
    return None
