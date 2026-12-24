"""Disposable PG16 exact synthetic Preview-only rehearsal lease; no provider or history marks."""
from pathlib import Path
from hashlib import sha256
from check_groq_professional_help_r2_single import run,check,denied,OPS,S,DB,origin,moves,A,B,CA,DA,XA,QUOTE,H,ORIG

REF="tuzspnktaesibhpecrzo"
THREAD="aaaaaa22-1111-4111-8111-111111111111"
DPL="dpl_FixturePreviewR3"
HOST="smartcampus-backend-abc123def-yerassyl-clous-projects.vercel.app"
K1="aaaaaaaa-aaaa-4aaa-8aaa-999999999991"
K2="aaaaaaaa-aaaa-4aaa-8aaa-999999999992"
SID_A="aaaaaaaa-1111-4111-8111-111111111111"
SID_B="bbbbbbbb-2222-4222-8222-222222222222"
NOTICE_SHA=sha256(b"Protected Preview synthetic recovery drill only. No provider is called and no vendor or production usage is recorded.").hexdigest()
TAB="smartcampus_private.groq_r3_preview_recovery_lease"
REC="smartcampus_private.groq_r3_preview_recovery_receipt"
parts=[p.read_text() for p in (S/"bootstrap.sql",*[p for p in moves if p.name<origin],
    S/"release.sql",OPS/"preview_api.sql",OPS/"profile_api.sql",*[p for p in moves if p.name>=origin],
    S/"accounts.sql",OPS/"personal_external_meter_candidate.sql",OPS/"preview_cloudflare_receipt.sql")]
overlay=(OPS/"groq_professional_recovery_preview_r3_candidate.sql").read_text()
parts += ["SET smartcampus.groq_r3_preview_install_ref='tuzspnktaesibhpecrzo';",overlay,
    check(f"NOT EXISTS(SELECT FROM {TAB}) AND NOT EXISTS(SELECT FROM {REC})","no active synthetic fixture or receipt seeded"),
    f"""UPDATE smartcampus_private.launch_participants SET issuer='https://{REF}.supabase.co/auth/v1';
     UPDATE public.auth_profiles SET account_class='registered',account_status='active',verified_consent=true,
       consent_version=(SELECT current_version FROM public.consent_policy WHERE policy_key=1),consent_accepted_at=clock_timestamp()
       WHERE owner_key IN ('{A}','{B}');
     INSERT INTO auth.sessions(id,user_id) VALUES('{SID_A}','{A}'),('{SID_B}','{B}');
     INSERT INTO smartcampus_private.assistant_allowlist VALUES('{A}',clock_timestamp()+interval '1 hour',true);
     INSERT INTO public.courses(id,owner_key,title) VALUES('{CA}','{A}','Synthetic public help');
     INSERT INTO public.threads(id,owner_key,course_id,title) VALUES('{THREAD}','{A}','{CA}','Synthetic QA thread');
     INSERT INTO public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,source_sha256,source_format,source_bytes)
       VALUES('{DA}','{A}','{CA}','Synthetic Public Help','ready',false,'{ORIG}','docx',1265);
     INSERT INTO public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
       VALUES('{XA}','{A}','{DA}',0,'paragraph:1','{QUOTE}');
     INSERT INTO smartcampus_private.document_text_manifests(owner_key,document_id,chunk_count,text_sha256) VALUES('{A}','{DA}',1,'{H}');"""]
def role(actor=A,issuer=REF):
    sid=SID_A if actor==A else SID_B
    return f"""SET LOCAL ROLE smartcampus_workspace_api;
      SELECT set_config('request.jwt.claim.sub','{actor}',true),set_config('request.jwt.claims',jsonb_build_object(
      'sub','{actor}','session_id','{sid}','role','authenticated','aud','authenticated',
      'iss','https://{issuer}.supabase.co/auth/v1','iat',floor(extract(epoch from clock_timestamp())),
      'exp',floor(extract(epoch from clock_timestamp()))+600,'is_anonymous',false,
      'amr',jsonb_build_array(jsonb_build_object('method','oauth','timestamp',floor(extract(epoch from clock_timestamp())))))::text,true);"""
def grant(key,fault):
    return f"""WITH ts AS (SELECT date_trunc('second',clock_timestamp()) r), manifest AS (
       SELECT r,r+interval '20 minutes' e,jsonb_build_object(
         'schema','groq-professional-local-recovery-preview-v1','tenant','{REF}','branch','integration/smartcampus-groq-professional-r3',
         'actor','{A}','course','{CA}','thread','{THREAD}','document','{DA}','chunk','{XA}','operation','{key}',
         'deployment','{DPL}','host','{HOST}','team','team_FixtureTeam1','project','prj_FixtureProject1','repo','12345','git_sha',repeat('a',40),
         'fault','{fault}','issued_at',extract(epoch from r)::bigint,'expires_at',extract(epoch from r+interval '20 minutes')::bigint,
         'notice_sha256','{NOTICE_SHA}','synthetic_only',true)::text raw FROM ts)
       INSERT INTO {TAB}(manifest_sha,manifest,actor,course,thread,document,chunk,operation,deployment,host,team,project,repo,git_sha,
       fault,reviewed_at,expires_at,fixture_evidence_sha,synthetic_only)
       SELECT encode(sha256(convert_to(raw,'UTF8')),'hex'),raw,'{A}','{CA}','{THREAD}','{DA}','{XA}','{key}','{DPL}','{HOST}',
       'team_FixtureTeam1','prj_FixtureProject1','12345',repeat('a',40),'{fault}',r,e,repeat('b',64),true FROM manifest;
       SELECT set_config('fixture.'||'{fault}',(SELECT manifest_sha FROM {TAB} WHERE operation='{key}'),false);"""
def scope(key=K1,fault="invalid_known",claim="false",host=HOST):
    return f"smartcampus_private.groq_r3_preview_recovery_scope(current_setting('fixture.{fault}',true),'{DPL}','{host}','{key}',{claim})"
parts += [
 role()+check(f"NOT EXISTS(SELECT FROM {scope()})","no owner-reviewed lease is closed"),
 grant(K1,"invalid_known"),grant(K2,"timeout_uncertain"),
 role()+check(f"EXISTS(SELECT FROM {scope()} WHERE delivery_state='settled' AND NOT claimed)","known Preview synthetic fault allowed within exact lease"),
 role(B)+check(f"NOT EXISTS(SELECT FROM {scope()})","other actor closed"),
 role(issuer="fictionalprodrefabcd")+check(f"NOT EXISTS(SELECT FROM {scope()})","wrong issuer closed"),
 role()+check(f"NOT EXISTS(SELECT FROM {scope(host='wrong-host.vercel.app')})","wrong host closed"),
 role()+check(f"NOT EXISTS(SELECT FROM {scope(key=K2)})","wrong operation cannot use known manifest"),
 role()+check(f"EXISTS(SELECT FROM {scope(claim='true')} WHERE claimed AND new_claim)","one immutable simulated known claim"),
 role()+check(f"EXISTS(SELECT FROM {scope(claim='true')} WHERE claimed AND NOT new_claim)","same-key replay no additional simulated claim"),
 role()+check(f"EXISTS(SELECT FROM {scope(K2,'timeout_uncertain','true')} WHERE delivery_state='uncertain' AND new_claim)","one distinct simulated uncertain claim"),
 f"UPDATE public.document_chunks SET excerpt=excerpt||' Private edit.' WHERE id='{XA}';",
 role()+check(f"NOT EXISTS(SELECT FROM {scope()})","changed fixture cannot return excerpt"),
 f"UPDATE public.document_chunks SET excerpt='{QUOTE}' WHERE id='{XA}';",
 f"UPDATE {TAB} SET revoked_at=clock_timestamp() WHERE operation='{K1}';",
 role()+check(f"NOT EXISTS(SELECT FROM {scope()})","owner lease revocation closes source and replay"),
 check(f"(SELECT count(*) FROM {REC})=2 AND NOT EXISTS(SELECT FROM smartcampus_personal.attempt) "
       "AND NOT EXISTS(SELECT FROM public.ai_usage_ledger) AND NOT EXISTS(SELECT FROM public.messages)",
       "two strictly simulated receipts, no provider/canonical/history writes in native probe"),
]
if __name__=="__main__":
    run(parts,prefix="sc-groq-professional-preview-r3.",minimum=12,label="Native R3 isolated Preview synthetic checks:")
