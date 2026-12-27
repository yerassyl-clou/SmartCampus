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
                                       _DIRECT_STALE_MODIFIER, _STATUS)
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
# Status assertions refer to the claim, not necessarily the section that
# contains them. Search every statement in the verified transcript, including
# after a noncurrent boundary. A demonstrative with an ambiguous source
# referent is withheld, rather than assuming it refers only to nearby notes.
_REF = re.compile(
    r"(?:(?:this|these|the|that|those|above|preceding|данн\w*|эт\w*|указанн\w*|осы|бұл|аталған)\s+)*"
    r"(?:(?:current|course|learning|учебн\w*|пәннің|курстың)\s+)*"
    r"(?:objectives?|aims?|goals?|цел[ьи]\w*|мақсат\w*)"
    r"(?:\s+(?:of (?:the )?course|курса|дисциплины))?\b", re.I)
_DEICTIC = re.compile(
    r"(?:(?:this|that|these|those|the preceding|the above|данн\w*|эт\w*|бұл|осы|аталған)\s+"
    r"(?:text|material\w*|statement\w*|claim\w*|section\w*|content|текст\w*|материал\w*|утверждени\w*|мәлімдеме\w*|мәтін\w*|бөлім\w*)"
    r"|it|they|это|ол)\b", re.I)
_FOREIGN_ROLE = re.compile(
    r"\b(?:another|other|different|foreign|unrelated)\s+(?:course|subject|syllabus)|"
    r"\b(?:друг\w*|чуж\w*|ин\w*)\s+(?:курс\w*|дисциплин\w*|силлабус\w*)|"
    r"\b(?:басқа|өзге)\s+(?:пән\w*|курс\w*|силлабус\w*)",re.I)
# Semantic predicates: invalid/current status, example-only role, replacement.
# Modifiers and targets can vary independently of reference heading wording.
_INVALID = re.compile(
    r"\b(?:replac(?:ed|ement)|withdrawn|revoked|cancelled|canceled|discarded|"
    r"illustrative|for (?:illustration|reference|example) only|(?:example|sample) only|"
    r"not\s+(?:(?:an?|the|our|this)\s+)?(?:current|actual|official|valid|(?:course )?objective|(?:course )?aim)\b|"
    r"замен[её]н\w*|заменил\w*|отмен[её]н\w*|аннулирован\w*|"
    r"иллюстративн\w*|(?:только )?для (?:примера|иллюстрации)|не\s+(?:текущ\w*|действующ\w*|цел[ьи]\w*)|"
    r"ауыстырыл\w*|алмастырыл\w*|жойыл\w*|тек\s+(?:мысал|үлгі)\w*|"
    r"(?:қазіргі|нақты)\s+мақсат\w*\s+емес)\b", re.I)


_CLAUSE_END = re.compile(r"[.!?;|:]")
_EN_PREDICATE = re.compile(
    r"^(?:(?:is|are|was|were|has been|have been|had been|will be)\s+)?"
    r"(?:(?:now|already|officially|only|explicitly|clearly|subsequently|entirely)\s+)*", re.I)
_FOREIGN_ATTACHMENT = re.compile(r"^(?:for|from|of|belongs? to|appl(?:ies|y) to)\s+",re.I)
# A neutral definite article is not a backward status assertion.
# “The objective of the course is to …” can restate a current field,
# while “The objective above …” still enters the backward-role guard.
_DEFINITE_ROLE = re.compile(
    r"^(?:this|these|that|those|above|preceding|данн\w*|эт\w*|указанн\w*|осы|бұл|аталған)\b"
    r"|\b(?:above|preceding|mentioned|указанн\w*|аталған)\s*$", re.I)
# Closed affirmative status clauses are not proof of a new objective; they
# are simply not evidence against an already independently verified one.
_CURRENT_STATUS = re.compile(
    r"(?:is|are|remains?|continues? to be)\s+(?:(?:the|still)\s+)?(?:current|valid|official|in force|applicable)"
    r"|(?:актуальн\w*|действу\w*|оста[её]тся актуальн\w*)"
    r"|(?:өзекті|қолданыста|күшінде)",re.I)
_POST_REF = re.compile(r"^(?:above|preceding|mentioned above|указанн\w* выше|жоғарыда аталған)\s+",re.I)


def objective_status_conflict(source):
    """Fail closed on a directly invalidated or ambiguous field referent.

    Clause boundaries are lexical (not trusted heading nesting). Test both
    stored lines and sentence continuations across line/chunk separators.
    A heading followed by ordinary teaching prose does not itself assert
    that its objective is old. No arbitrary distance from the evidence
    or cutoff can make a direct status statement irrelevant.
    """
    if source.coverage!="manifest_verified":
        return True
    deadline=time.monotonic()+.3
    full=normalize("NFKC",source.full_text).casefold()
    # Treat line breaks as candidates and as whitespace inside statements.
    # The regex does not join across sentence terminators or label colons.
    for start in re.finditer(r"(?:^|[\n.!?;|])\s*",full):
        if time.monotonic()>=deadline:
            return True
        objective_role=_REF.match(full,start.end())
        role=objective_role or _DEICTIC.match(full,start.end())
        if role is None:
            continue
        stop=_CLAUSE_END.search(full,role.end())
        predicate=_key(full[role.end():stop.start() if stop else len(full)])
        if not predicate:
            # A colon after a definite/deictic referent is not the
            # ordinary literal "Course objective:" field label.
            if objective_role and _DEFINITE_ROLE.search(objective_role[0]):
                return True
            continue
        # In "This course aims to teach ...", aims is a verb. Keep status
        # and foreign qualifiers blocked; "This course objective ..." is
        # still a reference to an earlier declaration.
        if (objective_role and objective_role[0] == "this course aims"
                and re.match(r"to [a-z]+\b", predicate)
                and not (_STATUS.search(predicate) or _INVALID.search(predicate)
                         or _FOREIGN_ROLE.search(predicate)
                         or any(_DIRECT_STALE_MODIFIER.fullmatch(w) for w in _WORD.findall(predicate)))):
            continue
        # Explicit backward references are authority assertions, not a
        # field-heading parser. Unknown wording cannot certify current
        # status even if no negative status keyword has been enumerated.
        if objective_role and (_DEFINITE_ROLE.search(objective_role[0]) or _POST_REF.match(predicate)):
            predicate=_POST_REF.sub("",predicate,count=1)
            if not _CURRENT_STATUS.fullmatch(predicate):
                return True
            continue
        # A direct subject must be followed by a status-bearing
        # predicate, not a field label or an unrelated sentence.
        if re.match(r"^[a-z]", predicate):
            direct=_EN_PREDICATE.sub("",predicate,count=1)
            first=_WORD.match(direct)
            if (_STATUS.match(direct) or _INVALID.match(direct)
                    or first and _DIRECT_STALE_MODIFIER.fullmatch(first[0])
                    or _FOREIGN_ATTACHMENT.match(direct) and _FOREIGN_ROLE.search(direct)):
                return True
        elif not _SPLIT_BODY.match(predicate) and (
                _STATUS.search(predicate) or _INVALID.search(predicate)
                or _FOREIGN_ROLE.search(predicate)
                or any(_DIRECT_STALE_MODIFIER.fullmatch(word) for word in _WORD.findall(predicate))):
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
    # The prefix boundary limits positive evidence only. The whole
    # verified source can still contradict a directly referred objective.
    if objective_status_conflict(source):
        return None
    scope=min(scope,cutoff)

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
