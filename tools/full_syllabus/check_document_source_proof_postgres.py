"""Opt-in, socket-free PostgreSQL check for the private ingestion proof writer."""
import json
import os
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "database/supabase"
MIGRATIONS = DB / "migrations"
BIN = Path(os.environ["SMARTCAMPUS_LOCAL_POSTGRES_BIN"]).resolve(strict=True)
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
ASSISTANT_START = "20261222111002_full_syllabus_assistant.sql"
PROOF = "20261222151000_assistant_document_source_proof.sql"
LOCKED = "20261222152000_assistant_locked_source_proof.sql"
FIRST, SECOND = Path(__file__).with_name("document_source_proof_fixture.sql").read_text().split(
    "-- SOURCE_PROOF_MIGRATION_BOUNDARY", 1,
)


def exact_parser_native_fixture():
    """Real original bytes -> same isolated parser -> real owned PG writer."""
    sys.path.insert(0,str(ROOT))
    from backend.app.services.document_ingestion import ingest_document
    payload=(ROOT/"backend/tests/fixtures/phase2-native-river-qa.pdf").read_bytes()
    result=ingest_document(payload,"native-proof.pdf","application/pdf",include_source_proof=True,bounded_source_proof=True)
    original=sha256(payload).hexdigest()
    assert original=="44ec2ec6f690d35cfbadec9f094ffaba645e8adce89db207c281ca27e36edb74"
    assert result.sha256==original and result.actual_bytes==2339 and result.page_count==1
    assert result.source_proof==dict(version=1,format="pdf",source_sha256=original,pages=["native_text"])
    assert len(result.chunks)==1 and result.chunks[0][0]=="page:1"
    text_sha=sha256(result.chunks[0][1].encode("utf8")).hexdigest()
    assert text_sha=="015bdc913fec883fc1bee94c420c2a6a3c944863a319525958f401bbe0ddb464"
    # Only disposable fixture constants and exact real synthetic parser output.
    # The normal student path has no synthetic source grant, policy or sender.
    as_json=lambda o: "convert_from(decode('"+json.dumps(o).encode().hex()+"','hex'),'UTF8')::jsonb"
    proof=as_json(result.source_proof)
    chunks=as_json([dict(locator=l,excerpt=t) for l,t in result.chunks])
    actor="22222222-2222-4222-8222-222222222222"
    doc,upload,lease,course=(f"66666666-6666-4666-8666-6666666666{n}" for n in (15,25,35,10))
    return f"""
      insert into public.documents(id,owner_key,course_id,title,ingestion_status)
      values ('{doc}','{actor}','{course}','Ordinary native fixture','pending');
      insert into public.upload_intents(id,operation_id,owner_key,course_id,document_id,object_key,
         original_filename,media_type,reserved_bytes,status)
      values ('{upload}','{upload}','{actor}','{course}','{doc}','ordinary-native-real-parser',
         'native-proof.pdf','application/pdf',{len(payload)},'reserved');
      insert into smartcampus_private.text_uploads(intent_id,expected_sha256) values ('{upload}',null);
      select set_config('request.jwt.claim.sub','{actor}',true);
      select set_config('request.jwt.claims',jsonb_build_object('sub','{actor}',
        'session_id','66666666-6666-4666-8666-666666666601','role','authenticated','aud','authenticated',
        'iss','https://staging.supabase.co/auth/v1','is_anonymous',false,
        'exp',extract(epoch from now())::bigint+300,'amr','[{{"method":"oauth"}}]'::jsonb)::text,true);
      set local role smartcampus_workspace_api;
      insert into smartcampus_private.upload_parts(intent_id,start_byte,payload)
        values ('{upload}',0,decode('{payload.hex()}','hex'));
      select smartcampus_private.claim_document_upload('{upload}','{actor}','{lease}',120);
      do $ordinary$
      begin
        if encode(sha256(smartcampus_private.consume_upload_parts('{upload}','{lease}')),'hex')
              is distinct from '{original}' then raise exception 'real upload bytes changed';end if;
        perform smartcampus_private.settle_processing_cpu('{upload}','{lease}',50);
        if (smartcampus_private.complete_document_upload_with_source_proof('{upload}','{lease}',2339,
             '{original}','pdf',1,{chunks},{proof})).status is distinct from 'ready'
          then raise exception 'real parsed upload not Ready';end if;
        if exists(select from smartcampus_private.assistant_lock_document_source_proof('{doc}'))
          then raise exception 'local source proof implicitly became synthetic external admission';end if;
      end $ordinary$;
      reset role;
      do $ordinary$
      begin
        if not exists(select from public.documents d
          join smartcampus_private.document_text_manifests m on (m.owner_key,m.document_id)=(d.owner_key,d.id)
          where d.owner_key='{actor}' and d.id='{doc}' and d.ingestion_status='ready'
            and d.source_sha256='{original}' and d.source_bytes=2339 and d.page_count=1
            and m.chunk_count=1 and m.text_sha256='{text_sha}' and m.source_proof={proof})
        or exists(select from smartcampus_private.upload_parts where intent_id='{upload}')
        or exists(select from smartcampus_private.assistant_synthetic_documents where owner_key='{actor}' and document_id='{doc}')
        then raise exception 'native local proof or no-egress guard mismatch';end if;
      end $ordinary$;
    """


def verify(phase):
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="sc-native-proof-") as temp:
        data = Path(temp) / "data"
        subprocess.run([BIN / "initdb", "-D", data, "-U", "postgres", "-E", "UTF8",
                        "--auth-local=trust", "--auth-host=reject"], env=ENV, check=True,
                       stdout=subprocess.DEVNULL)

        def apply(sql, label):
            sql = re.sub(r"(?im)^begin;[ \t]*$", "", sql, count=1)
            sql = re.sub(r"(?im)^commit;[ \t]*\s*$", "", sql, count=1)
            block = "DO $proof$ BEGIN EXECUTE convert_from(decode('" + sql.encode().hex() + "','hex'),'UTF8'); END $proof$;\n"
            result = subprocess.run([BIN / "postgres", "--single", "-j", "-D", data, "postgres"],
                                    env=ENV, text=True, input=block, capture_output=True)
            if result.returncode or "ERROR:" in result.stderr or "FATAL:" in result.stderr:
                raise RuntimeError(f"{label}: {result.stderr[:2400]}")

        def files(paths):
            for path in paths:
                apply(path.read_text(), path.name)

        ops = [DB / "operations/preview_api.sql", DB / "operations/profile_api.sql"]
        files([ROOT / "tools/closed_stage/bootstrap.sql",
               *sorted(p for p in MIGRATIONS.glob("*.sql") if p.name < ASSISTANT_START),
               ROOT / "tools/closed_stage/release.sql"])
        if phase == "upgrade":
            files(ops)
        files(sorted(p for p in MIGRATIONS.glob("*.sql") if ASSISTANT_START <= p.name < PROOF))
        if phase == "fresh":
            files([MIGRATIONS / PROOF, MIGRATIONS / LOCKED, *ops])
            apply("""select smartcampus_private.configure_document_source_proof_grants();
                     select smartcampus_private.configure_document_text_manifest_grants();
                     select smartcampus_private.configure_assistant_synthetic_grants();
                     select smartcampus_private.configure_locked_source_proof_grants();""", "late private grants")
        # The workspace role is created after the legacy CPU migration in this
        # standalone harness. Reproduce its existing conditional deployment grant.
        apply("""grant execute on function smartcampus_private.settle_processing_cpu(uuid,uuid,integer)
                  to smartcampus_workspace_api;""", "existing CPU grant")
        files([ROOT / "tools/closed_stage/accounts.sql"])
        apply(FIRST, "old writer creates Ready without proof")
        if phase == "upgrade":
            files([MIGRATIONS / PROOF, MIGRATIONS / LOCKED])
        apply(SECOND, "native proof and locked reader/denial/replay/locator/other owner")
        apply(exact_parser_native_fixture(), "real parser staged bytes -> local native proof, no synthetic admission")


if __name__ == "__main__":
    for mode in ("fresh", "upgrade"):
        verify(mode)
        print(f"{mode}: native source proof, legacy Ready, fail-closed denials PASS", flush=True)
