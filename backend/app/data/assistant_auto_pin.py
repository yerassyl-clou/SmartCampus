"""Private call-path pin for one positively committed Auto parent.

No HTTP callers can supply this context. No store/resolver/adapter or secret
is introduced here. Existing external claim, attempt and settlement paths
remain authoritative.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AutoSourcePin:
    owner: UUID = field(repr=False)
    turn: UUID = field(repr=False)
    thread: UUID = field(repr=False)
    child: UUID = field(repr=False)
    document: UUID = field(repr=False)
    source_fingerprint: str = field(repr=False)
    child_fingerprint: str = field(repr=False)
    # Private server-selected child mode from the committed parent. The
    # HTTP DTO has no such field. A broad CF-only child keeps the original
    # question's general strict validation instead of P1 alias semantics.
    broad_cf_only: bool = False
    # In-process only. Exact current-source passages already independently
    # checked for this request. Never included in a prompt, DTO or log.
    compact_rows: tuple[str, ...] = field(default=(), repr=False)

    def matches(self, actor, thread, key, document, source_fingerprint, child_fingerprint):
        return (
            (str(self.owner), self.thread, self.child, self.document)
            == (str(actor), thread, key, document)
            and self.source_fingerprint == source_fingerprint
            and self.child_fingerprint == child_fingerprint
        )


auto_source_pin: ContextVar[AutoSourcePin | None] = ContextVar("auto_source_pin", default=None)


@contextmanager
def bind_auto_source(pin: AutoSourcePin):
    if type(pin) is not AutoSourcePin or type(pin.broad_cf_only) is not bool or auto_source_pin.get() is not None:
        raise ValueError("invalid_auto_source_pin")
    token = auto_source_pin.set(pin)
    try:
        yield
    finally:
        auto_source_pin.reset(token)


def bind_published_pair(db, pin: AutoSourcePin, user_message_id, assistant_message_id):
    """Commit the IDs and existing external publication in the very same transaction."""
    return db.execute("""
        UPDATE smartcampus_private.auto_chat_turns
        SET state='completed',budget='external_metered',question=NULL,
            error_code=NULL,next_action=NULL,user_message_id=%s,assistant_message_id=%s
        WHERE owner_key=%s AND id=%s AND thread_id=%s AND child_key=%s AND document_id=%s
          AND child_fingerprint=%s AND source_fingerprint=%s
          AND state='generating' AND route='external' AND check_until>clock_timestamp()
        """, (user_message_id, assistant_message_id, pin.owner, pin.turn, pin.thread,
               pin.child, pin.document, pin.child_fingerprint, pin.source_fingerprint)).rowcount == 1


def bind_local_recovery_pair(db, pin: AutoSourcePin, user_message_id, assistant_message_id, budget):
    """Bind the existing local recovery writer, preserving the sole child."""
    if budget not in {"local_zero", "external_metered"}:
        return False
    return db.execute("""
        UPDATE smartcampus_private.auto_chat_turns
        SET state='completed',route='local',budget=%s,question=NULL,
            error_code=NULL,next_action=NULL,user_message_id=%s,assistant_message_id=%s
        WHERE owner_key=%s AND id=%s AND thread_id=%s AND child_key=%s AND document_id=%s
          AND child_fingerprint=%s AND source_fingerprint=%s
          AND state='generating' AND route='external' AND check_until>clock_timestamp()
        """, (budget, user_message_id, assistant_message_id, pin.owner, pin.turn, pin.thread,
               pin.child, pin.document, pin.child_fingerprint, pin.source_fingerprint)).rowcount == 1
