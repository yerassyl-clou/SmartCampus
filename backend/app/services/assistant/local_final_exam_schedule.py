"""Exact current-syllabus final-exam date/week, never a weight or provider intent."""
from hashlib import sha256
import re
import time

from ..deadline_candidates import extract_candidates, _calendar_matches, _MONTHS, _VETO
from . import validate as v
from .context import FullSyllabusContext
from .local_focus import _current_scope
from .local_natural_intents import _normalize
from .prompt import response_language
from .local_named_deadline import _SUFFIX, _ADJACENT_UNRESOLVED
from .local_natural_answer import broad_identity_clear, source_conflict
from .local_noncurrent_section import noncurrent_section_end


# Whole single-question frames only. A date and a relative week are
# distinct facts; a calendar date cannot establish the academic week.
_EXAM = r"(?:final exam(?:ination)?|(?:итоговый|финальный) экзамен|қорытынды емтихан)"
_EN_EVENT = r"(?:the |our )?final exam(?:ination)?"
_RU_EVENT = r"(?:итоговый|финальный) экзамен"
_WHEN = re.compile(rf"(?:when(?: is|['’]s) {_EN_EVENT}(?: held| scheduled(?: for)?)?"
                   rf"|when will {_EN_EVENT} (?:be(?: held)?|take place)"
                   rf"|when {_EN_EVENT} (?:is(?: held| scheduled)?|will (?:be(?: held)?|take place))"
                   rf"|when (?:do|will) we have {_EN_EVENT}"
                   rf"|когда (?:у нас )?(?:(?:будет|состоится|пройдет) )?(?:у нас )?{_RU_EVENT}"
                   rf"|когда {_RU_EVENT} (?:будет|состоится|пройдет)"
                   r"|қорытынды емтихан қашан(?: (?:болады|өтеді))?)", re.I)
_SHORT = re.compile(r"(?:(?:когда|какого числа) (?:у нас )?(?:будет )?(?:финал|экзамен)"
                    r"|when (?:is (?:the |our )?(?:final|exam)|(?:the |our )?exam is)"
                    r"|емтихан қашан(?: болады| өтеді)?)")
_DATE = re.compile(r"(?:(?:on )?(?:what|which) (?:is the )?date (?:is |of )?(?:the )?final exam(?:ination)?"
                   rf"|(?:on )?(?:what|which) (?:day|date) (?:is {_EN_EVENT}|{_EN_EVENT} (?:is|will be)(?: held)?)"
                   r"|what(?:['’]s| is) the final exam(?:ination)? date"
                   rf"|(?:on )?(?:what|which) date is {_EN_EVENT} scheduled(?: for)?"
                   rf"|на какое число назначен {_RU_EVENT}"
                   r"|какого числа (?:итоговый|финальный) экзамен"
                   r"|какая дата (?:итогового|финального) экзамена"
                   r"|(?:на )?какую дату назначен (?:итоговый|финальный) экзамен"
                   r"|қорытынды емтиханның күні (?:қандай|қашан))", re.I)
_WEEK = re.compile(r"(?:(?:in )?(?:which|what) week (?:is|will) (?:the )?final exam(?:ination)?(?: be)?"
                   r"|на какой неделе (?:будет |состоится |пройдет )?(?:итоговый|финальный) экзамен"
                   r"|қорытынды емтихан қай аптада(?: (?:болады|өтеді))?)", re.I)
# Detection is deliberately broader than positive proof. Even an
# unresolved, negated or compound timing request must bypass lexical hits.
_TIMING = re.compile(r"\b(?:when|dates?|day|week|time|scheduled?|deadline|когда|числа|число|дат[аыуе]|"
                     r"недел\w*|время|времени|во сколько|қашан|күні|қай күні|апта\w*|уақыты)\b")
_SHORT_TARGET = re.compile(r"\b(?:финал|final)\b(?! (?:project|assignment|report|presentation)\b)")
_TARGET = re.compile(r"\b(?:final exam(?:ination)?|(?:итогов\w*|финальн\w*) экзамен\w*|қорытынды емтихан\w*)\b", re.I)
# Grade rows cannot establish a date, but the actual observed exact
# percentage row is not a competing calendar declaration.
_WEIGHT = re.compile(rf"{_EXAM}\s*\|\s*(?:[0-9]{{1,2}}(?:[.,][0-9]{{1,2}})?|100)\s*%", re.I)
_DATE_PREFIX = re.compile(
    r"(?:final exam(?:ination)?(?: date)?\s*[:|–—-]\s*(?:scheduled(?: on)?\s+)?"
    r"|final exam(?:ination)? (?:is scheduled on|will be held on)\s+"
    r"|(?:итоговый|финальный) экзамен\s*(?:[:|–—-]\s*|(?:состоится|назначен на)\s+)"
    r"|дата (?:итогового|финального) экзамена\s*[:|–—-]\s*"
    r"|қорытынды емтихан(?:ның күні)?\s*[:|–—-]\s*)", re.I)
_WEEK_VALUE = r"(?:week\s+(?:[1-9]|[1-4][0-9]|5[0-2])|неделя\s+(?:[1-9]|[1-4][0-9]|5[0-2])|(?:[1-9]|[1-4][0-9]|5[0-2])[- ]апта)"
_WEEK_LINE = re.compile(rf"(?:{_WEEK_VALUE}\s*[:–—-]\s*{_EXAM}|{_EXAM}\s*[:–—-]\s*{_WEEK_VALUE})\.?", re.I)
_EXAM_WORD = re.compile(r"\b(?:exam\w*|экзамен\w*|емтихан\w*)\b", re.I)
_CANCEL = re.compile(r"\b(?:cancel\w*|postpon\w*|reschedul\w*|withdrawn|no longer|new (?:exam )?date|"
                     r"updated (?:exam )?date|date changed|отмен\w*|перен[её]с\w*|новая дата|дата изменен\w*|"
                     r"кейінге қалдыр\w*|күші жойыл\w*|жаңа күн)\b", re.I)

_COPY = {
    "en": ("Final exam date in the selected syllabus (original wording):", "Final exam week in the selected syllabus (original wording):",
           "This excerpt does not specify the time.", "This excerpt does not specify the time zone.", "No calendar date is stated in this excerpt."),
    "ru": ("Дата итогового экзамена в выбранном силлабусе (язык оригинала):", "Неделя итогового экзамена в выбранном силлабусе (язык оригинала):",
           "Время в этой выдержке не указано.", "Часовой пояс в этой выдержке не указан.", "Календарная дата в этой выдержке не указана."),
    "kk": ("Таңдалған силлабустағы қорытынды емтихан күні (түпнұсқа мәтіні):", "Таңдалған силлабустағы қорытынды емтихан аптасы (түпнұсқа мәтіні):",
           "Бұл үзіндіде уақыт көрсетілмеген.", "Бұл үзіндіде уақыт белдеуі көрсетілмеген.", "Бұл үзіндіде күнтізбелік күн көрсетілмеген."),
}


def final_exam_schedule_intent(question):
    """Return when/date/week, or blocked for an unresolved timing frame."""
    if type(question) is not str or not 0 < len(question) <= 600:
        return None
    clean = _normalize(response_language(question)[1])
    clean = re.sub(r"\bfinal[-‑–]exam", "final exam", clean)
    generic_exam = (re.search(r"\b(?:exam(?:ination)?|экзамен\w*|емтихан\w*)\b", clean)
                    and not re.search(r"\b(?:mid[ -]?term|промежуточн\w*|аралық)\b", clean))
    timing = (_TIMING.search(clean) or any(word in _MONTHS for word in clean.split())
              or re.search(r"\b\d{1,4}[./-]\d{1,2}\b", clean))
    if not (timing and (_TARGET.search(clean) or _SHORT_TARGET.search(clean) or generic_exam)):
        return None
    if not v._safe_quote_for_text(question) or v.known_prompt_directive(question) or any(ord(c) < 32 for c in question):
        return "blocked"
    for name, grammar in (("short", _SHORT), ("week", _WEEK), ("date", _DATE), ("when", _WHEN)):
        if grammar.fullmatch(clean):
            return name
    return "blocked"  # never resolve a weight or another course on timing-only lexical overlap


def ambiguous_short_final(source):
    # The abbreviated question cannot disambiguate multiple exams or
    # a separate final project. Only the explicit final exam is eligible.
    for line in source.full_text.splitlines():
        remaining = _TARGET.sub("", line)
        if (_EXAM_WORD.search(remaining)
                or re.search(r"\b(?:midterm|final|финал\w*|мидтерм|аралық бақылау)\b", remaining, re.I)):
            return True
    return False


def selected_final_exam_schedule(source, *, question, locale, document_id, course_title):
    """One exact current-source fact, or None. No history/date inference."""
    intent = final_exam_schedule_intent(question)
    stop = time.monotonic() + .3
    def alive():
        return time.monotonic() < stop

    if intent == "short":
        if type(source) is not FullSyllabusContext or ambiguous_short_final(source):
            return None
        intent = "date"
    if (intent not in ("when", "date", "week") or locale not in _COPY
            or type(source) is not FullSyllabusContext or source.document_id != document_id
            or source.coverage != "manifest_verified" or not source.spans or len(source.spans) > 200
            or source.utf8_bytes > 128 * 1024 or source_conflict(source) or not alive()
            or not broad_identity_clear(source, course_title) or not alive()
            or _current_scope(source) != len(source.full_text)
            or noncurrent_section_end(source, len(source.full_text), alive) != len(source.full_text)):
        return None

    # Explicit current title before the event, not just a matching folder
    # name or an unlabelled date. Use the same whole-title proof as the
    # broad-deadline rescue; no reopening a later/unknown root.
    active = v._key(course_title)
    lines = tuple(m for m in re.finditer(r"[^\r\n]+", source.full_text) if m[0].strip())
    title_end = None
    for m in lines[:40]:
        line = m[0].strip()
        title = v._LOCAL_OVERVIEW_TITLE.fullmatch(v._key(line))
        if active and title and title["title"] == active and v.local_course_overview_scope_quote_safe(line):
            title_end = m.end()
            break
    if title_end is None:
        return None

    starts = [span.start for span in source.spans]
    picked = None
    for i, span in enumerate(source.spans):
        if not alive():
            return None
        if span.end <= title_end or not _TARGET.search(span.excerpt):
            continue
        for raw in span.excerpt.splitlines():
            quote = raw.strip()
            if (not _TARGET.search(quote) or len(quote) > 180 or span.excerpt.count(quote) != 1
                    or source.full_text.count(quote) != 1 or v._FOCUSED_HEADING_FORMAT.search(quote)
                    or not v.local_course_overview_scope_quote_safe(quote) or v._flags(quote) or _VETO.search(quote)):
                continue
            clock = zone = False
            if _WEEK_LINE.fullmatch(quote):
                kind = "week"
            else:
                dates = _calendar_matches(quote)
                candidates = extract_candidates(quote)
                if len(dates) != 1 or len(candidates) != 1 or dates[0][2] is None or candidates[0]["quote"] != quote:
                    continue
                a, b, _ = dates[0]
                suffix = _SUFFIX.fullmatch(quote[b:])
                if not _DATE_PREFIX.fullmatch(quote[:a]) or suffix is None:
                    continue
                kind, clock, zone = "date", bool(suffix["clock"]), bool(suffix["zone"])
            a = span.excerpt.index(quote); b = a + len(quote)
            if (not title_end <= span.start + a < span.start + b
                    or not v._focused_neighbors_clear(source, i, a, b)):
                continue
            if picked is not None:
                return None  # even a second seemingly identical event is ambiguous
            picked = i, a, b, quote, kind, clock, zone
    if picked is None or not alive():
        return None
    i, a, b, quote, kind, clock, zone = picked
    if intent != "when" and intent != kind:
        return None
    # Inspect the complete original manifest for alternative/group/obsolete
    # schedules, direct status changes, split declarations and same-target
    # temporal ambiguity. Ignore only a standalone explicitly typed weight.
    previous = ""
    for m in lines:
        if not alive():
            return None
        raw = m[0].strip()
        line = v._key(raw)
        adjacent = previous + " " + line
        if (v._DEADLINE_UNCERTAIN_HEADER.match(line) or v._DEADLINE_GROUP_HEADER.match(line)
                or previous and v._DEADLINE_GROUP_HEADER.match(adjacent)
                or v._DEADLINE_SCHEDULE.search(adjacent) and v._DEADLINE_SCHEDULE_UNCERTAIN.search(adjacent)
                or _CANCEL.search(raw) or _ADJACENT_UNRESOLVED.search(raw)):
            return None
        if raw != quote and not _WEIGHT.fullmatch(raw):
            if (_TARGET.search(raw) or (_EXAM_WORD.search(raw) and (_VETO.search(raw)
                    or v._DEADLINE_SCHEDULE_UNCERTAIN.search(raw)
                    or v._flags(raw) & {"exception", "negated", "optional"}))
                    or _TARGET.search(adjacent) and not _TARGET.search(previous) and not _TARGET.search(line)):
                return None
        previous = line

    try:
        located = v._locate(quote, source, starts)
        v._require_conflicts("partial", [quote], source)
    except v.ValidationError:
        return None
    if tuple(located.ranges) != ((i, a, b),) or located.text != quote or not alive():
        return None
    intro_date, intro_week, no_time, no_zone, no_date = _COPY[locale]
    text = (intro_date if kind == "date" else intro_week) + "\n«" + quote + "» [1]"
    if kind == "week":
        text += "\n" + no_date
    else:
        if not clock:
            text += "\n" + no_time
        if not zone:
            text += "\n" + no_zone
    span = source.spans[i]
    cite = v.Citation(span.chunk_id, span.locator, a, b, sha256((span.locator + "\0" + quote).encode()).hexdigest())
    return v.ValidatedAnswer("partial", "grounded", text, (cite,))
