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
        if _SECTION.search(key):
            return start
        for i in range(len(previous)):
            parts = previous[i:]
            prefix = " ".join(text for _, text in parts) + " "
            # Direct current-line labels were handled above. A joined match
            # must begin within preceding text, not borrow an unrelated
            # ordinary sentence as a scope boundary.
            joined = _SECTION.search(prefix + key)
            if joined and joined.start() < len(prefix):
                return parts[0][0]
        title = v._LOCAL_OVERVIEW_TITLE.fullmatch(key)
        if title and title["title"]:
            title_seen = True
        previous = (previous + [(start, key)])[-2:]
    return scope if alive() else None
