"""Compose independent, literal answers inside one already locked syllabus.

No database access, provider admission or generated claims. Each field must
prove its own role. The history schema permits one exact interval per chunk.
"""

import re
from unicodedata import normalize

from .local_course_root import (
    _DESCRIPTION,
    _current_root,
    _key,
    _plain_body,
    catalogue_identity_conflict,
    local_table_grade_answer,
)
from .local_focus import (
    _APPENDIX,
    _LOCAL_OVERVIEW_TITLE,
    _NAMED_OVERVIEW,
    _SUBORDINATE_HEAD,
    _current_scope,
)
from .local_natural_answer import local_natural_answer, source_conflict
from .local_natural_intents import NaturalIntent, _normalize, natural_intent
from .validate import (
    _DATE,
    _date_key,
    _focused_stale_section,
    known_prompt_directive,
    local_course_overview_scope_quote_safe,
)

_SPLIT = re.compile(r"[?!;,\n]+|\s+(?:and|и|және|а также)\s+", re.IGNORECASE)
_OBJECTIVE = re.compile(
    r"(?:(?:explain|describe|what (?:is|are)) (?:the )?(?:course (?:objectives?|aims?|goals?)|"
    r"(?:objectives?|aims?|goals?) of (?:this|the) course)|"
    r"(?:(?:какая|какова|какие|каковы) )?цел[ьи] (?:этого )?(?:курса|предмета)|"
    r"(?:пәннің|курстың) мақсаты қандай)",
    re.IGNORECASE,
)
_EXTRA = {
    "grading": r"how is it (?:graded|assessed)|(?:the )?assessment criteria|как он оценивается|"
    r"бағалау жүйесі қандай|how much are they worth|сколько баллов я получу",
    "exam_date": r"when is (?:the )?final exam|когда (?:будет )?(?:финальный|итоговый) экзамен|"
    r"қорытынды емтихан қашан (?:болады|өтеді)",
    "exam_weight": r"how much is (?:the )?final exam worth|сколько баллов за экзамен|қанша балл береді",
    "exam_rules": r"(?:the )?final exam requirements|финальном экзамене|требования к экзамену",
    "instructor": r"who (?:teaches this course|is the instructor)|кто преподаватель|оқытушы кім",
    "contact": r"(?:what is )?(?:their|his|her) e-?mail|какая у (?:него|нее) почта|почта преподавателя",
    "credits": r"how many credits|сколько кредитов|қанша кредит",
    "assignments": r"что (?:мне )?нужно сдать|what assignments are required",
    "deadlines": r"олар қашан тапсырылады|когда их сдавать",
    "overview": r"расскажи о предмете|о чем курс",
}
_FIELDS = {k: re.compile(v, re.IGNORECASE) for k, v in _EXTRA.items()}
_NAMES = {
    "maximum": (
        "conditions for full marks",
        "условия получения максимального балла",
        "ең жоғары балл алу талаптары",
    ),
    "points": ("number of points", "количество баллов", "балл саны"),
    "criteria": ("detailed criteria", "подробные критерии", "нақты талаптар"),
    "objective": ("course objective", "цель курса", "пәннің мақсаты"),
    "overview": ("course description", "описание курса", "пән сипаттамасы"),
    "grading": ("grading breakdown", "разбалловка", "бағалау жүйесі"),
    "midterm": ("midterm date", "дата мидтерма", "аралық емтихан күні"),
    "exam_date": ("final exam date", "дата финального экзамена", "қорытынды емтихан күні"),
    "exam_weight": ("final exam weight", "вес экзамена", "емтиханның үлесі"),
    "exam_rules": ("final exam requirements", "требования к экзамену", "емтихан талаптары"),
    "assignments": ("assignments", "задания", "тапсырмалар"),
    "topics": ("topics", "темы", "тақырыптар"),
    "deadlines": ("deadlines", "сроки сдачи", "тапсыру мерзімдері"),
    "instructor": ("instructor", "преподаватель", "оқытушы"),
    "contact": ("instructor email", "почта преподавателя", "оқытушының поштасы"),
    "credits": ("credits", "кредиты", "кредиттер"),
}
_MISSING = ("Could not verify", "Не удалось подтвердить", "Расталмады")
_METADATA = {
    "instructor": re.compile(
        r"(?:instructor(?:s full name)?|преподаватель|оқытушы)\s*[:|]\s*"
        r"[^\W\d_]+(?:[ '-][^\W\d_]+){1,4}",
        re.IGNORECASE,
    ),
    "contact": re.compile(
        r"(?:instructor e-?mail|почта преподавателя|оқытушының поштасы)"
        r"\s*[:|]\s*[\w.+-]+@[\w.-]+\.[a-z]{2,}",
        re.IGNORECASE,
    ),
    "credits": re.compile(r"(?:course credits|credits|кредиты|кредиттер)\s*[:|]\s*[1-9]\d?", re.IGNORECASE),
    "criteria": re.compile(
        r"(?:course assessment criteria|критерии оценивания курса|пәннің бағалау критерийлері)"
        r"\s*[:|]\s*[^|]{5,450}",
        re.IGNORECASE,
    ),
    "maximum": re.compile(
        r"(?:full marks require|для максимального балла необходимо|ең жоғары балл үшін)"
        r"\s*[:|]?\s+[^|]{5,450}",
        re.IGNORECASE,
    ),
    "topics": re.compile(r"(?:course topics|темы курса|пән тақырыптары)\s*[:|]\s*[^|]{5,450}", re.IGNORECASE),
    "assignments": re.compile(
        r"(?:required assignments|обязательные задания|міндетті тапсырмалар)"
        r"\s*[:|]\s*[^|]{5,450}",
        re.IGNORECASE,
    ),
    "exam_rules": re.compile(
        r"(?:final exam requirements|требования к экзамену|емтихан талаптары)"
        r"\s*[:|]\s*[^|]{5,450}",
        re.IGNORECASE,
    ),
}
_EVENT = {
    "midterm": r"midterm(?: exam)?|мидтерм|аралық емтихан",
    "exam_date": r"final exam(?:ination)?|финальный экзамен|қорытынды емтихан",
    "deadlines": r"(?:[\w-]+ ){0,3}(?:project|assignment|report|lab|essay|жоба|проект)",
}
_CHANGE = re.compile(
    r"\b(?:cancel\w*|supersed\w*|replac\w*|reschedul\w*|provisional|withdrawn|"
    r"revised|postponed|moved|invalid|перенес\w*|отмен\w*|замен\w*|өзгер\w*|ауыст\w*)\b",
    re.IGNORECASE,
)
# A conflicting declaration can be split across rows and can follow
# intervening sections. Bind the qualifier to an assessment reference.
_QUALIFIER = (
    r"(?:new|revised|updated|alternative|corrected|former|prior|previous|illustrative|"
    r"unofficial|outdated|inactive|invalid|withdrawn|superseded|cancelled|deprecated|draft|"
    r"(?:an?|just|only) example|not for|does not|do not|not used|not valid|not applicable|"
    r"another|a different|belongs?|concerns?|relates? to|applies? to|intended for|assigned to)"
)
_ASSESSMENT = (
    r"(?:weights?|percentages?|figures|numbers|values?|split|tables?|grades?|grading|"
    r"assessment|breakdown|evaluation|distribution|allocations?)"
)
_GRADE_HOLD = re.compile(
    rf"\b{_QUALIFIER}\s+(?:(?:course|final|overall|assessment|grading) )?{_ASSESSMENT}\b|"
    rf"\b{_ASSESSMENT}\b[^.?!;]{{0,40}}\b{_QUALIFIER}\b|"
    r"\bproposed (?:grading|assessment|weights?|breakdown|table)\b|"
    r"\b(?:нов\w*|обновл\w*|стар\w*|предыдущ\w*|неактуальн\w*) (?:вес\w*|разбалловк\w*|таблиц\w*|оцен\w*)|"
    r"\b(?:жаңа|бұрынғы|өзгертілген) (?:бағалау|салмақ\w*|кесте\w*)|"
    r"\b(?:workload|effort allocation|rubric|hours allocation|учебн\w* нагрузк\w*|жүктеме\w*|"
    r"(?:these|those|table|weights?|figures|values?|percentages?|distribution|split|allocation) "
    r".{0,48}(?:study|credit|contact|teaching|class) (?:time|hours)|(?:time|credit) allocation|"
    r"(?:figures|percentages?|weights?|table|breakdown|split|values?) (?:above |below )?"
    r"(?:(?:are|is) )?(?:only )?(?:for|represent|reflect|refer|illustrative|an example|examples|outdated)|"
    r"(?:this|these|that|those|it) (?:is|are) (?:an? )?(?:only )?(?:examples?|sample|illustration)|"
    r"(?:previous|prior|archived|old) (?:term|semester|year|grade|assessment|version)|"
    r"(?:do|does) not (?:contribute|affect|belong)|no longer (?:applicable|used|current)|"
    r"(?:распределени\w*|таблиц\w*|разбалловк\w*|процент\w*|веса) .{0,55}"
    r"(?:пример\w*|друг\w*|час\w*|образ\w*|принадлеж\w*|относ\w*|нагрузк\w*)|"
    r"(?:пайыз\w*|бағалау|кесте\w*|салмақ\w*) .{0,55}(?:мысал\w*|тиесілі|үлгі\w*|сағат\w*)|"
    r"no longer valid|not (?:part of|used for|grade|counted)|obsolete|устарел\w*|ескір\w*|(?:do|does) not (?:count|apply)|"
    r"(?:weights?|figures|percentages?|table|breakdown) (?:apply|applies|belong\w*|refer\w*|are for|is for)|"
    r"(?:above|previous|preceding|earlier) (?:grading |assessment )?(?:table|weights?|percentages?)|"
    r"друг\w* дисциплин\w*|друг\w* курс\w*|басқа пән\w*|не учитыва\w*|есептелмей\w*)\b",
    re.IGNORECASE,
)
_BOUNDARY = re.compile(
    r"^(?:prerequisite course|prerequisites? *[:|] *(?!none[.]?$|n/a$)\w+|пререквизит\w*|"
    r"previous version|reference course|other course|другая дисциплина|басқа пән|"
    r"қосымша|үлгі|предыдущий семестр|алдыңғы семестр)\b",
    re.IGNORECASE,
)


_NAMED_DUE = re.compile(
    r'(?:когда (?:сдавать|сдать) [«"](?P<ru>[^»"]{3,70})[»"]|'
    r'[«"](?P<kk>[^»"]{3,70})[»"] қашан тапсыру керек)[?]?',
    re.IGNORECASE,
)
_ACTIVITY = re.compile(
    r"(?:[a-z-]+ ){1,3}(?:atlas|project|lab|assignment|report|journal|survey|essay|portfolio|notebook)",
    re.IGNORECASE,
)
_COURSE_HOLD = re.compile(
    r"\b(?:the |this )?(?:preceding |previous |above |following )?(?:paragraph|document|section|syllabus|material|text) "
    r"(?:belongs?|applies|is applicable|is assigned|is intended) (?:only |exclusively )?(?:to|for) "
    r"(?!(?:this|the current|our|the selected) course\b)|"
    r"\b(?:this (?:syllabus|document|material|course description)|these (?:materials|records)) "
    r"(?:is for|are for|is not|are not)|"
    r"\b(?:document|syllabus|paragraph|material|this text) (?:is )?(?:not applicable|no longer valid)|"
    r"\b(?:материал|абзац|силлабус) (?:не относится|не применяется)|\b(?:қатысы жоқ|"
    r"(?:all of )?the above (?:is|are|belongs?) (?:for|to) (?:a different|another|other) course|"
    r"(?:абзац|силлабус|материал) относится к (?:дисциплине|курсу)|"
    r"(?:ақпарат|мәтін|материал) .{1,60}пәніне (?:арналған|тиесілі)|"
    r"(?:this|it|that|the above) is not (?:the )?(?:current|applicable|valid) (?:version|syllabus|document)|"
    r"күшін жой\w*|к какому курсу|which course|unrelated course|another course only)\b|"
    r"(?:материал|информаци\w*|абзац|ақпарат\w*|мәтін\w*).{0,55}(?:чуж\w*|друг\w* курс\w*|басқа пән\w*)",
    re.IGNORECASE,
)


def disputed_document(source):
    """An explicit document restriction vetoes both publication and fallback."""
    prose = " ".join(normalize("NFKC", source.full_text).split())
    return bool(_COURSE_HOLD.search(prose))


def requested_fields(question, title):
    from .local_student_plan import student_plan
    return _legacy_fields(question, title) or student_plan(question, title)


def _legacy_fields(question, title):
    """Require whole clauses, including the target. A fragment never authorizes a send."""
    if natural_intent(question, title).blocked:
        return ()
    if _NAMED_DUE.fullmatch(question.strip()):
        return ("deadlines",)
    if re.fullmatch(
        r"(?:что мне нужно сделать,? чтобы получить максимальный балл|"
        r"как (?:набрать|получить) максимальный балл|how (?:do i|to) (?:get|earn) full marks)",
        _normalize(question),
    ):
        return ("grading", "maximum")
    fields = []
    for raw in _SPLIT.split(question):
        clause = _normalize(raw)
        if not clause or clause in {"подскажи", "пожалуйста", "please", "привет", "сәлем"}:
            continue
        if _OBJECTIVE.fullmatch(clause):
            name = "objective"
        else:
            name = next((k for k, rule in _FIELDS.items() if rule.fullmatch(clause)), None)
            if not name:
                intent = natural_intent(raw.strip(), title)
                if (
                    intent.blocked
                    or intent.unknown
                    or len(intent.fields) != 1
                    or intent.fields[0] not in _NAMES
                ):
                    return ()
                name = intent.fields[0]
        if name not in fields:
            fields.append(name)
        if clause in {"assessment criteria", "the assessment criteria"} and "criteria" not in fields:
            fields.append("criteria")
        if (
            clause in {"қанша балл береді", "сколько баллов за экзамен", "сколько баллов я получу"}
            and "points" not in fields
        ):
            fields.append("points")
    return tuple(fields) if 1 <= len(fields) <= 6 else ()


def _front(source, title):
    root = _current_root(source, title)
    lines = [
        (span, line.strip()) for span in source.spans for line in span.excerpt.splitlines() if line.strip()
    ]
    if not lines:
        return None
    # Exact title, optionally prefixed by the literal curriculum code.
    if root and root.name:
        name = re.sub(r"^[a-z]{2,10}[- ]?\d{2,5}[a-z]?\s+", "", _key(root.name))
        if _key(title) not in (name, _key(root.name)):
            return None
        start = root.anchor.refs[-1]["chunk_id"]
        begin = next(
            (
                i
                for i, (s, t) in enumerate(lines)
                if str(s.chunk_id) == str(start) and _key(root.name) in _key(t)
            ),
            None,
        )
        if begin is None:
            return None
        end = root.scope
    elif (label := _LOCAL_OVERVIEW_TITLE.fullmatch(lines[0][1])) and _key(label["title"] or "") == _key(title):
        # One PDF page can contain the title and several independent lines.
        end = _current_scope(source)
        if not end or source_conflict(source):
            return None
        begin = 0
    else:
        # Bare titles require a syllabus heading and an independent, named course predicate.
        begins = [
            i
            for i, (_, t) in enumerate(lines[:16])
            if i and _key(t) == _key(title) and _key(lines[i - 1][1]) == "syllabus"
        ]
        if len(begins) != 1 or source_conflict(source):
            return None
        begin, end = begins[0], len(source.full_text)
        if not any(
            (m := _NAMED_OVERVIEW.fullmatch(t)) and _key(m["name"]) == _key(title)
            for _, t in lines[begin + 1 : begin + 20]
        ):
            return None
    if any(_APPENDIX.match(t) or _BOUNDARY.match(t) for _, t in lines[:begin]):
        return None
    body = []
    for span, t in lines[begin + 1 :]:
        if (
            span.end > end
            or _APPENDIX.match(t)
            or _BOUNDARY.match(t)
            or _SUBORDINATE_HEAD.match(t)
            or _LOCAL_OVERVIEW_TITLE.fullmatch(t)
        ):
            break
        body.append((span, t))
    return body


# Reuse the C6 closed method grammar for unrelated course activities.
_METHOD_MOD = (
    r"(?:(?:controlled|repeated|comparative|standardized|standardised|paired|blind|"
    r"direct|experimental|laboratory|structured|individual|peer|practical|field|"
    r"systematic|manual|automated|calibrated|reference|baseline|independent|"
    r"(?:(?:independently|previously) )?(?:recorded|observed|measured)) ){0,4}"
)
_METHOD_NOUN = (
    r"(?:comparisons?|trials?|experiments?|measurements?|observations?|interviews?|"
    r"reviews?|tests?|surveys?|simulations?|benchmarks?|exercises?|workshops?)"
)
_EVIDENCE_NOUN = (
    r"(?:signals?|samples?|measurements?|standards?|responses?|observations?|"
    r"results?|predictions?|data|datasets?|readings?|records?|models?|benchmarks?)"
)
_EVIDENCE_NP = _METHOD_MOD + _EVIDENCE_NOUN
_METHOD_BODY = (
    r"(?:(?:through|using) " + _METHOD_MOD + _METHOD_NOUN + r"(?: (?:against|with|of) " + _EVIDENCE_NP + r")?|"
    r"by (?:comparing|recording|observing|analysing|analyzing|measuring) "
    + _EVIDENCE_NP
    + r"(?: (?:against|with) "
    + _EVIDENCE_NP
    + r")?)"
)
_SUBJECT = r"(?P<subject>[a-z]+(?:[ -][a-z]+){0,8})"
_PASSIVE_CLAUSE = re.compile(
    _SUBJECT + r" (?:is|are) (?P<verb>tested|evaluated|assessed|measured) " + _METHOD_BODY + r"\.",
    re.IGNORECASE | re.ASCII,
)
_ACTIVE_CLAUSE = re.compile(
    r"(?:students|we) (?P<verb>test|evaluate|assess|measure) " + _SUBJECT + r" " + _METHOD_BODY + r"\.",
    re.IGNORECASE | re.ASCII,
)


def _closed_deadline_context(lines):
    """A translated task name is not evidence for accepting free-form changes."""
    for span, text in lines:
        if span.locator.startswith("table:") and re.fullmatch(
            r"(?:course code|semester|term|assessment component|attendance|project|final exam|"
            r"midterm|assignments?|total|labs?|quizzes)\s*\|\s*"
            r"(?:weight \(%\)|[a-z]{2,8}[- ]?\d{2,5}|(?:fall|spring|summer|winter) \d{4}|\d{1,3}\s*%?)",
            text,
            re.IGNORECASE,
        ):
            continue
        if (heading := _DESCRIPTION.fullmatch(text)) and (not heading["body"] or _plain_body(heading["body"])):
            continue
        if _plain_body(text) or _ACTIVE_CLAUSE.fullmatch(text) or _PASSIVE_CLAUSE.fullmatch(text):
            continue
        if re.fullmatch(
            r"(?:the )?(?:[a-z-]+ ){0,3}(?:assignment|project|lab|survey|essay|report|"
            r"atlas|journal|notebook|portfolio) (?:is due on |deadline: ).{4,36}",
            text,
            re.IGNORECASE,
        ) and any(m.end() >= len(text.rstrip(".")) for m in _DATE.finditer(text)):
            continue
        return False
    return True


def _literal(field, lines, prose, title, target):
    if field in _EVENT:
        candidates = []
        if _CHANGE.search(prose) or re.search(
            r"\b(?:tentative|draft|unconfirmed|not confirmed|subject to|pending|не подтвержден\w*|"
            r"(?:all of )?the above (?:is|are|belongs?) (?:for|to) (?:a different|another|other) course|"
            r"(?:абзац|силлабус|материал) относится к (?:дисциплине|курсу)|"
            r"(?:ақпарат|мәтін|материал) .{1,60}пәніне (?:арналған|тиесілі)|"
            r"(?:this|it|that|the above) is not (?:the )?(?:current|applicable|valid) (?:version|syllabus|document)|"
            r"күшін жой\w*|расталмаған|отозван\w*)\b",
            prose,
            re.IGNORECASE,
        ):
            return []
        if target and (not _ACTIVITY.fullmatch(target) or prose.casefold().count(target.casefold()) != 1):
            return []
        for span, line in lines:
            if target:
                prefix = re.match(
                    rf"^(?:the )?{re.escape(target)} (?:is due on |deadline: )", line, re.IGNORECASE
                )
            elif field == "deadlines":
                prefix = re.match(
                    rf"^(?:{_EVENT[field]}) (?:is due (?:on|by) |deadline[:–—] )", line, re.IGNORECASE
                )
            else:
                prefix = re.match(
                    rf"^(?:{_EVENT[field]})\s*(?:date\s*)?(?:[:–—]|is on |is due on |deadline: )\s*",
                    line,
                    re.IGNORECASE,
                )
            if not prefix:
                if (
                    field != "deadlines"
                    and _DATE.search(line)
                    and re.search(_EVENT[field], line, re.IGNORECASE)
                ):
                    return []
                continue
            date = _DATE.fullmatch(line[prefix.end() :].rstrip("."))
            try:
                if not date or len(_date_key(date)) != 10:
                    return []
            except ValueError:
                return []
            candidates.append((span, line))
        return candidates if len(candidates) == 1 else []
    if field in _METADATA:
        if field == "contact" and sum(bool(_METADATA["instructor"].fullmatch(t)) for _, t in lines) != 1:
            return []
        hits = [(s, t) for s, t in lines if _METADATA[field].fullmatch(t)]
        return hits if len(hits) == 1 else []
    if field not in ("overview", "objective"):
        return []
    hits = []
    for i, (span, line) in enumerate(lines[:40]):
        heading = _DESCRIPTION.fullmatch(line)
        if not heading:
            continue
        label = line[: heading.start("body")] if heading["body"] else line
        goal = re.search(r"aim|objective|purpose|цел[ьи]|мақсат", label, re.IGNORECASE)
        proof = [(span, line)]
        body = heading["body"]
        if not body and i + 1 < len(lines):
            proof.append(lines[i + 1])
            body = lines[i + 1][1]
        if not body:
            continue
        named = _NAMED_OVERVIEW.fullmatch(body)
        # A duration qualifies the course, never an alternative subject name.
        titled = re.match(
            r"^The (?:\d{1,2}-week )?(.{2,100}?) course (?:introduces|covers|explores) ", body, re.IGNORECASE
        )
        if named or titled:
            if _key(named["name"] if named else titled[1]) != _key(title):
                continue
        elif not _plain_body(body):
            continue
        if field == "objective" and not (goal or re.search(r"\bcourse aims? to\b", body, re.IGNORECASE)):
            continue
        if field == "overview" and goal:
            continue
        hits.append(proof)
    return hits[0] if len(hits) == 1 else []


def _quote(answer, source, items):
    """Append exact quotes atomically. Never merge across intervening text."""
    text, cites = answer
    trial = list(items)
    remap = {}
    spans = {str(s.chunk_id): s for s in source.spans}
    for n, cite in enumerate(cites, 1):
        s = spans.get(cite["chunk_id"])
        quote = cite["quote"]
        if (
            not s
            or cite["document_id"] != str(source.document_id)
            or cite["page_or_section"] != s.locator
            or not 0 < len(quote) <= 800
            or s.excerpt.count(quote) != 1
            or not local_course_overview_scope_quote_safe(quote)
        ):
            return None
        if cite not in trial:
            existing = next((i for i, c in enumerate(trial) if c["chunk_id"] == cite["chunk_id"]), None)
            if existing is not None:
                old = trial[existing]["quote"]
                left, right = sorted((old, quote), key=s.excerpt.index)
                joint = s.excerpt[s.excerpt.index(left) : s.excerpt.index(right) + len(right)]
                # Same-page intervals may share a marker only when adjacent.
                if (
                    joint != left + "\n" + right
                    or len(joint) > 800
                    or not local_course_overview_scope_quote_safe(joint)
                ):
                    return None
                trial[existing] = dict(cite, quote=joint)
                remap[n] = existing + 1
                continue
            trial.append(cite)
        remap[n] = trial.index(cite) + 1
    if len(trial) > 32 or not cites or set(map(int, re.findall(r"\[(\d+)\]", text))) != set(remap):
        return None
    items[:] = trial
    return re.sub(r"\[(\d+)\]", lambda m: f"[{remap[int(m[1])]}]", text)


def _grade_proof(source, title, locale, lines):
    result, _ = local_natural_answer(source, NaturalIntent(("grading",)), locale, course_title=title)
    allowed = {str(s.chunk_id) for s, _ in lines}
    if result:
        # A grade renderer may resolve a different boundary from the
        # requested field. Require every role/value within both scopes.
        if all(c["chunk_id"] in allowed or _key(title) in _key(c["quote"]) for c in result["citations"]):
            return result
        return None
    # The existing table proof is independently bounded by the observed
    # course root. No excerpt from an excluded appendix may be published.
    if not any(_APPENDIX.match(t.strip()) for t in source.full_text.splitlines()):
        return None
    answer = local_table_grade_answer(source, locale, title)
    if answer is None:
        return None
    spans = {s.chunk_id: s for s in source.spans}
    cites = []
    for c in answer.citations:
        s = spans[c.chunk_id]
        quote = s.excerpt[c.quote_start : c.quote_end]
        if str(c.chunk_id) not in allowed and _key(title) not in _key(quote):
            return None
        cites.append(
            {
                "document_id": str(source.document_id),
                "chunk_id": str(c.chunk_id),
                "page_or_section": c.locator,
                "quote": quote,
            }
        )
    return {"text": answer.text, "citations": cites}


def compound_answer(source, question, locale, title):
    fields = _legacy_fields(question, title)
    due = _NAMED_DUE.fullmatch(question.strip())
    if not fields or not due and len(fields) < 2 and fields not in (("objective",), ("overview",)):
        return None
    if (
        source.coverage != "manifest_verified"
        or not title
        or catalogue_identity_conflict(source)
        or known_prompt_directive(normalize("NFKC", source.full_text))
    ):
        return None
    lines = _front(source, title)
    if not lines:
        return None
    prose = " ".join(normalize("NFKC", source.full_text).split()).replace("ё", "е")
    if _focused_stale_section(source.full_text):
        return None
    if source_conflict(source) and (
        len(fields) == 1 or not any(_APPENDIX.match(t.strip()) for t in source.full_text.splitlines())
    ):
        return None
    target = (due["ru"] or due["kk"]) if due else None
    if target and not _closed_deadline_context(lines):
        return None
    return compose_fields(source, fields, locale, title, lines, prose, target)


def compose_fields(source, fields, locale, title, lines, prose, target=None, excerpt=None):
    lang = ("en", "ru", "kk").index(locale)
    items, blocks, covered = [], [], []
    for field in fields:
        proof = _literal(field, lines, prose, title, target)
        block = None
        if field == "grading" and excerpt:
            block = _quote((excerpt["text"], excerpt["citations"]), source, items)
        elif proof:
            cites = [
                {
                    "document_id": str(source.document_id),
                    "chunk_id": str(s.chunk_id),
                    "page_or_section": s.locator,
                    "quote": t,
                }
                for s, t in proof
            ]
            text = " ".join(f"«{t}» [{n}]" for n, (_, t) in enumerate(proof, 1))
            block = _quote((text, cites), source, items)
        elif field in ("grading", "exam_weight") and not (_GRADE_HOLD.search(prose) or _CHANGE.search(prose)):
            result = _grade_proof(source, title, locale, lines)
            if result and (
                field == "grading"
                or re.search(r"final exam|итоговый экзамен|қорытынды емтихан", result["text"], re.IGNORECASE)
            ):
                block = _quote((result["text"], result["citations"]), source, items)
        if block:
            blocks.append(block)
            covered.append(field)
    if not blocks:
        return None
    missing = tuple(f for f in fields if f not in covered)
    if missing:
        blocks.append(_MISSING[lang] + ": " + ", ".join(_NAMES[k][lang] for k in missing) + ".")
    text = "\n\n".join(blocks)
    if len(text) > 9000:
        return None
    return (
        fields,
        tuple(covered),
        missing,
        {"kind": "grounded", "locale": locale, "text": text, "citations": items},
    )
