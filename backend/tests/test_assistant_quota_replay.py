"""Idempotent quota adjudication reads only the exact owned terminal receipt."""
from contextlib import contextmanager
from uuid import uuid4

import pytest

from backend.app.data import assistant_runtime_pg as pg
from backend.app.data.assistant_pg import ExistingOperation
from backend.app.routes.v2.assistant import AssistantFailure, AssistantQuestion
from backend.app.services.assistant.service import _replay_checked


@pytest.mark.parametrize("error,public_code", [
    ("provider_context_limit", "context_too_large"),
    ("provider_minute_limit", "assistant_provider_minute_limit"),
    ("provider_daily_limit", "assistant_provider_daily_limit"),
    ("provider_limit", "assistant_provider_limit"),
    ("invalid_output", "assistant_invalid_output"),
    ("non_public_internal_code", "assistant_operation_closed"),
])
@pytest.mark.parametrize("exact_receipt", [False, True])
def test_replay_preserves_only_fixed_matching_terminal_reason(monkeypatch,error,public_code,exact_receipt):
    actor, key, thread, doc = (uuid4() for _ in range(4))
    data = AssistantQuestion(question="What is in the course?",locale="en",document_id=str(doc))
    runtime = pg.ExternalRuntime(actor=actor,key=key,operation=None,thread=thread,payload=data,
                                 prepared=None,approved_notices={})
    events = []

    class DB:
        def execute(self, sql, params=None):
            if "assistant_operations" in sql:
                events.append("owned operation")
                assert params[:4] == (actor,key,thread,doc) and params[4] == runtime._fingerprint
                assert params[5:] == (None,None)
            return self

        def fetchone(self):
            return {"state":"failed","error_class":error}

    @contextmanager
    def transaction(who, *, consent):
        assert who == actor and consent is True
        yield DB()

    def receipt(_db,who,operation_key,fingerprint):
        events.append("receipt")
        assert (who,operation_key,fingerprint) == (actor,key,runtime._fingerprint)
        return {"result":{"assistant":True,"pending":False,"state":"failed",
                          "error":error if exact_receipt else "different_reason"}}

    monkeypatch.setattr(pg,"transaction",transaction)
    monkeypatch.setattr(pg,"_receipt",receipt)
    monkeypatch.setattr(pg,"_fresh_source",lambda *_a:pytest.fail("no source needed for quota replay"))
    with pytest.raises(AssistantFailure) as exc:
        _replay_checked(runtime,ExistingOperation("failed",None,error))
    assert exc.value.code == (public_code if exact_receipt else "assistant_operation_closed")
    assert exc.value.retry_after_seconds is None
    assert events == ([] if public_code == "assistant_operation_closed" else ["owned operation","receipt"])
