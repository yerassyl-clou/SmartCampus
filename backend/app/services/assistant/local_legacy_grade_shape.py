"""Negative-only recognizer of the unresolved old PDF assessment layout."""
import re
from .context import FullSyllabusContext

_PAGE = re.compile(r"page:([1-9][0-9]{0,5})(?:,row:([1-9][0-9]{0,5}))?")
_GRADE = re.compile(r"(?:оценивание|assessment|grading|evaluation|бағалау)\s*[:.]?", re.I)
_COMPONENT = re.compile(r"(?:компонент(?:ы)?|component(?:s)?|құрамдас(?:тар)?)(?:\s+(?:вес(?:а)?|weight(?:s)?|салмақ(?:тар)?))?", re.I)

def recognizable_legacy_grade_layout(source):
    if (type(source) is not FullSyllabusContext or source.coverage!="manifest_verified"
            or not 2<=len(source.spans)<=200 or source.utf8_bytes>128*1024):
        return False
    groups={}
    for span in source.spans:
        m=_PAGE.fullmatch(span.locator)
        if not m:return False
        groups.setdefault(int(m[1]),[]).append(span.excerpt)
    if 1 not in groups or 2 not in groups:return False
    lines=[x.strip() for x in "\n".join(groups[2]).splitlines() if x.strip()]
    # Header may appear after qualifiers. Shape proves no current role.
    return any(_GRADE.fullmatch(a) and _COMPONENT.fullmatch(b)
               for a,b in zip(lines,lines[1:]))
