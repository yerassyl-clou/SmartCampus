"""Local public excerpt never becomes a vendor result; exact invalid may save separately."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from types import SimpleNamespace
from uuid import UUID
import asyncio
import pytest

from backend.app.services.assistant import axforge_public_bootstrap as b
from backend.app.services.assistant import axforge_public_delivery as d
from backend.app.services.assistant.axforge_public_local_excerpt import (
    KNOWN_CANCELLED, KNOWN_INVALID, LocalPublicExcerpt, select_public_local_excerpt,
)
from backend.app.services.assistant.context import assemble_context
from backend.tests.test_axforge_public_bootstrap import make_bound
from backend.tests.test_axforge_public_delivery import QUOTE, case


def run(value):
    return asyncio.run(value)


def fixture(*,texts=(QUOTE,), coverage=True):
    env,source,grant=case()
    rows=[dict(chunk_id=UUID(int=100+i),chunk_index=i,locator=f"page:{i+1}",excerpt=text)
          for i,text in enumerate(texts)]
    digest=sha256("\n".join(texts).encode()).hexdigest()
    live=assemble_context(source.document,rows,source_sha256="9"*64,
                         expected_chunk_count=len(rows) if coverage else None,
                         expected_text_sha256=digest if coverage else None)
    source=replace(source,source_fingerprint=live.fingerprint)
    x=make_bound(source,grant,env)
    x.row.update(manifest="canonical-reviewed-fixture",issue_capsule="exact issue fixture",
                 revoke_capsule="exact revoke fixture",ax_issue=1,ax_revoke=2)
    return env,source,grant,live,x


def test_literal_exact_current_quote_only_and_source_or_digest_drift_denied():
    env,source,grant,live,x=fixture()
    out=select_public_local_excerpt(source,grant,live,"assessment",KNOWN_INVALID)
    assert type(out) is LocalPublicExcerpt and out.reason==KNOWN_INVALID
    assert out.citations[0].quote==QUOTE and out.citations[0].document_id==source.document
    assert out.citations[0].page_or_section=="page:1" and out.citations[0].chunk_id==UUID(int=100)
    assert select_public_local_excerpt(source,grant,live,"objective",KNOWN_INVALID) is None
    assert select_public_local_excerpt(source,grant,live,"assessment","uncertain") is None
    assert select_public_local_excerpt(replace(source,source_fingerprint="b"*64),grant,live,"assessment",KNOWN_INVALID) is None
    assert select_public_local_excerpt(source,replace(grant,edition_sha="c"*64),live,"assessment",KNOWN_INVALID) is None
    assert select_public_local_excerpt(source,grant,replace(live,document_id=UUID(int=999)),"assessment",KNOWN_INVALID) is None
    assert select_public_local_excerpt(source,grant,replace(live,coverage="legacy_contiguous_only"),"assessment",KNOWN_INVALID) is None
    _,dup,dupgrant,duplive,_=fixture(texts=(QUOTE,QUOTE))
    assert select_public_local_excerpt(dup,dupgrant,duplive,"assessment",KNOWN_INVALID) is None


def writer_fixture(monkeypatch,*,drift=None,terminal=KNOWN_INVALID):
    env,source,grant,live,x=fixture()
    seen=[]
    supplied=x.row.copy()
    if drift=="notice": supplied["consent_epoch"]+=1
    if drift=="document": supplied["document_id"]=UUID(int=999)
    if drift=="capsule": supplied["issue_capsule"]="changed"
    if drift=="section": supplied["canonical_sections"]="changed"
    if drift=="revoked": supplied=None
    if drift=="missing_signed_row":
        x.row.pop("manifest"); supplied.pop("manifest")
    class DB:
        def execute(self,sql,args=()):
            seen.append(sql)
            if "set_config" in sql or "pg_advisory_xact_lock(11706031" in sql:
                return SimpleNamespace(fetchone=lambda:None)
            if "pg_try_advisory_xact_lock" in sql:
                return SimpleNamespace(fetchone=lambda:{"ok":drift!="busy"})
            if "assistant_lock_release_approvals" in sql:
                second=sum("assistant_lock_release_approvals" in item for item in seen)>1
                return SimpleNamespace(fetchone=lambda:{"ok":drift!="base_revoked" and
                                                        not (second and drift=="late_base_expiry")})
            if "read_axforge_public_scope" in sql:
                second=sum("read_axforge_public_scope" in item for item in seen)>1
                current=None if second and drift=="late_edition_expiry" else supplied
                return SimpleNamespace(fetchone=lambda:current)
            pytest.fail("unexpected write or data read "+sql)
    @contextmanager
    def tx(actor,consent=True):
        assert actor==str(source.actor) and consent is True
        yield DB()
    monkeypatch.setattr(b,"public_policy_ready",lambda *_a,**_kw:drift!="expired")
    monkeypatch.setattr(b,"_fresh_source",lambda *_:replace(live,fingerprint="b"*64) if drift=="source" else live)
    svc=b.ProductionPublicService(env,{},tx=tx,platform=lambda _:drift!="platform")
    wire=d.compile_public_wire(grant,source,intent="assessment",language="en")
    writer=b.PGPublicWriter(svc,str(source.actor),UUID(int=707),source,x,wire,"assessment","en",svc.mono()+24)
    writer.local_terminal=terminal
    return svc,writer,seen


def test_current_source_recheck_and_local_lane_only(monkeypatch):
    svc,writer,seen=writer_fixture(monkeypatch,terminal=KNOWN_CANCELLED)
    out=svc._temporary_local_excerpt(writer)
    assert type(out) is LocalPublicExcerpt and out.citations[0].quote==QUOTE
    assert len(seen)==8 and all("SELECT" in sql and "UPDATE" not in sql and "INSERT" not in sql for sql in seen)


@pytest.mark.parametrize("drift",["notice","document","capsule","section","revoked","missing_signed_row","busy",
                                 "base_revoked","expired","source","platform","late_edition_expiry","late_base_expiry"])
def test_local_excerpts_fail_closed_on_scope_or_source_change(monkeypatch,drift):
    svc,writer,_=writer_fixture(monkeypatch,drift=drift)
    assert svc._temporary_local_excerpt(writer) is None


def test_native_unknown_and_untrusted_label_cannot_mint_local_receipt(monkeypatch):
    svc,writer,seen=writer_fixture(monkeypatch,terminal=None)
    assert svc._temporary_local_excerpt(writer) is None and not seen
    m=d.Marked(writer.source.operation,UUID(int=55),writer.source.source_fingerprint,writer.source.accept_epoch,
               writer.wire.digest,writer.x.grant.approval_sha,datetime.now(timezone.utc)+timedelta(seconds=2))
    monkeypatch.setattr(svc,"one",lambda *_a,**_kw:{"state":"uncertain"})
    assert writer._account(writer.source,m,"uncertain",None,None,1).result=="uncertain"
    assert writer.local_terminal is None
    def lost(*_a,**_kw): raise OSError("commit acknowledgement lost")
    monkeypatch.setattr(svc,"one",lost)
    with pytest.raises(OSError): writer._account(writer.source,m,"invalid",140,41,1)
    assert writer.local_terminal is None
    monkeypatch.setattr(svc,"one",lambda *_a,**_kw:{"state":"invalid"})
    assert writer._account(writer.source,m,"invalid",140,41,1).result=="invalid"
    assert writer.local_terminal==KNOWN_INVALID
    svc,writer,_=writer_fixture(monkeypatch,terminal=None)
    async def cancel(*_): return "cancelled"
    monkeypatch.setattr(svc,"cancel_before_mark",cancel)
    assert run(writer.cancel_before_mark(writer.source))=="cancelled" and writer.local_terminal==KNOWN_CANCELLED


def test_http_like_invalid_label_without_exact_writer_ack_never_fallback(monkeypatch):
    env,source,grant,_,x=fixture()
    svc=b.ProductionPublicService(env,{},platform=lambda _:True)
    monkeypatch.setattr(svc,"current",lambda *_:x)
    monkeypatch.setattr(svc,"one",lambda *_a,**_kw:x.row|{"result":"newly_claimed","operation_id":source.operation})
    async def invalid(*_a,**_kw): return d.PublicOutcome("invalid")
    monkeypatch.setattr(b,"deliver_public",invalid)
    monkeypatch.setattr(svc,"_temporary_local_excerpt",lambda *_:pytest.fail("no trusted native settlement ACK"))
    assert run(svc.public_message(str(source.actor),source.thread,UUID(int=707),"assessment","en",source.document)).result=="invalid"
