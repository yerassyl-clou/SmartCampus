"""Bounded evidence for one grading scale and explicitly named submissions.

This module consumes an already authorized snapshot. It neither selects a
document nor grants permission to contact a provider. All offsets are in
the original excerpt, even when recognition uses normalized text.
"""
from dataclasses import dataclass, field
import re

from . import validate as v
from .context import SourceSpan


@dataclass(frozen=True)
class Row:
    span: SourceSpan = field(repr=False)
    start: int
    end: int

    @property
    def text(self):
        return self.span.excerpt[self.start:self.end]

    @property
    def table(self):
        match = re.match(r"table:\d+", self.span.locator)
        return match[0] if match else None


@dataclass(frozen=True)
class Evidence:
    subject: str
    property: str
    value: str
    row: Row
    header: Row | None
    period: str
    flags: frozenset[str]


def _rows(source):
    for span in source.spans:
        for match in re.finditer(r"[^\r\n]+", span.excerpt):
            raw = match[0]
            if raw.strip():
                yield Row(span, match.start()+len(raw)-len(raw.lstrip()), match.start()+len(raw.rstrip()))


_WEIGHT = re.compile(r"([^|:—–%]{2,60}?)\s*[|:—–]\s*([1-9]\d?)\s*%[.]?")
_PERIOD = re.compile(r"\b(?:spring|summer|fall|autumn|winter|semester|term|семестр\w*|күзгі|көктемгі)"
                     r"\s*(?:20\d\d|[12])\b", re.I)
_REVISION = re.compile(r"\b(?:amend\w*|chang\w*|revis\w*|supersed\w*|updated?|измен\w*|поправк\w*|"
                       r"перен[её]с\w*|жаңарт\w*|өзгер\w*)\b", re.I)
_FEEDBACK = re.compile(
    r"\b(?:surveys?|polls?|prefer\w*|respondents?|votes?|опрос\w*|анкет\w*|предпочт\w*|"
    r"респондент\w*|сауалнама\w*|дауыс\w*|қалаул\w*)\b", re.I)
_CHANGE = re.compile(r"(?:new|revised|updated|extended|нов\w*|измен\w*|жаңа|өзгер\w*)", re.I)
_RISK = {"negated", "optional", "exception", "per_item", "min", "max", "bonus", "penalty"}


def _role(label):
    from .claim_binding import _subject
    for key in ("project", "final exam"):
        if re.fullmatch(_subject(key), label, re.I):
            return key
    return label


def _scales(rows):
    """A table boundary or prose ends a run. Spans and pages do not."""
    from .claim_binding import _GRADE_HEADING, _TOTAL
    block = []
    header = None
    period = ""
    feedback = False
    for row in rows:
        text = row.text
        match = _WEIGHT.fullmatch(text)
        total = _TOTAL.fullmatch(text)
        if block and (not (match or total) or
                      (row.table and block[-1].row.table and row.table != block[-1].row.table)):
            yield block, False
            block, header = [], None
            feedback = False
        if total:
            if block:
                yield block, True
            block, header = [], None
            feedback = False
        elif match:
            label = v._key(match[1])
            flags = v._flags(text) | (v._flags(header.text) if header else frozenset())
            if feedback:
                flags |= {"feedback"}
            block.append(Evidence(_role(label), "percent", match[2], row, header, period, flags))
        else:
            if p := _PERIOD.search(text):
                period = v._key(p[0])
            # Preserve a survey's purpose across its column headings.
            # A measurement ends the heading context, including prose statistics.
            if "%" in text:
                feedback = False
                header = None  # a prose statistic cannot title the next scale
            else:
                if _FEEDBACK.search(text):
                    feedback = True
                elif _GRADE_HEADING.search(text) and "|" not in text:
                    feedback = False
                if _GRADE_HEADING.search(text) or not (header and "|" in text):
                    header = row
    if block:
        yield block, False


def grading(source):
    """Return one provable scheme, or no facts. Never pool independent totals."""
    from .claim_binding import _GRADE_HEADING
    from .source_veto import _CANCELLED
    rows = tuple(_rows(source))
    candidates = []
    roles = {"project", "final exam"}
    for block, closed in _scales(rows):
        names = {item.subject for item in block}
        header = block[0].header
        declared = header and _GRADE_HEADING.search(header.text)
        if block[0].flags & {"feedback"} or not (names & roles or declared):
            continue
        if (any(name not in roles and (v._ALIASES["project"].search(name)
                                      or v._ALIASES["exam"].search(name)) for name in names)
                or not 2 <= len(block) <= 32 or len(names) != len(block)
                or any(f.flags or not re.fullmatch(r"[\w -]+", f.subject)
                       or not v.local_course_overview_scope_quote_safe(f.row.text) for f in block)):
            return ()
        # Any subset is bounded by the whole, but only an explicitly
        # exhaustive scale must account for the entire grade.
        subtotal = sum(int(f.value) for f in block)
        if (any("total" in v._labels(name) for name in names)
                or subtotal > 100 or (closed and subtotal != 100)):
            return ()
        if not (declared or closed or roles <= names):
            return ()
        candidates.append(block)
    if len(candidates) != 1:
        return ()
    facts, = candidates
    selected = {f.row for f in facts}
    # Outside the scale only counterevidence matters. A percentage in
    # attendance statistics has no bearing on a project's grade weight.
    for i, row in enumerate(rows):
        if row in selected:
            continue
        text = row.text
        related = v._ALIASES["project"].search(text) or v._ALIASES["exam"].search(text)
        if (related and i+1 < len(rows) and rows[i+1] not in selected
                and re.fullmatch(r"\d+(?:[.,]\d+)?\s*%[.]?", rows[i+1].text)):
            return ()
        if related and any(c.isdigit() for c in text):
            try:
                if any(unit == "percent" for _, unit in v._values(text)):
                    return ()
            except v.ValidationError:
                return ()
        if related and ("%" in text or _CANCELLED.search(text)
                        or (_REVISION.search(text) and not v._DATE.search(text))):
            return ()
    return tuple(facts)


_REQUIREMENT = re.compile(r"\b(?:requirements?|formats?|deliverables?|требовани\w*|формат\w*|талаптар\w*|пішім\w*)\b", re.I)
_DUE = re.compile(r"\b(?:due(?: date)?|deadline|срок(?: сдачи)?|дедлайн|мерзімі|тапсыру мерзімі)\b", re.I)
_SPLIT = re.compile(r"\s*[|:—–]\s*")


def _name(label):
    return re.sub(r"^(?:the |for |для |к )", "", v._key(label)).strip(" «»“”\".")


# Determine the requested properties before looking at any source values.
# An interrogative asking for an object is distinct from a temporal adjunct
# to the very same verb ("what to submit" vs "when to submit").
_CLAUSE = re.compile(r"(?:[?;!]|(?<!\d)\.(?=\s|$)|,|\s+\b(?:and|и|және|әрі)\b)\s*", re.I)
_QUESTION = re.compile(r"\b(?:what|which|how|when|who|where|why|что|чем|как\w*|когда|сколько|кто|где|"
                       r"не|нен[іе]|қандай|қай|қашан|қанша|кім|қалай)\b", re.I)
_OBJECT = re.compile(r"\b(?:what|which|что|не|нені)\b", re.I)
_CONTENT_ACTION = re.compile(
    r"\b(?:includ\w*|attach\w*|contain\w*|hand in|turn in|submit\w*|прило[жг]\w*|прикреп\w*|"
    r"включ\w*|сдать|сдава\w*|тірке\w*|қосу\w*|тапсыр\w*|өткіз\w*)\b", re.I)
_TIME_NOUN = re.compile(r"\b(?:day|date|time|deadline|срок\w*|дат[ауые]|числ[ао]|күн\w*|мерзім\w*)\b", re.I)


def _obligations(question, request):
    from .task_evidence import task

    properties = set(request.measures)
    unknown = False
    for clause in filter(None, _CLAUSE.split(question)):
        part = request if clause == question else task(clause)
        if (_REQUIREMENT.search(clause) or
                (_OBJECT.search(clause) and _CONTENT_ACTION.search(clause)
                 and not _TIME_NOUN.search(clause))):
            properties.add("requirement")
        elif _QUESTION.search(clause) and not (part.measures or part.comparison):
            unknown = True
    return properties, unknown


_QUOTED = re.compile(r'[«“"]([^»”"]+)[»”"]')
# Preserve the entire object of an explicit instruction, including lists,
# quantities, file types and modifiers. Do not synthesize individual items.
_INSTRUCTION = re.compile(
    r"\b(?:must|shall)\s+(?:include|contain|attach|provide|submit)\b|"
    r"\b(?:приложите|прикрепите|включите|долж\w* (?:содержать|включать))\b|"
    r"\b(?:тірке\w*|қосу\w*|тапсыру)\s+(?:қажет|керек|міндетті)\b", re.I)


def _quoted_subject(text):
    names = list(_QUOTED.finditer(text))
    if len(names) == 1:
        title, = names
        # A quoted object elsewhere in a sentence is not the owner.
        prefix = text[:title.start()].rstrip().split()
        suffix = text[title.end():].lstrip().split()
        if any(v._ALIASES["assignment"].fullmatch(token.strip(".,:"))
               for token in prefix[-1:] + suffix[:1]):
            return _name(title[1])
    return None


def _directive(text):
    predicate = _INSTRUCTION.search(text)
    if not predicate or v._DATE.search(text):
        return None
    subject = _quoted_subject(text)
    if not subject:
        subject = _name(text[:predicate.start()])
    if not subject or not re.fullmatch(r"[\w .'-]{1,80}", subject):
        return None
    return subject, text


def _quoted_match(surface, labels):
    # A direct document name wins. Resolve a Russian accusative only to
    # a unique existing nominative, never by fuzzy or substring matching.
    if surface in labels:
        return surface
    if surface.endswith(("у", "ю")):
        candidate = surface[:-1] + ("а" if surface.endswith("у") else "я")
        if candidate in labels:
            return candidate
    return None


def _submissions(rows):
    """Use exact labelled rows or explicit table columns, never nearby numbers."""
    from .source_veto import _event_key, _CANCELLED
    header = None
    columns = {}
    owner = None
    period = ""
    for row in rows:
        text = row.text
        pieces = _SPLIT.split(text, maxsplit=1)
        if len(pieces) == 2 and "|" not in text and v._ALIASES["assignment"].fullmatch(pieces[0]):
            owner, header = (_name(pieces[1]), row), None
            continue
        # A revised field still belongs to the same explicitly named
        # assignment. Keep alternatives instead of discarding the owner.
        if owner and not (_DUE.fullmatch(pieces[0]) or _REQUIREMENT.fullmatch(pieces[0])):
            # Do not transfer a correction from a different named assignment.
            qualifier = _DUE.sub("", pieces[0]).strip()
            revised = _DUE.search(pieces[0]) and _CHANGE.fullmatch(qualifier)
            if (revised or _CANCELLED.search(text) or _REVISION.search(text)) and not _QUOTED.search(text):
                yield Evidence(owner[0], "status", "", row, owner[1], period, frozenset({"cancelled"}))
            owner = None
        cells = [c.strip() for c in text.split("|")]
        if p := _PERIOD.search(text):
            period = v._key(p[0])
        if len(cells) >= 2 and any(_DUE.fullmatch(c) or _REQUIREMENT.fullmatch(c) for c in cells[1:]):
            columns = {i: "date" if _DUE.fullmatch(c) else "requirement" for i, c in enumerate(cells)
                       if i and (_DUE.fullmatch(c) or _REQUIREMENT.fullmatch(c))}
            header = row
            continue
        fields = {}
        if header and len(cells) == len(header.text.split("|")) and header.table == row.table:
            if len(set(columns.values())) != len(columns):
                continue
            label = _name(cells[0])
            fields = {kind: cells[i] for i, kind in columns.items()}
        else:
            header = None
            if owner and len(pieces) == 2:
                label = owner[0]
                fields["date" if _DUE.fullmatch(pieces[0]) else "requirement"] = pieces[1]
            elif len(pieces) == 2 and _REQUIREMENT.search(pieces[0]):
                label = _quoted_subject(pieces[0]) or _name(_REQUIREMENT.sub("", pieces[0]))
                fields["requirement"] = pieces[1]
            elif directive := _directive(text):
                label, fields["requirement"] = directive
            else:
                event, label = _event_key(text)
                if event != "submission":
                    continue
                label = _quoted_subject(text) or _name(label)
                dates = list(v._DATE.finditer(text))
                if len(dates) != 1 or not re.fullmatch(r"(?: года)?[.]?", text[dates[0].end():]):
                    continue
                fields["date"] = dates[0][0]
        if not label or len(label) > 80 or v._ALIASES["exam"].search(label):
            continue
        context = owner[1] if owner else header
        flags = v._flags(text) | (v._flags(context.text) if context else frozenset())
        if _CANCELLED.search(text):
            flags |= {"cancelled"}
        for kind, value in fields.items():
            if kind == "date":
                match = v._DATE.fullmatch(re.sub(r"(?: года)?[.]?$", "", value))
                if not match:
                    continue
                try:
                    value = v._date_key(match)
                except ValueError:
                    continue
                if len(value) != 10:
                    continue
            elif not value or len(value) > 300 or not v._safe_quote_for_text(value):
                continue
            yield Evidence(label, kind, value, row, context, period, flags)


def _named(source, question, properties):
    from .claim_binding import _subject
    from .source_veto import _CANCELLED
    rows = tuple(_rows(source))
    facts = list(_submissions(rows))
    query = v._key(question)
    names = {f.subject for f in facts if f.subject in query and
             re.search(r"(?<!\w)" + _subject(f.subject) + r"(?!\w)", query)}
    names = {name for name in names if not any(name in other and name != other for other in names)}
    labels = {f.subject for f in facts}
    quoted = {_quoted_match(_name(n), labels) for n in _QUOTED.findall(query)}
    if quoted:
        if None in quoted or names - quoted:
            return ()
        names = quoted
    if not names:
        for row in rows:
            pair = _SPLIT.split(row.text, maxsplit=1)
            if len(pair) == 2 and v._ALIASES["assignment"].fullmatch(pair[0]):
                title = _name(pair[1])
                if title and title in query:
                    return ()
            if _CANCELLED.search(row.text) and v._words(row.text) & v._words(query):
                return ()
        return () if {"date", "requirement"} <= properties else None
    if len(names) == 1 and _role(next(iter(names))) == "project" and "requirement" not in properties:
        return None  # retain the existing generic project policy
    if len(names) > 1 and (len(names) != 2 or properties != {"date"}):
        return ()
    result = []
    for name in sorted(names, key=query.find):
        group = _for_subject(rows, facts, name, properties)
        if not group:
            return ()
        result.extend(group)
    return tuple(result)


def _for_subject(rows, facts, name, properties):
    from .claim_binding import _subject
    from .source_veto import _CANCELLED
    owned = [f for f in facts if f.subject == name]
    selected = [f for f in owned if f.property in properties]
    # Repeated declarations of the same field can be replacements.
    # A single explicit instruction already preserves its entire list.
    if (any(f.property == "status" for f in owned)
            or len(selected) != len(properties)
            or {f.property for f in selected} != properties
            or any(item.flags & (_RISK | {"cancelled"}) for item in selected)
            or len({item.period for item in selected}) > 1):
        return ()
    # Unparsed alternatives still count as potential refutations.
    target = re.compile(r"(?<!\w)" + _subject(name) + r"(?!\w)", re.I)
    for row in rows:
        if any(row == item.row for item in selected):
            continue
        text = row.text
        if target.search(text) and (_CANCELLED.search(text) or _REVISION.search(text)
                or v._flags(text) & _RISK or ("date" in properties and v._DATE.search(text))
                or ("requirement" in properties and _REQUIREMENT.search(text))):
            return ()
    return tuple(selected)


def projection(source, question):
    """None leaves admission unchanged. Empty tuple means unsafe or absent.

    Only the two bounded tasks are projected. No return value authorizes
    egress. The caller separately checks ownership, scope and local safety.
    """
    from .auto_compose import compose_intent
    from .task_evidence import task
    # The established outline route proves multiple properties as one
    # scoped packet. A field label in that request is not an assignment.
    if compose_intent(question) is not None:
        return None
    request = task(question)
    if request.weeks or source.coverage != "manifest_verified":
        return None
    properties, unknown = _obligations(question, request)
    if "project" in request.subjects and request.subjects & {"exam", "final"}:
        if not v._ALIASES["exam"].search(question) or "date" in properties:
            return None
        if unknown or "requirement" in properties or properties == {"points"}:
            return ()
        if not ("percent" in properties or request.comparison):
            return None
        selected = tuple(f for f in grading(source) if f.subject in {"project", "final exam"})
        if len(selected) != 2:
            return ()
        if not properties or request.subjects - {"project", "exam", "final"}:
            return None
        return selected
    if properties and properties <= {"date", "requirement"} and not v._ALIASES["exam"].search(question):
        named = _named(source, question, properties)
        return () if named and unknown else named
    return None


def local_identity(source, title, facts):
    """Check an explicitly titled table without reading a cell and the
    year in the next column as a course code. This is local-only. Keep
    the original text for every cell, citation, veto and remote check.
    """
    from .local_natural_answer import text_identity_clear
    from .local_explicit_paragraph_grade import native_explicit_grade_prefix_conflict
    from .local_legacy_grade_shape import recognizable_legacy_grade_layout
    if (not title or source.full_text.splitlines()[0].strip() != title.strip()
            or native_explicit_grade_prefix_conflict(source) or recognizable_legacy_grade_layout(source)):
        return False
    for item in facts:
        if item.property != "date" or not item.header or "|" not in item.header.text:
            continue
        cells = item.row.text.split("|")
        columns = item.header.text.split("|")
        if len(cells) != len(columns):
            continue
        for i, column in enumerate(columns):
            if i and _DUE.fullmatch(column.strip()) and v._DATE.fullmatch(cells[i].strip()):
                boundary = item.row.span.start + item.row.start + len("|".join(cells[:i]))
                if source.full_text[boundary] != "|":
                    return False
                separated = source.full_text[:boundary] + "\n" + source.full_text[boundary+1:]
                return text_identity_clear(separated, title)
    return False


def _evidence_rows(item):
    if item.property != "percent" and item.header and item.subject not in v._key(item.row.text):
        yield item.header
    yield item.row


def supported(facts, text, quotes):
    """Recheck the displayed relations independently of the model's status."""
    from .task_evidence import _subjects
    from .claim_binding import visible_parts
    clean = re.sub(r"\[\d+\]", "", text)
    try:
        parts = [part for line in clean.splitlines() for part in visible_parts(line)]
        for item in facts:
            if not all(any(row.text in quote for quote in quotes) for row in _evidence_rows(item)):
                return False
            if item.property == "requirement":
                if item.value not in clean or item.subject not in v._key(clean):
                    return False
            elif item.property == "date":
                if not any(item.subject in v._key(part) and (item.value, "date") in v._values(part)
                           for part in parts):
                    return False
            else:
                role = "project" if item.subject == "project" else "final"
                if not any(role in _subjects(part) and (item.value, "percent") in v._values(part)
                           and not ({"project", "final"} - {role}) & _subjects(part)
                           for part in parts):
                    return False
    except v.ValidationError:
        return False
    return True


_LABELS = {
    "en": ("Project", "Final exam", "Submission deadline", "Requirements"),
    "ru": ("Проект", "Итоговый экзамен", "Срок сдачи", "Требования"),
    "kk": ("Жоба", "Қорытынды емтихан", "Тапсыру мерзімі", "Талаптар"),
}


def render(facts, rows, locale):
    from ..syllabus_evidence import Fact, Passage, References
    refs = References(rows)
    by_id = {row["chunk_id"]: row for row in rows}
    labels = _LABELS[locale]
    result = []
    for item in facts:
        passages = []
        for row in _evidence_rows(item):
            if row.span.excerpt.count(row.text) != 1:
                return None
            original = by_id[str(row.span.chunk_id)]
            passages.append(Passage(row.text, (dict(original, quote=row.text),)))
        if item.property == "percent":
            label = labels[0 if item.subject == "project" else 1]
            text = f"{label} — {item.value}%"
        else:
            label = labels[2 if item.property == "date" else 3]
            original = " ".join(row.text for row in _evidence_rows(item))
            match = re.search(re.escape(item.subject), original, re.I)
            name = match[0] if match else item.subject
            text = (f"{label} — {item.value}" if item.property == "requirement" and item.value == item.row.text
                    else f"{label} «{name}» — {item.value}")
        result.append(refs.mark(Fact(text, tuple(passages))))
    text = "\n".join(result)
    if not all(result) or not supported(facts, text, [ref["quote"] for ref in refs.items]):
        return None
    return dict(kind="grounded", locale=locale, text=text, citations=refs.items)
