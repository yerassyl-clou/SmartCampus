"""Extract common course facts without a model call. Preserve the original row and locator."""
import re

from .syllabus_evidence import Fact

CREDIT_QUESTION = re.compile(
    r"\b(?:сколько\s+(?:академических\s+)?кредит\w*|количество\s+кредит\w*"
    r"|how many\s+(?:course\s+|ects\s+)?credits?|how many ects|(?:number of |course )credits"
    r"|объ[её]м (?:этого )?курса в кредитах)"
    r"\b|\bқанша\s+кредит\b", re.I)
# Natural variants in the two supported classroom languages. Full-match the
# *whole* question for these forms: a transfer, exam or another course is not
# a request for the selected course's credit total.
KK_ECTS = re.compile(
    r"(?:(?:осы|бұл|осы бір)\s+)?(?:(?:пән|курс)(?:ге|ке|де|те|та|тың|дың|тің|нің|қа)?\s+)?"
    r"(?:қанша|неше)\s+(?:ects(?:\s*[-–]\s*|\s+))?кредит(?:і|ті|тен|ке|іне|інен|тік)?"
    r"(?:\s+(?:бар|керек|беріледі|тұрады|тең|қарастырылған|бөлінген))?", re.I)
EN_ECTS = re.compile(
    r"(?:(?:what(?:'s| is| are)|how many)\s+)?(?:the\s+)?"
    r"(?:(?:number|amount) of\s+)?(?:ects(?:\s+(?:credits?|value|points?|load|count))?"
    r"|(?:course\s+)?credits?\s*\(ects\))"
    r"(?:\s+(?:of|for|in|on|does|is|are|are awarded for|are assigned to)\s+"
    r"(?:(?:this|the|our)\s+)?(?:course|module|class)(?:\s+(?:worth|carry|award|offer|require))?)?", re.I)
KK_ECTS_FIRST = re.compile(
    r"(?:(?:осы|бұл)\s+)?(?:(?:пән(?:нің|ге|де)?|курс(?:тың|та|қа)?)\s+)?"
    r"ects(?:\s+кредит(?:і|тері|терінің|і?нің|тер)?|\s+кредиттер(?:інің|і)?)?"
    r"(?:\s+саны)?\s+(?:қанша|неше)", re.I)
CREDIT_OTHER = re.compile(
    r"prerequi|admission|graduat|transfer|other course|another course|foreign|external|assignment|"
    r"scholarship|semester total|предпосыл|предварител|поступлен|перезач|выпуск|внешн|"
    r"друг\w*\s+курс|(?:за|для)\s+(?:(?:это|этого)\s+)?(?:задани|лабораторн|лекци)|"
    r"нужно\s+(?:набрать|иметь)", re.I)
# Only answer course-level credit requests. Arbitrary tails ("for my internship",
# "does Biology award?") require their own evidence, not this course's total.
CREDIT_SCOPE = re.compile(
    r"(?:(?:у|для|за|в|по|на)\s+)?(?:(?:эт\w*|данн\w*|наш\w*)\s+)?"
    r"(?:курс\w*|дисциплин\w*|предмет\w*)?(?:\s+(?:всего|предусмотрено))?"
    r"|(?:(?:does|is|has|in|for|of|on)\s+)?(?:(?:this|the|our)\s+)?"
    r"(?:course|class|module)?(?:\s+(?:worth|carry|offer|give|have))?(?:\s+in total)?"
    r"|дают за (?:этот )?курс|(?:у\s+нас|всего|in total|worth)", re.I)
UNITS = r"(?:ECTS(?: credits?)?|credits?|кредит(?:а|ов|ы)?)"
COUNT = r"(\d{1,2}(?:[.,]\d{1,2})?)"
# A workload split or a separate catalog code may follow the explicit value.
TRAILER = r"(?:[ \t]*[,;]?[ \t]*\(?\d{1,2}/\d{1,2}/\d{1,2}\)?(?:[ \t]+course code[ \t]*[-:][ \t]*[A-Z0-9-]+)?)?"
CREDITS = re.compile(
    rf"^[ \t]*(?:(?:(?:course|academic|nu(?:m|in)ber of|volume of|total course)\s+)?{UNITS}"
    rf"|количество кредитов|объ[её]м кредитов)[ \t]*[:|=–—-][ \t]*{COUNT}(?:[ \t]+(?:{UNITS}))?"
    rf"{TRAILER}[ \t.]*$|^[ \t]*{COUNT}\s+{UNITS}[ \t.]*$", re.I)
# Labelled metadata only. Never equate generic institutional credits, credit
# hours or a percentage with ECTS; preserve exactly what the source says.
ECTS_METADATA = re.compile(
    r"[ \t]*(?:(?:course\s+)?(?:credits?|credit value|course load|workload|кредиты?|кредиттер|кредит саны)"
    r"\s*\(ECTS\)|(?:number of\s+)?ECTS(?:\s+(?:credits?|points?|кредиттер(?:і)?|кредит(?:і)?|кредит саны))?"
    r"|кредиттер саны\s*\(ECTS\))\s*[:=|–—-]\s*"
    r"(?P<value>\d{1,2}(?:[.,]\d{1,2})?)"
    r"(?:\s*ECTS(?:\s+credits?)?)?\s*[.]?", re.I)
# A cover paragraph can contain multiple sentences. Accept an explicit ECTS
# field on its own within that paragraph, but never fish through arbitrary
# prose or across a prerequisite, example, table cell, or other field.
COVER_PREFIX = re.compile(
    r"[ \t]*(?:(?:course|module)(?: name| title| code)?|title|semester)"
    r"\s*[:=–—-]\s*[^|:]+", re.I)
CLAUSE_END = re.compile(r"[.!?](?=[ \t]|$)|;")
# Only standalone lines in introductory course metadata are eligible, not
# e.g. a prerequisite's workload, an example or a minimum to graduate.
META_STOP = re.compile(r"^\s*(?:prerequisites?|corequisites?|course prerequisites?|admission requirements?|"
                       r"пререквизиты|предварительные требования|graduation requirements?)\s*(?:[:–—-].*)?$", re.I)

ORDINALS = (
    ("first", "перв"), ("second", "втор"), ("third", "треть"), ("fourth", "четв[её]рт"),
    ("fifth", "пят"), ("sixth", "шест"), ("seventh", "седьм"), ("eighth", "восьм"),
    ("ninth", "девят"), ("tenth", "десят"), ("eleventh", "одиннадцат"),
    ("twelfth", "двенадцат"), ("thirteenth", "тринадцат"), ("fourteenth", "четырнадцат"),
    ("fifteenth", "пятнадцат"), ("sixteenth", "шестнадцат"),
)
WEEK_WORD = r"(?:week|недел\w*|апта\w*)"
# Natural week references in Kazakh and English (including hyphenated нөмір).
BY_KK = re.compile(r"\b(?:([1-9]\d?)(?:[- ](?:ші|шы)|)(?:\s+|[-–])апта\w*|үшінші\s+апта\w*)\b", re.I)
BY_THREE = re.compile(r"\bweek\s+three\b", re.I)
NUMBER = r"([1-9]\d?)(?:-(?:й|я|ю|ая|ой|ую|ей|ші|шы)|st|nd|rd|th)?"
BY_NUMBER = re.compile(rf"\b(?:{WEEK_WORD}\s*[#№]?\s*{NUMBER}|{NUMBER}\s+{WEEK_WORD})\b", re.I)
BY_WORD = [(re.compile(rf"\b(?:{en}\s+week|{ru}\w*\s+недел\w*)\b", re.I), i)
           for i, (en, ru) in enumerate(ORDINALS, 1)]
TOPIC_QUERY = re.compile(r"\b(?:topic\w*|cover(?:ed)?|stud(?:y|ied)|learn(?:ed)?|тем[ауы]\b|теме\b|темы\b|"
                         r"проход\w*|прошл\w*|изуч\w*|тақырып\w*|что\s+(?:будет|на|во?\b))", re.I)
# After replacing the week reference, every remaining token must belong to a
# direct topic request. In particular, "NOT covered", rooms, instructors,
# grades and exam *dates* are different questions, even if they mention a topic.
TOPIC_TOKEN = re.compile(
    r"(?:what|which|topic|topics|is|are|was|were|do|did|does|will|be|it|covered?|stud(?:y|ied)|"
    r"learn(?:ed)?|taught|we|i|our|the|a|this|that|in|during|for|on|of|at|class|course|lesson|"
    r"please|tell|me|and|weekref|како[йеяю]|каки[ехйм]+|какая|какую|что|чему|тем[ауые]|темой|"
    r"изуча\w*|проход\w*|прошли|разбира\w*|рассматрива\w*|буде[мт]|был[оиа]?|мы|я|нам|мне|"
    r"на|по|об|в|во|за|для|у|курса?|курсе|дисциплин[ыеау]|предмет[ае]?|"
    r"этой|этого|нашем|нашего|пожалуйста|привет|подскажи(?:те)?|расскажи(?:те)?|и|"
    r"тақырып\w*|қандай|қай|не|өтіледі|қарастырылады|оқимыз|болады)", re.I)
NEGATED = re.compile(r"\b(?:не|not|never|except|исключ\w*|кроме)\b", re.I)

WEEK_COL = re.compile(r"(?:week|неделя|апта)(?:\s*(?:no\.?|number|#|№))?\.?$", re.I)
TOPIC_COL = re.compile(r"(?:topics?(?:\s+(?:of (?:the )?(?:lectures?|classes?)|covered))?"
                       r"|practical classes(?: \(format and delivery technologies of the practical class\))?|lecture topics?|тема(?: занятия| лекции)?|тақырып)\.?$", re.I)
TABLE = re.compile(r"^((?:table|page):\d+),row:\d+(?:,cell:\d+)?$")
EXPLICIT = re.compile(rf"^\s*{WEEK_WORD}\s+([1-9]\d?)\s*[:–—-]\s*"
                      r"(?:topic|lecture topic|тема|тақырып)\s*[:–—-]\s*(.{3,240})$", re.I)


def _scope_after_name(clause):
    # An explicit course name is not interchangeable with "this course". Our
    # metadata extractor only answers for the selected course and must not
    # satisfy a question about some named other course using its facts.
    return re.search(
        r"\b(?:курса?|курсу|курсе|дисциплина|дисциплины|дисциплине|course)"
        r"\s+(?!(?:worth|carry|have|give|offer|contain|in\s+total|and|и|всего|is|credits?|"
        r"предусмотрено|предусмотрены|дают)\b)[\w«\"]+", clause, re.I)


def fact_fields(clause):
    fields = []
    unsupported_scope = _scope_after_name(clause)
    normalized = " ".join(clause.casefold().split()).strip(" .,:!?")
    standalone = any(p.fullmatch(normalized) for p in (EN_ECTS, KK_ECTS, KK_ECTS_FIRST))
    credit = CREDIT_QUESTION.search(clause)
    if standalone:
        fields.append("ects" if "ects" in normalized else "credits")
    elif credit:
        tail = clause[credit.end():].strip(" .,:")
        if CREDIT_OTHER.search(clause) or unsupported_scope or not CREDIT_SCOPE.fullmatch(tail):
            fields.append("other")
        else:
            fields.append("ects" if re.search(r"\bECTS\b", clause, re.I) else "credits")
    if TOPIC_QUERY.search(clause):
        text = BY_THREE.sub(" weekref ", BY_KK.sub(" weekref ", clause))
        text = BY_NUMBER.sub(" weekref ", text)
        for ordinal, _ in BY_WORD:
            text = ordinal.sub(" weekref ", text)
        if "weekref" in text and (unsupported_scope or NEGATED.search(clause) or any(
                not TOPIC_TOKEN.fullmatch(w) for w in re.findall(r"\w+", text))):
            return fields + ["other"]
        numbers = [int(m[1] or m[2]) for m in BY_NUMBER.finditer(clause)]
        numbers += [n for pattern, n in BY_WORD if pattern.search(clause)]
        numbers += [int(m[1]) if m[1] else 3 for m in BY_KK.finditer(clause)]
        if BY_THREE.search(clause):
            numbers.append(3)
        # An interval or list must not silently become just its first week.
        if not re.search(r"\d\s*[-–—,&]\s*\d|weeks\b|недел[ия]\s+(?:с|со)\s+\d", clause, re.I):
            unique = list(dict.fromkeys(numbers))
            fields.extend(f"week:{n}" for n in unique[:4])
            if len(unique) > 4:
                fields.append("other")
    return fields


def _located_lines(part):
    for match in re.finditer(r"[^\r\n]+", part.text):
        yield match[0], match.span()


def _cover_ects(line, start):
    offset = 0
    for sep in [*CLAUSE_END.finditer(line), None]:
        end = sep.start() if sep else len(line)
        clause = line[offset:end].strip()
        hit = ECTS_METADATA.fullmatch(clause)
        if hit:
            left = offset + len(line[offset:end]) - len(line[offset:end].lstrip())
            yield hit["value"], (start + left, start + left + len(clause))
        elif not COVER_PREFIX.fullmatch(clause):
            break
        if sep:
            offset = sep.end()


def credits(blocks, locale, *, ects_only=False):
    """Trust labeled metadata only. Different stated values require disambiguation."""
    found = {}
    metadata = True

    def add(value, unit, part, span):
        if not ects_only or unit == "ECTS":
            label = {"ru": "Количество кредитов", "kk": "Кредит саны"}.get(locale, "Course credits")
            display = f"{label} (ECTS)" if unit == "ECTS" else label
            found.setdefault((value, unit), Fact(f"{display}: {value}", (part.excerpt(*span),)))

    for part in blocks:
        # Bare 'N credits' is a common cover-page convention. Restrict it
        # to the cover/opening paragraphs; don't lift it from later sections.
        match = re.fullmatch(r"paragraph:(\d+)|page:(\d+)", part.locator)
        on_cover = bool(match and (int(match[1]) <= 12 if match[1] else int(match[2]) == 1))
        for line, span in _located_lines(part):
            if META_STOP.fullmatch(line):
                metadata = False
            if not metadata:
                continue
            explicit = ECTS_METADATA.fullmatch(line)
            hit = CREDITS.fullmatch(line)
            if explicit or (hit and (hit[1] or on_cover)):
                value = explicit["value"] if explicit else hit[1] or hit[2]
                unit = "ECTS" if re.search(r"\bECTS\b", line, re.I) else "credits"
                add(value, unit, part, span)
            elif on_cover:
                for value, clause_span in _cover_ects(line, span[0]):
                    add(value, "ECTS", part, clause_span)
    return list(found.values())


# Native PDF text flattens a table into one or more chunks with no separators.
# Learn the calendar only from adjacent week *and* topic-column headings.
PDF_HEADER = re.compile(r"^\s*(?:week\b[^\n]{0,120}\n(?:[^\n]{0,120}\n){0,3}\s*(?:topic|topics)\b[^\n]{0,55}"
                        r"|course calendar\s*\nW\s*ee\s*k\s*\nClass work\b[\s\S]{0,190}?^Topic\s*$)", re.I | re.M)
PDF_END = re.compile(r"^\s*(?:references|literature|grading|assessment criteria|assessment policy|"
                     r"week\s+(?:[TS]+IS|assignments?|deadlines?)|prerequisites|bibliography|"
                     r"grading scale|total(?:\s+\d+)?|tasks)\s*[:.]?\s*$", re.I)
NUMBERED = re.compile(r"^\s*([1-9]\d?)\s+([^\d\W].{2,230})$", re.I)
DUP_WEEK = re.compile(r"^week\s*#?\s*([1-9]\d?)[.:]\s*(.+)$", re.I)


def _short_topic(topic):
    if len(topic) <= 240:
        return topic
    # Long Word cells often append the lesson plan. Preserve the first
    # complete topic sentence, not an invented summary or broken phrase.
    sentence = re.match(r"^.{3,235}?[.!?](?=\s+[A-ZА-ЯЁ]|$)", topic)
    return sentence[0] if sentence else ""


def week_topics(blocks, week):
    """Bind week and topic using headings in the very same table; never match an arbitrary row number."""
    columns = {}
    found = {}
    active_page = None
    page_header = None
    for part in blocks:
        table = TABLE.fullmatch(part.locator)
        if table and "|" in part.text:
            cells = [c.strip() for c in part.text.split("|")]
            wi = next((i for i, c in enumerate(cells) if WEEK_COL.fullmatch(c)), None)
            ti = next((i for i, c in enumerate(cells) if TOPIC_COL.fullmatch(c)), None)
            if wi is not None:
                if ti is not None:
                    columns[table[1]] = (wi, ti, part)
                else:
                    columns.pop(table[1], None)
                continue
            if table[1] not in columns:
                continue
            wi, ti, header = columns[table[1]]
            if max(wi, ti) >= len(cells) or not re.fullmatch(rf"(?:week\s+)?{week}[.]?", cells[wi], re.I):
                continue
            topic = _short_topic(cells[ti])
            if 3 <= len(topic) <= 240 and re.search(r"[^\W\d_]{2}", topic):
                found.setdefault(topic.casefold(), Fact(topic, (header, part)))
        else:
            # Plain PDFs may keep an explicit numbered topic, not a row.
            if part.locator != active_page:
                active_page, page_header = part.locator, None
            header_match = PDF_HEADER.search(part.text) if re.fullmatch(r"page:\d+", part.locator) else None
            lines = list(_located_lines(part))
            for idx, (line, span) in enumerate(lines):
                if header_match and span[0] >= header_match.end():
                    page_header = part.excerpt(*header_match.span())
                    header_match = None
                if PDF_END.fullmatch(line):
                    page_header = None
                if page_header and (item := NUMBERED.fullmatch(line)) and int(item[1]) == week:
                    topic = item[2]
                    dup = DUP_WEEK.match(topic)
                    if dup and int(dup[1]) != week:
                        continue
                    topic = re.sub(r"\s+\d+(?:\s+\d+){1,3}$", "", dup[2] if dup else topic).strip()
                    end = span[1]
                    if dup and idx + 1 < len(lines):
                        next_line, next_span = lines[idx + 1]
                        if re.match(r"^[^\W\d_][^:]{1,70}\s*\([^)]{1,20}\)\s*[-–]\s*(?:Part|Unit)\s+\d+$", next_line, re.I):
                            topic += " " + next_line.strip()
                            end = next_span[1]
                    found.setdefault(topic.casefold(), Fact(topic, (page_header, part.excerpt(span[0], end))))
                hit = EXPLICIT.fullmatch(line)
                if hit and int(hit[1]) == week:
                    topic = hit[2].strip()
                    found.setdefault(topic.casefold(), Fact(topic, (part.excerpt(*span),)))
    return list(found.values())
