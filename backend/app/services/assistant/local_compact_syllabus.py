"""Local excerpts for short, fully classified syllabi with a bare course title."""
import re

from ..deadline_candidates import _calendar_matches
from . import validate as v
from .local_focus import _current_scope
from .local_natural_answer import source_conflict, text_identity_clear
from .local_natural_intents import _normalize
from .prompt import response_language

# Only whole questions qualify. Never infer an assignment from a shared word.
_INTENTS = (
    ("ru", "objective", r"зачем (?:мы )?(?:вообще )?изучаем (?:этот )?(?:курс|предмет)"),
    ("ru", "overview", r"(?:в двух словах,? )?что (?:мы )?будем (?:проходить|изучать)"),
    ("ru", "date", r"(?:а )?(?:финальный|итоговый) экзамен (?:у нас )?какого числа"),
    ("ru", "weight", r"сколько процентов (?:дает|весит) (?:итоговый|финальный) экзамен"),
    ("ru", "grading", r"как (?:делятся|распределяются) баллы(?: между работами и экзаменом)?"),
    ("en", "objective", r"what should i be able to do by the end of (?:this|the) course"),
    ("en", "overview", r"(?:give me )?a (?:quick|short) (?:rundown|overview) of (?:the|this) course"),
    ("en", "date", r"what day is (?:our|the) final(?: exam)?(?: on)?"),
    ("en", "weight", r"how much of my grade comes from (?:the )?final exam"),
    ("en", "grading", r"how is (?:my|the) (?:overall )?grade split(?: up)?"),
    ("en", "date weight", r"when is (?:the |our )?final exam and what percentage is it worth"),
    ("kk", "objective", r"(?:бұл )?(?:пәнді|курсты) не үшін оқимыз"),
    ("kk", "overview", r"(?:курста|пәнде) не өтеміз(?:,? қысқаша айтып берші)?"),
    ("kk", "date", r"қорытынды емтихан қай күні(?: болады| өтеді)?"),
    ("kk", "weight", r"(?:қорытынды )?емтиханның үлесі қанша пайыз"),
    ("kk", "grading", r"баға қалай бөлінеді"),
)
_NAMED = (
    ("en", "due", r"when (?:do i need to turn in|must i submit) (?:the )?([\w -]+)"),
    ("ru", "due", r"до какого числа (?:нужно )?сдать ((?:отчет |проект )?«[^»]+»)"),
    ("ru", "due weight", r"когда сдавать «([^»]+)» и сколько весит экзамен"),
    ("kk", "due", r"([\w -]+?)(?:ді|ды|ті|ты|ні|ны) қай күнге дейін тапсырамыз"),
    ("kk", "due date", r"([\w -]+?)(?:ді|ды|ті|ты|ні|ны) қашан тапсырамыз және емтихан қай күні"),
)
_EXAM = r"(?:final exam|итоговый экзамен|финальный экзамен|қорытынды емтихан)"
_SPLIT = r"\s*(?:[|:—–])\s*"
_UNSAFE = re.compile(r"\b(?:archiv\w*|old|previous|other|draft|sample|example|cancel\w*|reschedul\w*|"
                     r"архив\w*|прошл\w*|пример\w*|друг\w*|отмен\w*|перен\w*|бұрынғы|ескі|басқа|үлгі|кейінге)\b", re.I)


def _intent(question):
    if len(question) > 300 or v.known_prompt_directive(question) or not v._safe_quote_for_text(question):
        return None
    explicit, phrase = response_language(question)
    query = _normalize(phrase)
    for lang, fields, pattern in _INTENTS + _NAMED:
        if match := re.fullmatch(pattern, query):
            return explicit or lang, fields.split(), match[1] if match.groups() else None
    return None


def _date_field(line, table):
    dates = _calendar_matches(line)
    if len(dates) != 1:
        return None
    start, end, day = dates[0]
    if not day or not re.fullmatch(r"(?: года)?[.]?", line[end:]):
        return None
    prefix = line[:start].strip()
    if re.fullmatch(_EXAM + r"(?: date| күні)?(?: состоится|\s*[|:—–])", prefix, re.I):
        return "date", None
    for pattern in (r"((?:отч[её]т|проект) «[\w -]+») сдайте до",
                    r"«([\w -]+)» тапсырмасының соңғы мерзімі\s*[—:–]",
                    r"([\w -]+)\s*\|" if table else r"(?!)"):
        if match := re.fullmatch(pattern, prefix, re.I):
            return "due", _normalize(match[1])
    return None


def _classify(lines):
    """Reject unknown sections, repeated facts, unbalanced weights and competing dates."""
    facts = {}
    grades = {}
    assignment = None
    grading = table = closed = False
    for line in lines:
        if grading:
            if re.fullmatch(r"(?:total|итого|барлығы)" + _SPLIT + "100%", line, re.I) and not closed:
                closed = True
                continue
            if closed and re.fullmatch(r"(?:passing threshold|өту шегі|проходной балл)" + _SPLIT + r"\d{1,2}%", line, re.I):
                continue
            row = re.fullmatch(r"([^|:—–%\d]{2,60}?)" + _SPLIT + r"([1-9]\d?)%", line)
            if closed or not row:
                return None
            label = _normalize(row[1])
            if label in grades or re.search(r"\b(?:total|итого|барлығы|шегі|threshold|порог|bonus|бонус|minimum)\b", label):
                return None
            grades[label] = int(row[2]), line
            if re.fullmatch(_EXAM, label):
                if "weight" in facts:
                    return None
                facts["weight"] = [line]
            elif re.search(r"exam|экзамен|емтихан", label):
                return None
            continue
        if re.fullmatch(r"grading breakdown|оценивание|бағалау жүйесі", line, re.I):
            grading = True
            continue
        if not table and re.fullmatch(r"assignment\s*\|\s*due date", line, re.I):
            table = True
            continue
        if re.fullmatch(r"(?:learning objective|цель курса|курстың мақсаты)" + _SPLIT + r"[^|%\d]+", line, re.I):
            key = "objective"
        elif re.fullmatch(r"(?:course overview|темы курса|курс мазмұны)" + _SPLIT + r"[^|%\d]+", line, re.I):
            key = "overview"
        else:
            dated = _date_field(line, table)
            if not dated:
                return None
            key, name = dated
            if name:
                assignment = name
        if key in facts:
            return None
        facts[key] = [line]
    if grading:
        if len(grades) < 2 or sum(value for value, _ in grades.values()) != 100:
            return None
        facts["grading"] = [line for _, line in grades.values()]
    return facts, assignment


def compact_excerpts(source, title, question):
    intent = _intent(question)
    if not intent or source.coverage != "manifest_verified" or source.utf8_bytes > 8192:
        return None
    lines = [line.strip() for line in source.full_text.splitlines() if line.strip()]
    if (not 2 <= len(lines) <= 32 or not title or lines[0] != title.strip()
            or not re.fullmatch(r"[\w .'-]{3,100}(?:\s*[|•]\s*(?:spring|fall|summer|winter|весна|осень) 20\d\d)?", lines[0], re.I)
            or _current_scope(source) != len(source.full_text) or source_conflict(source)
            or _UNSAFE.search(source.full_text) or v.known_prompt_directive(source.full_text)
            or any(not v.local_course_overview_scope_quote_safe(line) or
                   (v._flags(line) and not re.fullmatch(r"(?:passing threshold|өту шегі|проходной балл)" + _SPLIT + r"\d{1,2}%", line, re.I))
                   for line in lines)):
        return None
    # An exact term column is metadata only on the already matched first
    # line. Inspect every other line unchanged for a second course identity.
    root = re.split(r"\s*[|•]", lines[0], maxsplit=1)[0]
    if not text_identity_clear("\n".join([root, *lines[1:]]), root):
        return None
    parsed = _classify(lines[1:])
    if not parsed:
        return None
    facts, assignment = parsed
    locale, fields, name = intent
    if assignment and name and "«" in assignment and not name.startswith(("отчет ", "проект ")):
        assignment = assignment.split("«", 1)[1].rstrip("»")
        name = name.strip("«»")
    if (name and assignment != name) or any(key not in facts for key in fields):
        return None
    quotes = [quote for key in fields for quote in facts[key]]
    if any(source.full_text.count(quote) != 1 for quote in quotes):
        return None
    # A persisted answer can reference a source chunk only once. Merge
    # adjacent verbatim lines, never splice separated passages together.
    grouped = {}
    for quote in quotes:
        span = next((s for s in source.spans if quote in s.excerpt), None)
        if span is None:
            return None
        grouped.setdefault(span.chunk_id, []).append(quote)
    passages = []
    for chunk_id, parts in grouped.items():
        excerpt = next(s.excerpt for s in source.spans if s.chunk_id == chunk_id)
        parts.sort(key=excerpt.index)
        passage = excerpt[excerpt.index(parts[0]):excerpt.index(parts[-1]) + len(parts[-1])]
        if [line.strip() for line in passage.splitlines() if line.strip()] != parts:
            return None
        passages.append(passage)
    return locale, fields, passages
