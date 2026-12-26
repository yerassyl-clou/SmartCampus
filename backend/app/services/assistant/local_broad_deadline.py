"""First-party literal submission date for a broad submission question.

A date recognizer accepts exams, admin and other calendar events; those are
not submission evidence. This bounded rescue proves ONE exact example, not
a comprehensive deadline list, a time, a calendar event or provider access.
"""
from hashlib import sha256
import time
import re

from .local_natural_intents import _normalize

from ..deadline_candidates import extract_candidates
from .context import FullSyllabusContext
from .local_focus import _current_scope
from .local_natural_answer import broad_identity_clear, source_conflict
from .local_noncurrent_section import noncurrent_section_end, standalone_noncurrent_boundary
from . import validate as v

_QUESTIONS = frozenset((
    "what are the main deadlines",
    "какие основные дедлайны",
    "тапсыру мерзімдері қандай",
))
_PROJECT = v._MISSING_DEADLINE_FRAMES["project"]
_COPY = {
    "en": "One submission deadline found in the selected syllabus (original wording). This is not a full list; this excerpt does not specify a time or time zone.",
    "ru": "В выбранном силлабусе найден один срок сдачи (формулировка оригинала). Это не полный список; время и часовой пояс в выдержке не указаны.",
    "kk": "Таңдалған силлабустан бір тапсыру мерзімі табылды (түпнұсқа мәтіні). Бұл толық тізім емес; үзіндіде уақыт пен уақыт белдеуі көрсетілмеген.",
}


def broad_deadline_question(question):
    return (type(question) is str and 1 <= len(question) <= 96
            and not any(ord(c) < 32 for c in question)
            and v._safe_quote_for_text(question)
            and " ".join(question.casefold().strip().removesuffix("?").split()) in _QUESTIONS)


_PROJECT_REQUEST = re.compile(
    r"when (?:is the project due|the project is due|do we (?:submit|hand in) the project)"
    r"|what is the project deadline|когда (?:нужно )?(?:сдавать|сдать) проект"
    r"|до какого числа (?:нужно )?сдать проект|жобаны қашан (?:тапсырамыз|тапсыру керек)")


def project_deadline_question(question):
    return (type(question) is str and 1 <= len(question) <= 120
            and not any(ord(c) < 32 for c in question)
            and v._safe_quote_for_text(question) and not v.known_prompt_directive(question)
            and bool(_PROJECT_REQUEST.fullmatch(_normalize(question))))


def selected_broad_deadline(source, *, question, locale, document_id, course_title):
    """Give a verified literal, single-span partial or no evidence."""
    deadline = time.monotonic() + .3

    def alive():
        return time.monotonic() < deadline

    if (not (broad_deadline_question(question) or project_deadline_question(question)) or locale not in _COPY
            or type(source) is not FullSyllabusContext or source.document_id != document_id
            or source.coverage != "manifest_verified" or not source.spans or len(source.spans) > 200
            or source.utf8_bytes > 128 * 1024
            or source_conflict(source, local_prefix=True) or not alive()
            or not broad_identity_clear(source, course_title) or not alive()):
        return None
    scope = _current_scope(source)
    cutoff = noncurrent_section_end(source, len(source.full_text), alive)
    if (scope is None or cutoff is None
            or cutoff < len(source.full_text) and not standalone_noncurrent_boundary(source, cutoff)):
        return None
    scope = min(scope, cutoff)
    lines = source.full_text[:scope].splitlines(keepends=True)
    # An explicit current title (or an exact matching bare cover) is proof
    # distinct from owning the file. A foreign cover in this folder cannot
    # establish course-level authority merely by looking like a syllabus.
    offset = 0
    title_end = None
    nonempty = 0
    active = v._key(course_title)
    if not active:
        return None
    for raw in lines:
        offset += len(raw)
        line = raw.strip()
        if not line:
            continue
        nonempty += 1
        if nonempty > 40 or not alive():
            break
        if not v.local_course_overview_scope_quote_safe(line):
            continue
        key = v._key(line)
        title = v._LOCAL_OVERVIEW_TITLE.fullmatch(key)
        if (title and title["title"] == active) or (nonempty == 1 and key == active):
            title_end = offset
            break
    if title_end is None:
        return None
    starts = [span.start for span in source.spans]
    picked = None
    for i, span in enumerate(source.spans):
        if not alive():
            return None
        if span.end <= title_end or span.start >= scope:
            continue
        for candidate in extract_candidates(span.excerpt):
            if not alive():
                return None
            if candidate["date"] is None:
                continue
            quote = candidate["quote"].strip()
            literal = candidate["literal"]
            if (len(quote) > 180 or "\n" in quote or "\r" in quote
                    or quote.count(literal) != 1 or span.excerpt.count(quote) != 1
                    or source.full_text.count(quote) != 1 or v._FOCUSED_HEADING_FORMAT.search(quote)
                    or not v.local_course_overview_scope_quote_safe(quote) or v._flags(quote)):
                continue
            skeleton = v._key(quote.replace(literal, "@", 1))
            subject = "project"
            if not _PROJECT.fullmatch(skeleton):
                # A course-wide submission date can answer a general
                # request, never a request for a particular project.
                if not (broad_deadline_question(question)
                        and v._MISSING_DEADLINE_FRAMES["submission"].fullmatch(skeleton)):
                    continue
                subject = "submission"
            start = span.excerpt.index(quote)
            end = start + len(quote)
            if not title_end <= span.start + start < span.start + end <= scope:
                continue
            following_limit = cutoff if cutoff == scope and cutoff < len(source.full_text) else None
            if not v._focused_neighbors_clear(source, i, start, end, following_limit=following_limit):
                continue
            if picked is not None:
                return None
            picked = (i, start, end, quote, subject)
    if picked is None or not alive():
        return None
    i, start, end, quote, subject = picked
    # Preserve the established global ambiguity/alternate-group safeguards
    # even though the quote itself is limited to the proved current prefix.
    if not v._missing_deadline_scope_clear(source, quote, subject,
                                           allow_following_independent_exam=True) or not alive():
        return None
    try:
        located = v._locate(quote, source, starts)
        v._require_conflicts("partial", [quote], source)
    except v.ValidationError:
        return None
    if tuple(located.ranges) != ((i, start, end),) or located.text != quote or not alive():
        return None
    span = source.spans[i]
    digest = sha256((span.locator + "\0" + quote).encode()).hexdigest()
    return v.ValidatedAnswer("partial", "grounded", _COPY[locale] + "\n«" + quote + "» [1]",
                             (v.Citation(span.chunk_id, span.locator, start, end, digest),))
