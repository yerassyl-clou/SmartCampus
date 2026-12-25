"""Bounded local answer for an explicitly named prototype submission.

The #141 calendar reader only proposes human-reviewed dates; it is not a
proof that the date belongs to a particular deliverable. This narrower
reader binds one exact current-source submission declaration to the named
request, never writes a calendar event, infers a clock/zone, or sends text.
"""
from hashlib import sha256
import re
import time

from ..deadline_candidates import extract_candidates, _VETO, _calendar_matches
from .context import FullSyllabusContext
from .local_focus import _current_scope
from .local_noncurrent_section import noncurrent_section_end, standalone_noncurrent_boundary
from .local_natural_answer import broad_identity_clear, source_conflict
from . import validate as v

# Current requested RU frame only; self-contained target, no chat history,
# pronoun-only questions, generic course cutoff or other deliverable alias.
_QUESTION = re.compile(r"(?:(?:а|и)\s+)?когда\s+(?:нужно\s+)?(?:сдавать|сдать)\s+(?:именно\s+)?прототип(?:\s+проекта)?",re.I)
_TARGET = re.compile(r"\b(?:прототип\w*|prototype\w*)\b",re.I)
# Date candidate must be immediately after an explicit target/submission
# prefix. A mention of the artifact in a project/report/exam clause is not
# a deadline relation. Reuse original source literals, not an inferred date.
_PREFIX = re.compile(r"(?:прототип(?:\s+проекта)?\s*[:–—-]\s*(?:сдать\s+)?(?:до|не позднее)\s+|"
                     r"срок\s+сдачи\s+прототипа(?:\s+проекта)?\s*[:–—-]\s*(?:(?:до|не позднее)\s+)?|"
                     r"prototype\s*(?:submission\s+deadline\s*[:–—-]\s*|due\s+(?:on\s+)?))",re.I)
# Only an explicit single clock and optional explicit zone attached directly
# to the parsed date. No competing times, ranges, guess or conversion.
_SUFFIX = re.compile(r"\s*[,.]?\s*(?:(?:(?:в|at)\s+)?(?P<clock>[0-9]{1,2}:[0-9]{2})"
                     r"(?:\s+(?P<zone>по Алматы|Almaty time|Asia/Almaty|UTC\s*\+0?5(?::00)?))?)?\s*\.?\s*",re.I)
_TARGET_TIME = re.compile(r"\b(?:сдать|сдава\w*|сдач\w*|срок\w*|дедлайн\w*|дат[аыуе]\w*|до|не позднее|когда|"
                          r"due|deadline\w*|submit\w*|submission\w*|date\w*|cancel\w*|отмен\w*|перен[её]с\w*|"
                          r"не требуется|больше не|не надо|не нужен|не будет|не предусмотрен\w*|не выполня\w*|исключ\w*|"
                          r"not required|not needed|will not|no longer|перенос\w*|продл[её]н\w*|postpon\w*|reschedul\w*)\b|[0-9]{1,2}:[0-9]{2}",re.I)
_ADJACENT_UNRESOLVED = re.compile(r"\b(?:отмен\w*|перен[её]с\w*|перенос\w*|продл[её]н\w*|не\s+сдава\w*|"
    r"не\s+надо\s+сдава\w*|больше\s+не|срок\s+уточня\w*|новый срок|новая дата|срок измен[её]н\w*|"
    r"cancel\w*|postpon\w*|reschedul\w*|withdrawn|no longer|new deadline|updated deadline|deadline changed)\b|"
    r"^(?:(?:срок(?: сдачи)?|дедлайн|дата(?: сдачи)?|deadline|due date)\s*[:–—-]|(?:(?:в|at)\s+)?[0-9]{1,2}:[0-9]{2})",re.I)
_NONCURRENT_HEAD = re.compile(r"^(?:references?(?: only)?|bibliography|reading list|prerequisites?|"
    r"для справки|литература|источники|пререквизит\w*)\s*(?:[:–—-].*|[.]?)$",re.I)
_COPY={"ru":("Подтверждённый срок сдачи прототипа:","Время сдачи в этой выдержке не указано.","Часовой пояс в этой выдержке не указан."),
       "en":("Verified prototype submission deadline:","The cited passage does not specify a submission time.","The cited passage does not specify a time zone."),
       "kk":("Прототипті тапсырудың расталған мерзімі:","Бұл үзіндіде тапсыру уақыты көрсетілмеген.","Бұл үзіндіде уақыт белдеуі көрсетілмеген.")}


def named_prototype_deadline_question(question):
    return bool(type(question) is str and 1<=len(question)<=120
                and v._safe_quote_for_text(question) and not v.known_prompt_directive(question)
                and _QUESTION.fullmatch(" ".join(question.casefold().strip().rstrip(".?!").split())))


def selected_prototype_deadline(source, *, question, locale, document_id, course_title):
    """Return (verified literal citation, explicit date/clock/zone complete).

    No result on ambiguity/unproved evidence. Any positive result is a
    single exact span, not an instruction to create a deadline.
    """
    end_at=time.monotonic()+.3
    def alive():return time.monotonic()<end_at
    if (not named_prototype_deadline_question(question) or locale not in _COPY
            or type(source) is not FullSyllabusContext or source.document_id!=document_id
            or source.coverage!="manifest_verified" or not source.spans or len(source.spans)>200
            or source.utf8_bytes>128*1024 or len(source.full_text)>128*1024
            or source_conflict(source,local_prefix=True) or not alive()
            or not broad_identity_clear(source,course_title) or not alive()):
        return None
    scope=_current_scope(source)
    if scope is None or not alive():return None
    cut=noncurrent_section_end(source,len(source.full_text),alive)
    if cut is None:return None
    scope=min(scope,cut)
    # Only a proven standalone following reference/old-source heading can
    # delimit the neighbor veto. A mixed note or soft identity bound is
    # not such proof; the original whole-line/prior validations remain.
    following_limit=cut if cut==scope and standalone_noncurrent_boundary(source,cut) else None
    # A mixed line or direct source-status declaration is not proof of a
    # separate following section: it can qualify the preceding fact too.
    if cut<len(source.full_text) and not standalone_noncurrent_boundary(source,cut):
        return None
    # Positive titled course root in the real current interval (including
    # native/OCR one-page flattened lines), independent of folder name.
    lines=[];title_end=None
    for match in re.finditer(r"[^\r\n]+",source.full_text):
        if not alive():return None
        raw=match[0];line=raw.strip()
        if not line:continue
        a=match.start()+len(raw)-len(raw.lstrip());b=a+len(line)
        lines.append((a,b,line))
        if len(lines)<=40 and b<=scope and v.local_course_overview_scope_quote_safe(line):
            title=v._LOCAL_OVERVIEW_TITLE.fullmatch(" ".join(line.casefold().split()))
            if title and title["title"] and title_end is None:title_end=b
    if title_end is None:return None
    candidates=[];starts=[span.start for span in source.spans]
    for i,span in enumerate(source.spans):
        if not alive():return None
        if not _TARGET.search(span.excerpt):continue
        for fact in extract_candidates(span.excerpt):
            if not alive():return None
            if fact["date"] is None:continue
            quote=fact["quote"].strip();literal=fact["literal"]
            if (len(quote)>300 or quote.count(literal)!=1 or span.excerpt.count(quote)!=1
                    or source.full_text.count(quote)!=1 or not v.local_course_overview_scope_quote_safe(quote)
                    or v.known_prompt_directive(quote) or v._flags(quote)&{"negated","exception","optional"}):continue
            pos=quote.index(literal)
            if not _PREFIX.fullmatch(quote[:pos]):continue
            suffix=_SUFFIX.fullmatch(quote[pos+len(literal):])
            if suffix is None:continue
            a=span.excerpt.index(quote);b=a+len(quote)
            start,end=span.start+a,span.start+b
            if not title_end<=start<end<=scope:continue
            if not v._focused_neighbors_clear(source,i,a,b,following_limit=following_limit):continue
            try:loc=v._locate(quote,source,starts)
            except v.ValidationError:continue
            if loc.text!=quote or tuple(loc.ranges)!=((i,a,b),):continue
            candidates.append((i,a,b,quote,bool(suffix["clock"]),bool(suffix["zone"])))
    if len(candidates)!=1 or not alive():return None
    i,a,b,quote,clock,zone=candidates[0];span=source.spans[i]
    start,end=span.start+a,span.start+b
    # Do not choose a convenient date if another target-bound temporal
    # statement, an unresolved change, or conflicting mention exists.
    # Inspect the complete original manifest, including beyond scope.
    for n,(lo,hi,line) in enumerate(lines):
        if not alive():return None
        if lo>=start and hi<=end:continue
        # An earlier reference/prerequisite section never grants current
        # submission authority. Exact leading no-prerequisite metadata can
        # only be ignored before the already established current title.
        if hi<=start and _NONCURRENT_HEAD.fullmatch(line):
            if not (n<4 and hi<title_end and v._LOCAL_NO_PREREQ_METADATA.fullmatch(line)):
                return None
        if _TARGET.search(line) and (_TARGET_TIME.search(line) or _VETO.search(line) or _calendar_matches(line)):
            return None
    # Adjacent cancellation/unknown date/clock labels can refer to the same
    # declaration without repeating the target name. Other independently
    # named valid task dates are allowed and are never included in the quote.
    before=[line for lo,hi,line in lines if hi<=start][-2:]
    after=[(lo,hi,line) for lo,hi,line in lines if lo>=end][:2]
    # A clear later heading is not a qualifier of the previous fact. Still
    # retain explicit cancellation/change/date-label checks on the actual
    # original neighbors on both sides, even across the section boundary.
    # Skip only the known pure heading's generic veto, not any other line.
    after_checked=[line for lo,hi,line in after
                   if following_limit is None or not (following_limit<=lo
                        and not source.full_text[following_limit:lo].strip())]
    if any(_ADJACENT_UNRESOLVED.search(line) or _VETO.search(line)
           or any(a==0 for a,_,_ in _calendar_matches(line)) for line in (*before,*after_checked)):
        return None
    if following_limit is not None and any(
            not v._safe_quote_for_text(line) or v._FOCUSED_SCOPE_VETO.search(v._key(line))
            or v._flags(line)&{"exception","negated","optional"} for line in after_checked):
        return None  # no waiver of ambiguous actual notes beside the heading
    intro,no_clock,no_zone=_COPY[locale]
    text=intro+"\n«"+quote+"» [1]"
    if not clock:text+="\n"+no_clock
    if not zone:text+="\n"+no_zone
    cite=v.Citation(span.chunk_id,span.locator,a,b,sha256((span.locator+"\0"+quote).encode()).hexdigest())
    return v.ValidatedAnswer("partial","grounded",text,(cite,)),clock and zone
