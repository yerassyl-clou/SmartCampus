"""Closed, local-only clause grammar. No provider or history authorization."""

import re
from unicodedata import normalize

from .local_natural_intents import natural_intent

_RULES = {
    "objective": (
        r"(?:(?:какая|какова|какие|каковы) )?(?:основн(?:ая|ые) )?цел[ьи] (?:этого )?(?:курса|дисциплины|предмета)",
        r"(?:для чего нужен (?:этот )?(?:предмет|курс)|зачем мы изучаем (?:эту дисциплину|этот курс))",
        r"(?:(?:what is|what are) (?:the )?)?(?:course (?:aims?|objectives?|goals?)|(?:aim|objective) of (?:this|the) course)",
        r"why do we study this (?:subject|course)",
        r"(?:курстың|пәннің) мақсаты(?: қандай)?",
    ),
    "outcomes": (
        r"чему меня научит (?:этот )?курс|что я должен знать после прохождения курса|какие (?:практические )?навыки (?:я|мы) (?:получу|получим|приобрету|приобретем|освою|освоим)",
        r"what will i learn|what are the learning outcomes",
        r"бұл пәннен не үйренемін|оқыту нәтижелері қандай",
    ),
    "attendance": (
        r"(?:(?:какие|каковы) )?(?:(?:правила|требования)(?: к| по)? посещаемости|правила посещения|(?:какая |минимальная |какая минимальная )?посещаемость(?: нужна)?)",
        r"сколько занятий можно пропустить|что будет(?: за пропуски| если (?:пропускать|пропустить) (?:пары|занятие|занятия|пару|лекцию))|нужно ли (?:посещать лекции|ходить на пары)",
        r"(?:(?:what is|what are) (?:the )?)?attend[ae]nce(?: policy| requirements)?",
        r"how many classes can i miss|is attendance mandatory|what happens if i miss classes",
        r"сабаққа қатысу талаптары(?: қандай)?",
    ),
    "assignments": (
        r"(?:какие (?:будут |есть )?)?задания(?: на семестр| (?:(?:мне|нам) )?(?:надо|необходимо|нужно) (?:выполнить|сдать))?",
        r"что (?:мне )?(?:надо|нужно) (?:сдать|сдавать)(?: по этому предмету)?|что нужно сделать за семестр",
        r"(?:(?:what|which) (?:are the )?)?assignments(?: are required| do i need to complete)?",
        r"(?:what are the )?deliverables|what coursework is required|required coursework",
        r"қандай тапсырмалар(?:ды орындау керек| бар)",
    ),
    "scale": (
        r"(?:что мне нужно сделать для получения|сколько баллов (?:нужно )?на|сколько нужно для|порог для|как получить) [aа]-?",
        r"как получить максимальную оценку|(?:какая )?шкала (?:оценок|оценивания)",
        r"what score (?:do i|i) need for an a-?|how (?:can|do) i get (?:an a-?|the highest grade)",
        r"[aа](?: бағасын)? алу үшін қанша балл керек",
    ),
    "overview": (
        r"(?:расскажи(?:те)? о курсе|опиши(?:те)? курс|что это за предмет|о чем (?:этот )?курс)",
        r"what is this course about",
    ),
    "grading": (
        r"(?:его )?разбалловк[аеу]|как он оценивается|систему оценивания|how is it graded|бағалау жүйесі(?: қандай)?",
    ),
    "midterm": (r"когда (?:будет )?мидтерм|мидтерм когда|when is the midterm",),
    "exam_date": (
        r"(?:когда (?:будет )?|на какой неделе )?(?:финал|финальный экзамен)",
        r"(?:when|which week) is the final exam(?:ination)?|емтихан қашан болады",
    ),
    "exam_weight": (
        r"сколько он весит|сколько весит финал|how much is the final exam worth",
    ),
    "deadlines": (
        r"какие (?:дедлайны(?: по предмету)?|сроки сдачи)|(?:what are the submission |their )deadlines|тапсырмаларды қашан тапсыру керек",
    ),
    "instructor": (r"кто преподаватель|who is the instructor",),
    "credits": (r"сколько кредитов|how many credits",),
}
_PATTERNS = {field: re.compile("|".join(forms)) for field, forms in _RULES.items()}


def student_plan(question, title):
    # The generic overview parser otherwise consumes the conjunction as a named course.
    checked = re.sub(r"\s+(?:и|and|және|мен)\s+", "? ", question, flags=re.IGNORECASE)
    if natural_intent(checked, title).blocked:
        return ()
    text = " ".join(normalize("NFKC", question).casefold().replace("ё", "е").split())
    text = re.sub(
        r"^(?:подскажите|подскажи|привет|please(?: tell me)?|сәлем)[, ]+", "", text
    )
    text = re.sub(r"[, ]+пожалуйста[?!.]*$", "", text).replace(", если", " если")
    # These requests need interpretation. Retain relevant evidence for
    # local-only/recovery, without inventing advice or ranking priorities.
    clause = text.strip(" .?!")
    if re.fullmatch(
        r"(?:(?:что (?:мне |нам )?(?:нужно|надо|стоит) (?:делать|сделать),? чтобы|как (?:мне |нам )?)"
        r" *получить (?:хорошую|высокую|отличную) оценку"
        r"|how (?:can|do) i (?:get|earn) a (?:good|high|great) grade)"
        r"(?: по (?:этому )?(?:курсу|предмету)| in this course)?", clause
    ):
        return ("assignments", "scale", "guidance")
    if re.fullmatch(
        r"(?:что (?:самое важное|важнее всего|главное) в (?:этом )?(?:силлабусе|курсе|предмете)"
        r"|what(?:'s| is) (?:the )?most important (?:thing )?in (?:this|the) (?:syllabus|course))", clause
    ):
        return ("overview", "assignments", "priorities")
    fields = []
    for part in re.split(r"[?!;,]+|\s+(?:and|и|және|мен)\s+", text.strip(" .?!")):
        part = part.strip(" .")
        field = next((k for k, p in _PATTERNS.items() if p.fullmatch(part)), None)
        if not field or part == "сколько он весит" and "exam_date" not in fields:
            return ()
        if field not in fields:
            fields.append(field)
    return tuple(fields) if len(fields) <= 6 else ()
