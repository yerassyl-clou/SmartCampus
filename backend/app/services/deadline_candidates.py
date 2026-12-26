"""Review-only calendar candidates, with exact original-source evidence.

The stored deadline contract is calendar-date only (Asia/Almaty).  Do not
infer a date from a relative week or silently convert a foreign timezone.
The caller still needs an explicit human confirm to create a deadline.
"""
from bisect import bisect_right
from datetime import date, datetime
import re

# These are the previous recognizers.  Their *unfiltered* successful match
# positions define the existing candidate UUID namespace.  Keep them separate
# from the new recognizers so a suppressed old match never shifts another ID.
_LEGACY_DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4})\b", re.I)
_LEGACY_WEEK = re.compile(r"\bweek\s+\d+\b", re.I)

_MONTH_FORMS = (
    ("january jan jan. январь января қаңтар қаңтарда қаңтары", 1),
    ("february feb feb. февраль февраля ақпан ақпанда ақпаны", 2),
    ("march mar mar. март марта наурыз наурызда наурызы", 3),
    ("april apr apr. апрель апреля сәуір сәуірде сәуірі", 4),
    ("may май мая мамыр мамырда мамыры", 5),
    ("june jun jun. июнь июня маусым маусымда маусымы", 6),
    ("july jul jul. июль июля шілде шілдеде шілдесі", 7),
    ("august aug aug. август августа тамыз тамызда тамызы", 8),
    ("september sep sep. sept sept. сентябрь сентября қыркүйек қыркүйекте қыркүйегі", 9),
    ("october oct oct. октябрь октября қазан қазанда қазаны", 10),
    ("november nov nov. ноябрь ноября қараша қарашада қарашасы", 11),
    ("december dec dec. декабрь декабря желтоқсан желтоқсанда желтоқсаны", 12),
)
_MONTHS = {form: number for names, number in _MONTH_FORMS for form in names.split()}
_EN_MONTHS = {name for name in _MONTHS if name.isascii()}
_KK_MONTHS = {name for name in _MONTHS if name in {
    "қаңтар", "қаңтарда", "қаңтары", "ақпан", "ақпанда", "ақпаны", "наурыз", "наурызда", "наурызы",
    "сәуір", "сәуірде", "сәуірі", "мамыр", "мамырда", "мамыры", "маусым", "маусымда", "маусымы",
    "шілде", "шілдеде", "шілдесі", "тамыз", "тамызда", "тамызы", "қыркүйек", "қыркүйекте", "қыркүйегі",
    "қазан", "қазанда", "қазаны", "қараша", "қарашада", "қарашасы", "желтоқсан", "желтоқсанда", "желтоқсаны",
}}


def _alternatives(words):
    return "(?:" + "|".join(re.escape(word) for word in sorted(words, key=lambda word: (-len(word), word))) + ")"


# A single line wrap per token separator is safe; an empty line, page or
# different chunk is not.  Match the actual string, never a whitespace-
# normalized reconstruction, so a citation can resolve to the original.
_GAP = r"(?:[ \t\u00a0]+|[ \t\u00a0]*\r?\n[ \t\u00a0]*)"
_DAY = r"(?P<day>[0-9]{1,2})"
_YEAR = r"(?P<year>[0-9]{4})"
_ORDINAL = r"(?:st|nd|rd|th)?"
_YEAR_END = r"(?=$|[^\w]|(?:года|г\.|жылы|ж\.)(?!\w))"
_CALENDAR = tuple(re.compile(pattern, re.I) for pattern in (
    r"(?<![\w-])(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})(?![-/][0-9])(?=$|[^\w]|T[0-9]{2}:)",
    rf"(?<!\w)(?P<month>{_alternatives(_EN_MONTHS)}){_GAP}{_DAY}{_ORDINAL}(?:{_GAP}?,{_GAP}?|{_GAP}){_YEAR}(?!\w)",
    rf"(?<!\w){_DAY}{_ORDINAL}{_GAP}(?P<month>{_alternatives(_MONTHS)})(?:{_GAP}?,{_GAP}?|{_GAP}){_YEAR}{_YEAR_END}",
    rf"(?<!\w){_YEAR}{_GAP}(?:жылғы|жылдың|ж\.){_GAP}{_DAY}{_GAP}(?P<month>{_alternatives(_KK_MONTHS)})(?!\w)",
))

_DEADLINE = re.compile(
    r"\b(?:deadline\w*|due|submit\w*|submission\w*|deliverable\w*|assignment\w*|brief\w*|reports?|projects?|exam\w*|"
    r"mid[- ]?term\w*|end[- ]?term\w*|coursework|labs?|test\w*|presentation\w*|quiz\w*|defen[cs]e|assessment\w*|homework|essay\w*|tasks?|"
    r"дедлайн\w*|срок\w*|сдач\w*|сда(?:ть|ют|ёт|ется|ются)\w*|представит\w*|задани\w*|задач\w*|отч[её]т\w*|проект\w*|прототип\w*|"
    r"экзамен\w*|мидтерм\w*|эндтерм\w*|аттестаци\w*|контрольн\w*|защит\w*|лабораторн\w*|"
    r"тапсыр\w*|мерзім\w*|өткіз\w*|емтихан\w*|жоба\w*|есеп\w*|қорға\w*|аттестаци\w*)\b", re.I,
)
_VETO = re.compile(
    r"\b(?:tbd|tba|tentative|provisional|unknown|maybe|possibly|approximately|unconfirmed|to be confirmed|pending confirmation|cancelled|canceled|postponed|rescheduled|obsolete|"
    r"(?:will|to be) (?:be )?announced|not (?:yet )?(?:announced|set|scheduled|decided|due)|no (?:fixed )?deadline|not (?:a|the) deadline|"
    r"(?:date|deadline) (?:is )?(?:unconfirmed|not known)|subject to change|not before|"
    r"example|sample|illustration|(?:draft|previous|old) (?:schedule|syllabus|deadline|date|term)|another course|other course|different course|foreign course|"
    r"approv\w*|sign(?:ed|ature)|publication date|issuing date|issued|published|revised|revision|last updated|effective date|start date|kick[- ]?off|available from|"
    r"курс(?:а)? (?:начинается|начало)|начало (?:курса|проекта|при[её]ма)|не (?:является|назначен\w*|определ[её]н\w*|установлен\w*|задан\w*|извест\w*|указан\w*|подтвержд[её]н\w*|сдавать|проводит\w*)|"
    r"не раньше|не срок|не (?:дата сдачи|дата экзамена|дедлайн)|(?:дата|срок) неизвест\w*|будет объявлен\w*|будут объявлен\w*|будет уточн\w*|"
    r"предварительно|предварительн\w* (?:срок\w*|дат\w*|дедлайн\w*|график\w*)|ориентировочн\w*|предположительн\w*|уточняется|возможно|отмен\w*|перен[её]с\w*|пример\w*|образец\w*|"
    r"(?:предыдущ\w*|чернов\w*|устаревш\w*) (?:срок\w*|дат\w*|график\w*|семестр\w*)|старый срок|друг(?:ого|ой|ому) (?:курс\w*|дисциплин\w*|предмет\w*)|"
    r"утвержд\w*|подписан\w*|дата составления|дата публикации|опубликован\w*|редакци\w*|обновл[её]н\w*|"
    r"белгісіз|белгіленбеген|расталмаған|кейін жариялан\w*|жарияланады|ықтимал|шамамен|нақтыланады|басталу күні|алдын ала (?:мерзім\w*|күн\w*|кесте\w*)|күші жойыл\w*|тоқтатыл\w*|"
    r"кейінге қалдыр\w*|мысал\w*|үлгі\w*|басқа пән\w*|басқа курс\w*|бекітіл\w*|жарияланған күн)\b", re.I,
)
_ALTERNATIVE = re.compile(r"\b(?:or|или|либо|немесе|яки)\b", re.I)
_DAY_RANGE = re.compile(r"(?<!\d)[0-9]{1,2}\s*[-–—/]\s*[0-9]{1,2}\s+(?=" + _alternatives(_MONTHS) + r"\b)", re.I)
_FOREIGN_COURSE = re.compile(r"\b(?:another course|other course|different course|foreign course|"
                             r"друг(?:ого|ой|ому) (?:курс\w*|дисциплин\w*|предмет\w*)|басқа пән\w*|басқа курс\w*)\b", re.I)
_OFFSET = re.compile(r"\b(?:UTC|GMT)\s*(?P<offset>[+\-−]\s*[0-9:]+)?|"
                     r"(?<=\d:\d{2})\s*(?P<time_offset>[+\-−][0-9:]+)|(?<=\d:\d{2})Z\b", re.I)
_FOREIGN_ZONE = re.compile(r"\b(?:CET|CEST|EET|EEST|PST|PDT|MST|MDT|CST|CDT|EST|EDT|ET|PT|CT|MT|KST|JST|IST|MSK|BST|"
                           r"(?:Moscow|London|New York|Tokyo|Dubai|Beijing|Eastern|Pacific|Central|Mountain) time|по (?:Москве|московскому времени|Лондону)|"
                           r"МСК|Мәскеу уақытымен|(?!Asia/Almaty\b)(?:Asia|Europe|America|Africa|Pacific|Australia)/[\w+-]+(?:/[\w+-]+)?)\b", re.I)
_TIME = re.compile(r"(?<!\d)([0-9]{1,2}):([0-9]{2})(?!\d)")
_CLOCK_TOKEN = r"(?:[0-9]{1,2}:[0-9]{2}(?:\s*(?:am|pm))?|[0-9]{1,2}\s*(?:am|pm))"
_CLOCK = re.compile(rf"(?<!\d){_CLOCK_TOKEN}\b", re.I)
_TIME_CONTINUATION = re.compile(rf"^\s*(?:(?:at|в|сағат)\s*)?{_CLOCK_TOKEN}\b", re.I)
_ZONE_CONTINUATION = re.compile(r"^\s*(?:по\s+)?(?:UTC\b|GMT\b|Алматы\b|Almaty\b|Asia/Almaty\b)", re.I)
# Not a general geographic inference. These common foreign city forms are
# rejected only as an explicit clock label (or its parenthetical qualifier).
# A course about a city does not by itself imply the deadline's timezone.
_FOREIGN_CITY = r"(?:Moscow|London|New York|Tokyo|Dubai|Beijing|Москв[ае]|Мәскеу|Лондон|Нью[- ]Йорк|Токио|Дубай|Пекин)"
_FOREIGN_CITY_CLOCK = re.compile(rf"(?<!\d){_CLOCK_TOKEN}\s*[,—–-]?\s*\(?\s*(?:по\s+)?{_FOREIGN_CITY}\b", re.I)
_FOREIGN_CITY_PAREN = re.compile(rf"\(\s*{_FOREIGN_CITY}\s*\)", re.I)
_FOREIGN_CITY_CONTINUATION = re.compile(rf"^\s*\(?\s*(?:по\s+)?{_FOREIGN_CITY}\b", re.I)
_NEGATIVE_PREFIX = re.compile(r"\b(?:not(?:\s+(?:on|for))?|не(?:\s+(?:на|к|до))?)\s*[:—–-]?\s*$", re.I)
_NEGATIVE_SUFFIX = re.compile(r"^\s*(?:года|г\.|жылы|ж\.|күні)?[\s,;:.—–-]*"
                              r"(?:емес\b|(?:is\s+)?not\s+(?:(?:the|a)\s+)?(?:deadline|due date)\b|"
                              r"не\s+(?:дата(?:\s+сдачи|\s+экзамена)?|срок\w*|дедлайн\w*)\b)", re.I)


def _zone_continuation(line, *, has_clock):
    return (_ZONE_CONTINUATION.match(line) or _FOREIGN_ZONE.match(line.strip())
            or has_clock and _FOREIGN_CITY_CONTINUATION.match(line))


def _safe_clock(quote):
    """Date-only Almaty calendar: foreign/unknown offset is not inferred."""
    if (_FOREIGN_ZONE.search(quote) or _FOREIGN_CITY_CLOCK.search(quote)
            or _CLOCK.search(quote) and _FOREIGN_CITY_PAREN.search(quote)
            or any(int(h) > 23 or int(m) > 59 for h, m in _TIME.findall(quote))):
        return False
    for match in _OFFSET.finditer(quote):
        raw = match["offset"] or match["time_offset"]
        if not raw or raw.replace(" ", "") not in ("+5", "+05", "+5:00", "+05:00", "+0500"):
            return False
    return True


def _line_spans(text):
    offset = 0
    spans = []
    # splitlines() is also what the previous UUID computation used.
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip("\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029")
        spans.append((offset, offset + len(line), line))
        offset += len(raw)
    return spans


def _old_slots(spans):
    slots = {}
    index = 0
    for start, _, line in spans:
        for match in _LEGACY_DATE.finditer(line):
            literal = match.group()
            try:
                date.fromisoformat(literal) if literal[0].isdigit() else datetime.strptime(literal, "%B %d, %Y")
            except ValueError:
                continue
            slots[(start + match.start(), start + match.end())] = index
            index += 1
        for match in _LEGACY_WEEK.finditer(line):
            slots[(start + match.start(), start + match.end())] = index
            index += 1
    return slots


def _calendar_matches(text):
    matches = []
    for pattern in _CALENDAR:
        for match in pattern.finditer(text):
            try:
                month = match["month"]
                number = int(month) if month.isascii() and month.isdigit() else _MONTHS[month.casefold()]
                day = date(int(match["year"]), number, int(match["day"]))
            except (KeyError, ValueError):
                # Keep the invalid match only as a conflict guard. It must
                # not yield a date by itself or let another date in the same
                # unresolved utterance appear independently confirmable.
                matches.append((match.start(), match.end(), None))
            else:
                matches.append((match.start(), match.end(), day.isoformat()))
    # Prefer the complete form when multiple recognizers overlap. The
    # patterns intentionally cover distinct month-first/day-first syntax.
    ordered = sorted(set(matches), key=lambda row: (row[0], -row[1], row[2] is None))
    result = []
    for start, end, value in ordered:
        if not result or start >= result[-1][1]:
            result.append((start, end, value))
    return result


def extract_candidates(text):
    """Return exact candidate literals/quotes + a stable internal UUID slot.

    A contextual due date is not automatically confirmed. Keep foreign
    timezone conversions and alternatives out of this date-only workflow.
    Existing calendar/week candidate slots are stable across the upgrade.
    """
    spans = _line_spans(text)
    if not spans:
        return []
    starts = [span[0] for span in spans]
    old = _old_slots(spans)
    matches = _calendar_matches(text)
    # A clearly foreign section cannot contribute later dates from this
    # chunk even when one or more layout lines intervene. Without a proved
    # current-course boundary, do not infer that it resumed. This never
    # affects earlier independent entries or a different owned chunk.
    foreign = next((i for i, (_, _, line) in enumerate(spans) if _FOREIGN_COURSE.search(line)), len(spans))
    items = []
    for start, end, value in matches:
        if value is None:
            continue
        first = bisect_right(starts, start) - 1
        last = bisect_right(starts, end - 1) - 1
        if last >= foreign:
            continue
        q_start, q_end = spans[first][0], spans[last][1]
        full_line = text[q_start:q_end]
        # A conditional either/or or old/unknown date is not a separately
        # confirmable pair. Do not infer a date from a shorthand range.
        if (_ALTERNATIVE.search(full_line) or _DAY_RANGE.search(full_line)
                or _NEGATIVE_SUFFIX.match(text[end:q_end])):
            continue
        if first == last:
            # Independent semicolon-separated task declarations can each
            # yield a date; alternatives in the original line remain vetoed.
            left = text.rfind(";", q_start, start)
            right = text.find(";", end, q_end)
            if left != -1 or right != -1:
                q_start = left + 1 if left != -1 else q_start
                q_end = right if right != -1 else q_end
        quote = text[q_start:q_end]
        # A wrapped date can have its unambiguous task label immediately on
        # the preceding line of this same chunk. Never stitch across chunks,
        # blank lines or another calendar entry.
        if first > 0 and q_start == spans[first][0] and not _DEADLINE.search(quote):
            p_start, p_end, previous = spans[first - 1]
            if previous.strip() and _DEADLINE.search(previous) and not any(a < p_end and b > p_start for a, b, _ in matches):
                q_start = p_start
                quote = text[q_start:q_end]
        # Keep a wrapped time/zone attached to its own explicit date and
        # inspect that constraint before proposing a date-only Almaty day.
        # Do not absorb another date or a new task from the following line.
        after = last + 1
        if q_end == spans[last][1] and after < len(spans):
            n_start, n_end, following = spans[after]
            if _NEGATIVE_SUFFIX.match(following):
                continue
            if (_TIME_CONTINUATION.match(following) or _zone_continuation(following, has_clock=bool(_CLOCK.search(quote)))) and not any(
                    a < n_end and b > n_start for a, b, _ in matches):
                q_end = n_end
                quote = text[q_start:q_end]
                if _TIME_CONTINUATION.match(following) and after + 1 < len(spans):
                    z_start, z_end, zone = spans[after + 1]
                    if _zone_continuation(zone, has_clock=True) and not any(a < z_end and b > z_start for a, b, _ in matches):
                        q_end = z_end
                        quote = text[q_start:q_end]
        if (not _DEADLINE.search(quote) or _VETO.search(quote) or not _safe_clock(quote)
                or _NEGATIVE_PREFIX.search(text[q_start:start]) or _NEGATIVE_SUFFIX.match(text[end:q_end])):
            continue
        # A preceding explicit foreign/administrative/uncertain heading
        # also prevents a follow-on date declaration from becoming current.
        if first > 0:
            p_start, p_end, previous = spans[first - 1]
            if (_VETO.search(previous) and not any(a < p_end and b > p_start for a, b, _ in matches)
                    and (previous.rstrip().endswith(":") or q_start == p_start or _FOREIGN_COURSE.search(previous))):
                continue
        dates_in_quote = {v for a, b, v in matches if a >= q_start and b <= q_end}
        if len(dates_in_quote) != 1:
            continue
        slot = old.get((start, end), f"d4-calendar-v1-{start}-{end}")
        items.append((first, 0, start, {"date": value, "literal": text[start:end], "quote": quote, "slot": slot},
                      (q_start, q_end, value)))
    # A bilingual display of the same day in one exact task quote must not
    # introduce a second candidate on upgrade. Preserve every historical
    # legacy slot (including any old redundant ones); only deduplicate newly
    # introduced slots in that identical quote. Independent rows/documents
    # keep their own provenance and remain separate proposals.
    seen = {item[4] for item in items if isinstance(item[3]["slot"], int)}
    kept = []
    for item in items:
        if isinstance(item[3]["slot"], int):
            kept.append(item)
        elif item[4] not in seen:
            seen.add(item[4])
            kept.append(item)
    items = kept
    # Historical relative-week rows stay undated and unconfirmable; do not
    # create calendar dates for them or broaden this existing feature.
    for i, (start, _, line) in enumerate(spans):
        if i >= foreign or _VETO.search(line):
            continue
        for match in _LEGACY_WEEK.finditer(line):
            position = (start + match.start(), start + match.end())
            items.append((i, 1, position[0], {"date": None, "literal": match.group(), "quote": line, "slot": old[position]}, None))
    return [item[3] for item in sorted(items, key=lambda item: item[:3])]
