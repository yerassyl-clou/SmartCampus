"""Exercise both server-selected lanes without a real provider or hosted DB."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from backend.app.data import assistant_pg
from backend.app.routes.v2.assistant import AssistantFailure
from backend.app.services.assistant import service as svc
from backend.app.services.assistant.contracts import PromptEnvelope, RoutePolicy, WireReply, WireRequest
from backend.app.services.assistant.orchestrator import ProviderRoute
from backend.app.services.assistant.routing_v2 import SyntheticRoutingPlan

from backend.tests.test_assistant_preview_fixture_v2 import (
    live, OWNER, OTHER, ORIGINAL, DOCUMENT, NOW, WHEN, payload, prepared, source,
)

NOTICES = {"cloudflare.qa": assistant_pg.RecipientNotice(
    "cloudflare", "@cf/zai-org/glm-4.7-flash", "Cloudflare", "Synthetic fixture only.",
)}


def test_wrong_actor_and_untyped_fixture_gate_never_read_private_data(monkeypatch, live):
    failed = Mock(side_effect=AssertionError("must not query workspace"))
    monkeypatch.setattr(assistant_pg, "transaction", failed)
    for actor, proof in ((OTHER, live), (OWNER, True), (OWNER, {"rollout": "allowlist"})):
        with pytest.raises(AssistantFailure, match="assistant_disabled"):
            assistant_pg.prepare_request(actor=actor, key=uuid4(), thread_id=uuid4(), payload=payload(),
                                         approved_notices=NOTICES, dispatch_ready=True, preview_fixture_guard=proof)
    failed.assert_not_called()


def test_first_locked_preparation_admits_only_exact_archive_and_never_labels_it_pdf_proof(monkeypatch, live):
    synthetic = source()
    db = Mock()
    db.execute.return_value = SimpleNamespace(
        fetchone=lambda: {"ingestion_status": "ready", "source_sha256": ORIGINAL, "is_syllabus": True},
        fetchall=lambda: [],
    )

    @contextmanager
    def transaction(*_args, **_kwargs):
        yield db

    monkeypatch.setattr(assistant_pg, "transaction", transaction)
    monkeypatch.setattr(assistant_pg, "_notice", lambda *_: SimpleNamespace(
        rollout="allowlist", recipient_ids=tuple(NOTICES), version="safe",
    ))
    monkeypatch.setattr(assistant_pg, "_consent_state", lambda *_: SimpleNamespace(
        accepted=True, include_recent_context=False, include_tasks=False,
    ))
    monkeypatch.setattr(assistant_pg, "_receipt",lambda *_: None)
    monkeypatch.setattr(assistant_pg, "_current_consent_epoch",lambda *_: WHEN)
    monkeypatch.setattr(assistant_pg, "_synthetic_allowed",lambda *_: True)
    get = Mock(return_value=synthetic)
    monkeypatch.setattr(assistant_pg, "_assemble_locked_source",get)
    args = dict(actor=OWNER,key=uuid4(),thread_id=uuid4(),payload=payload(),approved_notices=NOTICES,
                dispatch_ready=True,preview_fixture_guard=live)
    pinned = assistant_pg.prepare_request(**args)
    assert pinned.preview_fixture_guard is live and pinned.source.extraction_proof is None
    assert pinned.require_extraction_proof is False
    assert get.call_args.kwargs == {}
    get.return_value = source(text="Tampered synthetic text.")
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        assistant_pg.prepare_request(**args)


def test_exact_fixture_is_checked_against_live_source_and_expiring_host(live):
    ready = prepared(preview_fixture_guard=live)
    assistant_pg.require_pinned_preview_fixture(OWNER,payload(),ready,live=source())
    for current in (source(), source(original="f"*64), source(text="Other synthetic text.")):
        if current.fingerprint == ready.source.fingerprint:
            continue
        with pytest.raises(AssistantFailure, match="assistant_disabled"):
            assistant_pg.require_pinned_preview_fixture(OWNER,payload(),ready,live=current)
    live._env["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE"] = ""
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        assistant_pg.require_pinned_preview_fixture(OWNER,payload(),ready,live=source())


@pytest.mark.parametrize("expire_after_mark", [False, True])
def test_typed_seam_can_reach_exact_synthetic_transport_only_while_held(monkeypatch, live, expire_after_mark):
    prepare = Mock(return_value=prepared(preview_fixture_guard=live))
    claim = Mock(return_value=(UUID(int=201), "pending", True))
    monkeypatch.setattr(svc, "prepare_request", prepare)
    monkeypatch.setattr(svc, "claim_prepared", claim)
    send = Mock(return_value=WireReply(error_class="uncertain",delivery_uncertain=True))
    marks = []

    class Runtime:
        def __init__(self, **kwargs):
            self.prepared = kwargs["prepared"]

        def revalidate(self, provider=None):
            assert self.prepared.preview_fixture_guard is live

        def begin(self, request):
            return request.provider

        def mark(self, attempt, request):
            marks.append(attempt)
            if expire_after_mark:
                live._env["SMARTCAMPUS_ASSISTANT_PREVIEW_V2_GATE"] = ""

        def abandon_before_send(self, attempt):
            pytest.fail("committed marker cannot be refunded")

        def settle_failed(self, *_args, **_kw):
            pass

        def terminal(self, code):
            assert code == "uncertain"

    def routes(**kw):
        q = PromptEnvelope(kw["system"],kw["user"],100,50)
        p = RoutePolicy("cloudflare","@cf/zai-org/glm-4.7-flash","Cloudflare",True,True,True,1000,1200,100,2**40)
        return SyntheticRoutingPlan({"cloudflare": ProviderRoute(
            p,q,lambda:WireRequest(p.provider,p.model,"https://fixture.invalid",{}, {},p,q),
            lambda *_:pytest.fail("an uncertain response must not be parsed"),
        )})

    s = svc.SynchronousAssistant(NOTICES,routes,hooks_factory=Runtime,enabled=True,send=send,
                                 synthetic_routing_v2=True,preview_fixture_guard=live)
    with pytest.raises(AssistantFailure):
        s.ask(actor=OWNER,key=uuid4(),thread_id=uuid4(),payload=payload())
    assert prepare.call_args.kwargs.get("preview_fixture_guard") is live
    assert "require_extraction_proof" not in prepare.call_args.kwargs
    assert claim.call_args.kwargs["routing_policy_version"] == 2 and marks == ["cloudflare"]
    assert send.call_count == int(not expire_after_mark)


@pytest.mark.parametrize("changes", [
    {"preview_fixture_guard": True, "synthetic_routing_v2": True},
    {"synthetic_routing_v2": False},
    {"synthetic_routing_v2": True, "production_scope": True},
])
def test_untyped_ordinary_or_nonv2_composition_never_falls_back(monkeypatch, live, changes):
    prepare = Mock()
    monkeypatch.setattr(svc,"prepare_request",prepare)
    config = {"preview_fixture_guard": live, "synthetic_routing_v2": True} | changes
    s = svc.SynchronousAssistant(NOTICES,Mock(),hooks_factory=Mock(),enabled=True,**config)
    with pytest.raises(AssistantFailure, match="assistant_disabled"):
        s.ask(actor=OWNER,key=uuid4(),thread_id=uuid4(),payload=payload())
    prepare.assert_not_called()
