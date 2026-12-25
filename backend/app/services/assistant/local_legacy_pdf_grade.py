"""Literal partial for the old, positively bounded PDF assessment layout.

No legacy grade-parser changes, overall-grade inference, OCR column pairing,
or external eligibility. Only a single selected verified manifest and an
exact two-page cover/assessment layout can enter this fallback.
"""
from decimal import Decimal
import re
from unicodedata import normalize

from . import validate as v
from .context import FullSyllabusContext
from .local_course_root import (
    _current_root, _emit, _blocked_grade_section, _adjacent_grade_role_conflict,
    _safe_component_label, _GRADE_ROW_BAD, _UNTITLED_SYLLABUS, _plain_body,
    _task_table_role,
)
from .local_current_percentage import _positive_course_start, _structural_lines
from .local_focus import _current_scope, _rows
from .local_natural_answer import source_conflict, broad_identity_clear
from ..grading import _GRADE_LABELS, _grade_label, NUMBER
from ..deadline_candidates import _calendar_matches
from ..syllabus_evidence import passages

_PAGE = re.compile(r"page:([1-9][0-9]{0,5})(?:,row:([1-9][0-9]{0,5}))?")
_GRADE = re.compile(r"(?:оценивание|assessment|grading|evaluation|бағалау)\s*[:.]?", re.I)
_COMPONENT = r"(?:компонент(?:ы)?|component(?:s)?|құрамдас(?:тар)?)"
_WEIGHT = r"(?:вес(?:а)?|weight(?:s)?|салмақ(?:тар)?)"
_COLUMNS = re.compile(rf"{_COMPONENT}\s+{_WEIGHT}", re.I)
_COMPONENT_HEAD = re.compile(_COMPONENT, re.I)
_WEIGHT_HEAD = re.compile(_WEIGHT, re.I)
_PAIRED = re.compile(rf"(?P<label>[^|\r\n]{{2,105}}?)\s+(?P<value>{NUMBER})\s*%")
_VALUE = re.compile(rf"(?P<value>{NUMBER})\s*%")
# Only a positively worded exam-admission threshold, not an assessment
# component or a generic percentage. It is never included in any reference.
_ELIGIBILITY = re.compile(
    rf"(?:допуск к экзамену:\s*посещаемость более|exam admission:\s*attendance (?:above|more than))\s+"
    rf"(?P<value>{NUMBER})\s*%[.]?", re.I
)
# Only a positively declared submission page may follow this narrowly
# proved legacy layout. Later old/reference/role notes are not silently
# ignored, even after intervening innocuous headings.
_SUBMISSION = re.compile(r"(?:сдача|submission(?:s)?|deadlines?|тапсыру)\s*[:.]?", re.I)
_DUE_PREFIX = re.compile(r"[^\W\d_]+(?:[ -][^\W\d_]+){0,7}\s*:\s*(?:до|не позднее|due(?: on)?)\s+", re.I)
_DUE_SUFFIX = re.compile(r"\s*[,.]?\s*(?:[0-9]{1,2}:[0-9]{2}(?:\s+(?:по Алматы|Almaty time|Asia/Almaty))?)?\s*[.]?\s*", re.I)
_ABOUT = re.compile(r"(?:о курсе|about (?:the|this) course|course description|пән туралы)\s*[:.]?", re.I)
_STUDENT_PROSE = re.compile(
    r"(?:студенты\s+(?:сравнива\w*|изуча\w*|стро\w*|разрабатыва\w*|анализиру\w*|проверя\w*|"
    r"исследу\w*|созда\w*)|students\s+(?:compare|study|build|develop|analy[sz]e|test|evaluate|create))\b",
    re.I
)
# Exact visible Latin OCR homoglyphs only in the second (Latin) half of a
# bilingual cover title. Used as an additional consistency veto, never to
# rewrite a quote, establish named identity or grant external eligibility.
_VISUAL_LATIN = str.maketrans("АВЕКМНОРСТХаеорсх", "ABEKMHOPCTXaeopcx")
_NONCURRENT = re.compile(
    r"\b(?:reference materials?|for reference|historical material(?:s)?|historical syllabus|previous course|"
    r"example(?:s)?|sample(?:s)?|archive(?:d)?|obsolete|(?:prior|previous|last) semester|для справки|справочн\w*|историческ\w*|"
    r"пример\w*|образец|образцы|архив\w*|(?:прошл\w*|предыдущ\w*) семестр\w*|үлгі\w*|мысал\w*|анықтама\w*|тарихи)\b", re.I
)

# The cover is a proof of current course context, not authorization to
# treat a grading table that students study as this course's own weights.
# Detect an assessment-artifact relationship, independent of whether the
# document describes a prior year/semester in a noun phrase or in prose.
_GRADE_OBJECT = re.compile(
    r"\b(?:grad(?:e|es|ing)|assessment|weights?|rubrics?|marking|оцениван\w*|оценк\w*|"
    r"разбалл\w*|балл\w*|вес(?:а|ов|ам|ами)?|рубри\w*|бағала\w*|салмақ\w*|ұпай\w*)\b",re.I
)
_TABLE_OBJECT = re.compile(
    r"\b(?:tables?|matrices|matrix|columns?|schemes?|breakdown|rubrics?|таблиц\w*|матриц\w*|"
    r"столбц\w*|схем\w*|распределени\w*|разбалл\w*|рубри\w*|кесте\w*|баған\w*)\b",re.I
)
_DIRECTED_TABLE = re.compile(
    r"\b(?:(?:following|next|preceding|above|below|this|given|следующ\w*|предыдущ\w*|данн\w*|"
    r"эт[аоу]|келесі|алдыңғы|төмендегі|жоғарыдағы|осы)\s+(?:\w+\s+){0,3}"
    r"(?:tables?|таблиц\w*|матриц\w*|кесте\w*)|"
    r"(?:tables?|таблиц\w*|кесте\w*)[^.!?;]{0,45}\b(?:next page|following page|следующ\w* страниц\w*|келесі бет\w*))\b",re.I
)
_PAGE_POINTER = re.compile(
    r"\b(?:next page|following page|следующ\w* страниц\w*|келесі бет\w*)\b",re.I
)
_PAST_GRADE_SCOPE = re.compile(
    r"\b(?:(?:past|previous|prior|preceding|last|former|earlier)\s+(?:(?:academic|school)\s+)?"
    r"(?:semesters?|terms?|years?|versions?|editions?|syllab(?:us(?:es)?|i)|materials?|notes?)|"
    r"(?:прошл\w*|прошедш\w*|предыдущ\w*|предшеств\w*|прежн\w*)\s+"
    r"(?:(?:учебн\w*|академическ\w*)\s+)?(?:семестр\w*|год\w*|верс\w*|редакци\w*|силлабус\w*|материал\w*)|"
    r"(?:өткен|алдыңғы|бұрынғы)\s+(?:(?:оқу|академиялық)\s+)?(?:семестр\w*|жыл\w*|нұсқа\w*)|"
    r"historical|archived?|obsolete|outdated|superseded|old|former|not current|not valid|"
    r"прошлогодн\w*|устарев\w*|архивн\w*|не актуальн\w*|қазіргі емес|ескірген|мұрағат\w*|былтырғы)\b",re.I
)
_TASK_TABLE_RELATION = re.compile(
    r"\b(?:for|of|applies to|belongs to)\s+(?:the\s+)?(?:(?:final|individual|term|lab)\s+)?"
    r"(?:project|lab(?:oratory)?|assignment)\b|"
    r"\b(?:для|относится к)\s+(?:(?:итогов\w*|отдельн\w*)\s+)?"
    r"(?:проект\w*|задани\w*|лабораторн\w*)\b|"
    r"\b(?:жоба\w*|тапсырма\w*|зертханал\w*)\s+(?:үшін|арналған)\b",re.I
)
# A standalone cover qualifier (including a late heading) is not the
# current assessment context. Keep normal academic descriptions distinct.
_SCOPE_LABEL = re.compile(
    r"^(?:reference materials?|for reference|historical materials?|examples?(?: only)?|"
    r"выдержк\w*|для справки|справочн\w* материал\w*|пример\w*|"
    r"анықтама үшін|үзінді\w*|мысал\w*|үлгі\w*)\b",re.I
)


# For the narrow legacy page structure, these roles identify a source
# heading, not a student discussing past course subject matter.
_SOURCE_SCOPE_LABEL = re.compile(
    r"^(?:(?:old|earlier|former|previous|prior|last|archived|historical|"
    r"прошл\w*|предыдущ\w*|архивн\w*|устарев\w*|өткен|алдыңғы|бұрынғы|ескі)\s+){0,3}"
    r"(?:syllabus|materials?|notes?|documents?|excerpts?|extracts?|fragments?|quotations?|copies|copy|programmes?|"
    r"силлабус\w*|материал\w*|документ\w*|программ\w*|выдержк\w*|конспект\w*|"
    r"силлабус\w*|материал\w*|құжат\w*|бағдарлама\w*|үзінді\w*)\b",re.I
)


# Explicit ownership of current weights is a different proposition from
# studying weights that were used elsewhere or in an earlier period.
_FOREIGN_GRADE_OWNER = re.compile(
    r"\b(?:another|other|different|foreign)\s+(?:university|institution|course|programme|program|syllabus)|"
    r"\b(?:друг\w*|чуж\w*|ин\w*)\s+(?:университет\w*|вуз\w*|курс\w*|программ\w*|силлабус\w*)|"
    r"\b(?:басқа|өзге)\s+(?:университет\w*|пән\w*|курс\w*|бағдарлама\w*)",re.I)
_PRIOR_USE = re.compile(
    r"\b(?:used|adopted|applied|introduced|published|approved)\s+(?:in|during|for)\s+(?:the\s+)?(?:19|20)\d{2}\b|"
    r"\b(?:использован\w*|применявш\w*|принят\w*|утвержден\w*)\s+в\s+(?:19|20)\d{2}\b|"
    r"\b(?:19|20)\d{2}\s+жыл\w*\s+(?:қолданыл\w*|бекітіл\w*)",re.I)
_CURRENT_COURSE = re.compile(
    r"\b(?:this|the current|current)\s+course(?:'s|’s)?\b|"
    r"\b(?:этого|данного|текущего)\s+курса\b|\b(?:осы|ағымдағы)\s+пән\w*\b",re.I)
_CURRENT_STATUS = re.compile(r"\b(?:current|currently|текущ\w*|актуальн\w*|ағымдағы|қазіргі)\b",re.I)
_NEGATED_IDENTITY = re.compile(r"\b(?:not|never|except|не|никогда|емес)\b",re.I)


def _cover_table_reference(text):
    # Exact front-matter prerequisite declaration is unrelated to grading.
    # Preserve a potentially OCR-wrapped body while removing that one
    # established metadata cell, not arbitrary negated prose.
    key=_key(" ".join(line for line in text.splitlines()
                      if not v._LOCAL_NO_PREREQ_METADATA.fullmatch(line.strip())))
    grade=bool(_GRADE_OBJECT.search(key))
    directed=bool(_DIRECTED_TABLE.search(key) or _PAGE_POINTER.search(key))
    if not grade and not directed:
        return False
    if (_TASK_TABLE_RELATION.search(key) or _task_table_role(key)
            or _PAST_GRADE_SCOPE.search(key) or _PRIOR_USE.search(key)
            or _FOREIGN_GRADE_OWNER.search(key) or _NEGATED_IDENTITY.search(key)):
        return True
    if grade and _CURRENT_COURSE.search(key) and _CURRENT_STATUS.search(key):
        return False
    return bool(_DIRECTED_TABLE.search(key) or (grade and _TABLE_OBJECT.search(key)))


def _scope_note(text):
    key=_key(text)
    return bool(_blocked_grade_section(text) or _task_table_role(key) or
                _cover_table_reference(key) and (_PAST_GRADE_SCOPE.search(key) or _TASK_TABLE_RELATION.search(key)) or
                any((_SCOPE_LABEL.match(_key(raw)) and (_NONCURRENT.search(raw) or _PAST_GRADE_SCOPE.search(raw)
                    or raw.strip().endswith(":"))) or
                    (_SOURCE_SCOPE_LABEL.match(_key(raw)) and _PAST_GRADE_SCOPE.search(raw))
                    for raw in text.splitlines()))


_HEADING = {
    "en": "Confirmed assessment rows in the selected document (not verified as the overall course grade):",
    "ru": "Подтверждённые строки оценивания в выбранном документе (не подтверждены как общая оценка курса):",
    "kk": "Таңдалған құжаттағы расталған бағалау жолдары (пәннің жалпы бағасы екені расталмады):",
}
_OCR_HEADING = {
    "en": "Literal weight column in the selected document. The extracted text does not verify which component each value belongs to or the full course grading:",
    "ru": "Дословный столбец весов из выбранного документа. Извлечённый текст не подтверждает соответствие весов компонентам и полное распределение оценки:",
    "kk": "Таңдалған құжаттағы салмақтар бағанының түпнұсқасы. Шығарылған мәтін әр мәннің қай құрамдасқа жататынын және толық бағалау бөлінісін растамайды:",
}


def _key(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def _title_consistent(title, course_title, *, unpaired):
    if _key(title) == _key(course_title):
        return True
    if not unpaired:
        return False
    left = title.split(" / ")
    right = course_title.split(" / ")
    if len(left) != 2 or len(right) != 2 or _key(left[0]) != _key(right[0]):
        return False
    # Refuse transliteration/fuzzy title matches. A selected Latin alias
    # must be exactly the same after visual OCR glyph comparison.
    return (bool(re.fullmatch(r"[A-Za-z][A-Za-z -]{1,79}", right[1]))
            and bool(re.fullmatch(r"[A-Za-zАВЕКМНОРСТХаеорсх -]{2,80}", left[1]))
            and _key(left[1].translate(_VISUAL_LATIN)) == _key(right[1]))


def _lines(span, page):
    """Literal nonempty lines and *original* character coordinates."""
    if len(span.excerpt) > 1200 or "\r" in span.excerpt:
        return None
    parts = []
    for m in re.finditer(r"[^\n]+", span.excerpt):
        raw = m[0]; text = raw.strip()
        if not text:
            continue
        start = m.start() + len(raw) - len(raw.lstrip())
        parts.append((text, start, start + len(text)))
    if parts and parts[0][0] == str(page):
        parts = parts[1:]
    return parts


def _eligibility(line):
    match = _ELIGIBILITY.fullmatch(line)
    return bool(match and Decimal(match["value"].replace(",", ".")) <= 100)


def _category(label):
    key = _grade_label(label)
    category = _GRADE_LABELS.get(key, "exam" if key == "финальный экзамен" else None)
    if (category is None or category in {"attendance", "participation"}
            or not _safe_component_label(label, False) or _GRADE_ROW_BAD.search(label)):
        return None
    return category


def _bounded_values(values):
    numbers = [Decimal(value.replace(",", ".")) for value in values]
    return 2 <= len(numbers) <= 14 and all(0 < n < 100 for n in numbers) and sum(numbers) <= 100


def _reference(source, span, quote):
    return dict(document_id=str(source.document_id), chunk_id=str(span.chunk_id),
                page_or_section=span.locator, quote=quote)


def _cover_clear(span, course_title, *, unpaired):
    if span.locator != "page:1":
        return False
    lines = _lines(span, 1)
    if lines is None or not 5 <= len(lines) <= 7:
        return False
    title, syllabus, *rest = (part[0] for part in lines)
    if (not _title_consistent(title, course_title, unpaired=unpaired)
            or not v.local_course_overview_scope_quote_safe(title)
            or not _UNTITLED_SYLLABUS.fullmatch(syllabus)
            or _NONCURRENT.search(title)):
        return False
    if rest and v._LOCAL_NO_PREREQ_METADATA.fullmatch(rest[0]):
        rest.pop(0)
    if not 2 <= len(rest) <= 3 or not _ABOUT.fullmatch(rest[0]):
        return False
    body = rest[1:]
    # Only a single literal declarative body, optionally OCR-wrapped onto
    # the following line. No hidden header or competing scope between it
    # and the assessment page. This body is not returned/bound to grading.
    if len(body) == 2 and (re.search(r"[.!?;:]$", body[0]) or not body[1][0].islower()):
        return False
    text = " ".join(body)
    return (bool(re.fullmatch(r"[^.!?;:]{24,800}[.]", text))
            and (_plain_body(text) or bool(_STUDENT_PROSE.match(text)))
            and not _NONCURRENT.search(text)
            and not _cover_table_reference(text)
            and v.local_course_overview_scope_quote_safe(text))


def _after_clear(groups):
    """Accept only an absent or exact separate submission page; no dates returned."""
    if set(groups)=={1,2}:
        return True
    if set(groups)!={1,2,3} or len(groups[3])!=1 or groups[3][0].locator!="page:3":
        return False
    rows=_lines(groups[3][0],3)
    if not rows or not 2<=len(rows)<=15 or not _SUBMISSION.fullmatch(rows[0][0]):
        return False
    for line,_,_ in rows[1:]:
        if _NONCURRENT.search(line) or not v.local_course_overview_scope_quote_safe(line):
            return False
        dates=_calendar_matches(line)
        if len(dates)!=1:
            return False
        a,b,date=dates[0]
        if date is None or not _DUE_PREFIX.fullmatch(line[:a]) or not _DUE_SUFFIX.fullmatch(line[b:]):
            return False
    return True


def _legacy_pdf_layout(source):
    """Return a recognized bounded grade layout, without asserting scope."""
    if (type(source) is not FullSyllabusContext or source.coverage!="manifest_verified"
            or not 2<=len(source.spans)<=200 or source.utf8_bytes>128*1024
            or len(source.full_text)>128*1024):
        return False
    groups={}
    for span in source.spans:
        match=_PAGE.fullmatch(span.locator)
        if not match:
            return False
        groups.setdefault(int(match[1]),[]).append(span.excerpt)
    if 1 not in groups or 2 not in groups:
        return False
    cover="\n".join(groups[1])
    assessment="\n".join(groups[2])
    lines=[raw.strip() for raw in assessment.splitlines() if raw.strip()]
    # Recognize the old generic labelled assessment structure, even when
    # a persistent qualifier precedes the page-2 header. Never infer
    # grade authority from such a pattern: this is a negative-only gate.
    pos=next((i for i in range(len(lines)-1) if _GRADE.fullmatch(lines[i])
              and (_COLUMNS.fullmatch(lines[i+1]) or _COMPONENT_HEAD.fullmatch(lines[i+1]))),None)
    if pos is None:
        return False
    return groups, cover, lines, pos


def legacy_pdf_grade_layout(source):
    return bool(_legacy_pdf_layout(source))


def legacy_pdf_grade_scope_excluded(source):
    layout=_legacy_pdf_layout(source)
    if not layout:
        return False
    groups,cover,lines,pos=layout
    remainder=lines[pos+2:]
    # In an explicitly column-first layout, the initial contiguous known
    # labels are component cells, not separate section headings. Never
    # mistake e.g. the actual "Проект"/"Финальный экзамен" OCR labels for a
    # subordinate section. This does not waive an actual role/status note
    # before the header or anywhere after the label run.
    if _COMPONENT_HEAD.fullmatch(lines[pos+1]):
        first_non_label=0
        while first_non_label<len(remainder) and _category(remainder[first_non_label]) is not None:
            first_non_label+=1
        remainder=remainder[first_non_label:]
    if (_cover_table_reference(cover) or _scope_note(cover)
            or any(_scope_note(line) for line in (*lines[:pos],*remainder))):
        return True
    # Explicit late contradictory scope on the same legacy layout, not
    # mere missing or malformed percentage cells.
    suffix="\n".join(text for page in sorted(groups) if page>2 for text in groups[page])
    return _scope_note(suffix) if suffix else False


def legacy_pdf_grade_partial(source, locale, course_title, *, incomplete_fields=None):
    """Return only separately verified literal partial values, or None."""
    if (locale not in _HEADING or type(source) is not FullSyllabusContext
            or not isinstance(course_title, str) or not course_title
            or source.coverage != "manifest_verified" or not 2 <= len(source.spans) <= 200
            or source.utf8_bytes > 128 * 1024 or len(source.full_text) > 128 * 1024
            or source_conflict(source, local_prefix=True) or not broad_identity_clear(source, course_title)
            or legacy_pdf_grade_scope_excluded(source)):
        return None
    scope = _current_scope(source)
    root = _current_root(source, course_title, allow_untitled=True)
    if scope != len(source.full_text) or root is None or root.scope != scope:
        return None
    by_id = {str(span.chunk_id):(i,span) for i,span in enumerate(source.spans)}
    blocks = tuple(passages(_rows(source)))
    proved = _positive_course_start(source, list(_structural_lines(source, blocks, by_id)),
                                    course_title, by_id, root)
    if proved is None or proved[1] != scope:
        return None
    # Pages must be in original order, with exactly one full-page cover and
    # one assessment page. Do not splice arbitrary locators/chunks.
    groups = {}
    last = 0
    for span in source.spans:
        match = _PAGE.fullmatch(span.locator)
        if not match:
            return None
        page = int(match[1])
        if page != last and page != last + 1:
            return None
        groups.setdefault(page, []).append(span)
        last = page
    if len(groups.get(1, ())) != 1 or 2 not in groups or not _after_clear(groups):
        return None
    group = groups[2]
    # A page-wide, unpaired layout alone does not attest which extraction
    # engine produced it. Do not label the response as verified OCR.
    unpaired = len(group) == 1
    if not _cover_clear(groups[1][0], course_title, unpaired=unpaired):
        return None
    start = group[0].start
    end = group[-1].end
    if (not proved[0] < start < end <= scope
            or _blocked_grade_section(source.full_text[:start])
            or _adjacent_grade_role_conflict(source, end)):
        return None
    # No second or competing percentage-bearing material outside the
    # single proven assessment page, even after another ordinary heading.
    outside = source.full_text[:start] + "\n" + source.full_text[end:]
    if (re.search(r"[%٪]", normalize("NFKC", outside))
            or any(_GRADE.fullmatch(raw.strip()) for raw in outside.splitlines())):
        return None
    head = group[0]
    if head.locator != "page:2":
        return None
    rows = _lines(head, 2)
    if rows is None or len(rows) < 2 or not _GRADE.fullmatch(rows[0][0]):
        return None
    if unpaired:
        if not _COMPONENT_HEAD.fullmatch(rows[1][0]):
            return None
        labels=[]; pos=2
        while pos<len(rows) and (name:=_category(rows[pos][0])) is not None:
            labels.append(name);pos+=1
        if not 2<=len(labels)<=14 or len(set(labels))!=len(labels):
            return None
        if pos<len(rows) and _eligibility(rows[pos][0]):
            pos+=1
        if pos>=len(rows) or not _WEIGHT_HEAD.fullmatch(rows[pos][0]):
            return None
        values=[_VALUE.fullmatch(t) for t,_,_ in rows[pos+1:]]
        if len(values)!=len(labels) or not all(values) or not _bounded_values([m["value"] for m in values]):
            return None
        # Original contiguous substring excludes the separately recognized
        # threshold and the unpaired component labels. Never zip columns.
        quote=head.excerpt[rows[pos][1]:rows[-1][2]]
        if not quote or quote.count("%")!=len(values):
            return None
        answer=_emit(source,locale,_OCR_HEADING[locale],
                     [("«"+quote+"»",(_reference(source,head,quote),))],scope)
    else:
        if len(rows)!=2 or not _COLUMNS.fullmatch(rows[1][0]):
            return None
        expected=len(rows)+1+(1 if head.excerpt.splitlines()[0].strip()=="2" else 0)
        tail=group[1:]
        # A single precise eligibility sentence in its own final page
        # span is not a component row. No other tail is silently omitted.
        if tail and tail[-1].locator=="page:2" and _eligibility(tail[-1].excerpt.strip()):
            tail=tail[:-1]
        if not 2<=len(tail)<=14:
            return None
        labels=[]; values=[]
        heading_quote=head.excerpt[rows[0][1]:rows[-1][2]]
        output=[("«"+heading_quote+"»",(_reference(source,head,heading_quote),))]
        for i,span in enumerate(tail):
            match=_PAIRED.fullmatch(span.excerpt.strip())
            if span.locator!=f"page:2,row:{expected+i}" or not match:
                return None
            label=_category(match["label"])
            if label is None or label in labels:
                return None
            labels.append(label);values.append(match["value"])
            quote=span.excerpt.strip()
            output.append(("«"+quote+"»",(_reference(source,span,quote),)))
        if not _bounded_values(values):
            return None
        answer=_emit(source,locale,_HEADING[locale],output,scope)
    if answer is not None and incomplete_fields is not None:
        incomplete_fields.add("grading")
    return answer
