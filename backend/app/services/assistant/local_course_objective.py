"""Literal objectives in a short, positively identified syllabus front matter.

This reader has no whole-document proof, fingerprint, or delivery authority.
A flattened transcript cannot reopen course scope after an unknown heading.
"""
from bisect import bisect_right
from dataclasses import dataclass
import re
import time
from unicodedata import normalize

from .local_focus import _TITLE_CELL, _current_scope
from .local_noncurrent_section import (noncurrent_section_end, standalone_noncurrent_boundary,
                                       _DIRECT_STALE_MODIFIER, _STATUS, _section_start)
from .local_natural_answer import broad_identity_clear, source_conflict
from .validate import (
    _LOCAL_OVERVIEW_TITLE, _LOCAL_SYLLABUS_ROOT, local_course_overview_scope_quote_safe,
)

_OBJECTIVE = re.compile(
    r"(?:course (?:learning )?(?:objectives?|aims?(?: and objectives?)?)"
    r"|(?:objectives?|aims?) of (?:the )?course"
    r"|цел[ьи] (?:курса|дисциплины|предмета)"
    r"|(?:пәннің|курстың) мақсат(?:ы|тары))"
    r"\s*(?:(?:[:|—–-])\s*(?P<body>.*))?", re.I,
)
_METADATA = re.compile(
    r"(?:faculty|department|school|program(?:me)?|academic year|semester|term"
    r"|course code|subject code|discipline code|credits?|ects credits?|instructor|lecturer"
    r"|факультет|кафедра|образовательная программа|учебный год|семестр"
    r"|код (?:курса|дисциплины|предмета)|(?:академические )?кредиты|преподаватель"
    r"|факультеті|кафедрасы|білім беру бағдарламасы|оқу жылы|семестр|пән коды"
    r"|кредиттер|оқытушы)\s*[:|—–-]\s*\S.{0,140}", re.I,
)
# Headingless body needs a positive statement of an aim, not the next
# arbitrary prose paragraph. A new objective heading never serves as a body.
_SPLIT_BODY = re.compile(
    r"^(?:"
    r"(?:(?:the aim is to|students? (?:will|should) (?:learn to|be able to)|to)\s+)"
    r"|(?:learn|develop|compare|build|design|critically analyze|analy[sz]e|apply|understand|introduce"
    r"|explore|evaluate|demonstrate|explain|identify|interpret|formulate|create|assess|practice)\b"
    r"|(?:научить|научиться|освоить|освоение|изучить|изучение|сформировать|формирование|развить"
    r"|развитие|познакомить|подготовить|овладеть|анализировать|сравнивать|объяснять|понимать)\b"
    r")", re.I,
)
_KK_VERBS = re.compile(r"\b(?:үйрену|үйрету|қалыптастыру|меңгеру|дамыту|түсіну|түсіндіру"
                       r"|таныстыру|салыстыру|қолдану|зерттеу|талдау|бағалау|жасау)\b", re.I)
_BULLET = re.compile(r"(?:[-*•]\s+|\d{1,2}[.)]\s+)")
_NUMBER = re.compile(r"\d{1,2}(?:\.\d{1,2})*\.?\s+")
_WORD = re.compile(r"[^\W\d_]+")
_DISQUALIFIED_BODY = re.compile(
    r"\b(?:not (?:an? |the )?(?:course objective|course aim|applicable|defined|specified|stated|available)"
    r"|to be (?:announced|decided|determined)|tbd|tba|pending publication"
    r"|не (?:указан\w*|определен\w*|определён\w*|сформулирован\w*|является целью)"
    r"|көрсетілмеген|белгіленбеген|анықталмаған|мақсат емес)\b", re.I,
)
_HISTORY = re.compile(r"\b(?:previous|prior|earlier|last|former|archived|historical|прошл\w*|предыдущ\w*"
                      r"|архивн\w*|өткен|алдыңғы|бұрынғы)\b", re.I)
_EDITION = re.compile(r"\b(?:semester|term|syllab\w*|version|edition|семестр\w*|силлабус\w*"
                      r"|верси\w*|редакци\w*|силлабус\w*|нұсқа\w*)\b", re.I)
# A backward-looking status assertion about the objective itself is not
# a forward section label. Reject the current excerpt if the selected
# source qualifies it directly, including a suffix after benign metadata.
_OBJECTIVE_ROLE = re.compile(
    r"(?:^|[.!?;]\s*)(?:(?:this|these|the|that|above|preceding|данн\w*|эт\w*|указанн\w*|осы|бұл|аталған)\s+)?"
    r"(?:(?:course|learning|пәннің|курстың)\s+)?(?:objectives?|aims?|цел[ьи]\w*|мақсат\w*)\b[^\r\n]{0,130}",re.I)
_FOREIGN_ROLE = re.compile(
    r"\b(?:another|other|different|foreign|unrelated)\s+(?:course|subject|syllabus)|"
    r"\b(?:друг\w*|чуж\w*|ин\w*)\s+(?:курс\w*|дисциплин\w*|силлабус\w*)|"
    r"\b(?:басқа|өзге)\s+(?:пән\w*|курс\w*|силлабус\w*)",re.I)


def _objective_role_conflict(text):
    for line in text.splitlines():
        for match in _OBJECTIVE_ROLE.finditer(_key(line)):
            role=match[0].split(":",1)[0] if ":" in match[0] else match[0]
            if (any(_DIRECT_STALE_MODIFIER.fullmatch(w) for w in _WORD.findall(role))
                    or _STATUS.search(role) or _FOREIGN_ROLE.search(role)):
                return True
    return False


_INTRO = {
    "en": "Verified objective excerpts from the selected syllabus (original wording; may not be exhaustive):",
    "ru": "Подтверждённые выдержки о цели курса из выбранного силлабуса (язык оригинала; список может быть неполным):",
    "kk": "Таңдалған силлабустағы пән мақсатының расталған үзінділері (түпнұсқа тілінде; тізім толық болмауы мүмкін):",
}


@dataclass(frozen=True, slots=True)
class LocalObjective:
    result: dict
    scope_end: int


def _key(value):
    return " ".join(normalize("NFKC", value).casefold().split())


def _safe(line):
    return (local_course_overview_scope_quote_safe(line)
            and not (_HISTORY.search(_key(line)) and _EDITION.search(_key(line))))


def _body(line, *, split):
    text = _BULLET.sub("", line, count=1) if split else line
    return (12 <= len(text) <= 550 and len(_WORD.findall(text)) >= 3 and _safe(line)
            and not _DISQUALIFIED_BODY.search(text) and not _OBJECTIVE.fullmatch(_key(text))
            and (not split or _SPLIT_BODY.match(text) or _KK_VERBS.search(text)))


def local_course_objective(source, locale, course_title):
    """Return independently scoped local evidence, never complete coverage.

    Selected/owned syllabus, verified manifest and document identity are
    required at the caller and rechecked structurally here. Without a title
    use a literal syllabus root, not the owner's possibly generic UI title.
    """
    if locale not in _INTRO or source.coverage != "manifest_verified":
        return None
    scope = _current_scope(source)
    if scope is None or source_conflict(source, local_prefix=True) or not broad_identity_clear(source, course_title):
        return None

    deadline=time.monotonic()+.3
    cutoff=noncurrent_section_end(source,len(source.full_text),lambda: time.monotonic()<deadline)
    if (cutoff is None or cutoff<len(source.full_text)
            and not standalone_noncurrent_boundary(source,cutoff)):
        return None
    # A forward-looking reference label does not override an immediately
    # following direct status declaration that can qualify the preceding
    # objective. Ordinary reference facts still cannot reopen scope.
    if cutoff<len(source.full_text):
        following=tuple(line.strip() for line in source.full_text[cutoff:].splitlines()
                        if line.strip())[1:4]
        for line in following:
            key=_key(line)
            if (_objective_role_conflict(line) or
                    _section_start(key) is not None and not key.endswith(":")):
                return None
    scope=min(scope,cutoff)
    if _objective_role_conflict(source.full_text[:scope]):
        return None

    # DOCX paragraphs and same-page lines may split a semantic heading and
    # body. Do not bridge a PDF page or untyped/table/grid locations.
    starts = [span.start for span in source.spans]

    def adjacent(previous, following):
        old, new = source.spans[previous[0]], source.spans[following[0]]
        if not re.fullmatch(r"[ \t\r]*\n[ \t]*", source.full_text[previous[2]:following[1]]):
            return False
        if old.locator == new.locator:
            return True
        a = re.fullmatch(r"(page:\d+,row):(\d+)", old.locator)
        b = re.fullmatch(r"(page:\d+,row):(\d+)", new.locator)
        # Paragraph locators have no prefix number; page row locators do.
        if old.locator.startswith("paragraph:") and new.locator.startswith("paragraph:"):
            return (new.chunk_index == old.chunk_index + 1
                    and int(new.locator.split(":")[1]) == int(old.locator.split(":")[1]) + 1)
        return bool(a and b and a[1] == b[1] and int(b[2]) == int(a[2]) + 1
                    and new.chunk_index == old.chunk_index + 1)

    def citation(line):
        a, b, raw = line
        i = bisect_right(starts, a) - 1
        if i < 0:
            return None
        span = source.spans[i]
        if b > min(scope, span.end) or span.excerpt.count(raw) != 1:
            return None
        if not re.fullmatch(r"(?:paragraph:[1-9]\d*|page:[1-9]\d*(?:,row:[1-9]\d*)?)", span.locator):
            return None
        return (i, a, b, raw)

    lines = []
    for match in re.finditer(r"[^\r\n]+", source.full_text):
        full = match[0]
        raw = full.strip()
        if not raw:
            continue
        a = match.start() + len(full) - len(full.lstrip())
        if a >= scope or len(lines) == 32:
            break
        # Keep original offsets. Normalized keys are solely for matching.
        lines.append((a, a + len(raw), raw))

    title = syllabus = False
    active = _key(course_title or "")
    position = 0
    for position, line in enumerate(lines):
        raw = line[2]
        key = _key(raw)
        label = _LOCAL_OVERVIEW_TITLE.fullmatch(key)
        if not _safe(raw):
            return None
        if not syllabus and _LOCAL_SYLLABUS_ROOT.fullmatch(key):
            syllabus = True
        elif not title and label and label["title"]:
            # Field must be an actual bounded title cell, not a composite.
            if len(label["title"]) > 150 or re.search(r"[;|:]", label["title"]):
                return None
            title = True
        elif not title and (_TITLE_CELL.fullmatch(key) or label):
            if position + 1 >= len(lines):
                return None
            j = position + 1
            value = _key(lines[j][2])
            # In the loose rescue, the split title cell needs an exact
            # active title match and physical adjacency, not a guess.
            first, following = citation(line), citation(lines[j])
            if (not active or value != active or not _safe(lines[j][2])
                    or not first or not following or not adjacent(first, following)):
                return None
            continue  # The next iteration establishes the actual bare title.
        elif not title and active and key == active:
            title = True
        elif _METADATA.fullmatch(key):
            continue
        else:
            break
    else:
        return None
    if not (title or syllabus):
        return None

    snippets = []
    while position < len(lines) and len(snippets) < 8:
        line = lines[position]
        match = _OBJECTIVE.fullmatch(_NUMBER.sub("", line[2], count=1))
        if not match:
            break
        cites = [citation(line)]
        if not cites[0] or not _safe(line[2]):
            return None
        position += 1
        body = match["body"]
        if body and body.strip():
            if not _body(body, split=False):
                return None
        else:
            # The same line or directly adjacent existing paragraph/page
            # only. Unknown text never becomes the continuation of a goal.
            found_body = False
            while position < len(lines) and len(cites) < 5:
                candidate = lines[position]
                numbered = _BULLET.match(candidate[2]) is not None
                if found_body and not numbered:
                    break
                if not _body(candidate[2], split=True):
                    break
                span = citation(candidate)
                if span is None or not adjacent(cites[-1], span):
                    return None
                cites.append(span)
                found_body = True
                position += 1
            if not found_body:
                return None
        if len(snippets) + len(cites) > 8:
            break
        snippets.extend(cites)
    if not snippets:
        return None

    # One durable citation per chunk. Merge only whitespace-separated
    # original spans; never absorb unrelated/unsafe text to get a match.
    grouped = {}
    output = [_INTRO[locale]]
    for i, first, last, raw in snippets:
        n = len(grouped) + 1
        if i in grouped:
            begin, prior_end, n = grouped[i]
            if source.full_text[prior_end:first].strip():
                return None
            first = begin
        grouped[i] = (first, last, n)
        output.append(f"«{raw}» [{n}]")
    citations = []
    for i, (first, last, _) in grouped.items():
        span = source.spans[i]
        quote = span.excerpt[first-span.start:last-span.start]
        if not _safe(quote) or span.excerpt.count(quote) != 1:
            return None
        citations.append(dict(document_id=str(source.document_id), chunk_id=str(span.chunk_id),
                              page_or_section=span.locator, quote=quote))
    return LocalObjective(dict(kind="grounded", locale=locale, text="\n".join(output), citations=citations), scope)
