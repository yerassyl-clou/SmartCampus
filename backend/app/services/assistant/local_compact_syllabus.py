"""Local excerpts for short, fully classified syllabi with a bare course title."""
import re

from ..deadline_candidates import _calendar_matches
from . import validate as v
from .local_focus import _current_scope
from .local_natural_answer import source_conflict, text_identity_clear
from .local_natural_intents import _normalize, week_request
from .auto_common_intents import common_intent
from .local_final_exam_schedule import ambiguous_short_final, final_exam_schedule_intent
from .local_student_questions import student_field
from .prompt import resolve_effective_locale, response_language

# Only whole questions qualify. Never infer an assignment from a shared word.
_INTENTS = (
    ("en", "objective", r"what(?: is|['’]s) (?:the )?(?:main|primary) (?:aim|purpose|goal|objective) of (?:this|the) course"),
    ("ru", "objective", r"(?:какая|какова|в чем) (?:основная|главная) цель (?:этого )?(?:курса|предмета)"),
    ("kk", "objective", r"(?:осы |бұл )?(?:пәннің|курстың) негізгі мақсаты қандай"),
    ("ru", "objective", r"зачем (?:мы )?(?:вообще )?изучаем (?:этот )?(?:курс|предмет)"),
    ("ru", "overview", r"(?:в двух словах,? )?что (?:мы )?будем (?:проходить|изучать)"),
    ("ru", "overview", r"(?:расскажи(?:те)? (?:вкратце|кратко),? )?о чем (?:этот )?(?:курс|предмет)"),
    ("ru", "date", r"(?:а )?(?:финальный|итоговый) экзамен (?:у нас )?какого числа"),
    ("ru", "weight", r"(?:а )?сколько (?:процентов )?(?:дает|весит) (?:итоговый|финальный) экзамен"),
    ("ru", "weight", r"какой процент (?:итоговой )?оценки приходится на (?:итоговый|финальный) экзамен"),
    ("ru", "grading", r"как (?:делятся|распределяются) баллы(?: по курсу| между работами и экзаменом)?"),
    ("ru", "grading", r"(?:из чего складывается|как рассчитывается) (?:итоговая )?оценка(?: по курсу)?"),
    ("en", "objective", r"what should i be able to do by the end of (?:this|the) course"),
    ("en", "overview", r"(?:give me )?a (?:quick|short|brief) (?:rundown|overview) of (?:the|this) course"),
    ("en", "overview", r"what is (?:the|this) course about"),
    ("en", "date", r"what day is (?:our|the) final(?: exam)?(?: on)?"),
    ("en", "weight", r"how much of my grade comes from (?:the )?final exam"),
    ("en", "weight", r"what percentage of (?:my|the) (?:final )?grade is (?:the )?final exam(?: worth)?"),
    ("en", "grading", r"how is (?:my|the) (?:overall )?grade split(?: up)?"),
    ("en", "grading", r"how are (?:marks|points|grades) distributed(?: (?:across|in) (?:the|this) course)?"),
    ("en", "grading", r"(?:what is (?:the )?(?:grading|grade|assessment) breakdown|how is this course graded)"),
    ("kk", "objective", r"(?:бұл )?(?:пәнді|курсты) не үшін оқимыз"),
    ("kk", "overview", r"(?:курста|пәнде) не өтеміз(?:,? қысқаша айтып берші)?"),
    ("kk", "overview", r"(?:бұл |осы )?(?:пән|курс) (?:не туралы|туралы (?:қысқаша )?мәлімет бере аласың ба)"),
    ("kk", "date", r"қорытынды емтихан қай күні(?: болады| өтеді)?"),
    ("kk", "weight", r"(?:қорытынды )?емтиханның үлесі қанша(?: пайыз)?"),
    ("kk", "weight", r"(?:қорытынды )?емтихан (?:неше|қанша) пайыз(?:ды құрайды)?"),
    ("kk", "grading", r"(?:қорытынды )?баға қалай (?:бөлінеді|есептеледі)"),
)
# Implicit subjects are bound only inside the same question, never by
# reading a prior answer. Both fields still require independent evidence.
_SECOND = {
    ("en", "date"): ("weight", r"(?:what percentage is it worth|how much is it worth)"),
    ("ru", "date"): ("weight", r"сколько (?:процентов )?он (?:весит|дает)"),
    ("kk", "date"): ("weight", r"(?:оның )?үлесі қанша(?: пайыз)?"),
    ("ru", "due"): ("weight", r"сколько весит экзамен"),
    ("kk", "due"): ("date", r"емтихан қай күні"),
}
_WEEK_LINE = re.compile(
    r"(?:week|неделя) ([1-9]\d?)\s*[:|—–]\s*(?:(?:topic|тема)\s*:\s*)?[^|%\d]+"
    r"|([1-9]\d?)[- ]апта\s*[:|—–]\s*(?:тақырып\s*:\s*)?[^|%\d]+", re.I)
_NAMED = (
    ("en", "due", r"when (?:is|are) (?:the )?([\w -]+) due"),
    ("en", "due", r"what(?: is|['’]s) the (?:deadline|due date) for (?:the )?([\w -]+)"),
    ("ru", "due", r"когда (?:нужно )?(?:сдавать|сдать) ((?:отчет |проект )?«[^»]+»)"),
    ("kk", "due", r"([\w -]+?)(?:ді|ды|ті|ты|ні|ны) қашан (?:тапсырамыз|тапсыру керек)"),
    ("en", "due", r"when (?:do i need to turn in|must i submit) (?:the )?([\w -]+)"),
    ("ru", "due", r"до какого числа (?:нужно )?сдать ((?:отчет |проект )?«[^»]+»)"),
    ("ru", "due", r"(?:когда |какой )?(?:крайний )?срок сдачи ((?:отчета|проекта) «[^»]+»)"),
    ("kk", "due", r"([\w -]+?)(?:ді|ды|ті|ты|ні|ны) қай күнге дейін тапсырамыз"),
    ("kk", "due", r"«([\w -]+)» жобасын қашан (?:тапсырамыз|тапсыру керек)"),
)
_EXAM = r"(?:final exam|итоговый экзамен|финальный экзамен|қорытынды емтихан)"
_SPLIT = r"\s*(?:[|:—–])\s*"
_UNSAFE = re.compile(r"\b(?:archiv\w*|old|previous|other|draft|sample|example|cancel\w*|reschedul\w*|"
                     r"архив\w*|прошл\w*|пример\w*|друг\w*|отмен\w*|перен\w*|бұрынғы|ескі|басқа|үлгі|кейінге)\b", re.I)


def _intent(question, ui_locale):
    if len(question) > 300 or v.known_prompt_directive(question) or not v._safe_quote_for_text(question):
        return None
    explicit, phrase = response_language(question)
    query = _normalize(phrase)
    # Try the complete question first, including names containing "and".
    single = _single(query, ui_locale)
    if single:
        lang, field, name = single
        return explicit or lang, [field], name
    parts = re.split(r" (?:and|и|және) ", query)
    if len(parts) != 2:
        return None
    first = _single(parts[0], ui_locale)
    if not first:
        return None
    lang, field, name = first
    follow = _SECOND.get((lang, field))
    if follow and re.fullmatch(follow[1], parts[1]):
        return explicit or lang, [field, follow[0]], name
    second = _single(parts[1], ui_locale)
    if second and second[0] == lang and second[1] != field:
        return explicit or lang, [field, second[1]], name or second[2]
    return None


def _single(query, ui_locale):
    if not query or len(query) > 300:
        return None
    for lang, field, pattern in _INTENTS + _NAMED:
        if match := re.fullmatch(pattern, query):
            return lang, field, match[1] if match.groups() else None
    if week := week_request(query):
        lang, number = week
        if 1 <= number <= 52:
            return lang, f"week:{number}", None
    # Reuse only whole-question grammars, never a partial intent or
    # guessed subject. A calendar date cannot answer a week request.
    locale = resolve_effective_locale(query, ui_locale)
    if final_exam_schedule_intent(query) in ("when", "date", "short"):
        return locale, "date", None
    field = student_field(query)
    if field in ("exam_weight", "objective"):
        return locale, ("weight" if field == "exam_weight" else field), None
    common = common_intent(query)
    if common and common.topic in ("objective", "grading"):
        return common.language, common.topic, None
    return None


def _label(value):
    # Greetings are meaningful in a source label, even when the question
    # normalizer would strip them from the start of an utterance.
    label = " ".join(value.casefold().replace("ё", "е").split())
    return re.sub(r"^(отчет|проект)а (?=«)", r"\1 ", label)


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
    for pattern in (r"([\w -]+?) deadline\s*[:—–]",
                    r"(?:крайний )?срок сдачи ((?:отч[её]та|проекта) «[\w -]+»)\s*[:—–]",
                    r"«([\w -]+)» жобасын тапсыру мерзімі\s*[:—–]",
                    r"((?:отч[её]т|проект) «[\w -]+») сдайте до",
                    r"«([\w -]+)» тапсырмасының соңғы мерзімі\s*[—:–]",
                    r"([\w -]+)\s*\|" if table else r"(?!)"):
        if match := re.fullmatch(pattern, prefix, re.I):
            if re.search(r"\b(?:exam\w*|экзамен\w*|емтихан\w*)\b", match[1], re.I):
                return None
            return "due", _label(match[1])
    return None


class ConflictingExamDates(Exception):
    """Two current declarations in the same verified compact course."""


def _classify(lines):
    """Reject unknown sections, repeated facts, unbalanced weights and competing dates."""
    facts = {}
    grades = {}
    assignments = {}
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
            label = _label(row[1])
            if label in grades or re.search(
                    r"\b(?:total|итого|барлығы|шегі|threshold|bonus|бонус|minimum|requirement\w*|"
                    r"required|порог\w*|требован\w*|тала[бп]\w*)\b", label):
                return None
            grades[label] = int(row[2]), line
            if re.fullmatch(_EXAM, label):
                if "weight" in facts:
                    return None
                facts["weight"] = [line]
            elif re.search(r"exam|экзамен|емтихан", label):
                return None
            continue
        if re.fullmatch(r"grading breakdown|course grading|оценивание|распределение баллов|бағалау жүйесі", line, re.I):
            grading = True
            continue
        if not table and re.fullmatch(r"assignment\s*\|\s*due date", line, re.I):
            table = True
            continue
        week = _WEEK_LINE.fullmatch(line)
        if week:
            number = int(week[1] or week[2])
            if number > 52 or re.search(r"\b(?:exam\w*|экзамен\w*|емтихан\w*|midterm|final|deadline)\b", line, re.I):
                return None
            key = f"week:{number}"
        elif re.fullmatch(r"(?:(?:learning|course) objectives?|цель курса|(?:курстың|пәннің) мақсаты)" + _SPLIT + r"[^|%\d]+", line, re.I):
            key = "objective"
        elif re.fullmatch(r"(?:course (?:overview|description)|(?:темы|описание) курса|курс мазмұны|(?:пәннің|курстың) сипаттамасы)" + _SPLIT + r"[^|%\d]+", line, re.I):
            key = "overview"
        else:
            dated = _date_field(line, table)
            if not dated:
                return None
            key, name = dated
            if name:
                if name in assignments:
                    return None
                assignments[name] = line
                continue
        table = False
        if key in facts:
            if key == "date" and _calendar_matches(facts[key][0])[0][2] != _calendar_matches(line)[0][2]:
                raise ConflictingExamDates
            return None
        facts[key] = [line]
    if grading:
        if len(grades) < 2 or sum(value for value, _ in grades.values()) != 100:
            return None
        facts["grading"] = [line for _, line in grades.values()]
    return facts, assignments


class AmbiguousComponent(Exception):
    """A comparison names a role with multiple possible component rows."""


def _grade_subset(question, rows):
    """Project explicit subjects onto distinct verified rows, without totals."""
    from .task_evidence import _subjects, task
    request = task(question)
    if (not rows or request.weeks or request.measures - {"points", "percent"}
            or not (request.comparison or "percent" in request.measures)
            or v._flags(question) or re.search(r'[«“"0-9]', question)
            or re.search(r"\b(?:other|another|except|not|кроме|басқа|емес)\b", question, re.I)):
        return ()
    chosen = {}
    for row in rows:
        label = _label(re.split(_SPLIT, row, maxsplit=1)[0])
        keys = _subjects(label) & request.subjects
        if not keys and re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", _label(question)):
            keys = {label}
        for key in keys:
            if key in chosen:
                if request.comparison and len(request.subjects) > 1:
                    raise AmbiguousComponent
                return ()
            chosen[key] = row
    if not request.subjects <= chosen.keys() or not 2 <= len(set(chosen.values())) <= 3:
        return ()
    return list(dict.fromkeys(chosen.values()))


def compact_excerpts(source, title, question, ui_locale):
    if source.coverage != "manifest_verified" or source.utf8_bytes > 8192:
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
    intent = _intent(question, ui_locale)
    if not intent:
        from .local_natural_intents import natural_intent
        if natural_intent(question, title).blocked or _UNSAFE.search(question):
            return None
    # An exact term column is metadata only on the already matched first
    # line. Inspect every other line unchanged for a second course identity.
    root = re.split(r"\s*[|•]", lines[0], maxsplit=1)[0]
    if not text_identity_clear("\n".join([root, *lines[1:]]), root):
        return None
    try:
        parsed = _classify(lines[1:])
    except ConflictingExamDates:
        if intent and "date" in intent[1]:
            raise
        return None
    if not parsed:
        return None
    facts, assignments = parsed
    if intent:
        locale, fields, name = intent
    else:
        from .task_evidence import compact_plan
        query = response_language(question)[1]
        subset = _grade_subset(query, facts.get("grading"))
        if subset:
            facts["grading"] = subset
        planned = (["grading"], None) if subset else compact_plan(query, assignments)
        if not planned:
            return None
        fields, name = planned
        locale = resolve_effective_locale(question, ui_locale)
    if "date" in fields and final_exam_schedule_intent(question) == "short" and ambiguous_short_final(source):
        return None
    if name:
        name = _label(name)
        # Preserve an explicit report/project qualifier. A short quoted
        # name must identify exactly one assignment across all rows.
        matches = [line for label, line in assignments.items()
                   if label == name or ("«" in label and label.split("«", 1)[1].rstrip("»") == name.strip("«»"))]
        if len(matches) != 1:
            return None
        facts["due"] = matches
    if any(key not in facts for key in fields):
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
    return locale, fields, passages, bool(intent)


def section_excerpts(source, title, question, locale):
    """Local-only projection for a selected current syllabus with extra prose.

    No new dispatch path. Require a unique row per requested event and
    measurement, preserving a separate citation per source span.
    """
    from .claim_binding import inventory
    from .local_natural_intents import natural_intent
    from .source_veto import source_veto
    from .task_evidence import task, _subjects, _named_rows, _coverage, _TOPICS
    # An interrogative with a finite predicate and a demonstrative
    # classroom adjunct has no free slot for a named course. This
    # distinction is local only and cannot authorize a provider.
    topic = _TOPICS.search(question) and re.fullmatch(
        r"(?:какие|что за) [а-яё]+ (?:мы )?[а-яё]+(?:ут|ют|ат|ят|ем|им) "
        r"(?:в|на) (?:наши|эти|наших|этих) (?:заняти[яй]|лекции|семинары|занятиях|лекциях|семинарах)[?.! ]*",
        question, re.I)
    if not topic and final_exam_schedule_intent(question) != "blocked":
        return None
    lines = source.full_text.splitlines()
    if (not title or not lines or lines[0].strip() != title.strip()
            or not v._safe_quote_for_text(question) or v.known_prompt_directive(question)
            or v._flags(question) - {"before", "mandatory"} or _UNSAFE.search(question)
            or re.search(r'["«»“”0-9]|\b(?:group\w*|section|retake|resit|midterm|room|time|'
                         r'групп\w*|пересда\w*|время|аудитори\w*|қайта|топ\w*|сағат)\b', question, re.I)
            or not text_identity_clear(source.full_text, title) or source_veto(source, question)):
        return None
    request = task(question)
    if not topic and (natural_intent(question, title).blocked or request.weeks
                      or "date" not in request.measures or "final" not in request.subjects
                      or not v._ALIASES["exam"].search(question)):
        return None
    index = tuple(inventory(source).values())
    if not index:
        return None
    if topic:
        groups = [[f for f in index if f.kind == "overview"]]
    else:
        if (request.measures - {"date", "percent"} or
                any(v._ALIASES["exam"].search(line) and v._DATE.search(line)
                    and not any(f.kind == "date" and f.row == line.strip() for f in index)
                    for line in lines)):
            return None
        groups = [[f for f in index if f.kind == "date"]]
        if "percent" in request.measures:
            groups.append([f for f in index if f.kind == "percent" and "final" in _subjects(f.row)])
        for subject in sorted((request.subjects - {"final"}) | _named_rows(question, source)):
            groups.append([f for f in index if f.kind == "due"
                           and (subject in _subjects(f.row) or subject == f.subject)])
    if any(len(group) != 1 for group in groups):
        return None
    selected = sorted((group[0] for group in groups), key=lambda f: source.full_text.index(f.row))
    quotes = [f.row for f in selected]
    spans = [s.chunk_id for quote in quotes for s in source.spans if quote in s.excerpt]
    if (len(spans) != len(quotes) or len(set(spans)) != len(spans)
            or _coverage(question, source, locale, "\n".join(quotes), quotes) is not True):
        return None
    return locale, ["weight" if f.kind == "percent" else f.kind for f in selected], quotes, True
