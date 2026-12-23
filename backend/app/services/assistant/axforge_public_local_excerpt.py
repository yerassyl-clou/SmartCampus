"""Volatile exact local excerpts, never AxForge output or chat history."""
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
import json
import re

from ...routes.v2.assistant import Citation
from .context import FullSyllabusContext, SourceSpan
from .axforge_public_delivery import ReviewedSource
from .axforge_public_policy import DIRECT, PublicPolicy, RECIPIENT, _INTENTS, _SLOTS, _digest, _pairs, encode_curated_edition
from .axforge_public_notice import VERSION

KNOWN_INVALID = "known_invalid"
KNOWN_CANCELLED = "known_cancelled_before_mark"


@dataclass(frozen=True, slots=True)
class LocalPublicExcerpt:
    """Only a locally re-proven source view; no durable ID or provider."""
    reason: str
    citations: tuple[Citation, ...] = field(repr=False)


def select_public_local_excerpt(source, grant, live, intent, reason):
    if (type(source) is not ReviewedSource or type(grant) is not PublicPolicy
            or grant.delivery_mode != DIRECT or grant.edition != source.edition
            or type(live) is not FullSyllabusContext or live.coverage != "manifest_verified"
            or source.document != live.document_id or source.source_fingerprint != live.fingerprint
            or source.recipient != RECIPIENT or source.notice != VERSION
            or source.include_history is not False or source.include_tasks is not False
            or type(intent) is not str or intent not in _INTENTS
            or reason not in (KNOWN_INVALID, KNOWN_CANCELLED)
            or type(source.canonical_sections) is not str or not 1<=len(source.canonical_sections)<=24000
            or not source.canonical_sections.isascii() or not _digest(grant.edition_sha)
            or not compare_digest(sha256(source.canonical_sections.encode("ascii")).hexdigest(),grant.edition_sha)):
        return None
    try:
        sections = json.loads(source.canonical_sections, object_pairs_hook=_pairs)
        if source.canonical_sections != encode_curated_edition(sections):
            return None
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return None
    slots = _SLOTS if intent == "summary" else (intent,)
    citations, used = [], set()
    for slot in slots:
        # Entire reviewed section, or whole literal line/sentence only.
        # Never repair paraphrases or take arbitrary partial words/offsets.
        text = sections[slot]
        candidates = [text]
        for line in text.splitlines():
            candidates.append(line.strip())
            candidates.extend(part.strip() for part in re.split(r"(?<=[.!?])\s+",line))
        for quote in dict.fromkeys(candidates):
            if not 12 <= len(quote) <= 350 or quote != quote.strip() or text.count(quote) != 1:
                continue
            matched = [span for span in live.spans if type(span) is SourceSpan and quote in span.excerpt]
            if len(matched) != 1:
                continue
            span = matched[0]
            if span.chunk_id in used or span.excerpt.count(quote) != 1:
                continue
            used.add(span.chunk_id)
            citations.append(Citation(document_id=source.document, chunk_id=span.chunk_id,
                                      page_or_section=span.locator, quote=quote))
            break
    return LocalPublicExcerpt(reason, tuple(citations)) if citations else None
