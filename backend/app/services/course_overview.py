"""Extract an overview from explicit sections of one authorized document."""
import re

from .syllabus_evidence import Fact, Passage

REQUEST = re.compile(
    r"\b(?:о\s+ч[её]м|что\s+(?:ты\s+|вы\s+)?зна(?:ешь|ете)\s+(?:об?|про)|"
    r"расскажи(?:те)?\s+(?:об?|про)|(?:что|какие темы)\s+изуча\w*\s+(?:на|в)|"
    r"обзор|описание|цели|темы|tell me about|what do you know about|(?:what is|what's)(?=.+\babout$)|"
    r"what (?:can|do) (?:i|we) learn in|course (?:description|overview)|learning outcomes)\s+(.+)$", re.IGNORECASE)
GENERIC = re.compile(
    r"^(?:(?:эт\w*|данн\w*|this|the|our)\s+)?(?:курс[еа]?|дисциплин[аыеу]|предмет[ае]?|course)\b\s*", re.IGNORECASE)
TITLE = re.compile(r"^(?:discipline|course(?: title| name)?|дисциплина|название курса)[ \t]*[:–—-][ \t]*(.+)$", re.IGNORECASE | re.MULTILINE)
HEADING = re.compile(
    r"^(?P<label>course (?:description|overview)|описание (?:курса|дисциплины)|"
    r"(?:course |learning )?(?:outcomes|objectives|aims(?: and objectives)?)|"
    r"цели (?:курса|дисциплины)|результаты обучения)[ \t]*(?:[:–—][ \t]*|$)", re.IGNORECASE | re.MULTILINE)
BOUNDARY = re.compile(
    r"^(?:[A-ZА-ЯЁ][A-ZА-ЯЁ &/-]{4,}(?=[:\n]|$)|(?i:(?:course |learning )?(?:description|outcomes|aims|objectives|"
    r"prerequisites|assessment|evaluation|grading|calendar|policy|schedule|literature|instructors?|"
    r"contacts?|e-?mail|syllabus|references|преподаватель|оценивание|литература|результаты обучения|"
    r"пререквизиты|распределение баллов|веса оценивания|система оценивания|"
    r"цели курса|требования)\b[^\n]{0,55}))[ \t]*[:–—]?", re.MULTILINE)


def overview_target(clause: str) -> str | None:
    """An empty target means the selected course. None means a different intent."""
    clause = clause.strip(" \t.,")
    if re.fullmatch(r"(?:course (?:description|overview)|learning outcomes)", clause, re.IGNORECASE):
        return ""
    # A finite verb phrase after "темы" is not a named course. Bind
    # only a complete selected-course clause, never strip a trailing name.
    if re.fullmatch(r"какие темы (?:мы )?(?:будем )?(?:изуча[а-яё]+|проход[а-яё]+)"
                    r" (?:на|в) (?:этом |нашем )?(?:курсе|предмете)", clause, re.I):
        return ""
    match = REQUEST.search(clause)
    if not match:
        return None
    target = re.sub(r"\s+about$", "", match[1], flags=re.IGNORECASE)
    # Keep ordinary questions about individual assignments in the existing search path.
    if (re.search(r"(?:расскажи(?:те)?|tell me)", match[0], re.IGNORECASE)
            and not GENERIC.match(target) and not re.fullmatch(r"[A-ZА-ЯЁ]{2,12}", target)):
        return None
    target = GENERIC.sub("", target).strip(" \t.,:«»\"")
    return target


def _matches(target: str, title: str) -> bool:
    def words(name):
        return re.findall(r"\w+", name.casefold())

    a, b = words(target), words(title)
    if not a or not b:
        return False
    if a == b:
        return True
    # Preserve a short leading initialism, e.g. AI System Design -> AISD.
    full, short = (a, b) if len(a) > len(b) else (b, a)
    if len(short) != 1 or len(full) < 2 or len(short[0]) < 2:
        return False
    initials = "".join(word[0] for word in full)
    return short[0] == initials or (len(full[0]) <= 3 and short[0] == full[0] + initials[1:])


def _sections(blocks: list[Passage]):
    for i, block in enumerate(blocks):
        if ",row:" in block.locator:
            continue
        for header in HEADING.finditer(block.text):
            label = header["label"].lower()
            kind = "description" if re.search("description|overview|описание", label) else (
                "outcomes" if re.search("outcomes|результаты", label) else "aims")
            part, start = block, header.end()
            if not block.text[start:].strip():
                # A DOCX heading often occupies its own paragraph.
                if i + 1 >= len(blocks) or ",row:" in blocks[i + 1].locator:
                    continue
                part, start = blocks[i + 1], 0
            stop = BOUNDARY.search(part.text, start)
            text = part.text[start:stop.start() if stop else None]
            if len(text.strip()) < 14 or "@" in text or "|" in text:
                continue
            yield kind, part.excerpt(start, start + len(text))


# Translate only terms actually present in the quoted section. Unknown
# subjects retain the original sentence under a localized label.
TERMS = {
    "project management": "управление проектами", "project initiation": "запуск проекта",
    "planning": "планирование", "risk management": "управление рисками",
    "stakeholder communication": "взаимодействие с заинтересованными сторонами",
    "team coordination": "координация работы команды", "project closure": "завершение проекта",
    "agile": "Agile", "scrum": "Scrum", "performance measurement": "оценка эффективности",
    "data analysis": "анализ данных", "visualization": "визуализация", "visualisation": "визуализация",
    "regression": "регрессия", "machine learning": "машинное обучение",
    "data structures": "структуры данных", "algorithms": "алгоритмы", "databases": "базы данных",
    "research methods": "методы исследования", "statistics": "статистика",
}
TERM = re.compile(r"\b(?:" + "|".join(TERMS) + r")\b", re.IGNORECASE)
LABELS = {
    "description": ("Описание курса", "Course description"),
    "outcomes": ("Результаты обучения", "Learning outcomes"),
    "aims": ("Цели курса", "Course objectives"),
}


def overview(blocks: list[Passage], target: str, course_title: str, ru: bool) -> list[Fact]:
    titles = [m[1].strip() for part in blocks for m in TITLE.finditer(part.text)]
    if target and not any(_matches(target, t) for t in titles or [course_title]):
        return []
    sections: dict[str, Passage] = {}
    for name, passage in _sections(blocks):
        sections.setdefault(name, passage)
    facts: list[Fact] = []
    mentioned: set[str] = set()
    for name in ("description", "outcomes", "aims"):
        if name not in sections or len(facts) >= 2:
            continue
        source = sections[name]
        text = " ".join(source.text.split())
        title = next((t for t in titles if t in text and len(t) <= 90), "")
        body = text.replace(title, "") if title else text
        terms = [term for term in dict.fromkeys(TERMS[m[0].lower()] for m in TERM.finditer(body))
                 if term not in mentioned]
        if ru and terms and not re.search(r"\b(?:no|not|never|exclud\w*|except|without|не|без|кроме)\b", text, re.IGNORECASE):
            topics = ", ".join(terms[:5])
            if len(terms) > 1:
                topics = " и ".join(topics.rsplit(", ", 1))
            mentioned.update(terms[:5])
            mentioned.update(TERMS[m[0].lower()] for m in TERM.finditer(title))
            lead = "В центре курса" if name == "description" else "Среди целей обучения"
            if name == "description" and title:
                lead += f" «{title}»"
            summary = f"{lead} — {topics}."
            if name == "outcomes" and re.search(r"\bapply\b", text, re.IGNORECASE) and all(
                    term.isascii() for term in terms[:5]):
                summary = f"Студенты учатся применять {topics}."
        else:
            sentence = re.split(r"(?<=[.!?])\s+(?=[A-ZА-ЯЁ])", text, maxsplit=1)[0]
            if len(sentence) > 320:
                sentence = sentence[:318].rsplit(" ", 1)[0] + "…"
            summary = f"{LABELS[name][0 if ru else 1]} — «{sentence}»"
        facts.append(Fact(summary, (source,)))
    return facts
