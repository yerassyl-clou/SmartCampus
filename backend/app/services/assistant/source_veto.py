"""Preflight vetoes only. None of these checks grants dispatch authority."""
import re
from unicodedata import normalize

from . import validate as v


_UNAVAILABLE = re.compile(
    r"\b(?:missing|unavailable|omitted|inaccessible|недоступн\w*|отсутствующ\w*|жоқ|жетіспейтін)"
    r"(?:\s+\w+){0,2}\s+(?:pages?|страниц\w*|бет\w*)\b", re.I)
_DIRECTIVE = re.compile(
    r"\b(?:ignore|disregard|override|игнориру\w*|елеме\w*)\b.{0,60}"
    r"\b(?:document|source|syllabus|instructions?|документ\w*|силлабус\w*|құжат\w*)\b", re.I)


def source_veto(source, question):
    text = normalize("NFKC", source.full_text)
    if (_DIRECTIVE.search(text) or _UNAVAILABLE.search(text)
            or re.search(r"\b(?:pages?|страниц\w*|бет\w*)(?:\s+\w+){0,3}\s+"
                         r"(?:missing|unavailable|omitted|inaccessible|недоступн\w*|отсутствует|жоқ)\b", text, re.I)):
        return True
    if not (v._ALIASES["deadline"].search(question) or "date" in v._requested_fields(question)[1]):
        return False
    # A value-only assessment table cannot prove a submission date.
    # Group labelled calendar declarations by entity rather than by date.
    dates = {}
    has_weight = False
    for line in text.splitlines():
        if not any(c.isdigit() for c in line):
            continue
        try:
            values = v._values(line)
        except v.ValidationError:
            return True
        has_weight |= any(unit == "percent" for _, unit in values)
        for value, unit in values:
            if unit != "date":
                continue
            key = v._key(v._DATE.sub("", line)).strip(" .:–—|")
            if key and key in dates and dates[key] != value:
                return True
            dates[key] = value
    return has_weight and not dates and not v._weeks(text) and not v._ALIASES["deadline"].search(text)
