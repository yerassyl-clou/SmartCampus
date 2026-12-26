"""No real Groq credential, external dial, provider call or hosted DB."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from time import time
from uuid import uuid4

import pytest
from fastapi import HTTPException
from backend.app.routes.v2 import pg_chat
from backend.app.services.ordinary_groq_authority import (
    FIXED,NOTICE_SHA256,PUBLIC_HELP_SCHEMA,PUBLIC_HELP_GATE,PUBLIC_HELP_MODE,PURPOSE,canonical,verify_recipient_row,
)
from backend.app.services.assistant.release_capsule import AUDIENCES,HEADER_TYPES,PinnedPublicKey,CapsuleNotVerified
from backend.tests.test_assistant_release_capsule import Ed25519PrivateKey,jwt
from backend.tests.test_assistant_release_resolver import lab  # noqa: F401
from tools.full_syllabus.build_groq_public_help_v1 import build,MIME,NAME,QUOTE

ARTIFACT=Path(__file__).resolve().parents[2]/"frontend/public"/NAME

def test_exact_publishable_fixture_uses_only_normal_ingestion():
    from backend.app.services.document_ingestion import ingest_document
    raw=build()
    assert ARTIFACT.read_bytes()==raw==build()
    assert (len(raw),sha256(raw).hexdigest())==(1265,"d23eedc442639e07af3a7cb0c7d481cb3ed976208b5128b9de6ac624af78f8c5")
    assert ingest_document(raw,NAME,MIME).chunks==(("paragraph:1",QUOTE),)

@pytest.mark.parametrize("kind",["legacy","exact","missing","zero","synthetic","legacy_extra","signed_mismatch"])
def test_real_signature_separates_catalog_from_old_pilot(lab,monkeypatch,kind):
    sign=Ed25519PrivateKey.generate()
    now=int(time())
    keyring={PURPOSE:PinnedPublicKey(PURPOSE,sign.public_key(),now-3600,now+7200)}
    target=lab.tokens.target
    account="fixture_account"
    fingerprint="e"*64
    obj={**FIXED,"notice_sha256":NOTICE_SHA256,"proof_class":"approved_public_nonpersonal",
         "evidence_sha256":"c"*64,"account_tag":account,"key_sha256":fingerprint}
    if kind!="legacy":
        obj["schema"]=PUBLIC_HELP_SCHEMA if kind!="legacy_extra" else FIXED["schema"]
        if kind!="missing":
            obj["public_catalog_sha256"]="0"*64 if kind=="zero" else "a"*64
        if kind=="synthetic":
            obj["proof_class"]="synthetic_nonpersonal"
    manifest=canonical(obj)
    claims={**lab.tokens.claims("issue"),"purpose":PURPOSE,"aud":AUDIENCES[PURPOSE],
            "sequence":9,"attestation_sha256":sha256(manifest.encode()).hexdigest()}
    capsule=jwt.encode(claims,sign,algorithm="EdDSA",headers={"kid":PURPOSE,"typ":HEADER_TYPES[PURPOSE]})
    if kind=="signed_mismatch":
        manifest=canonical({**obj,"public_catalog_sha256":"b"*64})
    args=dict(expected=target,public_keys=keyring,writer_account=account,writer_key=fingerprint)
    row=dict(sequence=9,disabled=False,capsule=capsule,manifest=manifest)
    if kind not in ("legacy","exact"):
        with pytest.raises(CapsuleNotVerified):
            verify_recipient_row(row,**args)
        return
    g=verify_recipient_row(row,**args)
    writer=SimpleNamespace(deployment_id=target.vercel_deployment_id,tag=account,key_digest=fingerprint)
    monkeypatch.delenv(PUBLIC_HELP_GATE,raising=False)
    assert pg_chat._ordinary_recipient_matches(writer,g) is (kind=="legacy")
    monkeypatch.setenv(PUBLIC_HELP_GATE,PUBLIC_HELP_MODE)
    assert pg_chat._ordinary_recipient_matches(writer,g) is True
    assert (g.public_catalog_sha256 is not None) is (kind=="exact")

def test_disabled_install_never_queries_database_or_reads_writer(monkeypatch):
    def not_allowed(*a,**k):
        raise AssertionError("disabled install attempted privileged I/O")
    monkeypatch.delenv(PUBLIC_HELP_GATE,raising=False)
    monkeypatch.setattr(pg_chat,"transaction",not_allowed)
    monkeypatch.setattr(pg_chat,"_groq_consent_authority",not_allowed)
    request=SimpleNamespace(url=SimpleNamespace(query=""))
    body=pg_chat.PublicGroqHelpInstall(edition="smartcampus-public-groq-help-v1")
    with pytest.raises(HTTPException,match="resource_missing"):
        pg_chat.install_ordinary_groq_public_help(request,uuid4(),body,uuid4(),str(uuid4()))

@pytest.mark.parametrize("supported",[False,True])
def test_new_catalog_grant_cannot_fall_through_to_r5_manual_scope(monkeypatch,supported):
    from contextlib import nullcontext
    from backend.app.services.ordinary_groq_authority import OrdinaryGroqGrant,NOTICE
    from tools.full_syllabus.build_groq_public_help_v1 import QUESTION
    from backend.app.data.assistant_release_pg import ReleaseSequencePin
    p=pg_chat
    deadline=int(time())+60
    writer=SimpleNamespace(deployment_id="dpl_catalogonly",tag="fixture_account",key_digest="f"*64,
                           production_ref="fixtureproductionaaa",git_sha="a"*40)
    pin=ReleaseSequencePin(writer.deployment_id,5,3,deadline)
    grant=OrdinaryGroqGrant(writer.deployment_id,8,deadline,NOTICE,NOTICE_SHA256,"approved_public_nonpersonal",
                          "b"*64,"c"*64,"e"*64,writer.tag,writer.key_digest,"a"*64)
    payload=p._ordinary_payload_pin(QUESTION,"en",[{"document_id":str(uuid4()),"chunk_id":str(uuid4()),"quote":QUOTE}])
    manual=p._ordinary_payload_pin("When is my quiz?","en",[
        {"document_id":str(uuid4()),"chunk_id":str(uuid4()),"quote":"My quiz is tomorrow."}])
    calls=[]
    class Db:
        def transaction(self):return nullcontext()
        def execute(self,sql,values=()):
            calls.append(sql)
            if "to_regprocedure" in sql:
                value={"ok":supported if "ordinary_groq_public_help_grant" in sql else True}
            elif "set_config" in sql or sql.startswith(("SAVEPOINT","ROLLBACK TO","RELEASE SAVEPOINT")):
                value={}
            elif "ordinary_groq_public_help_grant" in sql:
                value={"ok":False}
            else:
                raise AssertionError(f"Old RPC/fee path should not be reached: {sql}")
            return SimpleNamespace(fetchone=lambda:value)
    db=Db()
    monkeypatch.setenv(PUBLIC_HELP_GATE,PUBLIC_HELP_MODE)
    monkeypatch.setattr(p,"_ordinary_groq_writer",lambda:writer)
    monkeypatch.setattr(p,"admit",lambda *_:pytest.fail("catalog miss admitted vendor fee"))
    assert p._find_recipient_epoch(db,writer,pin,grant,manual) is None and calls==[]
    assert p._find_recipient_epoch(db,writer,pin,grant,payload) is None
    assert p._groq_consent_available(db,(writer,pin,grant)) is False
    assert p._recipient_live(db,uuid4(),writer,pin,grant) is False
    with pytest.raises(HTTPException,match="provider_unavailable"):
        p._prepare_ordinary_mark(db,uuid4(),uuid4(),writer,pin,grant,uuid4(),payload,p.monotonic()+5)
    assert sum("ordinary_groq_public_help_grant" in c for c in calls) == (8 if supported else 4)
