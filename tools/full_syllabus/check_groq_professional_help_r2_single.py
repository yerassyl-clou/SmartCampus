"""Socketless disposable PG16 R2 actual native-route fixture.
Fixture owner rows and fake native approval byte labels are synthetic; actual
Ed25519 signatures are exercised independently in backend unit tests.
Never run against a remote or existing database. Use an empty initialized
PG16 cluster under /tmp/sc-groq-professional-r2.<nonce>/data.
"""
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
DB=ROOT/"database/supabase"
OPS=DB/"operations"
S=ROOT/"tools/closed_stage"
origin="20261222111002_full_syllabus_assistant.sql"
moves=sorted((DB/"migrations").glob("*.sql"))
parts=[p.read_text() for p in (S/"bootstrap.sql",*[p for p in moves if p.name<origin],
    OPS/"preview_api.sql",OPS/"profile_api.sql",*[p for p in moves if p.name>=origin])]
parts.extend(["SET smartcampus.production_issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1'; "
              "SET smartcampus.preview_issuer='https://tuzspnktaesibhpecrzo.supabase.co/auth/v1';",
    (OPS/"production_admission.sql").read_text(),(S/"release.sql").read_text(),
    (S/"accounts.sql").read_text().replace("INSERT INTO smartcampus_private.launch_settings(text_only) VALUES (true);",""),
    *[(OPS/name).read_text() for name in ("personal_external_meter_candidate.sql","ordinary_groq_public_eligibility.sql",
                                         "ordinary_groq_recipient_scope.sql")],
    "SET smartcampus.groq_public_help_install_target='xfixvobhhzdvxajjwjlj';",
    (OPS/"ordinary_groq_public_help_candidate.sql").read_text(),
    "SET smartcampus.groq_professional_install_ref='xfixvobhhzdvxajjwjlj';",
    (OPS/"ordinary_groq_professional_scope_candidate.sql").read_text()])
overlay=(OPS/"ordinary_groq_professional_help_r2_candidate.sql").read_text()
def strip(sql):
    return re.sub(r"(?im)^[ \t]*(?:begin|commit);[ \t]*$","",sql)
hex_overlay=strip(overlay).encode().hex()
def reject_install(label,setup=""):
    return f"""DO $negative$ BEGIN BEGIN {setup}
      EXECUTE convert_from(decode('{hex_overlay}','hex'),'UTF8');
      RAISE EXCEPTION 'FAIL {label}';
    EXCEPTION WHEN insufficient_privilege THEN
      RAISE WARNING 'PASS {label}';
    END; END $negative$;"""
parts.extend([reject_install("wrong target denied"),
    "SET smartcampus.groq_professional_r2_install_ref='xfixvobhhzdvxajjwjlj';",
    reject_install("native function privilege drift denied",
                   "GRANT EXECUTE ON FUNCTION smartcampus_private.ordinary_groq_public_help_grant(text) TO authenticated;"),
    overlay])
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
REF="xfixvobhhzdvxajjwjlj"
SHA="996c8ee336175b01ac515737b71cfc4f1f4dfa1f"
ORIG="d23eedc442639e07af3a7cb0c7d481cb3ed976208b5128b9de6ac624af78f8c5"
QUOTE="To withdraw Groq consent, open Groq privacy in ordinary course chat and choose Withdraw Groq consent."
Q="908a5a83ac714001212f96151d2691f147f50f18b1f3de313001e49d401e7d69"
H="f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248"
N="3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301"
E1="88888888-8888-4888-8888-888888888881"
E2="88888888-8888-4888-8888-888888888882"
E3="88888888-8888-4888-8888-888888888883"
MARK="99998888-9999-4999-8999-999999999991"
BAD_MARK="99998888-9999-4999-8999-999999999992"
assert len(REF)==20
def check(expr,label):
    return f"DO $verify$ BEGIN IF ({expr}) IS NOT TRUE THEN RAISE EXCEPTION 'FAILED {label}'; END IF; RAISE WARNING 'PASS {label}'; END $verify$;"

parts.append(check("not exists(select from smartcampus_private.ordinary_groq_public_help_catalog)","empty dormant catalog"))
parts.append(f"""
UPDATE smartcampus_private.production_admission SET mode='open' WHERE singleton;
UPDATE smartcampus_private.launch_participants SET issuer='https://{REF}.supabase.co/auth/v1';
UPDATE smartcampus_private.ordinary_groq_notice SET version='ordinary-groq-professional-public-help-v2',notice_sha256='{N}' WHERE singleton;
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
 jsonb_build_object('schema','groq-ordinary-professional-public-help-v2','proof_class','approved_public_nonpersonal',
 'operator','Groq LLC','recipient','groq-professional-inference-public-help-v2','agreement_version','2026-06-22',
 'provider','groq','model','openai/gpt-oss-20b','url','https://api.groq.com/openai/v1/chat/completions',
 'service_tier','on_demand','free_no_paid',true,'inference_zdr',true,'prefix_cache','volatile_2h_idle_automatic',
 'source_limit_bytes',600,'max_input_tokens',1200,'max_output_tokens',300,
 'account_tag','fixture_account','key_sha256',repeat('c',64),'evidence_sha256',repeat('e',64),
 'adult_and_nonconsumer_required',true,'eligibility_policy','reviewed-adult-nonconsumer-epoch-v1',
 'professional_use_class','institutional_education','agreement_evidence_sha256',repeat('a',64),
 'notice','ordinary-groq-professional-public-help-v2','notice_sha256','{N}',
 'public_catalog_sha256',manifest_sha256)::text FROM cat;
SELECT set_config('fixture.catalog',(SELECT manifest_sha256 FROM smartcampus_private.ordinary_groq_public_help_catalog),false),
 set_config('fixture.manifest',(SELECT encode(sha256(convert_to(manifest,'UTF8')),'hex')
 FROM smartcampus_private.ordinary_groq_recipient_approvals),false);
""")
def role(actor=A,catalog="current_setting('fixture.catalog')",purpose='institutional_education',agreement='a'*64):
    sid="aaaaaaaa-1111-4111-8111-111111111111" if actor==A else "bbbbbbbb-2222-4222-8222-222222222222"
    return f"""SET LOCAL ROLE smartcampus_workspace_api;
    SELECT set_config('request.jwt.claim.sub','{actor}',true),set_config('request.jwt.claims',jsonb_build_object(
    'sub','{actor}','session_id','{sid}','role','authenticated','aud','authenticated',
    'iss','https://{REF}.supabase.co/auth/v1','iat',floor(extract(epoch from clock_timestamp())),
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
    set_config('smartcampus.groq_notice_version','ordinary-groq-professional-public-help-v2',true),
    set_config('smartcampus.groq_professional_use_class','{purpose}',true),
    set_config('smartcampus.groq_agreement_evidence_sha256','{agreement}',true),
    set_config('smartcampus.groq_notice_sha256','{N}',true),
    set_config('smartcampus.groq_proof_class','approved_public_nonpersonal',true),
    set_config('smartcampus.groq_public_catalog_sha256',{catalog},true);"""
attach=lambda course: f"smartcampus_private.ordinary_groq_attach_public_help('{course}')"
eligible=lambda d,x,q=Q: f"smartcampus_private.ordinary_groq_payload_eligible('{d}','{x}','en','{q}','{H}')"
scope=f"smartcampus_private.ordinary_groq_find_consent('{DA}','{XA}','en','{Q}','{H}')"


TAB="smartcampus_private.groq_professional_adult_entitlement"
def grant(actor,epoch,purpose="institutional_education",source="verified_institution_adult",adult="true",nonconsumer="true"):
    return f"""INSERT INTO {TAB}(actor,epoch,verification_source,use_class,adult_verified,nonconsumer_relationship_verified,
       evidence_sha,reviewed_at,expires_at)
    VALUES('{actor}','{epoch}','{source}','{purpose}',{adult},{nonconsumer},repeat('f',64),
           clock_timestamp(),clock_timestamp()+interval '1 hour');"""
def denied(body,condition,label):
    return f"""DO $negative$ BEGIN BEGIN {body} RAISE EXCEPTION 'FAIL {label}';
       EXCEPTION WHEN {condition} THEN RAISE WARNING 'PASS {label}'; END; END $negative$;"""
consent=lambda: "smartcampus_private.ordinary_groq_write_consent(true,'ordinary-groq-professional-public-help-v2','"+N+"')"
fn=f"smartcampus_private.ordinary_groq_recipient_live('{MARK}')"
parts += [
 check(f"NOT EXISTS(SELECT FROM {TAB}) AND NOT EXISTS(SELECT FROM smartcampus_private.ordinary_groq_consent)",
       "installer populated neither actors nor consent"),
 role()+check(attach(CA)+"='unavailable' AND NOT smartcampus_private.ordinary_groq_consent_available()",
              "even exact approval and file do not replace reviewed entitlement"),
 role()+denied(grant(A,E1),"insufficient_privilege","workspace user cannot grant adult relationship"),
 denied(grant(A,E1,adult="false"),"check_violation","unverified age rejected"),
 denied(grant(A,E1,nonconsumer="false"),"check_violation","consumer relationship rejected"),
 grant(A,E1),
 role(purpose="professional_qa")+check(attach(CA)+"='unavailable'","different signed cohort purpose denied"),
 role(agreement="b"*64)+check(attach(CA)+"='unavailable'","wrong legal evidence digest denied"),
 role(B)+check(attach(CA)+"='unavailable'","actor B cannot borrow A entitlement or source"),
 f"UPDATE public.documents SET source_sha256='{ORIG}' WHERE id='{DBB}';",
 role(B)+check(attach(CB)+"='unavailable'","exact public copy still insufficient without cohort"),
 role()+check(attach(CA)+"='linked'","authorized actor exact help link"),
 role()+check(attach(CA)+"='already_linked'","link idempotency"),
 role()+check("NOT "+eligible(WRONG_D,WRONG_X)+" AND NOT "+eligible(DA,XA,'0'*64),"wrong source and question denied"),
 role()+check("smartcampus_private.ordinary_groq_consent_available() AND "+scope+" IS NULL","grant/link not actual Groq consent"),
 role()+check(consent()+"='accepted'","exact professional notice accepted"),
 role()+check(scope+" IS NOT NULL","current eligible actor consent can claim"),
 role(catalog="''")+check(scope+" IS NULL","legacy/manual permit cannot authorize"),
 # Native canonical and vendor mark with no bound professional recipient
 # must fail at the deferred boundary, leaving no charge. No wire.
 role()+denied(f"""PERFORM smartcampus_private.reserve_ai('{BAD_MARK}','registered','{A}',1500);
       PERFORM smartcampus_private.ordinary_begin_with_personal('{BAD_MARK}');
       SET CONSTRAINTS ALL IMMEDIATE;""","insufficient_privilege","unbound mark rejected and rolled back"),
 check(f"NOT EXISTS(SELECT FROM public.ai_usage_ledger WHERE operation_id='{BAD_MARK}') "
       f"AND NOT EXISTS(SELECT FROM smartcampus_personal.attempt WHERE operation_id='{BAD_MARK}')","unbound attempt no durable fee"),
 role()+check(f"(SELECT created FROM smartcampus_private.reserve_ai('{MARK}','registered','{A}',1500))",
              "explicit bounded vendor reservation")+
       check(f"(SELECT result FROM smartcampus_private.ordinary_begin_with_personal('{MARK}'))='newly_marked'",
             "canonical mark")+check(f"smartcampus_private.ordinary_groq_bind_recipient('{MARK}',{scope},'{DA}','{XA}','en','{Q}','{H}')",
             "same exact consent and entitlement epoch bound to mark")+"SET CONSTRAINTS ALL IMMEDIATE;",
 check(f"EXISTS(SELECT FROM smartcampus_private.ordinary_groq_dispatch_scope WHERE operation_id='{MARK}' "
       f"AND professional_epoch='{E1}' AND professional_use_class='institutional_education')","native receipt contains pinned entitlement"),
 role()+check(fn,"before TLS and publication guard live"),
 f"UPDATE {TAB} SET revoked_at=clock_timestamp() WHERE actor='{A}' AND epoch='{E1}';",
 role()+check("NOT "+fn+" AND "+scope+" IS NULL AND NOT smartcampus_private.ordinary_groq_consent_available()",
              "withdrawn entitlement denies live marked receipt"),
 # Preserve accounting even if revoked during upstream delivery; usage is synthetic.
 role()+check(f"smartcampus_private.ordinary_groq_settle_owned('{MARK}',91,'groq')='settled'",
              "revocation does not erase existing usage"),
 grant(A,E2),
 role()+check("NOT "+eligible(DA,XA)+" AND "+scope+" IS NULL AND NOT "+fn,
              "new institutional entitlement does not revive old permit/consent/receipt"),
 role()+check(attach(CA)+"='linked'","explicit relink under distinct trusted epoch"),
 role()+check(scope+" IS NULL AND NOT "+fn,"new permit still needs new separate consent"),
 role()+check(consent()+"='accepted'","new explicit consent binds new epoch"),
 role()+check(scope+" IS NOT NULL","new consent allows new claim"),
 role()+check("NOT "+fn,"new consent and permit cannot revive old marked receipt"),
 check(f"EXISTS(SELECT FROM smartcampus_private.ordinary_groq_dispatch_scope WHERE operation_id='{MARK}' AND professional_epoch='{E1}')",
         "old evidence preserved after relink"),
 role()+check("smartcampus_private.ordinary_groq_write_consent(false,null,null)='revoked'","negative withdrawal always independent"),
 role()+check(scope+" IS NULL","withdrawn consent blocks new claim"),
 check("NOT EXISTS(SELECT FROM smartcampus_private.ordinary_groq_consent) AND "
       f"(SELECT count(*) FROM smartcampus_personal.attempt WHERE operation_id='{MARK}' AND state='terminal')=1 "
       f"AND (SELECT charged_tokens FROM public.ai_usage_ledger WHERE operation_id='{MARK}')=91",
       "only one fixture mark settled once and no consent remaining"),
]

def run(parts=parts, *, prefix="sc-groq-professional-r2.", minimum=29, label="Native R2 PG16 synthetic checks:"):
    chunks=["DO $run$ BEGIN EXECUTE convert_from(decode('"+strip(part).encode().hex()+"','hex'),'UTF8'); END $run$;" for part in parts]
    sql="\n\n".join(chunks)+"\n\n"
    if sys.argv[1:]==["--emit"]:
        print(sql,end="")
        raise SystemExit(0)
    PG,DATA=(Path(arg).resolve(strict=True) for arg in sys.argv[1:])
    assert DATA.is_relative_to(Path("/tmp").resolve()) and DATA.name=="data" and DATA.parent.name.startswith(prefix)
    assert DATA.joinpath("PG_VERSION").read_text().strip()=="16" and not DATA.joinpath("postmaster.pid").exists()
    assert not DATA.joinpath("postmaster.opts").exists()
    result=subprocess.run([str(PG),"--single","-j","-c","listen_addresses=","-D",str(DATA),"postgres"],
        input=sql,text=True,capture_output=True,check=True,timeout=90,env={"PATH":"/usr/bin:/bin","TZ":"UTC"})
    log=result.stdout+result.stderr
    bad=[line for line in log.splitlines() if any(k in line for k in ("ERROR:","FATAL:","PANIC:"))]
    if bad:
        raise RuntimeError("\n".join(bad[:20]))
    passed=[line.split("PASS ",1)[1] for line in log.splitlines() if "WARNING:  PASS " in line]
    assert len(passed)>=minimum,passed
    print(label,len(passed),", ".join(passed))

if __name__=="__main__":
    run()
