"""Unbound success-publication prerequisite; no network or route registration."""
from dataclasses import dataclass, field, replace
import json

from .activity import record
from .assistant_auto_pin import auto_source_pin, bind_published_pair
from .assistant_audience_pg import check_production_audience
from .assistant_follow_up_pg import check_references
from .assistant_pg import (PreparedRequest, _assemble_locked_source, _consent_state,
                           _current_consent_epoch, _hash, _notice, _receipt, _synthetic_allowed,
                           matches_prepared_source, require_pinned_preview_fixture)
from .assistant_release_pg import ReleaseSequencePin, lock_production_release
from .workspace_pg import transaction
from ..routes.v2.assistant import AssistantFailure, AssistantMessage
from ..routes.v2.pg_chat import digest, messages
from ..services.assistant.context import ContextError, MAX_CHUNKS
from ..services.assistant.contracts import ProviderResult
from ..services.assistant.diagnostics import diagnostic
from ..services.assistant.providers.cloudflare import MODEL as CLOUDFLARE_MODEL
from ..services.assistant.validate import (AnswerRejection, ValidatedAnswer, ValidationError, _local_missing_deadline,
                                          validate_for_delivery)


@dataclass(frozen=True)
class CheckedDelivery:
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    source_fingerprint: str = field(repr=False)
    request_fingerprint: str = field(repr=False)
    body: ValidatedAnswer = field(repr=False)


def _axforge_lane_valid(lane, prepared, payload, provider, model):
    if lane is None:
        return False
    from ..services.assistant.production_axforge_lane import _AxForgeLane
    return (type(lane) is _AxForgeLane and (provider,model)==("axforge","qwen3.8-27b")
            and lane._approved_prepared(prepared,payload))


def validate_delivery(source: PreparedRequest, payload, result: ProviderResult, *, axforge_lane=None,
                      allow_compact_quote_overflow: bool = False,
                      general_source_budget=None) -> CheckedDelivery:
    axforge_ok = _axforge_lane_valid(axforge_lane, source, payload, result.provider, result.model)
    if ((not axforge_ok and result.provider not in ("openrouter", "gemini", "cloudflare"))
            or axforge_ok and result.usage_known is not True
            or result.finish_reason not in ("stop", "STOP") or not result.content
            or result.error_class or result.delivery_uncertain):
        raise AssistantFailure("assistant_unavailable")
    if result.usage_known and (
        type(result.input_tokens) is not int or not 1 <= result.input_tokens <= 4_000_000
        or type(result.output_tokens) is not int or not 1 <= result.output_tokens <= 4_000_000
    ):
        raise AssistantFailure("assistant_unavailable")
    focused_partial = (
        source.production_scope is True and type(source.release_pin) is ReleaseSequencePin
        and source.preview_fixture_guard is None and source.declared_syllabus is True
        and source.source.coverage == "manifest_verified"
        and source.follow_up_refs is None and not source.include_recent_context and not source.include_tasks
        and result.provider == "cloudflare" and result.model == CLOUDFLARE_MODEL
        and result.finish_reason == "stop" and result.usage_known is True
    )
    compact_overflow = False
    if allow_compact_quote_overflow is True and result.provider == "cloudflare" and result.model == CLOUDFLARE_MODEL:
        from ..services.assistant.preview_fixture_v2 import PreviewV2FixtureGuard

        # Either the canonical signed production lane, or its exact isolated
        # synthetic compact Preview counterpart; not a client option.
        compact_preview = (not source.production_scope
                           and type(source.preview_fixture_guard) is PreviewV2FixtureGuard
                           and source.preview_fixture_guard.compact_cloudflare is True
                           and source.declared_syllabus is True and source.source.coverage == "manifest_verified"
                           and source.source.document_id == payload.document_id
                           and source.follow_up_refs is None and not source.include_recent_context
                           and not source.include_tasks and result.usage_known is True)
        compact_overflow = ((focused_partial or compact_preview)
                            and source.source.document_id == payload.document_id)
    # Map only a server-admitted exact four-field Auto composition to the
    # established outline relevance gate. Provider prompt, user history,
    # locale, source/child fingerprints and citation checks remain verbatim.
    # No new alias may widen the exceptional focused quote-salvage lane.
    from ..services.assistant.auto_compose import compose_intent
    compose = None
    common = None
    broad_alias = False
    validation_question = payload.question
    if (pin:=auto_source_pin.get()) is not None:
        from ..services.assistant.auto_compose import (
            CANONICAL_OUTLINE_QUESTION,local_outline_proof)
        from ..services.assistant.auto_common_intents import common_intent,local_common_proof

        # Exact private pin remains attached to this prepared source and
        # request. Broad is a server-only child mode, never a client alias
        # or permission to switch provider/relax cite verification.
        if (pin.document!=payload.document_id or pin.document!=source.source.document_id
                or pin.source_fingerprint!=source.source.fingerprint
                or pin.child_fingerprint!=source.request_fingerprint):
            raise AssistantFailure("text_incomplete")
        intent=compose_intent(payload.question)
        selected=common_intent(payload.question)
        if pin.broad_cf_only:
            if (result.provider,result.model)!=("cloudflare",CLOUDFLARE_MODEL):
                raise AssistantFailure("assistant_unavailable")
            # The broad route intentionally does not promise closed P1
            # coverage. Validate original question exactly as existing Full
            # syllabus AI, not as a different canonical strict outline.
            # No new exceptional focused quote salvage for these aliases.
            broad_alias=bool((intent is not None and intent.valid) or selected is not None)
        elif intent is not None and intent.valid:
            if not local_outline_proof(source.source).external_scope:
                raise AssistantFailure("text_incomplete")
            compose=intent
            validation_question=CANONICAL_OUTLINE_QUESTION
        elif selected is not None and selected.language==payload.locale:
            if not local_common_proof(source.source,selected).external_scope:
                raise AssistantFailure("text_incomplete")
            common=selected
            validation_question=common.validation_question
    indexed = {}
    if (result.provider == "cloudflare" and result.model == CLOUDFLARE_MODEL
            and validation_question == payload.question and not payload.include_recent_context
            and not source.include_tasks and not broad_alias and compose_intent(payload.question) is None):
        indexed["allow_row_binding"] = True
    if pin and pin.broad_cf_only and pin.compact_rows and not payload.include_recent_context:
        indexed["compact_rows"] = pin.compact_rows
    try:
        body = validate_for_delivery(result.content, source.source, locale=payload.locale, question=validation_question,
                                     allow_focused_original_partial=(focused_partial and validation_question == payload.question and not broad_alias),
                                     allow_compact_quote_overflow=compact_overflow, **indexed)
    except ValidationError as rejected:
        # One already-metered, complete structured CF response and the
        # current explicitly selected authorized source. The same writer
        # still revalidates notice, owner, epoch, source, route and receipt.
        if (not compact_overflow or source.consent_epoch is None
                or payload.include_recent_context or source.include_tasks):
            raise
        recovered = None
        if rejected.reason is AnswerRejection.QUOTE:
            from ..services.assistant.cf_quote_delivery import LOCAL, recover
            try:
                recovered = recover(result.content, source.source, locale=payload.locale,
                                    question=payload.question, validation_question=validation_question, rejected=rejected)
            except ValidationError:
                recovered = None
            if recovered is not None:
                diagnostic(result.provider, "validation_quote", rejected.quote_detail.value, usage_known=True)
                detail=("unverified_overview" if recovered.status=="unverified" else "local_source_excerpt"
                        if recovered.text.startswith(LOCAL[payload.locale]+"\n") else "verified_subset")
                diagnostic(result.provider, "quote_delivery", detail, usage_known=True)
        if recovered is None:
            from ..services.assistant.cf_complete_delivery import recover_formatting
            try:
                recovered = recover_formatting(result.content, source.source, locale=payload.locale,
                                               question=payload.question, validation_question=validation_question,
                                               rejected=rejected)
            except ValidationError:
                recovered = None
        if recovered is None:
            raise
        body = recovered
    if (compact_overflow and source.consent_epoch is not None and not payload.include_recent_context
            and not source.include_tasks and body.status == "missing"
            and body.withheld in (AnswerRejection.SEMANTIC, AnswerRejection.NUMERIC_DATE)):
        from ..services.assistant.cf_complete_delivery import recover_formatting, recover_qualitative_sentences
        try:
            # The old count-overflow parser could return all-missing even
            # with exact qualitative original-language evidence.
            # Re-evaluate locally on the SAME bounded completion only.
            recovered = recover_formatting(result.content, source.source, locale=payload.locale,
                                question=payload.question, validation_question=validation_question, rejected=None)
        except ValidationError:
            recovered = None
        if recovered is None and body.withheld is AnswerRejection.SEMANTIC:
            try:
                recovered = recover_qualitative_sentences(result.content, source.source, locale=payload.locale,
                                        question=payload.question, validation_question=validation_question)
            except ValidationError:
                recovered = None
        if recovered is not None:
            body = recovered
    # No second inference or repair of unsupported provider text. Only
    # an exact metered known-stop CF result that the strict validator turns
    # into missing may use independently verified local excerpts. Fatal
    # JSON/schema/unsafe/quote-location/finish failures do not reach here.
    if (focused_partial and body.status == "missing"
            and body.withheld in (None,AnswerRejection.SEMANTIC,AnswerRejection.NUMERIC_DATE)
            and source.consent_epoch is not None and payload.include_recent_context is False
            and source.source.document_id == payload.document_id):
        supplement=None
        if body.withheld is None:
            try:
                supplement = _local_missing_deadline(result.content, source.source,
                                                     locale=payload.locale, question=payload.question)
            except ValidationError:
                supplement = None
        if supplement is None:
            # The separate reviewed local-focus helper independently proves
            # only exact requested fields in the same current manifest. This
            # is a missing validated result, not quote repair, retry, or
            # inference. Keep the existing explicit deadline precedence and
            # preserve closed semantic/numeric withholding diagnostics.
            try:
                from ..services.assistant.local_focus import local_focused_answer
                local = local_focused_answer(source.source,question=payload.question,locale=payload.locale)
                if (type(local) is ValidatedAnswer and local.kind=="grounded"
                        and local.status in ("grounded","partial") and local.citations
                        and local.withheld is None):
                    intro={
                        "en":"The AI reply did not confirm this. Local exact excerpts from the selected syllabus (not AI-generated claims):",
                        "ru":"ИИ не подтвердил ответ. Локальные точные выдержки из выбранного силлабуса (не утверждения ИИ):",
                        "kk":"ЖИ жауапты растамады. Таңдалған силлабустан алынған жергілікті дәл үзінділер (ЖИ тұжырымдары емес):",
                    }[payload.locale]
                    supplement=replace(local,status="partial",text=intro+"\n"+local.text,withheld=body.withheld)
            except (ImportError,ValidationError,ValueError,KeyError,TypeError,AttributeError):
                supplement=None
        # In the exact canonical metered CF lane, a complete but semantically
        # missing qualitative response can still leave a useful local answer.
        # The topic and excerpt are independently identified from the current
        # verified manifest, NEVER from the vendor's choice of words. The
        # supplied budget callback is server-only; reserve time for publication.
        if (supplement is None and compact_overflow and not broad_alias
                and validation_question == payload.question
                and body.withheld in (None,AnswerRejection.SEMANTIC)
                and callable(general_source_budget) and general_source_budget()>=750):
            from ..services.assistant.local_question_excerpt import selected_question_excerpt
            local = selected_question_excerpt(source.source,question=payload.question,
                locale=payload.locale,document_id=payload.document_id,course_title="")
            if (type(local) is ValidatedAnswer and local.status=="partial" and local.kind=="grounded"
                    and local.citations and local.withheld is None):
                supplement=replace(local,withheld=body.withheld)
        if supplement is not None:
            body = supplement
    if (compose is not None or common is not None) and body.status == "grounded":
        from ..services.assistant.validate import _NOTES

        # A newly admitted outline could not prove the complete local
        # result (or requested explanation). Retain only the already
        # validated claims/citations and report partial rather than
        # claiming multilingual field completeness not proven here.
        body = replace(body, status="partial", text=body.text + "\n" + _NOTES[payload.locale]["partial"])
    # The compact system also serves direct Full and signed Preview.
    # Always check the original task after every recovery, regardless of
    # Auto pin presence. Only the private pin can supply local row proofs.
    if result.provider == "cloudflare" and result.model == CLOUDFLARE_MODEL:
        from ..services.assistant.task_evidence import check_delivery
        body = check_delivery(body, source.source, payload.question, payload.locale)
    if body.withheld:
        diagnostic(result.provider, "validation", body.withheld.value, usage_known=result.usage_known)
    return CheckedDelivery(
        result.provider, result.model, result.input_tokens if result.usage_known else None,
        result.output_tokens if result.usage_known else None, source.source.fingerprint,
        source.request_fingerprint, body,
    )


def _fresh_source(db, actor, thread_id, document_id, *, require_extraction_proof=False):
    metadata = ",d.source_format,d.page_count" if require_extraction_proof is True else ""
    row = db.execute(f"""
        SELECT d.ingestion_status,d.source_sha256{metadata}
        FROM public.threads t
        JOIN public.courses c ON (c.owner_key,c.id)=(t.owner_key,t.course_id)
        JOIN public.documents d ON (d.owner_key,d.course_id)=(c.owner_key,c.id)
        WHERE t.owner_key=%s AND t.id=%s AND d.id=%s
          AND t.deleted_at IS NULL AND c.deleted_at IS NULL AND d.deleted_at IS NULL
        FOR SHARE OF c,t,d
        """, (actor, thread_id, document_id)).fetchone()
    if not row:
        raise AssistantFailure("resource_missing")
    if row["ingestion_status"] != "ready":
        raise AssistantFailure("text_incomplete")
    values = db.execute("""
        SELECT id AS chunk_id,document_id,chunk_index,locator,excerpt
        FROM public.document_chunks WHERE owner_key=%s AND document_id=%s
          AND deleted_at IS NULL ORDER BY chunk_index LIMIT %s FOR SHARE
        """, (actor, document_id, MAX_CHUNKS + 1)).fetchall()
    try:
        proof = ({"require_extraction_proof": True, "source_format": row["source_format"],
                  "source_page_count": row["page_count"]} if require_extraction_proof is True else {})
        return _assemble_locked_source(db, actor, document_id, values, row["source_sha256"], **proof)
    except ContextError as exc:
        raise AssistantFailure(exc.code) from None


def _check_offsets(checked, source):
    by_id = {span.chunk_id: span for span in source.spans}
    seen = set()
    for citation in checked.body.citations:
        span = by_id.get(citation.chunk_id)
        if (span is None or citation.chunk_id in seen or span.locator != citation.locator
                or not 0 <= citation.quote_start < citation.quote_end <= len(span.excerpt)
                or digest(span.locator, span.excerpt[citation.quote_start:citation.quote_end]) != citation.digest):
            raise AssistantFailure("assistant_unavailable")
        seen.add(citation.chunk_id)


def _load_saved(db, actor, thread, message_id):
    items = messages(db, actor, thread, message_id=message_id)["items"]
    if len(items) != 1 or "outcome" not in items[0]:
        raise AssistantFailure("resource_missing")
    return AssistantMessage.model_validate(items[0])


def _persist_verified(db, *, actor, key, thread, payload, source, checked, witnessed_metadata=False):
    _check_offsets(checked, source)
    stored_outcome = checked.body.status
    if stored_outcome == "unverified":
        # This is an internally distinguished, deliberately unsourced overview.
        # Keep the existing durable/API vocabulary so #136 can replay the
        # same receipt after rollback, and keep the warning in the text so
        # it survives old clients, history, and copying.
        from ..services.assistant.cf_quote_delivery import WARNING

        warning = WARNING.get(payload.locale)
        if (witnessed_metadata or checked.provider != "cloudflare" or checked.model != CLOUDFLARE_MODEL
                or checked.body.kind != "insufficient" or checked.body.citations or not warning
                or not checked.body.text.startswith(warning + "\n")
                or not checked.body.text[len(warning) + 1:].strip()):
            raise AssistantFailure("assistant_unavailable")
        stored_outcome = "missing"
    pin = auto_source_pin.get()
    if pin is not None and not pin.matches(
        actor, thread, key, payload.document_id, source.fingerprint, checked.request_fingerprint
    ):
        raise AssistantFailure("operation_conflict")
    user_write = db.execute("""
        INSERT INTO public.messages(owner_key,thread_id,role,content,locale)
        VALUES (%s,%s,'user',%s,%s)
        """ + (" RETURNING id::text" if pin is not None else ""),
        (actor, thread, payload.question, payload.locale))
    auto_user = user_write.fetchone()["id"] if pin is not None else None
    msg = db.execute("""
        INSERT INTO public.messages(owner_key,thread_id,role,content,locale,answer_kind,citation_count)
        VALUES (%s,%s,'assistant',%s,%s,%s,%s) RETURNING id::text
        """, (actor, thread, checked.body.text, payload.locale, checked.body.kind,
                len(checked.body.citations))).fetchone()["id"]
    for ordinal, citation in enumerate(checked.body.citations, 1):
        db.execute("""
            INSERT INTO public.message_citations(owner_key,message_id,document_id,chunk_id,
                                                 ordinal,quote_start,quote_end,quote_hash)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, (actor, msg, payload.document_id, citation.chunk_id, ordinal, citation.quote_start,
                    citation.quote_end, citation.digest))
    if not witnessed_metadata:
        db.execute("""
            INSERT INTO smartcampus_private.assistant_message_metadata
                (message_id,owner_key,thread_id,document_id,provider,model,outcome)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            """, (msg, actor, thread, payload.document_id, checked.provider, checked.model, stored_outcome))
    # Preserve registered-user/release-scope metrics. Neither retry nor
    # ungrounded answers create a new grounded-chat activity.
    record(db, actor, key, "user_messages")
    record(db, actor, key, "assistant_messages")
    if checked.body.citations:
        record(db, actor, msg, "grounded_chat")
    if pin is not None and not bind_published_pair(db, pin, auto_user, msg):
        raise AssistantFailure("operation_conflict")
    return {"id": msg, "assistant": True, "outcome": stored_outcome,
            "provider": checked.provider, "model": checked.model}


def publish_external(*, actor, key, operation, thread, payload, prepared, checked,
                     approved_notices, latency_ms, countdown_timeout_ms, axforge_lane=None):
    """Atomic settlement, validated pair, canonical metrics, and id-only receipt.

    Unbound until the future controller handles all failed/uncertain settlements.
    The legacy Groq ledger has different rules and is intentionally not used here.
    """
    axforge_ok = _axforge_lane_valid(axforge_lane,prepared,payload,checked.provider,checked.model)
    if (type(latency_ms) is not int or not 0 <= latency_ms <= 600_000
            or type(countdown_timeout_ms) is not int or not 0 < countdown_timeout_ms <= 4_000
            or (not axforge_ok and checked.provider not in ("openrouter", "gemini", "cloudflare"))):
        raise AssistantFailure("assistant_unavailable")
    fingerprint = _hash(["POST", "/api/v2/threads/" + str(thread) + "/assistant/messages",
                         payload.model_dump(mode="json")])
    if (checked.request_fingerprint != prepared.request_fingerprint or fingerprint != prepared.request_fingerprint
            or checked.source_fingerprint != prepared.source.fingerprint):
        raise AssistantFailure("operation_conflict")

    with transaction(actor, consent=True) as db:
        db.execute("SELECT set_config('statement_timeout', %s, true)", (str(countdown_timeout_ms) + "ms",))
        db.execute("SELECT pg_advisory_xact_lock(11706031,1)")
        op = db.execute("""
            SELECT o.state,o.message_id,o.consent_epoch,o.lease_until>clock_timestamp() AS leased,a.status AS attempt_status
            FROM smartcampus_private.assistant_operations o
            JOIN smartcampus_private.assistant_attempts a ON a.operation_id=o.id
            WHERE o.owner_key=%s AND o.id=%s AND o.operation_key=%s AND o.thread_id=%s AND o.document_id=%s
              AND o.request_fingerprint=%s AND o.source_fingerprint=%s AND o.notice_version=%s
              AND a.provider=%s AND a.model=%s
            FOR UPDATE OF o
            """, (actor, operation, key, thread, payload.document_id, fingerprint,
                    prepared.source.fingerprint, prepared.notice_version, checked.provider, checked.model)).fetchone()
        saved = _receipt(db, actor, key, fingerprint)
        if not op or not saved or prepared.consent_epoch is None or op["consent_epoch"] != prepared.consent_epoch:
            raise AssistantFailure("operation_conflict")
        proof = {"require_extraction_proof": True} if prepared.require_extraction_proof else {}
        live = _fresh_source(db, actor, thread, payload.document_id, **proof)
        if not matches_prepared_source(live, prepared):
            raise AssistantFailure("text_incomplete")
        require_pinned_preview_fixture(actor, payload, prepared, live=live)
        notice = _notice(db, actor, approved_notices)
        if notice.rollout == "off":
            raise AssistantFailure("assistant_disabled")
        if notice.version != prepared.notice_version or notice.recipient_ids != prepared.recipient_ids:
            raise AssistantFailure("assistant_notice_changed")
        if prepared.synthetic_approved and not _synthetic_allowed(db, payload.document_id):
            raise AssistantFailure("assistant_disabled")
        if not any(r.provider == checked.provider and r.model == checked.model for r in notice.recipients):
            raise AssistantFailure("assistant_notice_changed")
        consent = _consent_state(db, actor, notice)
        if (not consent.accepted or prepared.include_recent_context and not consent.include_recent_context
                or prepared.include_tasks and not consent.include_tasks
                or _current_consent_epoch(db, actor, notice.version) != prepared.consent_epoch):
            raise AssistantFailure("assistant_consent_required")
        prior = saved["result"]
        if op["state"] == "succeeded" and op["attempt_status"] == "succeeded":
            if (not isinstance(prior, dict) or prior.get("assistant") is not True
                    or prior.get("id") != str(op["message_id"])
                    or prior.get("model") != checked.model or prior.get("provider") != checked.provider):
                raise AssistantFailure("operation_conflict")
            return _load_saved(db, actor, thread, prior["id"])
        check_production_audience(db, payload, prepared, notice.rollout)
        check_references(db, actor, thread, live, prepared)
        if op["state"] != "sending" or op["attempt_status"] != "sending" or not op["leased"]:
            raise AssistantFailure("operation_conflict")

        lock_production_release(db, prepared)
        require_pinned_preview_fixture(actor, payload, prepared, live=live)
        if axforge_ok:
            if not axforge_lane._live_publication(db, actor, operation, live, latency_ms):
                raise AssistantFailure("assistant_disabled")
            settlement = db.execute(
                "SELECT smartcampus_private.assistant_axforge_prod_settle(%s,'succeeded',%s,%s,%s) AS state",
                (operation,checked.input_tokens,checked.output_tokens,latency_ms)).fetchone()
        else:
            settlement = db.execute("""
                SELECT smartcampus_private.assistant_settle_external(%s,%s,'succeeded',%s,%s,NULL,%s) AS state
                """, (operation, checked.provider, checked.input_tokens, checked.output_tokens, latency_ms)).fetchone()
        if not settlement or settlement["state"] != "succeeded":
            raise AssistantFailure("operation_conflict")

        metadata = _persist_verified(db, actor=actor, key=key, thread=thread, payload=payload,
                                     source=live, checked=checked,**({'witnessed_metadata':True} if axforge_ok else {}))
        if db.execute("""
            UPDATE smartcampus_private.assistant_operations SET state='succeeded',message_id=%s
            WHERE owner_key=%s AND id=%s AND state='sending' AND lease_until>clock_timestamp()
            """, (metadata["id"], actor, operation)).rowcount != 1:
            raise AssistantFailure("operation_conflict")
        if axforge_ok:
            witness = db.execute("SELECT smartcampus_private.assistant_axforge_prod_history(%s,%s,%s) AS outcome",
                                 (operation,metadata["id"],checked.body.status)).fetchone()
            if not witness or witness["outcome"]!="ok":
                raise AssistantFailure("operation_conflict")
        if db.execute("""
            UPDATE smartcampus_private.workspace_requests SET result=%s::jsonb
            WHERE owner_key=%s AND operation_id=%s AND fingerprint=%s
            """, (json.dumps(metadata), actor, key, fingerprint)).rowcount != 1:
            raise AssistantFailure("operation_conflict")
        return _load_saved(db, actor, thread, metadata["id"])


def claim_prepared(*, actor, key, thread, payload, prepared, approved_notices,
                   routing_policy_version=1, routing_fallback_permitted=False):
    """Claim one authorized operation without reserving or initiating network I/O.

    This is deliberately unbound from the API. A subsequent attempt transaction
    must revalidate all rights and commit its own provider-specific reservation.
    Caller never gets document text or a credential in a receipt.
    """
    if not isinstance(prepared, PreparedRequest) or prepared.consent_epoch is None:
        raise AssistantFailure("operation_conflict")
    if (type(routing_policy_version) is not int or routing_policy_version not in (1, 2)
            or type(routing_fallback_permitted) is not bool
            or routing_policy_version == 1 and (routing_fallback_permitted or prepared.preview_fixture_guard is not None)
            or routing_policy_version == 2 and (
                prepared.production_scope or prepared.synthetic_approved is not True
                or prepared.source.coverage != "manifest_verified"
                or prepared.preview_fixture_guard is None and (
                    prepared.require_extraction_proof is not True or prepared.source.extraction_proof is None
                )
            )):
        raise AssistantFailure("assistant_disabled")
    fingerprint = _hash(["POST", "/api/v2/threads/" + str(thread) + "/assistant/messages",
                         payload.model_dump(mode="json")])
    if prepared.request_fingerprint != fingerprint:
        raise AssistantFailure("idempotency_conflict")
    with transaction(actor, consent=True) as db:
        db.execute("SELECT set_config('statement_timeout','3500ms',true)")
        db.execute("SELECT pg_advisory_xact_lock(11706031,1)")
        notice = _notice(db, actor, approved_notices)
        if notice.rollout == "off" or not notice.recipient_ids:
            raise AssistantFailure("assistant_disabled")
        if notice.version != prepared.notice_version or notice.recipient_ids != prepared.recipient_ids:
            raise AssistantFailure("assistant_notice_changed")
        consent = _consent_state(db, actor, notice)
        if (not consent.accepted or prepared.include_recent_context and not consent.include_recent_context
                or prepared.include_tasks and not consent.include_tasks
                or _current_consent_epoch(db, actor, notice.version) != prepared.consent_epoch):
            raise AssistantFailure("assistant_consent_required")
        proof = {"require_extraction_proof": True} if prepared.require_extraction_proof else {}
        live = _fresh_source(db, actor, thread, payload.document_id, **proof)
        if not matches_prepared_source(live, prepared):
            raise AssistantFailure("text_incomplete")
        require_pinned_preview_fixture(actor, payload, prepared, live=live)
        prior = _receipt(db, actor, key, fingerprint)
        if prior:
            # Success must be re-read through canonically checked history;
            # neither a missing nor a failed receipt authorizes a second call.
            prior_op = db.execute("""
                SELECT id,state FROM smartcampus_private.assistant_operations
                WHERE owner_key=%s AND operation_key=%s AND thread_id=%s
                  AND document_id=%s AND source_fingerprint=%s
                """, (actor, key, thread, payload.document_id, prepared.source.fingerprint)).fetchone()
            if not prior_op:
                raise AssistantFailure("operation_conflict")
            return prior_op["id"], prior_op["state"], False
        check_production_audience(db, payload, prepared, notice.rollout)
        check_references(db, actor, thread, live, prepared)
        if routing_policy_version == 2:
            if notice.rollout != "allowlist" or not _synthetic_allowed(db, payload.document_id):
                raise AssistantFailure("assistant_disabled")
            versioned = db.execute("""
                SELECT to_regprocedure('smartcampus_private.assistant_v2_next_attempt(uuid,text,smallint,boolean)')
                    IS NOT NULL AS available
                """).fetchone()
            if not versioned or versioned["available"] is not True:
                raise AssistantFailure("assistant_disabled")
        gate = db.execute("SELECT smartcampus_private.assistant_claim_slot() AS outcome").fetchone()
        if not gate or gate["outcome"] != "ok":
            error = gate["outcome"] if gate else None
            if error == "assistant_busy":
                raise AssistantFailure("assistant_busy", retry_after_seconds=1)
            raise AssistantFailure(error if error in (
                "send_pending", "assistant_rate_limit", "assistant_daily_limit",
            ) else "assistant_unavailable")
        db.execute("""
            INSERT INTO smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
            VALUES (%s,%s,%s,'{"assistant":true,"pending":true}'::jsonb)
            """, (actor, key, fingerprint))
        values = (actor, key, thread, payload.document_id, fingerprint,
                  prepared.source.fingerprint, prepared.notice_version, prepared.consent_epoch)
        if routing_policy_version == 2:
            saved = db.execute("""
                INSERT INTO smartcampus_private.assistant_operations
                    (owner_key,operation_key,thread_id,document_id,request_fingerprint,source_fingerprint,
                     notice_version,consent_epoch,routing_policy_version,routing_fallback_permitted)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
                """, (*values, routing_policy_version, routing_fallback_permitted)).fetchone()
        else:
            # Previous schema and previous server retain their exact insert
            # shape. The additive column must default to v1.
            saved = db.execute("""
                INSERT INTO smartcampus_private.assistant_operations
                    (owner_key,operation_key,thread_id,document_id,request_fingerprint,source_fingerprint,notice_version,consent_epoch)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
                """, values).fetchone()
        if not saved:
            raise AssistantFailure("operation_conflict")
        return saved["id"], "pending", True
