"""Rollback/readback coverage. The provider packet is synthetic; never send it."""
from contextlib import contextmanager
from dataclasses import replace
from typing import Literal
from uuid import uuid4

import pytest

from backend.app.data import assistant_publish_pg as pub, assistant_runtime_pg as runtime_pg
from backend.app.data.assistant_pg import ExistingOperation, _hash
from backend.app.routes.v2.assistant import AssistantFailure, AssistantMessage
from backend.app.routes.v2.pg_chat import restore_message
from backend.app.services.assistant.cf_quote_delivery import WARNING, DRAFT_TERMS
from backend.tests.test_assistant_cf_quote_delivery import CLAIM, DRAFT_DOC, claim, lane, packet, run


class PreviousAssistantMessage(AssistantMessage):
    """Frozen #136 typed-readback enum, intentionally not extended."""
    outcome: Literal["grounded", "partial", "conflict", "missing", "clarify", "social"]


def test_quote_overview_persists_once_and_replays_on_previous_backend(monkeypatch):
    actor, key, thread, msg_id = (uuid4() for _ in range(4))
    prepared, payload, result = lane(packet(claim(CLAIM)), doc=DRAFT_DOC)
    fp = _hash(["POST", f"/api/v2/threads/{thread}/assistant/messages", payload.model_dump(mode="json")])
    prepared = replace(prepared, request_fingerprint=fp)
    checked = run((prepared, payload, result))
    assert checked.body.status == "unverified"  # Internal diagnostic only.

    class PublishDb:
        def __init__(self):
            self.messages = []
            self.meta = None

        def execute(self, sql, params):
            if "INSERT INTO public.messages" in sql:
                assert params[:2] == (actor, thread)
                self.messages.append(params)
            elif "INSERT INTO smartcampus_private.assistant_message_metadata" in sql:
                assert self.meta is None
                assert params[:4] == (str(msg_id), actor, thread, payload.document_id)
                self.meta = dict(zip(("provider", "model", "outcome"), params[4:]))
            else:
                pytest.fail(f"Unexpected publication SQL: {sql}")
            return self

        def fetchone(self):
            return {"id": str(msg_id)}

    initial = PublishDb()
    events = []
    monkeypatch.setattr(pub, "record", lambda _db, owner, operation, event: events.append((owner, operation, event)))
    receipt = pub._persist_verified(initial, actor=actor, key=key, thread=thread,
                                    payload=payload, source=prepared.source, checked=checked)
    assert events == [(actor, key, "user_messages"), (actor, key, "assistant_messages")]
    assert len(initial.messages) == 2
    assert receipt == {"id": str(msg_id), "assistant": True, "outcome": "missing",
                       "provider": result.provider, "model": result.model}
    text, locale, kind, count = initial.messages[1][2:]
    assert (kind, count) == ("insufficient", 0)
    saved = restore_message(
        [dict(id=msg_id, role="assistant", text=text, locale=locale, answer_kind=kind, citation_count=count)],
        {**initial.meta, "source_live": True},
    )
    assert saved["text"] == WARNING["en"] + "\n" + DRAFT_TERMS["en"] + " interaction design, prototyping."
    assert saved["citations"] == []

    class ReadonlyDb:
        def execute(self, sql, params):
            # Any settle/reserve/publication call, even a SELECT-wrapped
            # mutation, must fail this exact query whitelist.
            if "set_config" not in sql:
                assert "FROM smartcampus_private.assistant_operations" in sql
                assert params[:5] == (actor, key, thread, payload.document_id, fp)
            return self

        def fetchone(self):
            return {"state": "succeeded", "message_id": msg_id, "source_fingerprint": prepared.source.fingerprint,
                    "error_class": None}

    @contextmanager
    def read_transaction(owner, *, consent):
        assert (owner, consent) == (actor, True)
        yield ReadonlyDb()

    def restore(_db, owner, ident, *, message_id):
        assert (owner, ident, message_id) == (actor, thread, str(msg_id))
        return {"items": [saved]}

    def stored_receipt(_db, owner, operation, fingerprint):
        assert (owner, operation, fingerprint) == (actor, key, fp)
        return {"result": receipt}

    def current_source(_db, owner, ident, document):
        assert (owner, ident, document) == (actor, thread, payload.document_id)
        return prepared.source

    monkeypatch.setattr(runtime_pg, "transaction", read_transaction)
    monkeypatch.setattr(runtime_pg, "_fresh_source", current_source)
    monkeypatch.setattr(runtime_pg, "_receipt", stored_receipt)
    monkeypatch.setattr(pub, "messages", restore)
    retry = runtime_pg.ExternalRuntime(actor=actor, key=key, operation=None, thread=thread,
                                       payload=payload, prepared=None, approved_notices={})
    existing = ExistingOperation("succeeded", msg_id)
    first = retry.replay(existing)
    assert first.model_dump() == saved
    monkeypatch.setattr(pub, "AssistantMessage", PreviousAssistantMessage)
    rollback = retry.replay(existing)
    assert isinstance(rollback, PreviousAssistantMessage)
    assert rollback.model_dump() == first.model_dump()
    assert events == [(actor, key, "user_messages"), (actor, key, "assistant_messages")]
    assert len(initial.messages) == 2


@pytest.mark.parametrize("defect", ["blank_text", "no_warning", "wrong_provider", "wrong_model", "wrong_kind",
                                     "unexpected_citation", "other_writer"])
def test_quote_overview_writer_rejects_broken_internal_shape_before_db_write(defect):
    actor, key, thread = (uuid4() for _ in range(3))
    prepared, payload, result = lane(packet(claim(CLAIM)), doc=DRAFT_DOC)
    checked = run((prepared, payload, result))
    if defect in {"blank_text", "no_warning", "wrong_kind"}:
        patch = {"blank_text": {"text": WARNING["en"] + "\n "}, "no_warning": {"text": CLAIM},
                 "wrong_kind": {"kind": "grounded"}}
        checked = replace(checked, body=replace(checked.body, **patch[defect]))
    if defect == "wrong_provider":
        checked = replace(checked, provider="gemini")
    if defect == "wrong_model":
        checked = replace(checked, model="some-other-model")
    if defect == "unexpected_citation":
        from backend.app.services.assistant.validate import Citation

        span = prepared.source.spans[0]
        citation = Citation(span.chunk_id, span.locator, 0, len(span.excerpt), pub.digest(span.locator, span.excerpt))
        checked = replace(checked, body=replace(checked.body, citations=(citation,)))

    class NoWrites:
        def execute(self, *_args):
            pytest.fail("Malformed unverified body reached SQL")

    with pytest.raises(AssistantFailure) as rejected:
        pub._persist_verified(NoWrites(), actor=actor, key=key, thread=thread, payload=payload,
                              source=prepared.source, checked=checked, witnessed_metadata=defect == "other_writer")
    assert rejected.value.code == "assistant_unavailable"
