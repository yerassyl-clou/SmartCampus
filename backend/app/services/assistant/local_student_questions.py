"""Single-field conversational aliases. No history, provider or transport decisions."""
import re
import time

from . import validate as v
from .local_final_exam_schedule import _TARGET, _WEIGHT
from .local_focus import _current_scope
from .local_natural_answer import broad_identity_clear, source_conflict
from .local_natural_intents import _normalize
from .local_noncurrent_section import noncurrent_section_end
from .prompt import response_language

_OBJECTIVE = re.compile(
    r"what(?: is|['’]s) (?:the )?(?:(?:aim|purpose|goal|objective) of (?:this|the) course|course (?:goal|purpose|objective))"
    r"|(?:какая|какова|в чем) цель (?:этого )?(?:курса|предмета)|(?:осы |бұл )?(?:пәннің|курстың) мақсаты қандай")
_CREDITS = re.compile(
    r"how many credits (?:(?:this|the) course (?:is worth|has)|does (?:this|the) course have)"
    r"|сколько кредитов (?:в этом курсе|за этот курс|по курсу)|(?:осы |бұл )?пәнде (?:неше|қанша) кредит(?: бар)?")
_WEIGHT_QUERY = re.compile(
    r"(?:what is (?:the )?(?:weight of the final exam|final exam weight)|how much (?:is the final exam worth|the final exam is worth)"
    r"|how much does the final exam count(?: for)?|what percentage is the final exam)"
    r"|сколько процентов (?:весит|дает|за) (?:итоговый|финальный) экзамен"
    r"|какой вес (?:у )?(?:итогового|финального) экзамена"
    r"|қорытынды емтихан(?:ның салмағы қандай| қанша пайыз(?: тұрады)?)")
_WEIGHT_CUE = re.compile(r"\b(?:weight|worth|percent(?:age)?|вес\w*|процент\w*|салма\w*|пайыз\w*)\b")


def student_field(question):
    clean = _normalize(response_language(question)[1])
    if not v._safe_quote_for_text(question) or v.known_prompt_directive(question):
        return None
    for field, grammar in (("objective", _OBJECTIVE), ("credits", _CREDITS), ("exam_weight", _WEIGHT_QUERY)):
        if grammar.fullmatch(clean):
            return field
    return None


def competing_exam_weights(source):
    return sum(1 for line in source.full_text.splitlines()
               if _TARGET.search(line) and ("%" in line or re.search(r"\d+\s*(?:points?|балл\w*)", line, re.I))) > 1


def unresolved_weight(question):
    return _TARGET.search(question) and _WEIGHT_CUE.search(question.casefold())


def current_field_scope(source, course_title):
    stop = time.monotonic() + .3
    if (source.coverage != "manifest_verified" or len(source.spans) > 200 or source.utf8_bytes > 128 * 1024
            or source_conflict(source) or not broad_identity_clear(source, course_title)
            or _current_scope(source) != len(source.full_text)
            or noncurrent_section_end(source, len(source.full_text), lambda: time.monotonic() < stop) != len(source.full_text)):
        return None
    offset = 0
    for line in source.full_text.splitlines(keepends=True)[:40]:
        offset += len(line)
        title = v._LOCAL_OVERVIEW_TITLE.fullmatch(v._key(line))
        if title and title["title"] == v._key(course_title) and v.local_course_overview_scope_quote_safe(line.strip()):
            return offset
    return None


def weight_row(source, rows, title_end):
    # A calendar declaration cannot supply a percentage. Reject competing
    # labels even if just one of them uses a recognizable table layout.
    candidates = []
    for i, row in enumerate(rows):
        for line in row["quote"].splitlines():
            if not _TARGET.search(line):
                continue
            if not _WEIGHT.fullmatch(line.strip()):
                if "%" in line or _WEIGHT_CUE.search(line.casefold()) or re.search(r"\d+\s*(?:points?|балл\w*)", line, re.I):
                    return None
                continue
            quote = line.strip()
            start = row["quote"].index(quote)
            if (source.spans[i].start + start < title_end or source.full_text.count(quote) != 1
                    or not v._focused_neighbors_clear(source, i, start, start+len(quote))):
                return None
            candidates.append(dict(row, quote=quote))
    return candidates[0] if len(candidates) == 1 else None
