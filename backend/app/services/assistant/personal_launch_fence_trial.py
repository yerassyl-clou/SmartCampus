"""Unwired transport-seam helper for the private quota boundary rehearsal.

Capture before starting the mark transaction. Arm only after a positive commit
acknowledgment. Consume at the last synchronous transport boundary. Any
malformed, stale, repeated or unknown state is not an egress authorization.
The existing transport must also enforce its provider/policy deadlines.
"""
from datetime import datetime, timezone
from threading import Lock
from time import monotonic_ns

_MAX_HANDOFF_NS = 5_000_000_000


class LaunchFence:
    def __init__(self, *, monotonic=monotonic_ns, wall_clock=None):
        self._monotonic = monotonic
        self._wall = wall_clock or (lambda: datetime.now(timezone.utc))
        self._start = self._monotonic()
        self._not_after = None
        self._state = "new"
        self._lock = Lock()

    def after_commit(self, result, not_after):
        with self._lock:
            if self._state != "new":
                self._state = "closed"
                return False
            self._state = "closed"
            if result != "newly_marked" or type(not_after) is not datetime or not_after.tzinfo is None:
                return False
            try:
                if not_after.utcoffset() is None:
                    return False
                self._not_after = not_after.astimezone(timezone.utc)
            except (ValueError, OverflowError):
                return False
            if not self._valid_now():
                return False
            self._state = "armed"
            return True

    def _valid_now(self):
        wall = self._wall()
        if type(wall) is not datetime or wall.tzinfo is None:
            return False
        try:
            return (wall.utcoffset() is not None and wall.astimezone(timezone.utc) < self._not_after
                    and 0 <= self._monotonic() - self._start < _MAX_HANDOFF_NS)
        except (ValueError, OverflowError, TypeError):
            return False

    def take_for_transport(self):
        with self._lock:
            armed = self._state == "armed"
            self._state = "closed"
            return armed and self._valid_now()
