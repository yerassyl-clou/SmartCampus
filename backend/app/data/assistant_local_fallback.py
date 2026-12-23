"""Owner-only local recovery authorized by durable provider or pre-send proof."""
from dataclasses import replace
import json
import re
from uuid import NAMESPACE_URL, uuid5

from .activity import record
from .assistant_pg import _hash
from .assistant_publish_pg import _fresh_source
from .workspace_pg import mutate, transaction
from ..routes.v2.assistant import AssistantFailure
from ..routes.v2.pg_chat import extract_answer, messages, save_turn, search_slot, thread
from ..services.assistant.prompt import resolve_effective_locale
from ..services.assistant.validate import (
    _safe_quote_for_text, local_course_overview_excerpt, local_course_overview_scope_end,
    local_course_overview_scope_quote_safe,
)
from ..services.syllabus_answers import plan, structured_answer

# Refusals, access/source/consent changes and ambiguous commits never create
# this marker. These are SERVER failure codes, not caller-supplied values.
_PRE_SEND = frozenset({
    "assistant_unavailable", "assistant_timeout", "assistant_busy", "assistant_rate_limit",
    "assistant_daily_limit", "assistant_provider_limit", "assistant_provider_minute_limit",
    "assistant_provider_daily_limit",
})
_TERMINAL = {
    "uncertain": {"uncertain"},
    "failed": {"invalid_output", "adapter_invalid", "provider_unavailable", "deadline",
               "rate_limit", "provider_limit", "provider_minute_limit", "provider_daily_limit",
               "assistant_rate_limit", "assistant_daily_limit", "skipped_billing"},
}
_PRE_SEND_MARKER = "assistant_local_pre_send_v1"
_LABEL = {
    "en": "From the selected syllabus (local search, no new AI request; this may cover only part of the question).",
    "ru": "Из выбранного силлабуса (локальный поиск без нового запроса к ИИ; ответ может быть неполным).",
    "kk": "Таңдалған силлабустан (жергілікті іздеу, ЖИ-ге жаңа сұрау жіберілген жоқ; жауап толық болмауы мүмкін).",
}

# A closed list of generic requests about the selected course only. Do
# not interpret arbitrary titles, compound questions, or another file.
_LOCAL_OVERVIEW_REQUEST = {
    "en": frozenset((
        "what is this course about", "what is the course about", "what is covered in this course",
        "tell me about the content of this course", "summarize this course", "summarize the syllabus",
    )),
    "ru": frozenset((
        "расскажи о содержании курса", "расскажите о содержании курса", "о чём этот курс", "о чем этот курс",
        "привет, о чём этот курс", "привет, о чем этот курс", "сделай краткое содержание силлабуса",
    )),
    "kk": frozenset((
        "бұл пән не туралы", "бұл курс не туралы", "бұл пәннің мазмұнын айтып бер", "пән не туралы",
    )),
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

    question = " ".join(payload.question.casefold().split()).rstrip(".?!")
    exact_generic_overview = question in _LOCAL_OVERVIEW_REQUEST[payload.locale]
    generic_overview = exact_generic_overview or (
        request_plan.fields == ("overview",) and not request_plan.target
    )
    scope_end = None
    if generic_overview:
        scope_end = (local_course_overview_scope_end(source)
                     if source.document_id == payload.document_id else None)
        if scope_end is None:
            # Both renderers must answer the selected current syllabus, not
            # a later assignment, other course or stale section in the text.
            raise AssistantFailure("assistant_local_no_evidence")
    span_starts = {str(span.chunk_id): span.start for span in source.spans}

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
            if generic_overview:
                offset = row["quote"].index(quote)
                if (not local_course_overview_scope_quote_safe(quote)
                        or offset != row["quote"].rfind(quote)
                        or span_starts[citation["chunk_id"]] + offset + len(quote) > scope_end):
                    return False
        return len(result["citations"]) <= 32

    # Existing structured local answers provide supported syllabus facts. KK
    # uses the verbatim extractor rather than the bilingual structured copy.
    result = None
    if request_plan.fields and payload.locale != "kk":
        result = structured_answer(request_plan, rows, {"ready"}, course_title=course_title,
                                   syllabus_ids={str(source.document_id)})
    if result is None or not safe(result):
        if exact_generic_overview:
            # Do not replace a failed overview proof with loose keyword hits
            # (even an untrusted document could repeat the question).
            excerpt = (local_course_overview_excerpt(source)
                       if source.document_id == payload.document_id else None)
            if excerpt is None:
                raise AssistantFailure("assistant_local_no_evidence")
            index, quote = excerpt
            result = dict(kind="grounded", locale=payload.locale, text=f"«{quote}» [1]",
                          citations=[dict(rows[index], quote=quote)])
        else:
            result = extract_answer(payload, rows)
    if not safe(result):
        raise AssistantFailure("assistant_local_no_evidence")
    return {**result, "text": _LABEL[payload.locale] + "\n" + result["text"]}, rows


def _canonical(thread_id, payload):
    locale = resolve_effective_locale(payload.question, payload.locale)
    payload = payload.model_copy(update={"locale": locale})
    fingerprint = _hash(["POST", f"/api/v2/threads/{thread_id}/assistant/messages",
                         payload.model_dump(mode="json")])
    return payload, fingerprint


def _local_key(actor, key):
    return uuid5(NAMESPACE_URL, f"smartcampus/assistant/local-answer-v1/{actor}/{key}")


def close_before_dispatch(actor, thread_id, key, payload, code, *, qa_guard=None):
    """Retire a never-claimed stable key following a server-classified failure."""
    if code not in _PRE_SEND:
        return
    payload, fingerprint = _canonical(thread_id, payload)
    with transaction(actor, consent=True) as db:
        db.execute("SET LOCAL statement_timeout = '2500ms'")
        # A known existing/pending/delivered operation belongs to its existing
        # lifecycle. Never replace it, including after a lost commit ACK.
        seen = db.execute("""
            SELECT 1 FROM smartcampus_private.workspace_requests
            WHERE owner_key=%s AND operation_id=%s
            """, (actor, key)).fetchone()
        if seen and qa_guard is None:
            return
        if not search_slot(db, thread_id, local=True):
            if qa_guard:
                raise AssistantFailure("assistant_busy")
            return
        source = _fresh_source(db, actor, thread_id, payload.document_id)
        if qa_guard:
            qa_guard(db, source)
        if seen or source.coverage != "manifest_verified":
            return
        # Serialize with claim_prepared. Its first workspace receipt also has
        # this unique owner/key; neither side can win after the other commits.
        db.execute("SELECT pg_advisory_xact_lock(11706031,1)")
        value = {"kind": _PRE_SEND_MARKER, "thread": str(thread_id),
                 "document": str(payload.document_id), "source": source.fingerprint}
        db.execute("""
            INSERT INTO smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
            SELECT %s,%s,%s,%s::jsonb
            WHERE NOT EXISTS (
                SELECT 1 FROM smartcampus_private.assistant_operations
                WHERE owner_key=%s AND operation_key=%s
            )
            ON CONFLICT (owner_key,operation_id) DO NOTHING
            """, (actor, key, fingerprint, json.dumps(value), actor, key))
        if qa_guard:
            qa_guard(db, source)


def _origin(db, actor, key):
    return db.execute("""
        SELECT r.fingerprint, r.result, o.id AS operation, o.state, o.error_class,
               o.thread_id::text AS thread_id, o.document_id::text AS document_id,
               o.source_fingerprint, o.request_fingerprint, o.message_id,
               EXISTS (
                   SELECT 1 FROM smartcampus_private.assistant_attempts a
                   WHERE a.operation_id=o.id AND a.status IN ('reserved','sending','blocked')
               ) AS disallowed_attempt
        FROM smartcampus_private.workspace_requests r
        LEFT JOIN smartcampus_private.assistant_operations o
          ON o.owner_key=r.owner_key AND o.operation_key=r.operation_id
        WHERE r.owner_key=%s AND r.operation_id=%s
        """, (actor, key)).fetchone()


def _authorization(row, thread_id):
    if row is None:
        return None
    receipt = row["result"]
    if row["operation"] is None:
        if (type(receipt) is dict and set(receipt) == {"kind", "thread", "document", "source"}
                and receipt["kind"] == _PRE_SEND_MARKER and receipt["thread"] == str(thread_id)):
            return receipt["document"], receipt["source"]
        return None
    if (row["thread_id"] != str(thread_id) or row["message_id"] is not None
            or row["fingerprint"] != row["request_fingerprint"] or row["disallowed_attempt"]
            or row["error_class"] not in _TERMINAL.get(row["state"], ())
            or receipt != {"assistant": True, "pending": False,
                           "state": row["state"], "error": row["error_class"]}):
        return None
    return row["document_id"], row["source_fingerprint"]


def recovery_status(actor, thread_id, key, *, qa_guard=None):
    """First-party readback only; no source text, mutation, or provider call."""
    with transaction(actor, consent=True) as db:
        if qa_guard:
            # Same transaction and consent/source locks as the origin/ID read.
            qa_guard(db)
        thread(db, actor, thread_id)
        origin = _origin(db, actor, key)
        if not _authorization(origin, thread_id):
            return {"state": "waiting"}
        result = db.execute("""
            SELECT r.result FROM smartcampus_private.workspace_requests r
            WHERE r.owner_key=%s AND r.operation_id=%s
            """, (actor, _local_key(actor, key))).fetchone()
        receipt = result["result"] if result else None
        if receipt == {"local_source": True, "no_evidence": True}:
            return {"state":"no_evidence"}
        if type(receipt) is dict and receipt.get("local_source") is True and receipt.get("id"):
            saved = db.execute("""
                SELECT id::text FROM public.messages
                WHERE owner_key=%s AND thread_id=%s AND id=%s AND role='assistant' AND deleted_at IS NULL
                """, (actor, thread_id, receipt["id"])).fetchone()
            return {"state":"saved", "id":saved["id"]} if saved else {"state":"waiting"}
        return {"state":"ready"}


def local_after_terminal(request, actor, thread_id, key, payload, *, qa_guard=None):
    payload, fingerprint = _canonical(thread_id, payload)
    local_key = _local_key(actor, key)
    with transaction(actor, consent=True) as db:
        db.execute("SET LOCAL statement_timeout = '4s'")
        active = thread(db, actor, thread_id)
        # Serialize only this fallback. Original operations and attempts
        # remain read-only; separate local receipt records one outcome.
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 810327))", (str(local_key),))
        origin = _origin(db, actor, key)
        authorization = _authorization(origin, thread_id)
        if (not authorization or origin["fingerprint"] != fingerprint
                or authorization[0] != str(payload.document_id)):
            raise AssistantFailure("assistant_operation_closed")
        if not search_slot(db, thread_id, local=True):
            raise AssistantFailure("assistant_busy")
        source = _fresh_source(db, actor, thread_id, payload.document_id)
        # The deployed full-syllabus lane requires a current text manifest.
        # Its fingerprint alone cannot distinguish removed coverage proof.
        if source.coverage != "manifest_verified" or source.fingerprint != authorization[1]:
            raise AssistantFailure("text_incomplete")
        if qa_guard:
            qa_guard(db, source)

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
        if qa_guard:
            qa_guard(db, source)
    if data is None:
        # Return the typed failure only after the no-evidence receipt commits.
        raise AssistantFailure("assistant_local_no_evidence")
    return data
