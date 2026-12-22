"""Citation-only continuity. Never retrieve previous question or answer text."""
from dataclasses import dataclass, field
from hashlib import sha256
from uuid import UUID

from ..routes.v2.assistant import AssistantFailure


@dataclass(frozen=True, slots=True)
class FollowUpReferences:
    message_id: UUID = field(repr=False)
    lines: tuple[tuple[int, int], ...]


def find_references(db, actor, thread_id, source, notice_version, consent_epoch):
    if source.coverage != "manifest_verified" or consent_epoch is None:
        return None
    # Look at the last visible turn only. The CTE projects neither ordinary
    # message content nor an old assistant answer, even if no prior AI matched.
    rows = db.execute("""
        WITH latest AS (
          SELECT m.id,m.role FROM public.messages m
          WHERE m.owner_key=%s AND m.thread_id=%s AND m.deleted_at IS NULL
          ORDER BY m.chat_seq DESC LIMIT 1
        )
        SELECT o.message_id, c.ordinal, c.chunk_id, c.quote_start, c.quote_end, c.quote_hash
        FROM latest m
        JOIN smartcampus_private.assistant_operations o ON o.message_id=m.id AND m.role='assistant'
        JOIN smartcampus_private.assistant_message_metadata h
          ON (h.owner_key,h.thread_id,h.document_id,h.message_id)=(o.owner_key,o.thread_id,o.document_id,m.id)
        JOIN public.message_citations c ON (c.owner_key,c.message_id,c.document_id)=(o.owner_key,m.id,o.document_id)
        WHERE o.owner_key=%s AND o.thread_id=%s AND o.document_id=%s AND o.state='succeeded'
          AND o.source_fingerprint=%s AND o.notice_version=%s AND o.consent_epoch=%s
          AND h.outcome IN ('grounded','partial','conflict')
        ORDER BY c.ordinal LIMIT 2
        """, (actor, thread_id, actor, thread_id, source.document_id, source.fingerprint,
                notice_version, consent_epoch)).fetchall()
    if not rows:
        return None
    spans = {span.chunk_id: span for span in source.spans}
    prior = rows[0]["message_id"]
    lines = set()
    for ordinal, row in enumerate(rows, 1):
        span = spans.get(row["chunk_id"])
        start, end = row["quote_start"], row["quote_end"]
        if (row["message_id"] != prior or row["ordinal"] != ordinal or span is None
                or type(start) is not int or type(end) is not int or not 0 <= start < end <= len(span.excerpt)):
            return None
        quote = span.excerpt[start:end]
        if sha256((span.locator + "\0" + quote).encode()).hexdigest() != row["quote_hash"] or not quote.strip():
            return None
        # Inclusive 1-based line numbers in the exact complete syllabus text.
        # No quote, database identifier, locator text or historical turn leaves.
        first = source.full_text.count("\n", 0, span.start + start) + 1
        last = source.full_text.count("\n", 0, span.start + end - 1) + 1
        lines.add((first, last))
    return FollowUpReferences(prior, tuple(sorted(lines)))


def check_references(db, actor, thread_id, live_source, prepared):
    if prepared.follow_up_refs is not None and (
        not prepared.include_recent_context or find_references(db, actor, thread_id, live_source,
            prepared.notice_version, prepared.consent_epoch) != prepared.follow_up_refs
    ):
        raise AssistantFailure("assistant_follow_up_changed")
