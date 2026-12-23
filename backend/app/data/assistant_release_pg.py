"""Production-only release sequence guard inside the business transaction."""
from dataclasses import dataclass
import re

from ..routes.v2.assistant import AssistantFailure

_DEPLOYMENT_ID = re.compile(r"dpl_[A-Za-z0-9]{8,64}\Z", re.ASCII)


@dataclass(frozen=True, slots=True)
class ReleaseSequencePin:
    """Exact latest sequence pair from the trusted verifier, no capsule/body."""
    deployment_id: str
    issue_sequence: int
    revoke_sequence: int
    expires_at: int

    def __post_init__(self):
        if (type(self.deployment_id) is not str or not _DEPLOYMENT_ID.fullmatch(self.deployment_id)
                or any(type(sequence) is not int or not 0 < sequence < 2**63
                       for sequence in (self.issue_sequence, self.revoke_sequence))
                or type(self.expires_at) is not int or not 0 < self.expires_at <= 4_102_444_800):
            raise ValueError("invalid release sequence pin")


def lock_production_release(db, prepared):
    """Apply the release guard to a prepared dispatch or publication."""
    pin = prepared.release_pin
    if prepared.production_scope is False and pin is None:
        return
    if prepared.production_scope is not True:
        raise AssistantFailure("assistant_disabled")
    lock_release_pin(db, pin)


def lock_release_pin(db, pin):
    """Lock exact active watermarks in the verified actor's business transaction.

    Test expiry against the DB clock *after* obtaining the locks. Never use
    this guard across network I/O or for a user's consent withdrawal.
    """
    if type(pin) is not ReleaseSequencePin:
        raise AssistantFailure("assistant_disabled")
    row = db.execute("""
        WITH locked AS MATERIALIZED (
          SELECT smartcampus_private.assistant_lock_release_approvals(%s,%s,%s) AS admitted
        )
        SELECT admitted AND clock_timestamp() < to_timestamp(%s) AS admitted FROM locked
        """, (pin.deployment_id, pin.issue_sequence, pin.revoke_sequence, pin.expires_at)).fetchone()
    if not row or row.get("admitted") is not True:
        raise AssistantFailure("assistant_disabled")


def read_attestation(*, actor, deployment_id):
    """Retrieve only the active issue record. Its signed digest is checked separately."""
    from .workspace_pg import transaction
    if not isinstance(deployment_id, str) or not _DEPLOYMENT_ID.fullmatch(deployment_id):
        return None
    with transaction(actor, consent=True, repeatable=False) as db:
        row = db.execute("""
            select smartcampus_private.assistant_read_attestation(%s) as proof
        """, (deployment_id,)).fetchone()
    return row["proof"] if row else None
