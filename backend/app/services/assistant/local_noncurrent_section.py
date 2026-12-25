"""Negative section boundary for local named-date and qualitative excerpts.

A verified text manifest preserves text order, not a trustworthy heading
hierarchy. A reference/historical section cannot establish current-course
authority, and a later ordinary heading, repeated title, or chunk/page
break cannot reopen it. Return only an original-text offset, never a
normalized citation or positive source proof.
"""
import re
from unicodedata import normalize

from . import validate as v

_ROLE = (
    r"references?(?: only)?|reference (?:materials?|notes?|information)(?: only| for illustration| for reference)?|"
    r"for reference(?: only)?|only for reference|for information only|"
    r"bibliograph(?:y|ies)|reading list|prerequisites?|"
    r"historical (?:materials?|notes?|information|examples?|syllabus)|archiv(?:al|ed) materials?|"
    r"(?:old|archived) syllabus|(?:previous|prior) courses?|previous semester|"
    r"(?:examples?|samples?)(?: only| for reference| for illustration)?|for illustration(?: only)?|"
    r"(?:только )?для справки|справочн(?:ый материал|ые материалы|ая информация|ые сведения)|"
    r"историческ(?:ий материал|ие материалы|ая информация|ие сведения)|"
    r"архивн(?:ый материал|ые материалы)|литература|источники|пререквизит\w*|"
    r"пример(?:ы)?(?: только)?|образец|образцы|исторический силлабус|старый силлабус|"
    r"предыдущи(?:й курс|е курсы)|прошлый курс|предыдущий семестр|"
    r"(?:тек )?анықтама үшін|анықтама ретінде|анықтамалық (?:материал(?:дар)?|ақпарат|мәліметтер)|"
    r"тарихи (?:материал(?:дар)?|ақпарат|мәліметтер)|мұрағаттық материал(?:дар)?|"
    r"әдебиеттер(?: тізімі)?|дереккөздер|пререквизит\w*|үлгі|үлгілер|мысал|мысалдар|"
    r"тарихи силлабус|ескі силлабус|алдыңғы пән|алдыңғы курс|өткен пән|өткен курс|өткен семестр"
)
# Explicit standalone or delimited labels, not an arbitrary mention of
# reference books or historical topics in descriptive academic prose.
_SECTION = re.compile(
    r"(?:^|[.!?;|–—]\s*)\s*(?:[#>*•-]{1,6}\s*)?"
    r"(?:(?:section|раздел|бөлім)\s+\d{1,2}\s*[:.)–—-]\s*)?"
    r"(?:\d{1,2}(?:\.\d{1,2})*\s*(?:[.)-]\s*|\s+))?"
    rf"(?:{_ROLE})(?=\s*(?:$|[:|–—-]|[.](?:\s|$)|[;(]))", re.I
)


# A version/semester qualifier is compositional: a temporal/status marker
# qualifies a resource or academic period, not one exact heading spelling.
# Restrict it to a structural noun/metadata phrase (or a direct source
# status declaration). Ordinary teaching prose discussing past materials
# remains prose, not a persistent section boundary.
_PAST = re.compile(
    r"(?:past|previous|prior|last|former|earlier|old|historical|archive(?:d)?|archival|"
    r"obsolete|superseded|outdated|expired|draft|"
    r"прошл\w*|прошедш\w*|предыдущ\w*|предшеств\w*|прежн\w*|стар(?:ый|ого|ому|ым|ая|ой|ую|ое|ые|ых|ыми)|историческ\w*|"
    r"архивн\w*|устарев\w*|неактуальн\w*|чернов\w*|"
    r"өткен|алдыңғы|бұрынғы|бұрын|былтырғы|ескі|ескірген|мұрағат\w*|тарихи)", re.I
)
_PERIOD_OR_RESOURCE = re.compile(
    r"(?:semesters?|terms?|trimesters?|years?|versions?|editions?|revisions?|syllabus|syllabi|"
    r"materials?|notes?|documents?|sources?|content|handouts?|references?|programmes?|programs?|"
    r"outlines?|schedules?|calendars?|assessments?|grading|grades?|weights?|assignments?|"
    r"projects?|deadlines?|examples?|samples?|courses?|lectures?|workshops?|reports?|"
    r"rubrics?|records?|polic(?:y|ies)|instructions?|methods?|criteria|criterion|texts?|"
    r"семестр\w*|триместр\w*|год\w*|лет|верс\w*|редакци\w*|период\w*|силлабус\w*|"
    r"материал\w*|конспект\w*|заметк\w*|документ\w*|источник\w*|программ\w*|"
    r"расписан\w*|календар\w*|план\w*|срок\w*|дедлайн\w*|оцениван\w*|оценк\w*|"
    r"курс\w*|задани\w*|проект\w*|лекци\w*|отч[её]т\w*|метод\w*|пример\w*|критери\w*|"
    r"семестр\w*|тоқсан\w*|жыл\w*|нұсқа\w*|редакци\w*|кезең\w*|силлабус\w*|"
    r"материал\w*|құжат\w*|дереккөз\w*|жазба\w*|бағдарлама\w*|пән\w*|курс\w*|кесте\w*|"
    r"тапсырма\w*|жоба\w*|мерзім\w*|бағалау\w*|дәріс\w*|есеп\w*|әдіс\w*)", re.I
)
# Topic terms (project, methods, assignments) may appear in a qualifying
# heading, but are not a noncurrent source/epoch by themselves. "Last
# project", "Historical methods", and bare current lesson titles remain
# instructional headings, not historical versions.
_SOURCE_OR_EPOCH = re.compile(
    r"(?:semesters?|terms?|trimesters?|years?|versions?|editions?|revisions?|syllabus|syllabi|"
    r"materials?|notes?|documents?|sources?|content|handouts?|references?|programmes?|programs?|"
    r"outlines?|calendars?|schedules?|records?|polic(?:y|ies)|texts?|"
    r"семестр\w*|триместр\w*|год\w*|лет|верс\w*|редакци\w*|период\w*|силлабус\w*|"
    r"материал\w*|конспект\w*|заметк\w*|документ\w*|источник\w*|программ\w*|"
    r"расписан\w*|календар\w*|план\w*|"
    r"тоқсан\w*|жыл\w*|нұсқа\w*|редакци\w*|кезең\w*|силлабус\w*|"
    r"материал\w*|құжат\w*|дереккөз\w*|жазба\w*|бағдарлама\w*|кесте\w*)", re.I
)
# Connectors, metadata qualifiers, and copulas only: not instructional
# subject/verbs such as students use/compare/study/discuss materials.
_METADATA_WORD = re.compile(
    r"(?:the|a|an|of|from|for|in|on|during|as|and|or|only|to|"
    r"these|this|that|those|preceding|following|below|above|attached|not|current|valid|active|"
    r"official|approved|academic|teaching|learning|original|updated|revised|used|carried|over|retained|reused|prepared|compiled|issued|written|supplementary|supplemental|additional|instructional|educational|by|"
    r"is|are|was|were|belong(?:s)?|appl(?:y|ies)|s|source|copy|copies|date|dated|effective|spring|fall|autumn|winter|summer|"
    r"из|за|для|по|и|или|с|со|на|в|от|к|этот|это|эти|этого|"
    r"данн\w*|текущ\w*|действующ\w*|не|только|учебн\w*|академическ\w*|справк\w*|дополнительн\w*|методическ\w*|"
    r"официальн\w*|утвержд[её]н\w*|обновл[её]н\w*|использован\w*|использовавш\w*|применявш\w*|актуальн\w*|справочн\w*|источник\w*|копи\w*|относится|относятся|относил\w*|составлен\w*|подготовлен\w*|осенн\w*|весенн\w*|зимн\w*|летн\w*|"
    r"осы|бұл|тек|үшін|бойынша|және|немесе|оқу|қазіргі|емес|ресми|бекітілген|"
    r"жаңартылған|қолданылған\w*|анықтамал\w*|көшірме\w*|тиесілі|арналған|алынған|жасалған|берілген|пайдаланылған|күзгі|көктемгі|қысқы|жазғы|қосымша|әдістемелік)", re.I
)
_HEADING_START = re.compile(
    r"(?:^|[.!?;|–—:]\s*)\s*(?:[#>*•-]{1,6}\s*)?"
    r"(?:(?:section|раздел|бөлім)\s+\d{1,2}\s*[:.)–—-]\s*)?"
    r"(?:\d{1,2}(?:\.\d{1,2})*\s*(?:[.)-]\s*|\s+))?", re.I
)
_HEAD_END = re.compile(r"[:|;–—.!?]")
_TOKEN = re.compile(r"[^\W\d_]+|[0-9]{1,4}")
_STATUS = re.compile(
    r"\b(?:not (?:current|valid|applicable|in force)|no longer (?:current|valid|in use|"
    r"in force|applicable|applies?)|не (?:актуальн\w*|действу\w*|применя\w*|применим\w*)|"
    r"больше не (?:актуальн\w*|действу\w*)|қазіргі емес|өзекті емес|"
    r"(?:(?:енді|қазір)\s+)?қолданылмайды|қолданыста емес|күші жой\w*)\b", re.I
)
_STATUS_WORD = re.compile(
    r"(?:no|longer|use|force|applicable|больше|действу\w*|применя\w*|применим\w*|енді|қазір|өзекті|қолданылмайды|қолданыста|күші|жой\w*)", re.I
)


def _epoch_heading_start(line):
    """Beginning of a delimited old-version/resource qualifier, or None."""
    # Token precheck on the original normalized line makes ordinary
    # document rows cheap; only qualifying structural phrases are parsed.
    if not any(_PAST.fullmatch(word) for word in _TOKEN.findall(line)) and not _STATUS.search(line):
        return None
    for lead in _HEADING_START.finditer(line):
        pos = lead.end()
        head = _HEAD_END.split(line[pos:], maxsplit=1)[0].strip()
        variants = (head, head.split("(", 1)[0].strip()) if "(" in head else (head,)
        for candidate in variants:
            if not 2 <= len(candidate) <= 200:
                continue
            words = _TOKEN.findall(candidate)
            if not 2 <= len(words) <= 24:
                continue
            if re.sub(r"[\s()'’/,‐‑-]+", "", _TOKEN.sub("", candidate)):
                continue
            status = bool(_STATUS.search(candidate))
            if not (any(_PAST.fullmatch(w) for w in words) or status):
                continue
            if not any(_SOURCE_OR_EPOCH.fullmatch(w) for w in words):
                continue
            if all(w.isdecimal() or _PAST.fullmatch(w) or _PERIOD_OR_RESOURCE.fullmatch(w)
                   or _METADATA_WORD.fullmatch(w) or status and _STATUS_WORD.fullmatch(w) for w in words):
                return lead.start()
    return None


def _section_start(line):
    exact = _SECTION.search(line)
    epoch = _epoch_heading_start(line)
    if exact is None:
        return epoch
    return exact.start() if epoch is None else min(exact.start(), epoch)


def _key(line):
    return " ".join(v._FOCUSED_HEADING_FORMAT.sub("", normalize("NFKC", line)).casefold().split())


def noncurrent_section_end(source, scope, alive):
    """Bound the prior identity-checked scope; None on elapsed budget."""
    previous = []
    count = 0
    title_seen = False
    for match in re.finditer(r"[^\r\n]+", source.full_text[:scope]):
        if not alive():
            return None
        key = _key(match[0])
        start = match.start()
        if not key:
            continue
        count += 1
        # Exact previously reviewed F1 front-matter metadata, not a section.
        # Never ignore it after a title or after a noncurrent boundary.
        if count <= 4 and not title_seen and v._LOCAL_NO_PREREQ_METADATA.fullmatch(key):
            previous = []
            continue
        # A short structural label may be split across stored spans/pages.
        # Search the immediately preceding one/two nonempty physical lines,
        # returning the original first line's offset if the label is joined.
        if _section_start(key) is not None:
            return start
        for i in range(len(previous)):
            parts = previous[i:]
            prefix = " ".join(text for _, text in parts) + " "
            # Direct current-line labels were handled above. A joined match
            # must begin within preceding text, not borrow an unrelated
            # ordinary sentence as a scope boundary.
            joined = _section_start(prefix + key)
            if joined is not None and joined < len(prefix):
                return parts[0][0]
        title = v._LOCAL_OVERVIEW_TITLE.fullmatch(key)
        if title and title["title"]:
            title_seen = True
        previous = (previous + [(start, key)])[-2:]
    return scope if alive() else None
