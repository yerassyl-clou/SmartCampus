"""Production-only document and canary eligibility, enforced per transaction."""
from ..routes.v2.assistant import AssistantFailure
from ..services.assistant.audience import SYNTHETIC_CANARY_QUESTIONS


def production_catalog_allowed(prepared, question):
    """Initial gate; policy and document state are checked again before egress."""
    if getattr(prepared, "declared_syllabus", False) is not True:
        return False
    mode = getattr(prepared, "rollout", None)
    return mode == "all" or (
        mode == "allowlist" and getattr(prepared, "synthetic_approved", False) is True
        and isinstance(question, str) and question in SYNTHETIC_CANARY_QUESTIONS
    )


def check_production_audience(db, payload, prepared, live_rollout):
    if not prepared.production_scope:
        return
    if live_rollout != prepared.rollout or not production_catalog_allowed(prepared, payload.question):
        raise AssistantFailure("assistant_disabled")
    # The caller has checked the actor, thread, immutable source and notice.
    # SQL locks rollout and the current exact fixture through the dispatch mark.
    row = db.execute("""
        SELECT smartcampus_private.assistant_production_audience(%s,%s) AS admitted
    """, (payload.document_id, prepared.rollout)).fetchone()
    if not row or row["admitted"] is not True:
        raise AssistantFailure("assistant_disabled")
