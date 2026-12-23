"""An explicitly requested, owner-only excerpt after a durable AI failure."""
from dataclasses import replace
import re
from uuid import NAMESPACE_URL, uuid5

from .activity import record
from .assistant_pg import _hash
from .assistant_publish_pg import _fresh_source
from .workspace_pg import mutate, transaction
from ..routes.v2.assistant import AssistantFailure
from ..routes.v2.pg_chat import extract_answer, messages, save_turn, search_slot, thread
from ..services.assistant.prompt import resolve_effective_locale
from ..services.assistant.validate import _safe_quote_for_text
from ..services.syllabus_answers import plan, structured_answer

_TERMINAL = {"uncertain": "uncertain", "failed": "invalid_output"}
_LABEL = {
    "en": "From the selected syllabus (local search, no new AI request; this may cover only part of the question).",
    "ru": "Из выбранного силлабуса (локальный поиск без нового запроса к ИИ; ответ может быть неполным).",
    "kk": "Таңдалған силлабустан (жергілікті іздеу, ЖИ-ге жаңа сұрау жіберілген жоқ; жауап толық болмауы мүмкін).",
}


def _local_answer(payload, source, course_title):
    rows = [dict(document_id=str(source.document_id), chunk_id=str(span.chunk_id),
                 page_or_section=span.locator, quote=span.excerpt) for span in source.spans]
    by_chunk = {row["chunk_id"]: row for row in rows}
    request_plan = replace(plan(payload.question, payload.locale), locale=payload.locale)
    if not request_plan.fields and re.fullmatch(
        r"(?:(?:please )?summari[sz]e (?:the|this) (?:syllabus|course)|"
        r"кратко изложи(?:те)? (?:этот )?силлабус)[.!?]?", payload.question, re.I
    ):
        request_plan = replace(request_plan, fields=("overview",))

    def safe(result):
        if result["kind"] != "grounded" or not result["citations"]:
            return False
        if not _safe_quote_for_text(re.sub(r"\[\d+\]", "", result["text"])):
            return False
        for citation in result["citations"]:
            row = by_chunk.get(citation["chunk_id"])
            quote = citation["quote"]
            if (row is None or citation["document_id"] != row["document_id"]
                    or citation["page_or_section"] != row["page_or_section"]
                    or not _safe_quote_for_text(quote) or quote not in row["quote"]):
                return False
        return len(result["citations"]) <= 32

    # Existing structured local answers provide supported syllabus facts. KK
    # uses the verbatim extractor rather than the bilingual structured copy.
    result = None
    if request_plan.fields and payload.locale != "kk":
        result = structured_answer(request_plan, rows, {"ready"}, course_title=course_title,
                                   syllabus_ids={str(source.document_id)})
    if result is None or not safe(result):
        result = extract_answer(payload, rows)
    if not safe(result):
        raise AssistantFailure("assistant_local_no_evidence")
    return {**result, "text": _LABEL[payload.locale] + "\n" + result["text"]}, rows


def local_after_terminal(request, actor, thread_id, key, payload):
    locale = resolve_effective_locale(payload.question, payload.locale)
    payload = payload.model_copy(update={"locale": locale})
    body = payload.model_dump(mode="json")
    fingerprint = _hash(["POST", "/api/v2/threads/" + str(thread_id) + "/assistant/messages", body])
    local_key = uuid5(NAMESPACE_URL, f"smartcampus/assistant/local-answer-v1/{actor}/{key}")
    with transaction(actor, consent=True) as db:
        db.execute("SET LOCAL statement_timeout = '4s'")
        active = thread(db, actor, thread_id)
        # Serialize only this fallback. The external lifecycle and its
        # accounting rows are not written, reopened, refunded or reconciled.
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 810327))", (str(local_key),))
        origin = db.execute("""
            SELECT o.state, o.error_class, o.source_fingerprint, r.result
            FROM smartcampus_private.assistant_operations o
            JOIN smartcampus_private.workspace_requests r
              ON r.owner_key=o.owner_key AND r.operation_id=o.operation_key
             AND r.fingerprint=o.request_fingerprint
            WHERE o.owner_key=%s AND o.thread_id=%s AND o.document_id=%s
              AND o.operation_key=%s AND o.request_fingerprint=%s
              AND o.first_sent_at IS NOT NULL AND o.message_id IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM smartcampus_private.assistant_attempts a
                  WHERE a.operation_id=o.id AND a.status IN ('reserved','sending')
              )
            """, (actor, thread_id, payload.document_id, key, fingerprint)).fetchone()
        if (not origin or origin["state"] not in _TERMINAL or _TERMINAL[origin["state"]] != origin["error_class"]
                or origin["result"] != {"assistant": True, "pending": False,
                                        "state": origin["state"], "error": origin["error_class"]}):
            raise AssistantFailure("assistant_operation_closed")
        if not search_slot(db, thread_id, local=True):
            raise AssistantFailure("assistant_busy")
        source = _fresh_source(db, actor, thread_id, payload.document_id)
        # The deployed full-syllabus lane requires a current text manifest.
        # Its fingerprint alone cannot distinguish removed coverage proof.
        if source.coverage != "manifest_verified" or source.fingerprint != origin["source_fingerprint"]:
            raise AssistantFailure("text_incomplete")

        def save():
            try:
                result, rows = _local_answer(payload, source, active["course_title"])
            except AssistantFailure as exc:
                if exc.code != "assistant_local_no_evidence":
                    raise
                # This is a completed first-party search, not an AI attempt.
                return {"local_source": True, "no_evidence": True}
            saved = save_turn(db, actor, thread_id, payload, result, rows)
            record(db, actor, local_key, "user_messages")
            record(db, actor, local_key, "assistant_messages")
            record(db, actor, saved["id"], "grounded_chat")
            return {"id": saved["id"], "local_source": True}

        receipt = mutate(db, request, actor, local_key, {"origin": str(key), "fingerprint": fingerprint}, save)
        if receipt == {"local_source": True, "no_evidence": True}:
            data = None
        else:
            if not isinstance(receipt, dict) or receipt.get("local_source") is not True or not receipt.get("id"):
                raise AssistantFailure("assistant_operation_closed")
            items = messages(db, actor, thread_id, message_id=receipt["id"])["items"]
            if (len(items) != 1 or items[0].get("provider") or not items[0].get("citations")
                    or any(citation["document_id"] != str(payload.document_id) for citation in items[0]["citations"])):
                raise AssistantFailure("text_incomplete")
            data = items[0]
    if data is None:
        # Return the typed failure only after the no-evidence receipt commits.
        raise AssistantFailure("assistant_local_no_evidence")
    return data
