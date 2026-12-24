"""An additive, own-actor read; never resolves credentials or emits traffic."""
from datetime import timedelta

from pydantic import ValidationError
from psycopg import Error

from ..routes.v2.assistant import AssistantBudgetV1


def read_budget(db, status, personal):
    """Legacy status survives an optional meter read/schema failure."""
    try:
        with db.transaction():  # optional query uses a savepoint, preserving prior personal status
            row = db.execute("""
                SELECT smartcampus_private.api_cf_fair_share_v1(%s) AS budget
            """, (status.notice_version,)).fetchone()
    except Error:
        return None
    if not row or row["budget"] is None:
        return None
    try:
        budget = AssistantBudgetV1.model_validate(row["budget"])
        if not timedelta(0) < budget.resets_at - status.server_time <= timedelta(days=1):
            return None
        if not status.consent.accepted:
            # Do not show a stale positive value if a consent write raced GET.
            return (budget if budget.state == "unavailable" else None)
        if budget.state == "available" and (personal["daily_used"] >= status.daily_limit
                or type(personal.get("rolling_used")) is int and type(personal.get("rolling_limit")) is int
                   and personal["rolling_used"] >= personal["rolling_limit"]):
            # Retained shared 15-request safety fence is orthogonal to units.
            return budget.model_copy(update={"state": "limited", "shared_burst_available": False})
        return budget
    except (ValidationError, TypeError):
        return None
