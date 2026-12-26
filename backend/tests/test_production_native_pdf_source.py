"""Real isolated PDF/DOCX parser through authenticated upload finalization.

DB boundary is an explicit synthetic fixture here. Native writer/RLS/rollback
and replay run separately in check_document_source_proof_postgres.py.
"""
from contextlib import contextmanager
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.app.routes.v2 import files
from backend.app.routes.v2.workspace import require_actor
from backend.app.services.document_ingestion import IngestionError, ingest_document

from test_full_syllabus_ingestion_fixtures import (
    COURSE_A, DOCX, PDF, mixed_pdf, mixed_word_table, native_pdf, scan_pdf,
)

ACTOR = str(UUID(int=100))
COURSE, DOCUMENT, UPLOAD, KEY = (UUID(int=n) for n in range(101, 105))
PROD_ENV = {
    "VERCEL": "1", "VERCEL_ENV": "production", "VERCEL_TARGET_ENV": "production",
    "SMARTCAMPUS_RELEASE_MODE": "workspace", "SMARTCAMPUS_WORKSPACE_SERVICE": "1",
    "SMARTCAMPUS_WORKSPACE_AUTH": "1", "SMARTCAMPUS_CAPTURE_FROM_INSTALL": "1",
    "SMARTCAMPUS_PRODUCTION_WORKSPACE": "1", "SMARTCAMPUS_PRODUCTION_REF": "main",
    "VERCEL_GIT_COMMIT_REF": "main", "VERCEL_GIT_COMMIT_SHA": "d" * 40,
    "VERCEL_DEPLOYMENT_ID": "dpl_ProductionFixtureOnly",
    "SMARTCAMPUS_PRODUCTION_SUPABASE_REF": "l" * 20,
    "SMARTCAMPUS_PREVIEW_SUPABASE_REF": "p" * 20,
    "SMARTCAMPUS_SUPABASE_URL": f"https://{'l' * 20}.supabase.co",
}

@pytest.fixture
def host(monkeypatch):
    for k,v in PROD_ENV.items():
        monkeypatch.setenv(k,v)
    return files._production_pdf_source_scope(PROD_ENV)


class LocalUpload:
    """Native handler-facing boundary with no actual network or live identity."""
    def __init__(self, monkeypatch, data, name, mime, *, expected=True, installed=True, typed_refused=False):
        self.data, self.installed, self.typed_refused = data, installed, typed_refused
        self.calls, self.typed, self.legacy, self.failure, self.activity = [], [], [], [], []
        self.actor = ACTOR
        self.own = True
        self.row = dict(id=UPLOAD, course_id=COURSE, status="reserved", expired=False,
                        reserved_bytes=len(data), original_filename=name,
                        media_type=mime, expected_sha256=sha256(data).hexdigest() if expected else None,
                        is_syllabus=False)
        monkeypatch.setattr(files.pg, "transaction", self.tx)
        monkeypatch.setattr(files.pg, "mutate", lambda _db,_r,_a,_k,_body,save: save())
        monkeypatch.setattr(files, "intent", self.intent)
        monkeypatch.setattr(files, "received", lambda _db,_id: len(data))
        monkeypatch.setattr(files, "record", lambda _db,_actor,_doc,event,_syllabus: self.activity.append(event))

    def intent(self, db, actor, ident, by="id"):
        assert db is self and by=="document_id" and ident==DOCUMENT
        if not self.own or actor!=ACTOR:
            raise HTTPException(404,"resource_missing")
        return self.row

    @contextmanager
    def tx(self, actor, consent=True):
        if actor!=ACTOR or not self.own or not consent:
            raise HTTPException(403,"workspace_denied")
        yield self

    def execute(self, sql, args=(), **_):
        self.calls.append(sql)
        row=None
        if "claim_document_upload" in sql:
            assert args[:2]==(UPLOAD,ACTOR)
            self.row.update(status="processing", lease_token=args[2])
        elif "consume_upload_parts" in sql:
            assert args==(UPLOAD,self.row["lease_token"])
            row={"payload":self.data}
        elif "settle_processing_cpu" in sql:
            assert args[:2]==(UPLOAD,self.row["lease_token"])
        elif "fail_document_upload" in sql:
            assert args[:2]==(UPLOAD,self.row["lease_token"])
            self.failure.append(args[-1])
            self.row["status"]="failed"
        elif "has_function_privilege" in sql:
            row={"ready":self.installed}
        elif "complete_document_upload_with_source_proof(" in sql:
            assert args[:2]==(UPLOAD,self.row["lease_token"])
            self.typed.append(args)
            if self.typed_refused:
                raise HTTPException(403,"access_denied")
            self.row["status"]="ready"
        elif "complete_document_upload(" in sql:
            assert args[:2]==(UPLOAD,self.row["lease_token"])
            self.legacy.append(args)
            self.row["status"]="ready"
        else:
            pytest.fail("unexpected data boundary: "+sql)
        return SimpleNamespace(fetchone=lambda:row)

    def finalize(self):
        api=FastAPI()
        api.include_router(files.router)
        @api.middleware("http")
        async def request_id(req, call):
            req.state.request_id=str(KEY)
            return await call(req)
        api.dependency_overrides[require_actor]=lambda:self.actor
        return TestClient(api).post(f"/documents/{DOCUMENT}/finalize",
                         json={"version":1},headers={"idempotency-key":str(KEY)})


@pytest.mark.parametrize("field,value",[
    ("VERCEL",""),("VERCEL_ENV","preview"),("VERCEL_TARGET_ENV","preview"),
    ("SMARTCAMPUS_WORKSPACE_AUTH","0"),("SMARTCAMPUS_RELEASE_MODE","demo"),
    ("SMARTCAMPUS_WORKSPACE_SERVICE","0"),("SMARTCAMPUS_PRODUCTION_WORKSPACE","0"),
    ("VERCEL_GIT_COMMIT_REF","wrong"),("VERCEL_GIT_COMMIT_SHA","bad"),
    ("VERCEL_DEPLOYMENT_ID","bad"),("SMARTCAMPUS_SUPABASE_URL","https://bad.supabase.co"),
    ("SMARTCAMPUS_PRODUCTION_SUPABASE_REF","p"*20),
    ("SMARTCAMPUS_CAPTURE_FROM_INSTALL","0"),
])
def test_scope_rejects_wrong_deployment_or_tenant(field,value):
    assert files._production_pdf_source_scope(PROD_ENV)
    assert files._production_pdf_source_scope(PROD_ENV|{field:value}) is None


@pytest.mark.parametrize("build,name,mime,typed",[
    (lambda: (Path(__file__).parent/"fixtures/phase2-native-river-qa.pdf").read_bytes(),"one.pdf",PDF,True),
    (native_pdf,"native.pdf",PDF,True),
    (scan_pdf,"scan.pdf",PDF,False),
    (mixed_pdf,"mixed.pdf",PDF,False),
    (lambda: native_pdf((COURSE_A[0], (), COURSE_A[2])),"blank.pdf",PDF,False),
    (mixed_word_table,"word.docx",DOCX,False),
])
def test_actual_finalize_parser_preserves_legacy_and_writes_only_complete_native(
        monkeypatch,host,build,name,mime,typed):
    data=build()
    # The project CI installs the pinned OCR binding. On a stripped local
    # workstation where the pre-existing OCR dependency is absent, prove
    # that opted-in extraction preserves its exact failure, not false Ready.
    if name in ("scan.pdf","mixed.pdf","blank.pdf") and importlib.util.find_spec("tesserocr") is None:
        with pytest.raises(IngestionError) as old:
            ingest_document(data,name,mime)
        assert old.value.code=="document_processing_failed"
        lane=LocalUpload(monkeypatch,data,name,mime)
        assert lane.finalize().status_code==200
        assert lane.failure==[old.value.code] and not lane.typed and not lane.legacy and not lane.activity
        return
    baseline=ingest_document(data,name,mime)
    lane=LocalUpload(monkeypatch,data,name,mime)
    resp=lane.finalize()
    assert resp.status_code==200,resp.json()
    assert resp.json()["data"]["status"]=="processing"
    assert lane.row["status"]=="ready" and lane.activity==["document_ready"] and not lane.failure
    assert len(lane.typed)==int(typed) and len(lane.legacy)==int(not typed)
    args=(lane.typed or lane.legacy)[0]
    assert args[2:6]==(len(data),sha256(data).hexdigest(),baseline.file_format,baseline.page_count)
    assert json.loads(args[6])==[dict(locator=loc,excerpt=text) for loc,text in baseline.chunks]
    if typed:
        assert json.loads(args[7])==dict(version=1,format="pdf",source_sha256=sha256(data).hexdigest(),
                                         pages=["native_text"]*baseline.page_count)
    assert not any("phase2_native_pdf_upload_capsule" in call for call in lane.calls)
    assert not any("axforge" in call or "provider" in call for call in lane.calls)


@pytest.mark.parametrize("installed,expected,typed",[(True,False,True),(False,True,False)])
def test_actual_digest_without_client_sha_and_optional_writer_support(monkeypatch,host,installed,expected,typed):
    data=native_pdf((COURSE_A[0],))
    lane=LocalUpload(monkeypatch,data,"native.pdf",PDF,expected=expected,installed=installed)
    assert lane.finalize().status_code==200
    assert bool(lane.typed)==typed and bool(lane.legacy)==(not typed)
    assert (lane.typed or lane.legacy)[0][3]==sha256(data).hexdigest()


def test_wrong_owner_and_revoked_consent_never_claim(monkeypatch,host):
    lane=LocalUpload(monkeypatch,native_pdf((COURSE_A[0],)),"native.pdf",PDF)
    lane.actor=str(UUID(int=991))
    assert lane.finalize().status_code==403
    assert not lane.calls
    lane.actor=ACTOR
    lane.own=False
    assert lane.finalize().status_code==403
    assert not lane.calls


def test_hash_mismatch_never_typed_or_legacy_completion(monkeypatch,host):
    lane=LocalUpload(monkeypatch,native_pdf((COURSE_A[0],)),"native.pdf",PDF)
    lane.row["expected_sha256"]="f"*64
    assert lane.finalize().status_code==200
    assert lane.failure==["upload_hash_mismatch"] and not lane.typed and not lane.legacy


def test_old_ready_replay_cannot_backfill(monkeypatch,host):
    lane=LocalUpload(monkeypatch,native_pdf((COURSE_A[0],)),"native.pdf",PDF)
    lane.row["status"]="ready"
    assert lane.finalize().json()["data"]["status"]=="ready"
    assert not lane.calls


def test_typed_denial_never_falls_back_to_legacy(monkeypatch,host):
    lane=LocalUpload(monkeypatch,native_pdf((COURSE_A[0],)),"native.pdf",PDF,typed_refused=True)
    assert lane.finalize().status_code==200
    assert len(lane.typed)==1 and not lane.legacy and not lane.activity


@pytest.mark.parametrize("drift",["env","course","lease","media","expected","access"])
def test_fresh_completion_scope_required(monkeypatch,host,drift):
    data=native_pdf((COURSE_A[0],))
    lane=LocalUpload(monkeypatch,data,"native.pdf",PDF)
    original=files.ingest_document
    def extract(*args,**kwargs):
        out=original(*args,**kwargs)
        if drift=="env": monkeypatch.setenv("VERCEL_DEPLOYMENT_ID","dpl_OtherFixture")
        elif drift=="course": lane.row["course_id"]=UUID(int=991)
        elif drift=="lease": lane.row["lease_token"]=UUID(int=992)
        elif drift=="media": lane.row["media_type"]=DOCX
        elif drift=="expected": lane.row["expected_sha256"]="f"*64
        else: lane.own=False
        return out
    monkeypatch.setattr(files,"ingest_document",extract)
    assert lane.finalize().status_code==200
    assert not lane.typed and not lane.legacy and not lane.activity


def test_nonproduction_ordinary_upload_does_not_produce_native_proof(monkeypatch,host):
    monkeypatch.setenv("VERCEL_TARGET_ENV","preview")
    lane=LocalUpload(monkeypatch,native_pdf((COURSE_A[0],)),"native.pdf",PDF)
    assert lane.finalize().status_code==200
    assert not lane.typed and len(lane.legacy)==1


@pytest.mark.parametrize("budget", ["time", "objects", "wall"])
def test_optional_proof_budget_abandons_only_metadata_and_retains_exact_units(monkeypatch,budget):
    from backend.app.services import pdf_worker
    data=native_pdf()
    count,units=pdf_worker.decode(data)
    proof_count,proof_units,modes=pdf_worker.decode(data,source_proof=True,bounded_source_proof=True)
    assert (proof_count,proof_units)==(count,units)
    assert modes==["native_text"]*count
    if budget=="time": monkeypatch.setattr(pdf_worker,"PROOF_EXTRA_SECONDS",0)
    elif budget=="objects": monkeypatch.setattr(pdf_worker,"PROOF_OBJECTS_PER_PAGE",0)
    else: monkeypatch.setattr(pdf_worker,"PROOF_ABANDON_AFTER",0)
    assert pdf_worker.decode(data,source_proof=True,bounded_source_proof=True)==(count,units,None)
    # Protected Preview's strict explicit proof request is unchanged.
    assert pdf_worker.decode(data,source_proof=True)==(count,units,["native_text"]*count)
