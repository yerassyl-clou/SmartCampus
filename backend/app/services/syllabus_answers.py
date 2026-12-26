"""Bilingual, extractive answers for course rules and assessment tables."""
from dataclasses import dataclass
from itertools import groupby
import re

from .chat_v2 import EMPTY
from .course_facts import CREDIT_QUESTION, credits, fact_fields, week_topics
from .course_overview import overview, overview_target
from .grading import exam_weight, grades
from .syllabus_evidence import References, contacts, passages, policy

# Identify independent requests. An instructor mentioned as the recipient
# of a phone/email question does not itself request the person's name.
INTENTS = {
    "duration": r"(?:сколько (?:времени|минут|часов)|длит|продолжительност|время на|how long|duration).{0,55}(?:экзам|финал|exam)|(?:экзам|exam).{0,40}(?:длит|минут|duration|how long)",
    "late": r"опоздан|опозда[тюе]|позж[еа]|просроч|после (?:срока|дедлайна)|не успе|сдать в срок|late (?:work|submi|assign)|submit.{0,25}late|miss.{0,15}deadline",
    "plagiarism": r"плагиат|списыва|списал|plagiari[sz]",
    "absence": r"пропу(?:ст|ск|щ)|прогул|не (?:ходить|посещать)|неявк|absen[ct]|miss.{0,12}(?:class|lesson)",
    "grading": (
        r"распредел\w*.{0,30}(?:балл|процент|оцен)|балл\w*.{0,26}(?:распредел|дают|получ|набрать|состо|начисл)"
        r"|\bразбал+овк\w*|по баллам|разбивк\w*.{0,20}(?:балл|процент)|оценива|оценк"
        r"|(?:вес|дол[яи])\b.{0,30}(?:работ|экзам|задан|аттест)|сколько (?:балл|процент)"
        r"|как (?:счит|вычисл|формир|рассчит|начисл).{0,30}(?:итог|результат|балл)"
        r"|(?:итогов|финальн|общ)\w*\s+(?:балл|отметк|результат)"
        r"|(?:из чего|как)\s+(?:складыва|состо|определ|выставл|высчит)\w*.{0,24}(?:балл|отметк)"
        r"|вклад.{0,32}(?:задани|работ|экзам|финал)|(?:весит|вес)\s+(?:финал|экзам)"
        r"|grading|evaluation (?:criteria|weight|breakdown)|(?:final|overall) (?:grade|score)|grade (?:breakdown|weight)"
        r"|(?:points|grades?).{0,15}distribut|assessment (?:criteria|weight|breakdown)"
    ),
    "instructor": (
        r"\bкто\b.{0,55}(?:вед[её]т|препод|лектор|чита|проводит|учит|обуча)"
        r"|(?:как зовут|имя|фамили[яю]|фио|назови(?:те)?|назвать)\b.{0,35}(?:препод|лектор|профессор|учител)"
        r"|(?:препод\w*|лектор\w*).{0,24}(?:зовут|фио)"
        r"|who (?:is |are )?.{0,35}(?:teach|instructor|professor|lecturer|runs)|instructor.s? name"
    ),
    "contact": r"контакт|связ[ьаи]|написать|писать|связат|почт|емейл|имейл|мейл|e-?mail|reach (?:him|her|the)|contact",
    "phone": r"телефон|позвони|звонить|мобильн|номер\w*\s+(?:преподавател|препода|лектора)|phone|call (?:him|her|the)",
}
PATTERNS = {key: re.compile(pattern, re.I) for key, pattern in INTENTS.items()}
CALCULATION = re.compile(r"итог|финальн\w*\s+оцен|складыва|формул|вы[сч]|счита|аттестац|calculat|final grade", re.I)
EXAM_WEIGHT = re.compile(
    r"(?:сколько (?:балл|процент)\w*|(?:сколько )?вес(?:ит)?|доля)\s+(?:(?:дают|весит)\s+)?(?:на |за |у )?"
    r"(?:(?:финальн|итогов|промежуточн)\w*\s+(?:и\s+)?){0,2}(?:экзам|финал(?:а|е|у)?\b)|"
    r"(?:how many (?:points|percent)|weight).{0,25}exam|exam.{0,16}(?:worth|weight)", re.I)
EXAM_KIND = re.compile(
    r"(?P<midterm>\bmid[ -]?term\b|промежуточн\w*|мидтерм)|\bfinal\b|финальн\w*|итогов\w*", re.I)
EXAM_NOUN = re.compile(
    r"\s+(?:(?:и|and)\s+(?:промежуточн\w*|финальн\w*|итогов\w*|mid[ -]?term|final)\s+)?(?:экзам|exam)", re.I)
OTHER = re.compile(r"стипенди|стоимост|сколько стоит|цена |парковк|столов|адрес (?:дома|прожив)|tuition|parking|cafeteria", re.I)
SCALE = re.compile(r"шкал|буквенн|letter grades?|grad(?:ing|e) scale", re.IGNORECASE)
MISSING = {
    "ects": ("количество кредитов ECTS", "the number of ECTS credits"),
    "credits": ("количество кредитов", "the number of course credits"),
    "overview": ("описание или цели этого курса", "a description or objectives for this course"),
    "grading": ("распределение баллов", "grade breakdown"),
    "exam_weight": ("вес экзамена", "exam weight"),
    "midterm_exam_weight": ("вес промежуточного экзамена", "midterm weight"),
    "midterm_duration": ("длительность промежуточного экзамена", "midterm duration"),
    "instructor": ("имя преподавателя", "instructor name"),
    "contact": ("контакт преподавателя", "instructor contact"),
    "phone": ("номер телефона", "phone number"),
    "duration": ("длительность экзамена", "exam duration"),
    "absence": ("правило о пропусках", "absence policy"),
    "late": ("правило о просрочке", "late work policy"),
    "plagiarism": ("последствия плагиата", "plagiarism policy"),
    "other": ("ответ на остальную часть вопроса", "the rest of the answer"),
}
STATE_TEXT = {
    "processing": {
        "ru": "Файл ещё обрабатывается. Дождитесь статуса «Готово».",
        "en": "The file is still being processed. Wait until it is ready.",
        "kk": "Файл әлі өңделуде. «Дайын» күйін күтіңіз.",
    },
    "failed": {
        "ru": "Не удалось прочитать файл. Проверьте его на странице курса.",
        "en": "The file could not be read. Check it on the course page.",
        "kk": "Файлды оқу мүмкін болмады. Курс бетінен тексеріңіз.",
    },
}


@dataclass(frozen=True)
class Plan:
    fields: tuple[str, ...]
    locale: str
    calculation: bool
    target: str = ""


def plan(question, locale):
    fields = []
    target = ""
    extra = False
    for clause in re.split(r"[?;!\n]+|(?:,|\sи|\sа|\sand)\s+(?=что|как|сколько|кто|когда|где|what|how|who|when|where)",
                           question, flags=re.I):
        if not clause.strip():
            continue
        selected = [key for key, regex in PATTERNS.items() if regex.search(clause)]
        selected.extend(fact_fields(clause))
        if "grading" in selected and SCALE.search(clause):
            selected.remove("grading")
        if not selected and (name := overview_target(clause)) is not None:
            selected.append("overview")
            target = name
        # "How many credits is the final exam worth?" asks for credits,
        # not grade points. Never report a percentage as this answer.
        if EXAM_WEIGHT.search(clause) and not CREDIT_QUESTION.search(clause):
            if "grading" in selected and not re.search(r"распредел|разбивк|разбал+овк|итогов\w+ оцен|breakdown", clause, re.I):
                selected.remove("grading")
            selected.append("exam_weight")
        elif "grading" in selected and any(k in selected for k in ("absence", "plagiarism", "late")):
            if not re.search(r"распредел|итогов|формул|breakdown|grading|final grade", clause, re.I):
                selected.remove("grading")
        if not selected and re.fullmatch(r"(?i)\s*(?:препод\w*|лектор|instructor|professor)\s*", clause):
            selected = ["instructor"]
        if not selected and len(clause.split()) > 1 and not re.fullmatch(
                r"(?i)\s*(?:привет|добрый день|спасибо|подскажите|пожалуйста)[ ,]*", clause):
            extra = True
        # A shared noun can refer to both exams. Keep qualifiers in this
        # clause, in order, and deduplicate fields across repeated questions.
        qualifiers = ["midterm_" if m["midterm"] else "" for m in EXAM_KIND.finditer(clause)
                      if EXAM_NOUN.match(clause, m.end()) or m[0].lower() == "мидтерм"]
        for key in selected:
            if key in ("duration", "exam_weight") and qualifiers:
                fields.extend(prefix + key for prefix in qualifiers)
            else:
                fields.append(key)
    if (fields and extra) or OTHER.search(question):
        fields.append("other")
    if re.search(r"[А-Яа-яЁё]{2}", question) and not re.search("[ӘәҒғҚқҢңӨөҰұҮүҺһІі]", question):
        locale = "ru"
    elif not re.search("[А-Яа-яЁё]", question) and re.search("[a-z]{2}", question, re.IGNORECASE):
        locale = "en"
    return Plan(tuple(dict.fromkeys(fields)), locale, bool(CALCULATION.search(question)), target)


def state_answer(states, locale):
    if "ready" in states:
        return None
    kind = "processing" if {"pending", "processing"} & states else "failed" if "failed" in states else None
    if kind:
        return dict(kind=kind, text=STATE_TEXT[kind][locale], citations=[], locale=locale)
    return None


@dataclass(frozen=True, slots=True)
class StructuredCoverage:
    covered: tuple[str, ...]
    missing: tuple[str, ...]
    conflicts: tuple[str, ...]
    incomplete: bool
    overflow: bool


def structured_answer(request, rows, states, *, course_title="", syllabus_ids=None):
    result, _ = structured_assessment(
        request, rows, states, course_title=course_title, syllabus_ids=syllabus_ids
    )
    return result


def structured_assessment(request, rows, states, *, course_title="", syllabus_ids=None):
    """Existing rendered answer plus independent machine-readable coverage."""
    locale = request.locale
    ru = locale == "ru"
    refs = References(rows)
    found = {}
    incomplete = False
    variants = {key: {} for key in ("grading", "exam_weight", "midterm_exam_weight") if key in request.fields}
    variants.update({key: {} for key in request.fields if key in ("credits", "ects") or key.startswith("week:")})
    profile = {"instructor", "contact", "phone"}.intersection(request.fields)
    best_profile = (0, False)
    # Select a whole instructor profile, never fill a missing address
    # with another document's contact details.
    for document_id, source in groupby(rows, lambda row: row["document_id"]):
        blocks = list(passages(source))
        if "overview" in request.fields:
            facts = overview(blocks, request.target, course_title, ru)
            if len(facts) > len(found.get("overview", [])):
                found["overview"] = facts
        for key, versions in variants.items():
            if (key in ("credits", "ects") or key.startswith("week:")) and syllabus_ids is not None and document_id not in syllabus_ids:
                continue
            if key == "grading":
                facts, complete = grades(blocks, ru, calculation=request.calculation)
                incomplete |= bool(facts) and not complete
            elif key in ("credits", "ects"):
                facts = credits(blocks, locale, ects_only=key == "ects")
                # Distinct metadata values in one syllabus must not be silently reconciled.
                for fact in facts:
                    versions.setdefault((fact.text.casefold(),), [fact])
                continue
            elif key.startswith("week:"):
                facts = week_topics(blocks, int(key.split(":")[1]))
            else:
                facts = exam_weight(blocks, ru, key.startswith("midterm_"))
            if facts:
                versions.setdefault(tuple(sorted(f.text for f in facts)), facts)
        if profile:
            candidate = dict(zip(("instructor", "contact", "phone"), contacts(blocks)))
            score = (sum(bool(candidate[key]) for key in profile), bool(candidate["instructor"]))
            if score > best_profile:
                found.update(candidate)
                best_profile = score
        for key in ("late", "duration", "midterm_duration", "plagiarism", "absence"):
            if key in request.fields and key not in found:
                fact = policy(blocks, key.removeprefix("midterm_"), ru, midterm=key.startswith("midterm_"))
                if fact:
                    found[key] = [fact]
    output = []
    missing = []
    covered_fields, missing_fields, conflicting_fields = [], [], []
    overflow = False
    for field in request.fields:
        versions = list(variants.get(field, {}).values())
        if len(versions) > 1:
            conflicting_fields.append(field)
            output.append("Данные в документах различаются. Уточните, какая версия действует." if ru else
                          "The documents differ. Please check which version applies.")
            for number, items in enumerate(versions, 1):
                marked_items = [refs.mark(item) for item in items]
                overflow |= not all(marked_items)
                if any(marked_items):
                    output.append(("Вариант " if ru else "Version ") + str(number))
                    output.extend(item for item in marked_items if item)
            continue
        facts = versions[0] if versions else found.get(field, [])
        if not facts:
            missing_fields.append(field)
            if field == "overview" and request.target:
                output.append("Не удалось подтвердить описание этого курса. Уточните название или выберите нужный курс."
                              if ru else "I could not verify this description. Check the title or select the course.")
                continue
            if field.startswith("week:"):
                number = field.split(":")[1]
                label = f"тему недели {number}" if ru else f"the topic for week {number}"
            else:
                label = MISSING[field][0 if ru else 1]
            if "midterm_" + field in request.fields:
                label = label.replace("экзамена", "итогового экзамена").replace("exam", "final exam")
            missing.append(label)
            continue
        complete_field = True
        for fact in facts:
            marked = refs.mark(fact)
            complete_field &= bool(marked)
            if not marked:
                overflow = True
            if marked:
                if field == "instructor":
                    marked = ("Преподаватель — " if ru else "Instructor — ") + marked
                if field == "contact":
                    marked = ("Почта — " if ru else "Email — ") + marked
                output.append(marked)
        if complete_field:
            covered_fields.append(field)
        else:
            missing_fields.append(field)
    if overflow:
        output.append("Часть ответа не показана из-за лимита цитат. Уточните вопрос." if ru else
                      "Some facts exceeded the citation limit. Please narrow your question.")
    if incomplete:
        output.append("Полной разбивки по видам работ в источнике нет." if ru else
                      "I could not verify a full breakdown by activity.")
    if missing:
        if syllabus_ids == set() and any(f in ("credits", "ects") or f.startswith("week:") for f in request.fields):
            output.append("Для этого вопроса загрузите документ с отметкой «Это силлабус»." if ru else
                          "For this question, upload a document marked as the syllabus.")
        if {"pending", "processing"} & states:
            output.append(STATE_TEXT["processing"][locale])
        elif "failed" in states:
            output.append(STATE_TEXT["failed"][locale])
        if rows:
            output.append(("В доступных источниках не удалось найти " if ru else
                           "I could not verify ") + ", ".join(missing) + ".")
    return (dict(kind="grounded" if refs.items else "insufficient", locale=locale,
                text="\n".join(output) or EMPTY[locale], citations=refs.items),
            StructuredCoverage(tuple(covered_fields), tuple(missing_fields),
                               tuple(conflicting_fields), incomplete, overflow))
