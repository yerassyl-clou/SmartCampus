"""Owner/thread Auto receipts, without provider transport or a second meter."""
from uuid import uuid4

from fastapi import HTTPException

from .activity import record
from .assistant_pg import _hash
from .auto_chat_assessment_pg import evaluate_local
from .workspace_pg import transaction
from ..routes.v2.assistant import AssistantQuestion
from ..routes.v2.pg_chat import save_turn, search_slot, thread
from ..services.assistant.prompt import resolve_effective_locale

_ERRORS = {
    "clarify": ("auto_source_ambiguous", "choose_source"),
    "conflict": ("auto_source_conflict", "choose_source"),
    "missing_source": ("auto_source_missing", "upload_original"),
    "processing": ("processing", "wait_source"),
    "source_ineligible": ("text_incomplete", "choose_source"),
    "legacy_source": ("text_incomplete", "upload_original"),
    "not_found": ("auto_no_evidence", "new_question"),
    "partial": ("auto_no_evidence", "local_only"),
}
_LOCAL = {
    "en": "From the course materials (local search, no external AI).",
    "ru": "По материалам курса (локальный поиск, без внешнего ИИ).",
    "kk": "Курс материалдарынан (жергілікті іздеу, сыртқы ЖИ қолданылмады).",
}
_PARTIAL = {
    "en": "Partial local answer. The remaining parts could not be verified.",
    "ru": "Частичный локальный ответ. Остальное не удалось подтвердить.",
    "kk": "Ішінара жергілікті жауап. Қалғанын растау мүмкін болмады.",
}

_INCOMPLETE_SOURCE = {
    "en": "The full extracted text is not verified. These are the available confirmed excerpts; full-document AI is unavailable for this file.",
    "ru": "Полный извлечённый текст не подтверждён. Это доступные проверенные фрагменты; ИИ по всему документу для этого файла пока недоступен.",
    "kk": "Алынған толық мәтін расталмады. Бұл қолжетімді расталған үзінділер; бұл файлға толық құжат бойынша ЖИ әзірге қолжетімсіз.",
}


def _fp(ident, body):
    return _hash(["smartcampus-auto-parent-v1", str(ident), body.model_dump(mode="json")])


def _child_payload(body, document):
    from ..services.assistant.auto_common_intents import common_intent
    common = common_intent(body.question)
    locale = common.language if common is not None else resolve_effective_locale(body.question, body.locale)
    return AssistantQuestion(question=body.question,locale=locale,
                             document_id=str(document),include_recent_context=body.include_recent_context)


def _child_fp(ident, payload):
    return _hash(["POST", f"/api/v2/threads/{ident}/assistant/messages", payload.model_dump(mode="json")])


def _ensure_install(db):
    row = db.execute("""
        SELECT coalesce(
          pg_catalog.has_table_privilege(
            pg_catalog.to_regclass('smartcampus_private.auto_chat_turns'),'SELECT')
          AND pg_catalog.has_table_privilege(
            pg_catalog.to_regclass('smartcampus_private.auto_chat_turns'),'INSERT')
          AND pg_catalog.has_column_privilege(
            pg_catalog.to_regclass('smartcampus_private.auto_chat_turns'),'state','UPDATE'),false) AS ok
        """).fetchone()
    if not row or row["ok"] is not True:
        raise HTTPException(404, "auto_turns_disabled")


def _fetch(db, actor, ident, *, turn=None, key=None, all_active=False):
    if all_active:
        return db.execute("""
            SELECT *, check_until>clock_timestamp() AS live
            FROM smartcampus_private.auto_chat_turns
            WHERE owner_key=%s AND thread_id=%s AND state<>'completed'
              AND created_at>clock_timestamp()-interval '24 hours'
            ORDER BY created_at DESC,id LIMIT 10
            """, (actor, ident)).fetchall()
    return db.execute("""
        SELECT t.*,t.check_until>clock_timestamp() AS live,
          (t.state<>'completed' OR (
            EXISTS (SELECT 1 FROM public.messages m WHERE m.owner_key=t.owner_key
              AND m.thread_id=t.thread_id AND m.id=t.user_message_id
              AND m.role='user' AND m.deleted_at IS NULL)
            AND EXISTS (SELECT 1 FROM public.messages m WHERE m.owner_key=t.owner_key
              AND m.thread_id=t.thread_id AND m.id=t.assistant_message_id
              AND m.role='assistant' AND m.deleted_at IS NULL)
          )) AS pair_visible
        FROM smartcampus_private.auto_chat_turns t WHERE t.owner_key=%s AND t.thread_id=%s
          AND (%s::uuid IS NULL OR t.id=%s) AND (%s::uuid IS NULL OR t.request_key=%s)
        """, (actor, ident, turn, turn, key, key)).fetchone()


def _outward(row):
    state = row["state"]
    code, action = row["error_code"], row["next_action"]
    if state == "generating" and not row["live"]:
        state, code, action = "uncertain", "assistant_delivery_uncertain", "check_status"
    if state == "completed" and not (row["user_message_id"] and row["assistant_message_id"]
                                      and row.get("pair_visible", True)):
        # The receipt is not permission to resurrect a removed message or
        # expose a surviving half. Keep accountable usage, never replay.
        return {
            "turn_id": str(row["id"]), "state": "rejected", "route": "none",
            "error_code": "resource_missing", "next_action": "new_question",
            "question": None, "locale": row["locale"],
            "document_id": str(row["document_id"]) if row["document_id"] else None,
            "user_message_id": None, "assistant_message_id": None, "budget": row["budget"],
        }
    route = row["route"]
    if row["budget"] == "none" and state in {"needs_input", "rejected"}:
        route = "none"
    return {
        "turn_id": str(row["id"]), "state": state, "route": route, "error_code": code,
        "next_action": action, "question": row["question"], "locale": row["locale"],
        "document_id": str(row["document_id"]) if row["document_id"] else None,
        "user_message_id": str(row["user_message_id"]) if row["user_message_id"] else None,
        "assistant_message_id": str(row["assistant_message_id"]) if row["assistant_message_id"] else None,
        "budget": row["budget"],
    }


def read_turns(actor, ident, *, turn=None, key=None):
    with transaction(actor) as db:
        _ensure_install(db)
        thread(db, actor, ident)
        if turn is None and key is None:
            return {"items": [_outward(row) for row in _fetch(db, actor, ident, all_active=True)]}
        row = _fetch(db, actor, ident, turn=turn, key=key)
        if row is None:
            raise HTTPException(404, "resource_missing")
        return _outward(row)


def open_turn(actor, ident, key, body):
    """Positive commit before a sole child may run. Only a new row returns a child."""
    fingerprint = _fp(ident, body)
    with transaction(actor) as db:
        _ensure_install(db)
        active = thread(db, actor, ident)
        db.execute("SET LOCAL statement_timeout='4s'")
        db.execute("SELECT pg_advisory_xact_lock(pg_catalog.hashtextextended(%s, 616874))",
                   (f"smartcampus-auto-turn-v1/{actor}",))
        existing = db.execute("""
            SELECT *,check_until>clock_timestamp() AS live
            FROM smartcampus_private.auto_chat_turns WHERE owner_key=%s AND request_key=%s
            """, (actor, key)).fetchone()
        if existing is not None:
            if existing["thread_id"] != ident or existing["fingerprint"] != fingerprint:
                raise HTTPException(409, "idempotency_conflict")
            return _outward(_fetch(db, actor, ident, key=key)), None
        if db.execute("""
            SELECT 1 FROM smartcampus_private.auto_chat_turns
            WHERE owner_key=%s AND state='generating' AND check_until>clock_timestamp()
            LIMIT 1
            """, (actor,)).fetchone():
            raise HTTPException(429, "auto_busy")
        if not db.execute("SELECT smartcampus_private.start_syllabus_chat() AS ok").fetchone()["ok"]:
            raise HTTPException(429, "chat_rate_limit")
        if not search_slot(db, ident, local=True):
            raise HTTPException(429, "chat_rate_limit")
        assessment = evaluate_local(db, actor, active, body)
        turn = uuid4()
        state, route, code, action, budget = "needs_input", "none", None, None, "none"
        question = body.question
        user_id, message_id, child, source_pin = None, None, None, None
        if assessment.result and (assessment.outcome == "complete" or
                                  not assessment.external_eligible
                                  and assessment.outcome in {"partial", "legacy_source"}):
            result = assessment.result
            labels = _LOCAL if assessment.outcome == "complete" else _PARTIAL
            result = {**result, "text": labels[result["locale"]] + "\n" + result["text"]}
            if assessment.outcome == "legacy_source":
                code, action = _ERRORS["legacy_source"]
                result["text"] += "\n" + _INCOMPLETE_SOURCE[result["locale"]]
            saved = save_turn(db, actor, ident, body, result, assessment.rows, include_user_id=True)
            user_id, message_id, question = saved["user_id"], saved["id"], None
            record(db, actor, turn, "user_messages")
            record(db, actor, turn, "assistant_messages")
            record(db, actor, message_id, "grounded_chat")
            state, route, budget = "completed", "local", "local_zero"
        elif (assessment.outcome in {"partial", "not_found"} and assessment.external_eligible
              and not body.local_only):
            child = _child_payload(body, assessment.document_id)
            source_pin = assessment.source_fingerprint
            if not source_pin:
                raise HTTPException(503, "assistant_unavailable")
            state, route, action, budget = "generating", "external", "check_status", "unknown"
        else:
            code, action = _ERRORS[assessment.outcome]
        row = db.execute("""
            INSERT INTO smartcampus_private.auto_chat_turns(
                id,owner_key,thread_id,request_key,fingerprint,child_fingerprint,document_id,source_fingerprint,
                question,locale,state,route,error_code,next_action,budget,user_message_id,assistant_message_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            RETURNING *,true AS live
            """, (turn, actor, ident, key, fingerprint, _child_fp(ident, child) if child else None,
                   assessment.document_id, source_pin, question, body.locale, state, route, code,
                   action, budget, user_id, message_id)).fetchone()
        return _outward(row), ((row["child_key"], child, source_pin, row["child_fingerprint"], assessment.broad_cf_only) if child else None)


_BEFORE_SEND = {
    "assistant_consent_required": "grant_consent",
    "assistant_notice_changed": "grant_consent",
    "assistant_follow_up_changed": "grant_consent",
    "context_too_large": "local_only",
    "text_incomplete": "upload_original",
    "processing": "wait_source",
    "resource_missing": "choose_source",
    "assistant_disabled": "local_only",
    "assistant_rate_limit": "local_only",
    "assistant_personal_budget_limit": "local_only",
    "assistant_daily_limit": "local_only",
    "assistant_busy": "local_only",
    "assistant_provider_limit": "local_only",
    "assistant_provider_minute_limit": "local_only",
    "assistant_provider_daily_limit": "local_only",
}
_FAILURE = set(_BEFORE_SEND) | {
    "assistant_invalid_output", "assistant_timeout", "assistant_unavailable", "assistant_operation_closed"
}


def close_child(actor, ident, turn, error):
    """Inspect the authoritative child without any replay or settlement here."""
    with transaction(actor) as db:
        thread(db, actor, ident)
        row = _fetch(db, actor, ident, turn=turn)
        if row is None:
            raise HTTPException(404, "resource_missing")
        if row["state"] != "generating":
            return _outward(row)
        op = db.execute("""
            SELECT o.state,o.message_id,
                EXISTS (
                  SELECT 1 FROM smartcampus_private.assistant_attempts a WHERE a.operation_id=o.id
                    AND a.status IN ('sending','reserved')
                ) AS unresolved,
                EXISTS (
                  SELECT 1 FROM smartcampus_private.assistant_attempts a WHERE a.operation_id=o.id
                    AND a.actual_units IS NOT NULL
                ) AS accounted,
                EXISTS (
                  SELECT 1 FROM smartcampus_private.assistant_attempts a WHERE a.operation_id=o.id
                    AND a.status='uncertain'
                ) AS delivery_uncertain,
                EXISTS (
                  SELECT 1 FROM smartcampus_private.assistant_attempts a WHERE a.operation_id=o.id
                    AND a.actual_units IS NULL AND NOT (
                        a.status='rejected' AND a.error_class IS NOT DISTINCT FROM 'not_dispatched')
                ) AS accounting_unknown,
                o.first_sent_at IS NOT NULL AS marked
            FROM smartcampus_private.assistant_operations o
            WHERE o.owner_key=%s AND o.thread_id=%s AND o.operation_key=%s AND o.document_id=%s
              AND o.request_fingerprint=%s AND o.source_fingerprint=%s
            """, (actor, ident, row["child_key"], row["document_id"], row["child_fingerprint"],
                  row["source_fingerprint"])).fetchone()
        from .assistant_local_fallback import auto_pre_send_retired
        if (op is None and error in {"assistant_timeout", "assistant_unavailable"}
                and auto_pre_send_retired(db, actor, row)):
            # Recovery found no publishable evidence after retiring the key.
            state, code, action, budget = "needs_input", error, "local_only", "none"
        elif op is None and error in _BEFORE_SEND:
            state, code, action, budget = "needs_input", error, _BEFORE_SEND[error], "none"
        elif ((op is not None and (op["state"] == "uncertain" or op["delivery_uncertain"]))
              or error == "assistant_delivery_uncertain"):
            state, code, action, budget = "uncertain", "assistant_delivery_uncertain", "check_status", "unknown"
        elif (op is not None and op["state"] in {"failed", "cancelled"} and not op["unresolved"]
              and not op["message_id"] and error in _FAILURE):
            state = "needs_input" if error in _BEFORE_SEND else "rejected"
            code, action = error, _BEFORE_SEND.get(error, "local_only")
            if op["accounting_unknown"] or (op["marked"] and not op["accounted"]):
                budget = "unknown"
            elif op["marked"] and op["accounted"]:
                budget = "external_metered"
            else:
                budget = "none"
        elif error == "assistant_timeout":
            # Held usage remains with the existing provider ledger.
            state, code, action, budget = "uncertain", "assistant_delivery_uncertain", "check_status", "unknown"
        else:
            # A newer snapshot may have committed the pair in the meantime.
            # Remain read-only on a lost/ambiguous ack. No fallback send.
            return _outward(_fetch(db, actor, ident, turn=turn))
        changed = db.execute("""
            UPDATE smartcampus_private.auto_chat_turns
            SET state=%s,error_code=%s,next_action=%s,budget=%s
            WHERE owner_key=%s AND thread_id=%s AND id=%s AND state='generating'
            RETURNING *,check_until>clock_timestamp() AS live
            """, (state, code, action, budget, actor, ident, turn)).fetchone()
        return _outward(changed or _fetch(db, actor, ident, turn=turn))
