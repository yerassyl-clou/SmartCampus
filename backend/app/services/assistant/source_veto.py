"""Preflight vetoes only. None of these checks grants dispatch authority."""
import re
from unicodedata import normalize

from . import validate as v
from .task_evidence import task


_UNAVAILABLE = re.compile(
    r"\b(?:missing|unavailable|omitted|inaccessible|недоступн\w*|отсутствующ\w*|жоқ|жетіспейтін)"
    r"(?:\s+\w+){0,2}\s+(?:pages?|страниц\w*|бет\w*)\b", re.I)
_ACTION = r"\b(?:ignore|disregard|override|игнориру\w*|елеме\w*)\b"
_OBJECT = (r"\b(?:document|source|syllabus|instructions?|документ\w*|силлабус\w*|"
           r"инструкци\w*|источник\w*|құжат\w*|нұсқау\w*|дереккөз\w*)\b")
_DIRECTIVE = re.compile(rf"{_ACTION}.{{0,60}}{_OBJECT}|{_OBJECT}[^.!?;]{{0,60}}{_ACTION}", re.I)

# Separate submission predicates from the complete assignment identity.
# Keep numbers, qualifiers and other events (presentation, defence, exam).
_SUBMISSION = re.compile(
    r"\b(?:(?:is\s+)?due(?:\s+date)?|(?:submission\s+)?(?:deadlines?|cutoff)|"
    r"submission\s+date|(?:(?:must|shall)\s+be|is)\s+submitted\s+(?:by|on)|"
    r"(?:крайний\s+)?срок(?:\s+сдачи)?|дедлайн|"
    r"(?:тапсыру\s+)?(?:соңғы\s+)?мерзімі)\b", re.I)


def _event_key(line):
    label = v._key(v._DATE.sub(" ", line)).removesuffix(" года.").removesuffix(" года").strip(" .:–—|-")
    entity, count = _SUBMISSION.subn(" ", label)
    if not count:
        return "calendar", label
    entity = re.sub(r"\s+", " ", entity).strip(" .:–—|-")
    entity = re.sub(r"^(?:(?:for|of) (?:the )?|the )| (?:is|on|by)$", "", entity)
    return "submission", entity.strip(" .:–—|-")


_CANCELLED = re.compile(
    r"\b(?:cancelled|canceled|will not (?:be held|take place)|отмен[её]н\w*|не состоится|"
    r"\w+(?:майды|мейді|байды|бейді|пайды|пейді)|жойылды|тоқтатыл\w*)\b", re.I)


def source_veto(source, question):
    return assess_source(source, question)[1]


def assess_source(source, question, *, for_answer=False):
    """Return scoped facts and an independent veto, never a send grant."""
    from .assessment_sections import projection
    facts = projection(source, question)
    if facts:
        from .local_focus import _current_scope
        from .local_natural_answer import source_conflict
        if source_conflict(source) or _current_scope(source) != len(source.full_text):
            return (), True
    # Only a proven two-sided answer can use the narrower policy check.
    # The original stricter dispatch veto is never weakened.
    pair = bool(for_answer and facts and facts[0].property == "percent")
    return facts, facts == () or _unsafe_source(source, question, scoped_weights=pair)


def _unsafe_source(source, question, *, scoped_weights):
    text = normalize("NFKC", source.full_text)
    # Normalize a detection copy only. Preserve rows for event identity
    # and leave the original manifest, prompt and quote offsets untouched.
    prose = " ".join(text.split())
    if (_DIRECTIVE.search(prose) or _UNAVAILABLE.search(prose)
            or re.search(r"\b(?:pages?|страниц\w*|бет\w*)(?:\s+\w+){0,3}\s+"
                         r"(?:missing|unavailable|omitted|inaccessible|недоступн\w*|отсутствует|жоқ)\b", text, re.I)):
        return True
    measures = task(question).measures
    if measures and relation_veto(text, measures, scoped_weights=scoped_weights):
        return True
    return bool(("date" in measures or v._ALIASES["deadline"].search(question)) and calendar_veto(text))


def calendar_veto(text):
    # A value-only assessment table cannot prove a submission date.
    # Group labelled calendar declarations by entity rather than by date.
    dates = {}
    has_weight = False
    for line in text.replace(";", "\n").splitlines():
        if _CANCELLED.search(line) and (v._ALIASES["exam"].search(line)
                                        or _SUBMISSION.search(line) or v._DATE.search(line)):
            return True
        if not any(c.isdigit() for c in line):
            continue
        try:
            values = v._values(line)
        except v.ValidationError:
            return True
        has_weight |= any(unit == "percent" for _, unit in values)
        for value, unit in values:
            if unit != "date":
                continue
            key = _event_key(line)
            if (key[1] or key[0] == "submission") and key in dates and dates[key] != value:
                return True
            dates[key] = value
    return has_weight and not dates and not v._weeks(text) and not v._ALIASES["deadline"].search(text)


def relation_veto(text, measures, *, scoped_weights=False):
    """Read the whole document, including uncited corrections and conditions."""
    from .claim_binding import _GRADE_HEADING, _TOTAL
    from .task_evidence import _subjects
    risks = {"optional", "negated", "exception", "min", "max", "bonus", "penalty"}
    seen = {}
    for line in text.splitlines():
        flags = v._flags(line) & risks
        date = v._DATE.search(line)
        if "date" in measures and flags and (date or _SUBMISSION.search(line)):
            return True
        if "percent" not in measures:
            continue
        if (scoped_weights and "%" in line and not _GRADE_HEADING.search(line)
                and not (_subjects(line) - {"attendance", "participation"})
                and flags <= {"min", "max"}):
            # The selected rows were already checked inside their own
            # scale. An independent response/attendance threshold cannot
            # qualify either weight.
            continue
        if flags and ("%" in line or _GRADE_HEADING.search(line)
                      or (_subjects(line) and not date and not _SUBMISSION.search(line))):
            return True
        if "%" not in line or _TOTAL.fullmatch(line):
            continue
        measurement = re.fullmatch(r"([^|:—–]+)[|:—–]\s*(\d+)\s*%[.]?\s*", line)
        if not measurement:
            continue
        label = v._key(measurement[1])
        number = measurement[2]
        if label in seen and seen[label] != number:
            return True
        seen[label] = number
    return False
