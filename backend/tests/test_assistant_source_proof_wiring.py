from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from backend.app.data import assistant_pg
from backend.app.routes.v2 import files
from backend.app.services.assistant import preview_source_proof_runtime as runtime_code
from backend.app.services.assistant.context import ContextError, assemble_context
from backend.app.services.assistant.preview_source_proof_runtime import PreviewPdfFixture, PreviewSourceProofRuntime
from backend.app.services.document_ingestion import IngestedDocument


OWNER = UUID("88888888-8888-4888-8888-888888888888")
COURSE = UUID("77777777-7777-4777-8777-777777777777")
DOCUMENT = UUID("66666666-6666-4666-8666-666666666666")
DIGEST = "a" * 64
COMMIT = "b" * 40
REF = "c" * 20
PROOF = {"version": 1, "format": "pdf", "source_sha256": DIGEST, "pages": ["native_text", "native_text"]}
CHUNKS = [
    {"chunk_index": 0, "chunk_id": uuid4(), "locator": "page:1", "excerpt": "First page"},
    {"chunk_index": 1, "chunk_id": uuid4(), "locator": "page:2", "excerpt": "Last page"},
]
TEXT_DIGEST = sha256(b"First page\nLast page").hexdigest()
ENV = {
    "VERCEL": "1", "VERCEL_ENV": "preview", "VERCEL_TARGET_ENV": "preview",
    "VERCEL_DEPLOYMENT_ID": "dpl_SyntheticFixture",
    "VERCEL_GIT_COMMIT_SHA": COMMIT, "VERCEL_GIT_COMMIT_REF": "feature/full-syllabus-assistant",
    "SMARTCAMPUS_RELEASE_MODE": "workspace", "SMARTCAMPUS_WORKSPACE_SERVICE": "1",
    "SMARTCAMPUS_WORKSPACE_AUTH": "1", "SMARTCAMPUS_PREVIEW_SUPABASE_REF": REF,
    "SMARTCAMPUS_SUPABASE_URL": f"https://{REF}.supabase.co",
}


def runtime():
    return PreviewSourceProofRuntime(ENV["VERCEL_DEPLOYMENT_ID"], COMMIT, REF, 100, 500,
                                     (PreviewPdfFixture(OWNER, COURSE, DIGEST),))


def test_upload_only_binds_exact_preview_deployment_owner_course_and_digest(monkeypatch):
    monkeypatch.setattr(runtime_code, "time", SimpleNamespace(time=lambda: 120))
    adapter = runtime()
    kwargs = {"actor": OWNER, "course": COURSE, "original_sha256": DIGEST, "mime": "application/pdf", "env": ENV}
    assert adapter.allows(**kwargs)
    for overrides in [
        {"actor": uuid4()}, {"course": uuid4()}, {"original_sha256": "e" * 64},
        {"mime": "application/octet-stream"}, {"env": {**ENV, "VERCEL_ENV": "production"}},
        {"env": {**ENV, "VERCEL_TARGET_ENV": ""}}, {"env": {**ENV, "VERCEL_GIT_COMMIT_SHA": "e" * 40}},
        {"env": {**ENV, "VERCEL_DEPLOYMENT_ID": "dpl_OtherPreview"}},
        {"env": {**ENV, "SMARTCAMPUS_PREVIEW_SUPABASE_REF": "e" * 20,
                 "SMARTCAMPUS_SUPABASE_URL": f"https://{'e'*20}.supabase.co"}},
    ]:
        assert not adapter.allows(**(kwargs | overrides))
    monkeypatch.setattr(runtime_code, "time", SimpleNamespace(time=lambda: 500))
    assert not adapter.allows(**kwargs)


def test_strict_source_reader_requires_scoped_private_lock_and_exact_contents():
    db = Mock()
    db.execute.side_effect = [
        SimpleNamespace(fetchone=lambda: {"installed": True}),
        SimpleNamespace(fetchone=lambda: {"chunk_count": 2, "text_sha256": TEXT_DIGEST, "source_proof": PROOF}),
    ]
    locked = assistant_pg._assemble_locked_source(db, OWNER, DOCUMENT, CHUNKS, DIGEST, require_extraction_proof=True,
                                                source_format="pdf", source_page_count=2)
    assert locked.coverage == "manifest_verified" and locked.extraction_proof.pages == ("native_text", "native_text")
    assert "assistant_lock_document_source_proof(" in db.execute.call_args.args[0]
    db.execute.side_effect = [SimpleNamespace(fetchone=lambda: {"installed": False})]
    with pytest.raises(ContextError):
        assistant_pg._assemble_locked_source(db, OWNER, DOCUMENT, CHUNKS, DIGEST, require_extraction_proof=True,
                                            source_format="pdf", source_page_count=2)


def test_exact_proof_is_pinned_in_addition_to_same_text_and_citations():
    options = {"source_sha256": DIGEST, "expected_chunk_count": 2, "expected_text_sha256": TEXT_DIGEST}
    plain = assemble_context(DOCUMENT, CHUNKS, **options)
    attested = assemble_context(DOCUMENT, CHUNKS, **options, source_format="pdf", source_page_count=2,
                                source_proof=PROOF, require_extraction_proof=True)
    replaced = assemble_context(DOCUMENT, CHUNKS, **options, source_format="pdf", source_page_count=2,
                                source_proof={**PROOF, "pages": ["native_text", "ocr_verified"]},
                                require_extraction_proof=True)
    exact = assistant_pg.PreparedRequest("notice", (), False, False, "stable", attested,
                                         synthetic_approved=True, require_extraction_proof=True)
    assert plain.fingerprint == attested.fingerprint == replaced.fingerprint
    assert assistant_pg.matches_prepared_source(attested, exact)
    assert not assistant_pg.matches_prepared_source(plain, exact)
    assert not assistant_pg.matches_prepared_source(replaced, exact)
    assert assistant_pg.matches_prepared_source(plain, replace(exact, require_extraction_proof=False))


@pytest.mark.parametrize("pinned,still_allowed", [(False,False), (True,True), (True,False)])
def test_worker_rechecks_finite_preview_binding_and_keeps_ordinary_completion(monkeypatch, pinned, still_allowed):
    data = b"synthetic native only"
    digest = sha256(data).hexdigest()
    upload, lease = uuid4(), uuid4()
    grant = replace(runtime(), fixtures=(PreviewPdfFixture(OWNER, COURSE, digest),)) if pinned else None
    events = []
    calls = iter([120, 120 if still_allowed else 500])
    monkeypatch.setattr(runtime_code, "time", SimpleNamespace(time=lambda: next(calls)))
    for key, value in ENV.items():
        monkeypatch.setenv(key,value)
    db = Mock()

    @contextmanager
    def tx(actor, consent=True):
        assert actor == OWNER and consent
        yield db

    monkeypatch.setattr(files.pg, "transaction", tx)
    monkeypatch.setattr(files, "intent", lambda *_: {"id": upload, "status": "processing", "lease_token": lease,
                                                    "course_id": COURSE, "is_syllabus": True})
    monkeypatch.setattr(files, "cpu_sample", lambda: None)
    monkeypatch.setattr(files, "record", lambda _db, *_args: events.append("ready"))
    writer = Mock()
    monkeypatch.setattr(files, "complete_ingested_document", writer)
    ingested = IngestedDocument("pdf",len(data),digest,2,tuple((r["locator"],r["excerpt"]) for r in CHUNKS),
                               {**PROOF,"source_sha256":digest})
    parser = Mock(return_value=ingested)
    monkeypatch.setattr(files, "ingest_document", parser)
    files.process_upload(OWNER,DOCUMENT,upload,lease,"source.pdf","application/pdf",data,digest,
                         proof_runtime=grant,proof_course=COURSE)
    # Ordinary uploads opt into isolated partial OCR; exact pinned proof never does.
    assert parser.call_args.kwargs == ({"include_source_proof":True} if pinned else {"partial_ocr":True})
    assert writer.call_count == int(still_allowed)
    assert events == ["ready"]
    if not still_allowed:
        assert "complete_document_upload(" in db.execute.call_args.args[0]


def test_preview_install_is_explicit_pinned_and_not_replaced(monkeypatch):
    from backend.app.routes.v2 import application as app
    monkeypatch.setattr(app, "service", True)
    monkeypatch.setattr(runtime_code, "time", SimpleNamespace(time=lambda: 120))
    monkeypatch.setattr(app.api, "state", SimpleNamespace())
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    assert not hasattr(app.api.state, "preview_source_proof_runtime")
    assert not app.install_preview_source_proof_runtime({"enabled": True})
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert not app.install_preview_source_proof_runtime(runtime())
    monkeypatch.setenv("VERCEL_ENV", "preview")
    original = runtime()
    assert app.install_preview_source_proof_runtime(original)
    assert not app.install_preview_source_proof_runtime(runtime())
    assert app.api.state.preview_source_proof_runtime is original


def test_strict_service_without_proof_never_consults_catalog_or_claim(monkeypatch):
    from backend.app.routes.v2.assistant import AssistantFailure, AssistantQuestion
    from backend.app.services.assistant import service as service_code
    candidate = assemble_context(DOCUMENT, CHUNKS, source_sha256=DIGEST, expected_chunk_count=2,
                                 expected_text_sha256=TEXT_DIGEST)
    prepared = assistant_pg.PreparedRequest(
        "notice", ("synthetic-fixture",), False, False, "fingerprint", candidate,
        consent_epoch=SimpleNamespace(), synthetic_approved=True, require_extraction_proof=True,
    )
    prepare = Mock(return_value=prepared)
    claim = Mock()
    catalog = Mock()
    monkeypatch.setattr(service_code, "prepare_request", prepare)
    monkeypatch.setattr(service_code, "claim_prepared", claim)
    notices = {"synthetic-fixture": assistant_pg.RecipientNotice(
        "cloudflare", "@cf/zai-org/glm-4.7-flash", "Cloudflare", "Exact synthetic QA only.",
    )}
    service = service_code.SynchronousAssistant(notices,catalog,hooks_factory=Mock(),enabled=True,
                                                synthetic_routing_v2=True)
    with pytest.raises(AssistantFailure, match="text_incomplete"):
        service.ask(actor=OWNER,key=uuid4(),thread_id=uuid4(),
                    payload=AssistantQuestion(question="What is the syllabus topic?",document_id=str(DOCUMENT),locale="en"))
    claim.assert_not_called()
    catalog.assert_not_called()
    assert prepare.call_args.kwargs["require_extraction_proof"] is True


@pytest.mark.parametrize("trusted", [False, True])
def test_finalize_queues_only_exact_pinned_source_and_old_requests_still_work(monkeypatch, trusted):
    data = b"synthetic queued"
    digest = sha256(data).hexdigest()
    upload = uuid4()
    monkeypatch.setattr(runtime_code, "time", SimpleNamespace(time=lambda: 120))
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    pinned = replace(runtime(), fixtures=(PreviewPdfFixture(OWNER, COURSE, digest),))
    request = SimpleNamespace()
    if trusted:
        request.scope = {"app": SimpleNamespace(state=SimpleNamespace(preview_source_proof_runtime=pinned))}
    db = Mock()
    db.execute.return_value = SimpleNamespace(fetchone=lambda: {"payload": data})

    @contextmanager
    def tx(_actor):
        yield db

    monkeypatch.setattr(files.pg, "transaction", tx)
    monkeypatch.setattr(files.pg, "mutate", lambda _db, _r, _a, _k, _body, save: save())
    monkeypatch.setattr(files, "intent", lambda *_: {
        "id": upload, "course_id": COURSE, "status": "reserved", "expired": False,
        "reserved_bytes": len(data), "original_filename": "native.pdf",
        "media_type": "application/pdf", "expected_sha256": digest,
    })
    monkeypatch.setattr(files, "received", lambda *_: len(data))
    monkeypatch.setattr(files, "response", lambda _request, result: result)
    background = Mock()
    receipt = files.finalize(DOCUMENT,files.Version(version=1),request,uuid4(),background,OWNER)
    assert receipt["status"] == "processing"
    assert background.add_task.call_args.args[0] is files.process_upload
    assert background.add_task.call_args.kwargs == (
        {"proof_runtime": pinned, "proof_course": COURSE} if trusted else {}
    )
