"""Owner-only local recovery authorized by durable provider or pre-send proof."""
from dataclasses import replace
import json
import re
from uuid import NAMESPACE_URL, uuid5

from .activity import record
from .assistant_auto_pin import AutoSourcePin, bind_local_recovery_pair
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
from ..services.assistant.local_focus import focused_kind, local_focused_answer

# Refusals, access/source/consent changes and ambiguous commits never create
# this marker. These are SERVER failure codes, not caller-supplied values.
_PRE_SEND = frozenset({
    "assistant_unavailable", "assistant_timeout", "assistant_busy", "assistant_rate_limit",
    "assistant_daily_limit", "assistant_personal_budget_limit", "assistant_provider_limit", "assistant_provider_minute_limit",
    "assistant_provider_daily_limit",
})
_TERMINAL = {
    "uncertain": {"uncertain"},
    "failed": {"invalid_output", "adapter_invalid", "provider_unavailable", "deadline",
               "rate_limit", "provider_limit", "provider_minute_limit", "provider_daily_limit",
               "assistant_rate_limit", "assistant_daily_limit", "assistant_personal_budget_limit", "skipped_billing"},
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


def exact_generic_overview_request(question, locale):
    return " ".join(question.casefold().split()).rstrip(".?!") in _LOCAL_OVERVIEW_REQUEST[locale]


def _local_answer(payload, source, course_title):
    rows = [dict(document_id=str(source.document_id), chunk_id=str(span.chunk_id),
                 page_or_section=span.locator, quote=span.excerpt) for span in source.spans]
    by_chunk = {row["chunk_id"]: row for row in rows}
    kind = focused_kind(payload.question, payload.locale)
    def focused():
        if source.document_id != payload.document_id:
            return None
        body=local_focused_answer(source,question=payload.question,locale=payload.locale)
        if body is None:return None
        return dict(kind=body.kind,locale=payload.locale,text=body.text,citations=[
            dict(by_chunk[str(c.chunk_id)],quote=by_chunk[str(c.chunk_id)]["quote"][c.quote_start:c.quote_end])
            for c in body.citations])
    if kind is not None and not exact_generic_overview_request(payload.question,payload.locale):
        # The new finite intents are handled ONLY by the source-scoped
        # deterministic evidence helper, never a lexical guess.
        selected=focused()
        if selected is None:raise AssistantFailure("assistant_local_no_evidence")
        return {**selected,"text":_LABEL[payload.locale]+"\n"+selected["text"]},rows
    request_plan = replace(plan(payload.question, payload.locale), locale=payload.locale)
    if not request_plan.fields and re.fullmatch(
        r"(?:(?:please )?summari[sz]e (?:the|this) (?:syllabus|course)|"
        r"кратко изложи(?:те)? (?:этот )?силлабус)[.!?]?", payload.question, re.I
    ):
        request_plan = replace(request_plan, fields=("overview",))

    exact_generic_overview = exact_generic_overview_request(payload.question, payload.locale)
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
                result=focused()
                if result is None:raise AssistantFailure("assistant_local_no_evidence")
            else:
                index, quote = excerpt
                result = dict(kind="grounded", locale=payload.locale, text=f"«{quote}» [1]",
                              citations=[dict(rows[index], quote=quote)])
        else:
            result = extract_answer(payload, rows)
    if not safe(result):
        raise AssistantFailure("assistant_local_no_evidence")
    return {**result, "text": _LABEL[payload.locale] + "\n" + result["text"]}, rows


def _full_natural_result(payload,source,course_title):
    # Preserve all previously reviewed exact legacy focused/overview
    # renderers. A new natural answer is a separate verified local path,
    # not a new interpretation of the prior provider's claims.
    if focused_kind(payload.question,payload.locale) is not None or exact_generic_overview_request(payload.question,payload.locale):
        return None
    from ..services.assistant.full_local_natural import full_local_natural
    checked=full_local_natural(source,question=payload.question,locale=payload.locale,
                               document_id=payload.document_id,course_title=course_title)
    if checked is None and not payload.include_recent_context:
        # No vendor content or second dispatch. The durable caller requires
        # the existing accounted terminal/pre-wire origin. The other caller
        # is the existing read-only provisional excerpt, with no publication.
        from ..services.assistant.local_question_excerpt import general_topic_question,selected_question_excerpt
        if general_topic_question(payload.question,payload.locale,course_title):
            checked=selected_question_excerpt(source,question=payload.question,locale=payload.locale,
                                             document_id=payload.document_id,course_title=course_title)
            if checked is None:
                # An unsuccessful recognized query cannot be replaced with
                # arbitrary legacy keyword overlap unrelated to the topic.
                raise AssistantFailure("assistant_local_no_evidence")
    if checked is None:return None
    rows=[dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),
               page_or_section=span.locator,quote=span.excerpt) for span in source.spans]
    by_id={row["chunk_id"]:row for row in rows}
    result=dict(kind="grounded",locale=payload.locale,text=_LABEL[payload.locale]+"\n"+checked.text,
                citations=[dict(by_id[str(c.chunk_id)],quote=by_id[str(c.chunk_id)]["quote"][c.quote_start:c.quote_end])
                           for c in checked.citations])
    return result,rows


def _known_full_local_origin(origin):
    # Only a durably retired pre-wire key or fully accounted failed native
    # operation qualifies for the new durable natural recovery. A marked
    # unknown/uncertain result may still display the existing provisional
    # local excerpt; it never gains a new durable publisher or wire.
    if origin["operation"] is None:return True
    return (origin["state"]=="failed" and origin.get("marked") is origin.get("attempted")
            and type(origin.get("marked")) is bool and origin.get("accounted") is True)


def _canonical(thread_id, payload):
    locale = resolve_effective_locale(payload.question, payload.locale)
    payload = payload.model_copy(update={"locale": locale})
    fingerprint = _hash(["POST", f"/api/v2/threads/{thread_id}/assistant/messages",
                         payload.model_dump(mode="json")])
    return payload, fingerprint


def _local_key(actor, key):
    return uuid5(NAMESPACE_URL, f"smartcampus/assistant/local-answer-v1/{actor}/{key}")


# Auto may still publish verified local evidence when no sender is
# configured or the full prompt cannot fit. Never forward to another API.
_AUTO_PRE_SEND = _PRE_SEND | {"assistant_disabled", "context_too_large"}
_AUTO_FAILURES = _AUTO_PRE_SEND | {"assistant_invalid_output"}


def close_before_dispatch(actor, thread_id, key, payload, code, *, qa_guard=None, auto_pin=None):
    """Retire a never-claimed stable key following a server-classified failure."""
    if auto_pin is not None and (type(auto_pin) is not AutoSourcePin or qa_guard is not None):
        raise AssistantFailure("assistant_operation_closed")
    if code not in (_AUTO_PRE_SEND if auto_pin is not None else _PRE_SEND):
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
        if auto_pin is not None and not auto_pin.matches(
            actor, thread_id, key, payload.document_id, source.fingerprint, fingerprint
        ):
            raise AssistantFailure("text_incomplete")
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
               ) AS disallowed_attempt,
               o.first_sent_at IS NOT NULL AS marked,
               EXISTS (SELECT 1 FROM smartcampus_private.assistant_attempts x
                  WHERE x.operation_id=o.id AND NOT (
                    x.status='rejected' AND x.error_class IS NOT DISTINCT FROM 'not_dispatched')) AS attempted,
               NOT EXISTS (SELECT 1 FROM smartcampus_private.assistant_attempts x
                  WHERE x.operation_id=o.id AND NOT (
                    x.status='rejected' AND x.error_class IS NOT DISTINCT FROM 'not_dispatched')
                  AND (x.status NOT IN ('invalid','rejected') OR x.actual_units IS NULL)) AS accounted
        FROM smartcampus_private.workspace_requests r
        LEFT JOIN smartcampus_private.assistant_operations o
          ON o.owner_key=r.owner_key AND o.operation_key=r.operation_id
        WHERE r.owner_key=%s AND r.operation_id=%s
        """, (actor, key)).fetchone()


def _authorization(row, thread_id, *, auto=False):
    if row is None:
        return None
    receipt = row["result"]
    if row["operation"] is None:
        if (type(receipt) is dict and set(receipt) == {"kind", "thread", "document", "source"}
                and receipt["kind"] == _PRE_SEND_MARKER and receipt["thread"] == str(thread_id)):
            return receipt["document"], receipt["source"]
        return None
    # A claimed Auto child can fail sizing before any external attempt.
    # Keep this exception out of manual recovery and all marked requests.
    context_skip = (auto and row["state"] == "failed" and row["error_class"] == "provider_context_limit"
                    and not row["marked"] and not row["attempted"])
    if (row["thread_id"] != str(thread_id) or row["message_id"] is not None
            or row["fingerprint"] != row["request_fingerprint"] or row["disallowed_attempt"]
            or (not context_skip and row["error_class"] not in _TERMINAL.get(row["state"], ()))
            or receipt != {"assistant": True, "pending": False,
                           "state": row["state"], "error": row["error_class"]}):
        return None
    return row["document_id"], row["source_fingerprint"]


def auto_pre_send_retired(db, actor, parent):
    """A timeout alone cannot certify zero spend. Require the exact retired child."""
    origin = _origin(db, actor, parent["child_key"])
    return bool(origin and origin["operation"] is None
                and origin["fingerprint"] == parent["child_fingerprint"]
                and _authorization(origin, parent["thread_id"]) ==
                (str(parent["document_id"]), parent["source_fingerprint"]))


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


def _auto_recovery_budget(db, actor, thread_id, key, origin, pin, body):
    """Only fully retired, accounted origins are eligible to publish Auto local recovery.

    Caller holds the existing dispatch advisory lock. _authorization already
    checks the exact native terminal receipt, disallowed statuses and source.
    An unmarked released hold or durable pre-send marker does not cost quota.
    A marked attempt needs known accounting for *every* dispatched attempt;
    no save for delivery uncertainty, provider refusal or unknown usage.
    """
    parent = db.execute("""
        SELECT 1 FROM smartcampus_private.auto_chat_turns
        WHERE owner_key=%s AND thread_id=%s AND id=%s AND child_key=%s AND document_id=%s
          AND child_fingerprint=%s AND source_fingerprint=%s AND fingerprint=%s AND state='generating'
          AND route='external' AND check_until>clock_timestamp() FOR UPDATE
        """, (actor, thread_id, pin.turn, key, pin.document, pin.child_fingerprint,
              pin.source_fingerprint,_hash(["smartcampus-auto-parent-v1",str(thread_id),
                                            body.model_dump(mode="json")]))).fetchone()
    if not parent:
        raise AssistantFailure("assistant_operation_closed")
    if origin["operation"] is None:
        return "local_zero"  # _authorization confirmed the immutable pre-wire marker.
    if origin["state"] != "failed":
        raise AssistantFailure("assistant_operation_closed")
    proof = db.execute("""
        SELECT o.first_sent_at IS NOT NULL AS marked,
          EXISTS (SELECT 1 FROM smartcampus_private.assistant_attempts a
            WHERE a.operation_id=o.id AND NOT (
              a.status='rejected' AND a.error_class IS NOT DISTINCT FROM 'not_dispatched')) AS attempted,
          EXISTS (SELECT 1 FROM smartcampus_private.assistant_attempts a
            WHERE a.operation_id=o.id AND NOT (
              a.status='rejected' AND a.error_class IS NOT DISTINCT FROM 'not_dispatched')
            AND (a.status NOT IN ('invalid','rejected') OR a.actual_units IS NULL)) AS unknown
        FROM smartcampus_private.assistant_operations o
        WHERE o.owner_key=%s AND o.id=%s AND o.thread_id=%s AND o.operation_key=%s
          AND o.state='failed' AND o.message_id IS NULL FOR UPDATE OF o
        """, (actor, origin["operation"], thread_id, key)).fetchone()
    if proof and not proof["unknown"]:
        if not proof["marked"] and not proof["attempted"]:
            return "local_zero"
        if proof["marked"] and proof["attempted"]:
            return "external_metered"
    raise AssistantFailure("assistant_operation_closed")


def recover_auto_after_failure(request, actor, thread_id, payload, pin, body, code):
    """Server-only, exactly one existing local recovery lane. No new dispatch."""
    if type(pin) is not AutoSourcePin or code not in _AUTO_FAILURES:
        return
    close_before_dispatch(actor, thread_id, pin.child, payload, code, auto_pin=pin)
    return local_after_terminal(request, actor, thread_id, pin.child, payload, auto_pin=pin, auto_body=body)


def local_after_terminal(request, actor, thread_id, key, payload, *, qa_guard=None, auto_pin=None, auto_body=None):
    if auto_pin is not None:
        from ..routes.v2.auto_turns import AutoQuestion
        if type(auto_pin) is not AutoSourcePin or type(auto_body) is not AutoQuestion or qa_guard is not None:
            raise AssistantFailure("assistant_operation_closed")
    elif auto_body is not None:
        raise AssistantFailure("assistant_operation_closed")
    payload, fingerprint = _canonical(thread_id, payload)
    local_key = _local_key(actor, key)
    with transaction(actor, consent=True) as db:
        db.execute("SET LOCAL statement_timeout = '4s'")
        active = thread(db, actor, thread_id)
        # Serialize only this fallback. Original operations and attempts
        # remain read-only; separate local receipt records one outcome.
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 810327))", (str(local_key),))
        if auto_pin is not None:
            db.execute("SELECT pg_advisory_xact_lock(11706031,1)")
        origin = _origin(db, actor, key)
        authorization = _authorization(origin, thread_id, auto=auto_pin is not None)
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
        auto_budget = None
        assessed = None
        if auto_pin is not None:
            if not auto_pin.matches(actor, thread_id, key, payload.document_id, source.fingerprint, fingerprint):
                raise AssistantFailure("text_incomplete")
            auto_budget = _auto_recovery_budget(db, actor, thread_id, key, origin, auto_pin, auto_body)
            # The native terminal budget and the freshly locked exact
            # parent source above remain mandatory. External eligibility
            # may legitimately disappear (provider/consent/rollout changed)
            # after this one attempted child. It must not suppress an
            # independently verified local answer from that SAME source.
            from .auto_chat_assessment_pg import evaluate_local,_verified_local
            assessed = evaluate_local(db, actor, active, auto_body)
            exact_rows=tuple(dict(document_id=str(source.document_id),chunk_id=str(span.chunk_id),
                                  page_or_section=span.locator,quote=span.excerpt) for span in source.spans)
            if not (assessed.outcome in {"complete","partial"} and assessed.result
                    and assessed.document_id == auto_pin.document
                    and assessed.source_fingerprint in (None,auto_pin.source_fingerprint)
                    and assessed.rows==exact_rows and _verified_local(assessed.result,exact_rows)):
                raise AssistantFailure("assistant_local_no_evidence")

        def save():
            try:
                if assessed is not None:
                    # Preserve the exact freshly verified Auto result.
                    # No second lexical renderer, new source, or request.
                    result = {**assessed.result,
                              "text": _LABEL[assessed.result["locale"]] + "\n" + assessed.result["text"]}
                    rows = assessed.rows
                else:
                    natural=(_full_natural_result(payload,source,active["course_title"])
                             if auto_pin is None and _known_full_local_origin(origin) else None)
                    if natural is not None:
                        result,rows=natural
                    else:
                        result,rows=_local_answer(payload,source,active["course_title"])
            except AssistantFailure as exc:
                if exc.code != "assistant_local_no_evidence":
                    raise
                # This is a completed first-party search, not an AI attempt.
                return {"local_source": True, "no_evidence": True}
            opts = {"include_user_id": True} if auto_pin is not None else {}
            saved = save_turn(db, actor, thread_id, payload, result, rows, **opts)
            if auto_pin is not None and not bind_local_recovery_pair(
                db, auto_pin, saved["user_id"], saved["id"], auto_budget
            ):
                raise AssistantFailure("assistant_operation_closed")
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
            if auto_pin is not None and not db.execute("""
                SELECT 1 FROM smartcampus_private.auto_chat_turns
                WHERE owner_key=%s AND id=%s AND thread_id=%s AND child_key=%s
                  AND state='completed' AND route='local' AND user_message_id IS NOT NULL
                  AND assistant_message_id=%s AND budget=%s
                """, (actor, auto_pin.turn, thread_id, key, receipt["id"], auto_budget)).fetchone():
                raise AssistantFailure("assistant_operation_closed")
            data = items[0]
        if qa_guard:
            qa_guard(db, source)
    if data is None:
        # Return the typed failure only after the no-evidence receipt commits.
        raise AssistantFailure("assistant_local_no_evidence")
    return data
