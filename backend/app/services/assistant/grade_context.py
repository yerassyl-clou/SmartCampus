"""Classify retained percentage rows without changing source text or offsets."""
import re
from unicodedata import normalize


def _key(text):
    return " ".join(normalize("NFKC", text).casefold().split()).strip(' .:;«»"“”')


_OWNER = re.compile(
    r"\b(?:weights?|percentages|figures|marks|(?:grading|grade|assessment|evaluation|weighting) "
    r"(?:table|matrix|scheme|criteria|breakdown|distribution|weights)) "
    r"(?:(?:only )?(?:belongs?|appl(?:y|ies)|refers?) (?:(?:only|exclusively) )?to|(?:are |is )?(?:specific|exclusive) to|(?:(?:is|are) )?(?:only )?for) "
    r"(?:(?:the )?(?:course|subject)[: ]+)?(.+)$|"
    r"\b(?:вес[аы]?|процент\w*|разбалловк\w*|(?:таблица|система|критерии) оцен\w*) "
    r"(?:относится к |относятся к |принадлежит |принадлежат |применяются только к |для )(?!(?:курс|дисциплин))(.+)$|"
    r"\b(?:вес[аы]?|процент\w*|разбалловк\w*|(?:таблица|система|критерии) оцен\w*) "
    r"(?:(?:применя\w*|относ(?:я|и)тся|принадлеж\w*) )?(?:только )?(?:в |к |для )?"
    r"(?:курс\w*|дисциплин\w*)[: ]+(.+)$|"
    r"\b(?:бағалар|пайыздар|салмақтар\w*|бағалау (?:кестесі|критерийлері|жүйесі|салмақтары)) "
    r"(?:тек )?(.+?) (?:пәніне|курсына) (?:тиесілі|қатысты|арналған|жатады)[.]?$")
_DENIAL = re.compile(
    r"\b(?:(?:do|does|are|is) not (?:apply|belong|count|contribute|affect|part of|used for)|"
    r"not (?:the |final |course )*(?:grade|grading|assessment)\b|"
    r"не (?:учитыва\w*|вход\w*|влия\w*|относ(?:я|и)тся|применя\w*|вес\w* оцен\w*)|"
    r"есептелмейді|ескерілмейді|қатысты емес|бағалау салмағы емес)\b")
# Withdrawals can follow the last row on a later page. Require an
# assessment reference so an obsolete textbook does not revoke a grade.
_GRADE_REF = re.compile(
    r"\b(?:weights?|percentages|figures|grading|assessment|grade|table|breakdown|"
    r"разбалловк\w*|вес[аы]?|оцен\w*|таблиц\w*|бағалау|кесте\w*|салмақ\w*|пайыз\w*)\b")
_RETIRED = re.compile(
    r"\b(?:obsolete|superseded|replaced|outdated|withdrawn|no longer (?:valid|current|applicable|used)|"
    r"old|previous|archived|устаре\w*|замен[её]н\w*|отмен[её]н\w*|утратил\w* силу|"
    r"ескір\w*|ауыстырыл\w*|күші жой\w*)\b")
_OTHER = re.compile(
    r"\b(?:work\s?load|(?:study|contact|teaching|credit) hours|time allocation|rubrics?|attendance (?:thresholds?|requirements?)$|"
    r"(?:ects|credits?) (?:distribution|allocation|breakdown|weights?|split|shares?)|(?:distribution|allocation) of credits|"
    r"(?:these|the above) (?:figures|percentages|values).{0,55}\b(?:hours|credits|ects)|"
    r"нагрузк\w*|распределение (?:кредитов|часов)|рубрик\w*|жүктеме\w*|кредиттер\w* бөл\w*|айдар\w*)\b")
_HEADING = re.compile(
    r"(?:(?:course|final|overall) )?(?:grading|assessment|evaluation|grade)"
    r"(?: (?:weights?|breakdown|criteria|components?|system|policy|parameters))?|"
    r"система оценивания|распределение баллов|веса оценивания|бағалау(?: жүйесі| салмақтары)?")
_BACK_REFERENCE = re.compile(
    r"\b(?:these|those|above|figures|percentages|represent|describe|refer to|эти|выше|процент\w*|"
    r"отражают|показывают|бұл|пайыз\w*|көрсетеді)\b")
_PERCENT = re.compile(r"\d\s*%")


def excluded_rows(lines, title, *, alive=None):
    """Resolve each table before selecting any quotes, including trailing notes.

    Page breaks and missing pages do not reset scope. A role heading starts a
    section, while explanatory prose can qualify the preceding group as well.
    """
    target = _key(title or "")
    excluded = set()
    group = []
    blocked = False
    pending = False
    previous = ""
    for index, raw in enumerate(lines):
        if alive is not None and not alive():
            break
        line = _key(raw)
        if not line:
            continue
        if _HEADING.fullmatch(line):
            group.clear()
            blocked = pending
            previous = ""
            continue
        # Stitch wrapped predicates, but never append a new row to an owner.
        context = (previous + " " + line).strip()
        owner = _OWNER.search(context)
        foreign = owner and _key(next(x for x in owner.groups() if x)) not in {
            target, "this course", "the current course", "the course", "осы пән"}
        other = _OTHER.search(line) or line in {"credits", "ects", "hours", "кредиты", "часы", "кредиттер"}
        denial = _DENIAL.search(context)
        retired = _RETIRED.search(context) and _GRADE_REF.search(context)
        if foreign or denial or other or retired:
            # A bare workload heading has forward scope. A note about
            # "these percentages" also reaches back to the previous rows.
            note = foreign or denial or retired or _BACK_REFERENCE.search(context)
            pending = bool(note and not group)
            if note:
                excluded.update(group)
            group.clear()
            blocked = True
        if _PERCENT.search(line) or re.search(r"\| *\d{1,3}(?:[.,]\d+)?$", line):
            pending = False
            if blocked:
                excluded.add(index)
            else:
                group.append(index)
            previous = ""
        else:
            previous = "" if owner or other or denial or retired else context[-240:]
    return excluded


def contradicted_grades(source, title, answer=None):
    """For a rendered answer check only its original source intervals."""
    lines = source.full_text.splitlines(keepends=True)
    blocked = excluded_rows(lines, title)
    if answer is None or not blocked:
        return bool(blocked)
    spans = {span.chunk_id: span for span in source.spans}
    ranges = [(spans[c.chunk_id].start + c.quote_start, spans[c.chunk_id].start + c.quote_end)
              for c in answer.citations]
    offset = 0
    for i, line in enumerate(lines):
        end = offset + len(line)
        if i in blocked and any(start < end and stop > offset for start, stop in ranges):
            return True
        offset = end
    return False
