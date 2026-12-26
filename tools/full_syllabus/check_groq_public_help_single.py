"""Socketless disposable PG16: positive link, negative proof, zero marks."""
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
DB=ROOT/"database/supabase"
OPS=DB/"operations"
PG=Path(sys.argv[1]).resolve(strict=True)
DATA=Path(sys.argv[2]).resolve(strict=True)
assert DATA.is_relative_to(Path("/tmp").resolve()) and DATA.name=="data"
assert (DATA/"PG_VERSION").read_text().strip()=="16" and not (DATA/"postmaster.pid").exists()
origin="20261222111002_full_syllabus_assistant.sql"
moves=sorted((DB/"migrations").glob("*.sql"))
parts=[p.read_text() for p in (ROOT/"tools/closed_stage/bootstrap.sql",*[p for p in moves if p.name<origin],
    ROOT/"tools/closed_stage/release.sql",OPS/"preview_api.sql",OPS/"profile_api.sql",
    *[p for p in moves if p.name>=origin],ROOT/"tools/closed_stage/accounts.sql",
    OPS/"personal_external_meter_candidate.sql",OPS/"ordinary_groq_public_eligibility.sql",
    OPS/"ordinary_groq_recipient_scope.sql")]
overlay=(OPS/"ordinary_groq_public_help_candidate.sql").read_text()
overlay_statement=re.sub(r"(?im)^\s*(?:begin|commit);\s*$","",overlay).encode().hex()
def reject_install(todo,err,label):
    return f"""DO $negative$ BEGIN
      BEGIN {todo}
        EXECUTE convert_from(decode('{overlay_statement}','hex'),'UTF8');
        RAISE EXCEPTION 'overlay unexpectedly applied';
      EXCEPTION WHEN insufficient_privilege THEN
        IF SQLERRM<>'{err}' THEN RAISE; END IF;
        RAISE WARNING 'PASS {label}';
      END;
    END $negative$;"""
parts.append(reject_install("","groq_catalog_exact_install_target_required","owner cannot install without explicit target"))
parts.append("SET smartcampus.groq_public_help_install_target='dedicated-socketless-pg16';")
parts.append(reject_install("""GRANT EXECUTE ON FUNCTION
    smartcampus_private.ordinary_groq_consent_available() TO authenticated;""",
    "groq_catalog_native_preimage_mismatch","drifted ACL stops prior to table creation"))
parts.append(reject_install("""CREATE OR REPLACE FUNCTION smartcampus_private.ordinary_groq_consent_available()
   RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=''
   AS $drift$ BEGIN RETURN false; END $drift$;""",
   "groq_catalog_native_preimage_mismatch","drifted native source stops before replacement"))
parts.append(overlay)

A="22222222-2222-4222-8222-222222222222"
B="44444444-4444-4444-8444-444444444444"
CA="11111111-cccc-4aaa-8aaa-111111111111"
CA2="12111111-cccc-4aaa-8aaa-111111111111"
CB="22222222-cccc-4bbb-8bbb-222222222222"
DA="11111111-dddd-4aaa-8aaa-111111111111"
DA2="12111111-dddd-4aaa-8aaa-111111111111"
WRONG_D="01111111-dddd-4aaa-8aaa-111111111111"
WRONG_X="01111111-aaaa-4aaa-8aaa-111111111111"
DBB="22222222-dddd-4bbb-8bbb-222222222222"
XA="11111111-aaaa-4aaa-8aaa-111111111111"
XA2="12111111-aaaa-4aaa-8aaa-111111111111"
XB="22222222-aaaa-4bbb-8bbb-222222222222"
DP="dpl_GroqPublicHelpLocal"
REF="catalogfixtureonlyaa"
SHA="996c8ee336175b01ac515737b71cfc4f1f4dfa1f"
ORIG="d23eedc442639e07af3a7cb0c7d481cb3ed976208b5128b9de6ac624af78f8c5"
QUOTE="To withdraw Groq consent, open Groq privacy in ordinary course chat and choose Withdraw Groq consent."
Q="908a5a83ac714001212f96151d2691f147f50f18b1f3de313001e49d401e7d69"
H="f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248"
N="6809cb70a3e6988b9dd470e9a4f93c4ec0da2176ee9da3a5fc9970db27ab8006"
assert len(REF)==20
def check(expr,label):
    return f"DO $verify$ BEGIN IF ({expr}) IS NOT TRUE THEN RAISE EXCEPTION 'FAILED {label}'; END IF; RAISE WARNING 'PASS {label}'; END $verify$;"

parts.append(check("not exists(select from smartcampus_private.ordinary_groq_public_help_catalog)","empty dormant catalog"))
parts.append(f"""
UPDATE public.auth_profiles SET account_class='registered',account_status='active',verified_consent=true,
 consent_version=(SELECT current_version FROM public.consent_policy WHERE policy_key=1),consent_accepted_at=clock_timestamp()
 WHERE owner_key IN ('{A}','{B}');
INSERT INTO auth.sessions(id,user_id) VALUES ('aaaaaaaa-1111-4111-8111-111111111111','{A}'),
 ('bbbbbbbb-2222-4222-8222-222222222222','{B}');
INSERT INTO public.courses(id,owner_key,title) VALUES ('{CA}','{A}','A help'),('{CA2}','{A}','A second course'),('{CB}','{B}','B help');
INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,source_sha256,source_format,source_bytes)
 VALUES ('{DA}','{A}','{CA}','Public help','ready',false,'{ORIG}','docx',1265),
 ('{DA2}','{A}','{CA2}','Public help','ready',false,'{ORIG}','docx',1265),
 ('{DBB}','{B}','{CB}','Public help lookalike','ready',false,repeat('1',64),'docx',1265),
 ('{WRONG_D}','{A}','{CA}','Same exact file marked syllabus','ready',true,'{ORIG}','docx',1265);
INSERT INTO public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
 VALUES ('{XA}','{A}','{DA}',0,'paragraph:1','{QUOTE}'),('{XA2}','{A}','{DA2}',0,'paragraph:1','{QUOTE}'),('{XB}','{B}','{DBB}',0,'paragraph:1','{QUOTE}'),
 ('{WRONG_X}','{A}','{WRONG_D}',0,'paragraph:1','{QUOTE}');
INSERT INTO smartcampus_private.document_text_manifests(owner_key,document_id,chunk_count,text_sha256)
 VALUES ('{A}','{DA}',1,'{H}'),('{A}','{DA2}',1,'{H}'),('{B}','{DBB}',1,'{H}'),('{A}','{WRONG_D}',1,'{H}');

UPDATE smartcampus_private.assistant_config SET rollout='all';
INSERT INTO smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,disabled,capsule)
 VALUES ('{DP}','issue',1,false,'aaa.bbbbb.cccc'),('{DP}','revoke',1,false,'aaa.bbbbb.cccc');
SELECT smartcampus_personal.activate_first('{DP}','{SHA}','{REF}',1,1,
 clock_timestamp()+interval '20 min',true,true);
UPDATE smartcampus_private.ordinary_groq_policy SET enforced=true,free_no_paid_verified=true,ordinary_privacy_verified=true,
 account_tag='fixture_account',production_deployment_id='{DP}',production_git_sha='{SHA}',production_ref='{REF}',
 production_key_sha256=repeat('c',64),evidence_sha256=repeat('e',64),verified_at=now()-interval '10 s',
 valid_until=now()+interval '10 min',verified_rpd=90,verified_rpm=4,verified_tpd=165000,verified_tpm=6000,
 external_rpd_bound=1,external_rpm_bound=1,external_tpd_bound=1500,external_tpm_bound=1500;
WITH ts AS (SELECT date_trunc('second',clock_timestamp()) r), manifest AS (
 SELECT r,r+interval '1 day' e,jsonb_build_object(
  'schema','smartcampus-groq-public-help-edition-v1','edition','smartcampus-public-groq-help-v1',
  'original_sha256','{ORIG}','extracted_sha256','{H}','quote_sha256','{H}','question_sha256','{Q}',
  'original_bytes',1265,'chunk_count',1,'locator','paragraph:1','locale','en','public_and_nonpersonal',true,
  'public_processing_right',true,'rights_evidence_sha256',repeat('f',64),
  'reviewed_at',extract(epoch from r)::bigint,'expires_at',extract(epoch from r+interval '1 day')::bigint)::text raw FROM ts)
INSERT INTO smartcampus_private.ordinary_groq_public_help_catalog(manifest_sha256,manifest,reviewed_at,expires_at)
 SELECT encode(sha256(convert_to(raw,'UTF8')),'hex'),raw,r,e FROM manifest;
WITH cat AS (SELECT manifest_sha256 FROM smartcampus_private.ordinary_groq_public_help_catalog)
INSERT INTO smartcampus_private.ordinary_groq_recipient_approvals
 SELECT '{DP}',1,false,'aaa.groqA.signature',
 jsonb_build_object('schema','groq-ordinary-short-public-help-v1','proof_class','approved_public_nonpersonal',
 'public_catalog_sha256',manifest_sha256)::text FROM cat;
SELECT set_config('fixture.catalog',(SELECT manifest_sha256 FROM smartcampus_private.ordinary_groq_public_help_catalog),false),
 set_config('fixture.manifest',(SELECT encode(sha256(convert_to(manifest,'UTF8')),'hex')
 FROM smartcampus_private.ordinary_groq_recipient_approvals),false);
""")
def role(actor=A,catalog="current_setting('fixture.catalog')"):
    sid="aaaaaaaa-1111-4111-8111-111111111111" if actor==A else "bbbbbbbb-2222-4222-8222-222222222222"
    return f"""SET LOCAL ROLE smartcampus_workspace_api;
    SELECT set_config('request.jwt.claim.sub','{actor}',true),set_config('request.jwt.claims',jsonb_build_object(
    'sub','{actor}','session_id','{sid}','role','authenticated','aud','authenticated',
    'iss','https://staging.supabase.co/auth/v1','iat',floor(extract(epoch from clock_timestamp())),
    'exp',floor(extract(epoch from clock_timestamp()))+600,'is_anonymous',false,
    'amr',jsonb_build_array(jsonb_build_object('method','oauth','timestamp',floor(extract(epoch from clock_timestamp())))))::text,true),
    set_config('smartcampus.groq_deployment_id','{DP}',true),set_config('smartcampus.groq_git_sha','{SHA}',true),
    set_config('smartcampus.groq_production_ref','{REF}',true),set_config('smartcampus.groq_account_tag','fixture_account',true),
    set_config('smartcampus.groq_key_sha256',repeat('c',64),true),set_config('smartcampus.groq_evidence_sha256',repeat('e',64),true),
    set_config('smartcampus.personal_issue_seq','1',true),set_config('smartcampus.personal_revoke_seq','1',true),
    set_config('smartcampus.personal_expires_epoch',floor(extract(epoch from clock_timestamp()+interval '25 min'))::text,true),
    set_config('smartcampus.groq_recipient_expires',floor(extract(epoch from clock_timestamp()+interval '10 min'))::text,true),
    set_config('smartcampus.groq_recipient_seq','1',true),
    set_config('smartcampus.groq_capsule_sha256',encode(sha256(convert_to('aaa.groqA.signature','UTF8')),'hex'),true),
    set_config('smartcampus.groq_manifest_sha256',current_setting('fixture.manifest'),true),
    set_config('smartcampus.groq_notice_version','ordinary-groq-nonpersonal-v1',true),
    set_config('smartcampus.groq_notice_sha256','{N}',true),
    set_config('smartcampus.groq_proof_class','approved_public_nonpersonal',true),
    set_config('smartcampus.groq_public_catalog_sha256',{catalog},true);"""
attach=lambda course: f"smartcampus_private.ordinary_groq_attach_public_help('{course}')"
eligible=lambda d,x,q=Q: f"smartcampus_private.ordinary_groq_payload_eligible('{d}','{x}','en','{q}','{H}')"
scope=f"smartcampus_private.ordinary_groq_find_consent('{DA}','{XA}','en','{Q}','{H}')"
parts+=[
 role(catalog="''")+check(attach(CA)+"='unavailable'","no catalog grant"),
 role(B)+check(attach(CA)+"='unavailable'","not another owner course"),
 role(B)+check(attach(CB)+"='unavailable'","same quote alone not published file"),
 role()+check(attach(CA)+"='linked'","valid copy found despite earlier exact-byte syllabus lookalike"),
 role()+check("NOT "+eligible(WRONG_D,WRONG_X),"same-byte syllabus does not inherit public permit"),
 role()+check(attach(CA)+"='already_linked'","one durable idempotent permit"),
 role()+check("smartcampus_private.ordinary_groq_consent_available() AND "+scope+" IS NULL","offer does not grant consent"),
 role()+check("smartcampus_private.ordinary_groq_write_consent(true,'ordinary-groq-nonpersonal-v1','"+N+"')='accepted'","explicit separate Groq consent"),
 role()+check(scope+" IS NOT NULL AND NOT "+eligible(DA,XA,'0'*64),"exact question only"),
 role(catalog="''")+check("NOT "+eligible(DA,XA),"legacy capsule cannot use catalog permit"),
 role()+check(attach(CA2)+"='linked'","explicit second owned course attachment"),
 f"UPDATE public.document_chunks SET excerpt=excerpt||' Changed.' WHERE id='{XA}';",
 role()+check(scope+" IS NULL","same original and quote substring with changed chunk denied"),
 role()+check("smartcampus_private.ordinary_groq_consent_available()","valid scope still offers with stale copy"),
 f"UPDATE public.document_chunks SET excerpt='{QUOTE}' WHERE id='{XA}';",
 role()+check("smartcampus_private.ordinary_groq_write_consent(false,null,null)='revoked'","withdraw remains reachable"),
 role()+check(scope+" IS NULL","withdraw blocks link at dispatch"),
 f"UPDATE public.documents SET source_sha256='{ORIG}' WHERE id='{DBB}';",
 role(B)+check(attach(CB)+"='linked'","second exact owned copy independently derives"),
 "UPDATE smartcampus_private.ordinary_groq_public_help_catalog SET revoked_at=clock_timestamp();",
 role()+check("NOT "+eligible(DA,XA)+" AND "+attach(CA)+"='unavailable'","one catalog revocation closes A"),
 role(B)+check("NOT "+eligible(DBB,XB)+" AND "+attach(CB)+"='unavailable'","one catalog revocation closes B"),
 check("(SELECT count(*) FROM smartcampus_private.ordinary_groq_payload_permits)=3 AND "
       "NOT EXISTS(SELECT FROM public.ai_usage_ledger) AND NOT EXISTS(SELECT FROM smartcampus_personal.attempt)",
       "three derived records but no physical or personal marks or fee"),
]
chunks=[]
for part in parts:
    sql=re.sub(r"(?im)^\s*(?:begin|commit);\s*$","",part)
    chunks.append("DO $run$ BEGIN EXECUTE convert_from(decode('"+sql.encode().hex()+"','hex'),'UTF8'); END $run$;")
result=subprocess.run([PG,"--single","-j","-c","listen_addresses=","-D",DATA,"postgres"],input="\n\n".join(chunks)+"\n\n",
                      text=True,capture_output=True,check=True,timeout=55,env={"PATH":"/usr/bin:/bin","TZ":"UTC"})
log=result.stdout+result.stderr
bad=[line for line in log.splitlines() if any(k in line for k in ("ERROR:","FATAL:","PANIC:"))]
if bad:
    raise RuntimeError("\n".join(bad[:18]))
passed=[line.split("PASS ",1)[1] for line in log.splitlines() if "WARNING:  PASS " in line]
assert len(passed)==23,passed
print("Native PG16 public help checks:",len(passed),", ".join(passed))
