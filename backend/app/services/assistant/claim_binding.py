"""Bind a natural assertion to complete source rows before combining facts.

This is a positive proof for a small class of statements, not fuzzy similarity.
Unrecognized syntax stays on the ordinary validation path. No model, glossary
or client can supply the set of rows.
"""
from dataclasses import dataclass
import re

from . import validate as v


@dataclass(frozen=True)
class Fact:
    row: str
    subject: str
    kind: str


_GRADE_HEADING = re.compile(
    r"\b(?:grad(?:ing|es?)|assessment|weights?|оценк\w*|оцениван\w*|балл\w*|вес|бағалау|үлес\w*)\b", re.I)
_TOTAL = re.compile(r"(?:total|итого|всего|барлығы|жалпы)\s*[|:—–]\s*100%", re.I)
_CALENDAR = re.compile(r"\b(?:calendar|deadlines?|due date|календарь|срок\w*|кестесі|мерзім\w*)\b", re.I)
_CONTENT = re.compile(
    r"(?:(?P<objective>(?:learning|course) objectives?|цель курса|(?:курстың|пәннің) мақсаты)|"
    r"(?P<overview>course (?:overview|description)|темы (?:курса|занятий)|описание курса|"
    r"курс мазмұны|(?:пәннің|курстың) сипаттамасы|(?:негізгі )?тақырыптар))\s*[|:—–]\s*"
    r"|(?P<learn>students (?:will )?learn to )|(?P<cover>(?:the |this )?course covers )", re.I)


def _weight_rows(lines):
    """Index standalone measurements, independent of table order or title.

    Require a complete 100% partition with distinct subjects and a grading
    context. Do not infer grade weights from an arbitrary percentage list.
    """
    from .task_evidence import _subjects
    entries = {}
    total = 0
    closed = False
    for row in lines:
        if "%" not in row:
            continue
        if _TOTAL.fullmatch(row):
            if closed:
                return {}
            closed = True
            continue
        measured = re.fullmatch(r"([^|:—–%]{2,60}?)\s*[|:—–]\s*([1-9]\d?)\s*%[.]?", row)
        if not measured or v._flags(row) or not v.local_course_overview_scope_quote_safe(row):
            return {}
        label = _norm(measured[1])
        if (label in entries or "total" in v._labels(label) or len(entries) >= 32
                or not re.fullmatch(r"[\w -]+", label) or v._weeks(label)):
            return {}
        entries[label] = Fact(row, label, "percent")
        total += int(measured[2])
    if total != 100 or len(entries) < 2:
        return {}
    if not (any(_GRADE_HEADING.search(row) for row in lines if "%" not in row)
            or (closed and any(_subjects(label) for label in entries))):
        return {}
    return {fact.row: fact for fact in entries.values()}


def _sections(lines):
    """Additional prose is never evidence for a measured predicate."""
    from .local_compact_syllabus import _EXAM
    from .source_veto import calendar_veto, _event_key
    rows = _weight_rows(lines)
    calendar = False
    unsafe_dates = calendar_veto("\n".join(lines))
    for row in lines:
        if len(row) > 512 or not v.local_course_overview_scope_quote_safe(row):
            calendar = False
            continue
        match = _CONTENT.match(row)
        if match and not v._flags(row) and not any(c.isdigit() for c in row):
            kind = "objective" if match.lastgroup in {"objective", "learn"} else "overview"
            rows[row] = Fact(row, "", kind)
        dates = list(v._DATE.finditer(row))
        if len(dates) != 1 or unsafe_dates:
            calendar = bool(_CALENDAR.search(row) and not v._flags(row) and not dates)
            continue
        date, = dates
        if date.start() == 0 or not re.fullmatch(r"(?: года)?[.]?", row[date.end():]):
            calendar = False
            continue
        prefix = _norm(row[:date.start()]).strip(" :|—–")
        exam = re.fullmatch(r"(?:the )?"+_EXAM+r"(?: date| is (?:scheduled for|on)| күні)?", prefix)
        if exam:
            rows[row] = Fact(row, "final exam", "date")
            continue
        event, label = _event_key(row)
        label = re.sub(r"^the ", "", label)
        if (event != "submission" and not calendar) or not re.fullmatch(r"[\w -]{2,60}", label):
            continue
        if v._flags(row) and not _SUBMITTED.fullmatch(v._DATE.sub("#", row)):
            continue
        if not v._ALIASES["exam"].search(label):
            rows[row] = Fact(row, label, "due")
    return rows


_SUBMITTED = re.compile(r"(?:the )?[\w -]+ must be submitted by #[.]?", re.I)


def inventory(source):
    from .local_compact_syllabus import _classify, ConflictingExamDates
    from .local_natural_answer import source_conflict
    from .local_focus import _current_scope
    if source.coverage != "manifest_verified" or source.utf8_bytes > 131072:
        return {}
    lines = [s.strip() for s in source.full_text.splitlines() if s.strip()]
    if (not lines or source_conflict(source) or _current_scope(source) != len(source.full_text)
            or v._flags(lines[0]) or not v.local_course_overview_scope_quote_safe(lines[0])):
        return {}
    try:
        parsed = _classify(lines[1:]) if len(lines) <= 32 and source.utf8_bytes <= 8192 else None
    except ConflictingExamDates:
        return {}
    facts, names = parsed or ({}, {})
    result = _sections(lines)
    for kind in ("objective", "overview", "date"):
        for row in facts.get(kind, ()):
            result[row] = Fact(row, "final exam" if kind == "date" else "", kind)
    for name, row in names.items():
        result[row] = Fact(row, name, "due")
    for row in facts.get("grading", ()):
        label = re.split(r"[|:—–]", row, maxsplit=1)[0].strip()
        result[row] = Fact(row, label, "percent")
    from .source_veto import relation_veto
    if relation_veto(source.full_text, {"percent"}):
        result = {row: fact for row, fact in result.items() if fact.kind != "percent"}
    return {row: fact for row, fact in result.items()
            if source.full_text.count(row) == 1 and not v._weeks(row)
            and (not v._flags(row) or (fact.kind == 'due' and _SUBMITTED.fullmatch(v._DATE.sub('#', row))))}


# Sentence segmentation must not split a decimal, calendar date or topic list.
_JOIN = re.compile(r"\s+(?:and|и|және)\s+|(?<!\d)[.;]|\.(?=\s|$)|,(?!\d)", re.I)


def parts(text):
    if len(v._values(text)) < 2:
        return [text]
    out, start = [], 0
    for match in _JOIN.finditer(text):
        part = text[start:match.start()].strip()
        if v._values(part) and v._values(text[match.end():]):
            out.append(part)
            start = match.end()
    return [*out, text[start:].strip()]


def _norm(text):
    return " ".join(text.casefold().replace("ё", "е").split()).strip(" .")


def _subject(label):
    # Translate only a complete role, retaining modifiers and proper names.
    if re.fullmatch(r"final exam(?:ination)?|(?:итоговый|финальный) экзамен|қорытынды емтихан", label):
        return r"(?:final exam(?:ination)?|(?:итогов|финальн)(?:ый экзамен|ого экзамена)|қорытынды емтихан(?:ның|ға)?)"
    if label in {"project", "проект", "жоба", "жобаны"}:
        return r"(?:project|проект(?:а)?|жоба(?:ны|ның|ға)?)"
    # Genitive/dative case modifies the label, never a separate entity.
    return re.escape(label) + (r"(?:ның|нің|дың|дің|тың|тің|ға|ге|қа|ке)?" if re.search("[а-яәғқңөұүһі]", label) else "")


# Functional grammar around a measured fact. Content words must be
# consumed by the actual row label. No catch-all adjective/verb slot.
_GRADE = re.compile(
    r"(?:(?:the |your |my |на |за )?@(?: work)?|@) ?(?:is worth|counts for|accounts for|contributes|for|"
    r"да[её]т|дают|составляет|приходится|үлесі|—|–|:|\|)? ?(?:жалпы )?(?:қорытынды )?(?:бағаның )?#"
    r"(?: of (?:the |your |my )?(?:overall |final )?grade| оценки|(?:-ын|-ін)? құрайды| беріледі)?")
_EVENT = re.compile(r"(?:the )?@ (?:is (?:scheduled )?(?:for |on )?|takes place (?:on )?|"
                    r"состоится |пройдет |проходит |назначен на |will take place on |— |: )?#(?: года| өтеді)?")
_DUE = re.compile(r"(?:the )?@ (?:is due (?:on |by )?|(?:нужно сдать |сдается |сдайте )(?:до )?|"
                  r"(?:тапсырмасын |— )?)#(?: года| тапсырасыз| тапсырылады| дейін (?:тапсыру|өткізу) керек)?")


def _qualitative(text, fact):
    # Retain the entire ordered content, including objects and modifiers.
    heading = _CONTENT.match(fact.row)
    if not heading:
        return False
    content = _norm(fact.row[heading.end():])
    if len(v._words(content)) < 2:
        return False
    if fact.kind == "overview":
        return bool(re.fullmatch(r"(?:(?:the |this )?course covers |(?:you|students) will study |"
                                 r"на курсе изучают |курста )" + re.escape(content) + r"(?: қарастырылады)?", text)
                    or text == content + " тақырыптарын өтеміз")
    if fact.kind == "objective":
        if content.startswith("научиться ") and text == "вы научитесь " + content[len("научиться "):]:
            return True
        if content.endswith(" үйрету") and text == content.removesuffix(" үйрету") + " үйренесіз":
            return True
        if re.fullmatch(r"(?:you|students) (?:will |can )?learn to " + re.escape(content), text):
            return True
        # Kazakh verbal noun with a case suffix under a teaching predicate.
        if content.endswith(" үйрену"):
            verb = content.removesuffix(" үйрену")
            return (verb.endswith(("уды", "уді")) and
                    text == "курс " + verb[:-2] + ("ге" if verb.endswith("уді") else "ға") + " үйретеді")
    return False


def _matches(part, fact, previous, *, sole_exam=False):
    text = _norm(part)
    if text == _norm(fact.row):
        return True
    if v._flags(text) - ({"before"} if fact.kind == "due" else set()):
        return False
    if fact.kind in {"objective", "overview"}:
        return _qualitative(text, fact)
    values = v._values(fact.row)
    if len(values) != 1 or v._values(part) != values or re.search(r"[@#]", text):
        return False
    text = re.sub(r"^(?:and|while|а|и|ал|және) ", "", text)
    text = (v._NUMBER if fact.kind == "percent" else v._DATE).sub("#", text)
    label = _norm(fact.subject)
    if fact.kind == "due" and "«" in text and "«" not in label:
        label = "«" + label + "»"
    if fact.kind == "date":
        text = re.sub(r"^(?:date of |дата )", "", text)
    if fact.kind == "due":
        text = re.sub(r"^срок сдачи (проекта|отчета) ", lambda m: m[1][:-1] + " ", text)
    pattern = _subject(label)
    if sole_exam and fact.kind == "date":
        pattern = "(?:" + pattern + r"|exam|экзамен|емтихан" + ")"
    text, count = re.subn(r"(?<!\w)" + pattern + r"(?!\w)", "@", text)
    if (not count and previous and previous.kind in ("date", "due") and fact.kind == "percent"
            and _subject(label) == _subject(_norm(previous.subject))):
        text = "@ " + text.removeprefix("оның ")
    grammar = {"date": _EVENT, "due": _DUE, "percent": _GRADE}[fact.kind]
    return bool(grammar.fullmatch(text))


def bind(claims, source):
    """Require every visible assertion and every supplied row exactly once."""
    if not claims or len(claims) > 12:
        return ()
    index = inventory(source)
    # A shortened event name is valid only if the entire selected source
    # uses that role exclusively for the same final examination.
    sole_exam = (any(f.kind == "date" for f in index.values()) and
                 not v._ALIASES["exam"].search(re.sub(_subject("final exam"), "", source.full_text, flags=re.I)))
    bound = []
    for claim in claims:
        if not all(row in index for row in claim.quotes):
            return ()
        remaining = [index[row] for row in claim.quotes]
        previous = None
        clauses = parts(claim.text)
        # Ordering words are assertions too. Require strictly increasing
        # full calendar dates before recognizing a chronological list.
        if len(clauses) == 2 and all(f.kind in ("date", "due") for f in remaining):
            first = re.match(r"^(?:first|сначала|алдымен) ", clauses[0], re.I)
            second = re.match(r"^(?:then|затем|содан кейін) ", clauses[1], re.I)
            if first and second:
                dates = v._values(claim.text)
                if len(dates) != 2 or dates[0] >= dates[1]:
                    return ()
                clauses = [clauses[0][first.end():], clauses[1][second.end():]]
                clauses[0] = re.sub(r"^сда[её]тся (.+) до ", r"\1 сдается до ", clauses[0], flags=re.I)
        for part in clauses:
            matches = [fact for fact in remaining if _matches(part, fact, previous, sole_exam=sole_exam)]
            if len(matches) != 1:
                return ()
            previous, = matches
            bound.append(previous)
            remaining.remove(previous)
        if remaining:
            return ()
    return tuple(bound) if len(set(bound)) == len(bound) else ()


def visible_parts(text):
    """Resolve only a shared subject in two predicates of one sentence."""
    split = parts(text)
    if len(split) == 2:
        for role, predicate in (("final exam", _EVENT), ("project", _DUE)):
            lead = re.search(_subject(role), split[0], re.I)
            tail = _norm(split[1]).removeprefix("оның ")
            if (lead and predicate.fullmatch(re.sub(_subject(role), "@", v._DATE.sub("#", _norm(split[0]))))
                    and _GRADE.fullmatch("@ " + v._NUMBER.sub("#", tail))):
                split[1] = lead.group() + " " + split[1]
                break
    return split


def requested(binding, question, source):
    """A measured fact cannot substitute for a different requested unit."""
    from .task_evidence import task, _named_rows, _subjects, _OBJECTIVE, _TOPICS
    intent = task(question)
    names = _named_rows(question, source)
    targets = intent.subjects | names
    all_grades = (v._BREAKDOWN.search(question) or
                  re.search(r"\b(?:all|всем\w*|әр)\b", question, re.I))
    if (all_grades and "percent" in intent.measures and
            {f for f in binding if f.kind == "percent"} ==
            {f for f in inventory(source).values() if f.kind == "percent"}):
        targets = frozenset()
    kinds = {"date" if f.kind == "due" else f.kind for f in binding}
    if (not intent.measures and kinds & {"percent", "date"} and not
            (intent.comparison or v._BREAKDOWN.search(question) or v._ASSESS_PROBE.search(question)
             or v._ALIASES["deadline"].search(question) or len(targets) > 1
             or ("date" in kinds and any(f.kind == "due" for f in binding) and names))):
        return False
    if intent.measures and (not kinds <= intent.measures or
                            ("date" in intent.measures and "date" not in kinds)):
        return False
    if v._flags(question) & {"pass", "penalty", "bonus", "min", "max", "optional", "exception"}:
        return False
    for fact in binding:
        if fact.kind in ("objective", "overview"):
            if not (_OBJECTIVE.search(question) if fact.kind == "objective" else
                    _TOPICS.search(question) or v._OVERVIEW_QUERY.search(question)):
                return False
        elif targets:
            if not (_subjects(fact.row) & targets or _norm(fact.subject) in names):
                return False
        elif fact.kind == "percent" and not ("percent" in intent.measures or v._BREAKDOWN.search(question)):
            return False
        elif fact.kind in ("due", "date") and "date" not in intent.measures:
            return False
    return True
