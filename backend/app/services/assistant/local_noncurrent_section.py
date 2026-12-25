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
    r"архивн\w*|устарев\w*|неактуальн\w*|устарел(?:а|о|и)?|чернов\w*|"
    r"өткен|алдыңғы|бұрынғы|бұрын|былтырғы|ескі|ескірген|мұрағат\w*|тарихи)", re.I
)
_PERIOD_OR_RESOURCE = re.compile(
    r"(?:semesters?|terms?|trimesters?|years?|versions?|editions?|revisions?|syllab(?:us(?:es)?|i)|curricul(?:um|a)|"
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
    r"(?:semesters?|terms?|trimesters?|years?|versions?|editions?|revisions?|syllab(?:us(?:es)?|i)|curricul(?:um|a)|"
    r"materials?|notes?|documents?|sources?|content|handouts?|references?|programmes?|programs?|"
    r"outlines?|calendars?|schedules?|records?|polic(?:y|ies)|texts?|"
    r"семестр\w*|триместр\w*|год\w*|лет|верс\w*|редакци\w*|период\w*|силлабус\w*|"
    r"материал\w*|конспект\w*|заметк\w*|документ\w*|источник\w*|программ\w*|"
    r"расписан\w*|календар\w*|план\w*|"
    r"тоқсан\w*|жыл\w*|нұсқа\w*|редакци\w*|кезең\w*|силлабус\w*|"
    r"материал\w*|құжат\w*|дереккөз\w*|жазба\w*|бағдарлама\w*|кесте\w*)", re.I
)
# Derived-source nouns/participles describe an excerpt, copy, extract or
# adaptation of another source. They are structural vocabulary only;
# unlike a bare occurrence of "excerpt", a past/invalid epoch of the
# source (or an explicit stale status of the derivative itself) is still
# required. This handles inflected genitives and suffixes without a
# catalogue of exact translated heading strings.
_DERIVED_SOURCE_ROLE = re.compile(
    r"(?:excerpts?|extracts?|quotations?|quotes?|fragments?|copies|copy|reprints?|reproductions?|"
    r"transcripts?|transcriptions?|adaptations?|translations?|summar(?:y|ies)|"
    r"выдержк\w*|выписк\w*|отрыв(?:ок|к\w*)|цитат\w*|фрагмент\w*|копи\w*|перепечатк\w*|"
    r"извлечен\w*|адаптаци\w*|перевод\w*|үзінді\w*|көшірме\w*|дәйексөз\w*|аударма\w*)", re.I
)
_DERIVATION_WORD = re.compile(
    r"(?:excerpted|extracted|copied|quoted|reproduced|reprinted|transcribed|adapted|translated|derived|"
    r"taken|drawn|based|annotated|взят\w*|извлеч[её]н\w*|заимствован\w*|скопирован\w*|"
    r"привед[её]н\w*|адаптирован\w*|перевед[её]н\w*|келтірілген|алынған|көшірілген|бейімделген)", re.I
)
_DIRECT_STALE_MODIFIER = re.compile(
    r"(?:old|outdated|superseded|obsolete|archiv(?:ed|al)?|draft|"
    r"стар(?:ый|ого|ому|ым|ая|ой|ую|ое|ые|ых|ыми)|устарев\w*|устарел(?:а|о|и)?|архивн\w*|неактуальн\w*|"
    r"ескі|ескірген|мұрағат\w*)", re.I
)
# Connectors, metadata qualifiers, and copulas only: not instructional
# subject/verbs such as students use/compare/study/discuss materials.
_METADATA_WORD = re.compile(
    r"(?:the|a|an|of|from|for|in|on|during|as|and|or|only|to|"
    r"these|this|that|those|preceding|following|below|above|attached|not|current|valid|active|"
    r"official|approved|academic|teaching|learning|original|updated|revised|used|carried|over|retained|reused|prepared|compiled|issued|written|supplementary|supplemental|additional|instructional|educational|by|"
    r"is|are|was|were|belong(?:s)?|appl(?:y|ies)|s|source|copy|copies|date|dated|effective|spring|fall|autumn|winter|summer|"
    r"из|за|для|по|и|или|с|со|на|в|от|к|этот|эта|это|эти|этого|"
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


# Direct demonstrative source-status assertions can qualify the preceding
# content even when its noun is not in the heading vocabulary. Keep this
# a bounded, complete negative declaration (not arbitrary past-tense prose).
_DEICTIC_STALE = re.compile(
    r"(?:this|that|these|those|the preceding|the above)\s+[^\W\d_]+(?:\s+[^\W\d_]+){0,3}\s+"
    r"(?:is|are|was|were)\s+(?:obsolete|outdated|superseded|not current|not valid|no longer current|no longer applicable)|"
    r"(?:этот|эта|это|эти|данн\w*)\s+[^\W\d_]+(?:\s+[^\W\d_]+){0,3}\s+"
    r"(?:устарел(?:а|о|и)?|не актуальн\w*|больше не действу\w*)|"
    r"(?:бұл|осы)\s+[^\W\d_]+(?:\s+[^\W\d_]+){0,3}\s+"
    r"(?:ескірген|өзекті емес|қолданылмайды)", re.I
)


def _temporal_source_attachment(words):
    """In a derivative phrase the temporal marker must qualify a source
    or academic period, not an intervening topical word such as project.
    """
    for i,word in enumerate(words):
        if not _PAST.fullmatch(word):
            continue
        if i>0 and _SOURCE_OR_EPOCH.fullmatch(words[i-1]):
            return True
        for following in words[i+1:i+5]:
            if _SOURCE_OR_EPOCH.fullmatch(following):
                return True
            if not (_METADATA_WORD.fullmatch(following) or following.isdecimal()):
                break
    return False


def _epoch_heading_start(line):
    """Beginning of a delimited old-version/resource qualifier, or None."""
    # Token precheck on the original normalized line makes ordinary
    # document rows cheap; only qualifying structural phrases are parsed.
    if not any(_PAST.fullmatch(word) for word in _TOKEN.findall(line)) and not _STATUS.search(line):
        return None
    for lead in _HEADING_START.finditer(line):
        pos = lead.end()
        tail = line[pos:]
        endmark = _HEAD_END.search(tail)
        head = (tail[:endmark.start()] if endmark else tail).strip().strip('"«»“”„').strip()
        variants = (head, head.split("(", 1)[0].strip()) if "(" in head else (head,)
        for candidate in variants:
            if not 2 <= len(candidate) <= 200:
                continue
            words = _TOKEN.findall(candidate)
            if not 2 <= len(words) <= 24:
                continue
            if re.sub(r"[\s()'’/,‐‑-]+", "", _TOKEN.sub("", candidate)):
                continue
            if _DEICTIC_STALE.fullmatch(candidate):
                return lead.start()
            status = bool(_STATUS.search(candidate))
            if not (any(_PAST.fullmatch(w) for w in words) or status):
                continue
            derived = any(_DERIVED_SOURCE_ROLE.fullmatch(w) or _DERIVATION_WORD.fullmatch(w)
                          for w in words)
            source = any(_SOURCE_OR_EPOCH.fullmatch(w) for w in words)
            direct_stale_derivative = any(
                _DERIVED_SOURCE_ROLE.fullmatch(w) and
                (status or (i > 0 and _DIRECT_STALE_MODIFIER.fullmatch(words[i-1]))
                 or (i+1<len(words) and _DIRECT_STALE_MODIFIER.fullmatch(words[i+1]))
                 or (i+2<len(words) and words[i+1] in {"is","are","was","were"}
                     and _DIRECT_STALE_MODIFIER.fullmatch(words[i+2])))
                for i,w in enumerate(words))
            if not (source or direct_stale_derivative):
                continue
            if derived and not (status or direct_stale_derivative or _temporal_source_attachment(words)):
                continue
            # A colon/dash in ordinary teaching prose does not make its
            # subordinate derived-source object a new section. A derived
            # noun phrase is structural only at a real line start, after
            # completed sentence/cell delimiter, or with its own header
            # delimiter. E.g. "Students compare: excerpts ..." is prose.
            if (derived and lead.start()>0 and line[lead.start()] not in ".!?|"
                    and not (endmark and endmark[0] in ":|")):
                continue
            if all(w.isdecimal() or _PAST.fullmatch(w) or _PERIOD_OR_RESOURCE.fullmatch(w)
                   or _METADATA_WORD.fullmatch(w) or _DERIVED_SOURCE_ROLE.fullmatch(w)
                   or _DERIVATION_WORD.fullmatch(w) or status and _STATUS_WORD.fullmatch(w)
                   for w in words):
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


def standalone_noncurrent_boundary(source, boundary):
    """A pure forward section label, not a mixed qualifier/claim line.

    Used only to prevent the neighbor veto for the preceding independently
    verified fact from treating a later heading as its own qualifier.
    Never allow a mixed line, a split fragment or a nonphysical offset.
    """
    full=source.full_text
    if boundary is None or not 0<boundary<len(full) or full[boundary-1]!="\n":
        return False
    end=full.find("\n",boundary)
    line=_key(full[boundary:end if end>=0 else len(full)])
    head=line.rstrip(" :.")
    if not head or len(head)>200:
        return False
    # The exact old-role regex consumes heading decorations; semantic
    # headings must be complete structural phrases, without trailing body.
    if _SECTION.fullmatch(head):
        return True
    # A direct status declaration (e.g. "This material is obsolete.")
    # can qualify the preceding source itself, not prove a new section.
    # Only an explicitly delimited, nominal semantic header is safe here.
    words=_TOKEN.findall(head)
    return bool(line.endswith(":") and not _STATUS.search(head)
                and not any(w in {"is","are","was","were","this","these","это","данный","данная","бұл","осы"}
                            for w in words)
                and not re.search(r"[:|;–—.!?]",head) and _epoch_heading_start(head)==0)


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
