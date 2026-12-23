"""Numeric focus hints from the exact already-authorized syllabus only."""
import re

from .context import FullSyllabusContext
from .providers.cloudflare import MODEL

OUTLINE_FIELD = "syllabus_outline_lines"
_OVERVIEW_REQUEST = re.compile(
    r"^\s*(?:please\s+)?(?:summari[sz]e\s+(?:the|this)\s+(?:course|syllabus)\b"
    r"|give\s+(?:a\s+)?(?:course|syllabus)\s+overview\b)", re.I,
)
OutlineLines = dict[str, list[int]]


def cloudflare_only_recipient(prepared, approved_notices) -> bool:
    ids = getattr(prepared, "recipient_ids", ())
    if type(ids) is not tuple or len(ids) != 1 or type(ids[0]) is not str:
        return False
    notice = approved_notices.get(ids[0])
    return (
        getattr(notice, "provider", None) == "cloudflare"
        and getattr(notice, "operator", None) in ("Cloudflare", "cloudflare")
        and getattr(notice, "model", None) == MODEL
    )


def outline_lines(source: FullSyllabusContext, *, question: str, locale: str) -> OutlineLines | None:
    if (type(source) is not FullSyllabusContext or source.coverage != "manifest_verified"
            or locale != "en" or type(question) is not str
            or not _OVERVIEW_REQUEST.search(question)):
        return None

    # No change to validation or the source manifest. With no existing
    # claims, this closed extractor returns objective, 2–6 assessment rows,
    # deadline, deliverable (in that order), or nothing on ambiguity.
    from .validate import ValidationError, _verified_outline_excerpts

    try:
        excerpts = _verified_outline_excerpts(question, source, [])
    except ValidationError:
        return None
    if not 5 <= len(excerpts) <= 9 or len(set(excerpts)) != len(excerpts):
        return None
    targets = frozenset(excerpts)
    places: dict[str, int] = {}
    for number, raw in enumerate(source.full_text.split("\n"), start=1):
        line = raw.strip()
        if line in targets:
            if line in places:
                return None
            places[line] = number
    if places.keys() != targets:
        return None

    objective, *grades, deadline, artifact = (places[line] for line in excerpts)
    if grades != sorted(grades):
        return None
    return {"objective": [objective], "grading": grades, "deadline": [deadline], "deliverable": [artifact]}


def outline_field_matches(envelope: dict, expected: OutlineLines | None) -> bool:
    if type(envelope) is not dict:
        return False
    if expected is None:
        return OUTLINE_FIELD not in envelope
    got = envelope.get(OUTLINE_FIELD)
    return (type(got) is dict and got.keys() == expected.keys()
            and all(type(numbers) is list and all(type(n) is int for n in numbers)
                    for numbers in got.values())
            and got == expected)
