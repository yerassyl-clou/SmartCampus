"""Offline native PG single-user rehearsal, never a hosted target or inference."""
from pathlib import Path
import json,re,subprocess,sys
ROOT=Path(__file__).resolve().parents[2]
DB=ROOT/"database/supabase"
SQL=ROOT/"tools/full_syllabus"
PG=Path(sys.argv[1]).resolve(); DATA=Path(sys.argv[2]).resolve()
assert DATA.is_relative_to(Path("/tmp").resolve()) and DATA.name=="data"
assert not (DATA/"postmaster.pid").exists()
assert DATA.joinpath("PG_VERSION").read_text().strip()=="16"
orig="20261222111002_full_syllabus_assistant.sql"
moves=sorted((DB/"migrations").glob("*.sql"))
artifacts=(ROOT/"tools/closed_stage/bootstrap.sql",*[p for p in moves if p.name<orig],
           ROOT/"tools/closed_stage/release.sql",DB/"operations/preview_api.sql",
           DB/"operations/profile_api.sql",*[p for p in moves if p.name>=orig],
           ROOT/"tools/closed_stage/accounts.sql",DB/"operations/personal_external_meter_candidate.sql")
parts=[a.read_text() for a in artifacts]
A="b4f00ec9-00c7-46e2-9101-e07bf540851d"; T="1242d338-b9d1-446b-aafb-fe295729cc71"
D="c3bf9790-8619-41f6-a02a-7dae38effec3"; E="41261b7b-c27f-46ec-81aa-7c429d7c8093"
DP="dpl_SyntheticAxPublic53426"; SHA="4b764501d18c7bb7c50924f252d8d6cca7941f1b"
REF="xfixvobhhzdvxajjwjlj"; NOTICE="1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94"
OP_KEY="3537c6e5-0b97-4834-98d6-3464a10260cf"
def assert_sql(expr,label):
    return f"""do $check$ begin if ({expr}) is not true then raise exception 'FAILED {label}'; end if;
      raise warning 'PASS {label}'; end $check$;"""
parts.append(f"""set smartcampus.axforge_public_install_ref='{REF}';
 create table smartcampus_private.production_admission(singleton boolean primary key,issuer text,mode text);
 insert into smartcampus_private.production_admission values(true,'https://{REF}.supabase.co/auth/v1','open');
""")
parts.append((DB/"operations/axforge_public_native_candidate.sql").read_text())
parts.append((DB/"operations/axforge_public_witnessed_publication_candidate.sql").read_text())
parts.append((DB/"operations/axforge_public_housekeeping_candidate.sql").read_text())
parts.append(assert_sql("""not exists(select from smartcampus_private.axp_account)
 and not exists(select from smartcampus_private.axp_edition)
 and not exists(select from smartcampus_private.axp_authorization)
 and (select paused from smartcampus_personal.lane_control where provider='axforge')""","owner DDL dormant"))
seed=(SQL/"groq_protected_preview_fixture.sql").read_text().split("with fixture as (")[0]
seed=seed.replace("tuzspnktaesibhpecrzo",REF).replace("'ready',false","'ready',true").replace("'docx'","'pdf'")
parts.append(seed)
parts.append(f"""insert into public.threads(id,owner_key,course_id,title)
 values('{T}','{A}','69377b6d-eb5d-4e2d-807d-b57439bf15df','Synthetic public material');
 update public.documents set page_count=1 where id='{D}';
 insert into smartcampus_private.document_text_manifests(owner_key,document_id,chunk_count,text_sha256,source_proof)
 select owner_key,id,1,repeat('a',64),jsonb_build_object('source_sha256',source_sha256,'version',1,'format','pdf','pages',jsonb_build_array('native_text'))
  from public.documents where id='{D}';
 insert into smartcampus_private.axp_account values(true,repeat('e',64),repeat('d',64),
 date_trunc('second',clock_timestamp())+interval '1 hour',0,0,false);
 with edition(raw) as(values('{{"assessment":"The exam is forty percent.","deliverable":"Present a short term report.","objective":"Understand academic design.","submission":"Submit Friday at nine."}}'))
 , binds as (
  select d.source_sha256 orig,raw,encode(sha256(convert_to(raw,'UTF8')),'hex') ed
    from edition cross join public.documents d where id='{D}'
 ), proof as (
  select *,jsonb_build_object('schema','axforge-public-edition-authority-v1','edition_id','{E}',
      'original_sha256',orig,'extracted_sha256',repeat('a',64),'source_fingerprint',repeat('f',64),
      'curated_sha256',ed,'rights_evidence_sha256',repeat('b',64),'public_and_nonpersonal',true,
      'public_processing_right',true)::text authority from binds
 )
 insert into smartcampus_private.axp_edition
 select '{E}'::uuid,'{A}'::uuid,'{T}'::uuid,'{D}'::uuid,orig,repeat('a',64),repeat('f',64),repeat('b',64),
   encode(sha256(convert_to(authority,'UTF8')),'hex'),ed,authority,raw,clock_timestamp()+interval '45 minutes'
 from proof;
 update smartcampus_private.assistant_config set rollout='all' where config_key=1;
 insert into smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence,disabled,capsule)
 values('{DP}','issue',1,false,'aaa.bbbbb.cccc'),('{DP}','revoke',1,false,'aaa.bbbbb.cccc');
 select smartcampus_personal.activate_first('{DP}','{SHA}','{REF}',1,1,clock_timestamp()+interval '40 minutes',true,false);
 update smartcampus_personal.lane_control set paused=false where provider='axforge';
 with manifest as (
  select jsonb_build_object('schema','signed-public-edition-v1','model','qwen3.8-27b-nvfp4','wire_model','qwen3.8-27b',
   'operator','AxForge','region','eu-se-1+eu-es-1','terms_profile','axforge-terms-2026-12-21-privacy-2026-12-22-dpa-regions-2026-12-18',
   'region_evidence_sha',repeat('7',64),'vendor_terms_snapshot_sha',repeat('3',64),
   'region_reviewed_at',floor(extract(epoch from statement_timestamp()))::bigint,
   'terms_reviewed_at',floor(extract(epoch from statement_timestamp()))::bigint,
   'region_binding_sha',encode(sha256(convert_to(concat_ws('|','axforge-public-region-pair-v2',
     a.account_tag,a.key_sha,'qwen3.8-27b-nvfp4','qwen3.8-27b','eu-se-1+eu-es-1','axforge-terms-2026-12-21-privacy-2026-12-22-dpa-regions-2026-12-18',
     repeat('7',64),repeat('3',64),floor(extract(epoch from statement_timestamp()))::bigint,
     floor(extract(epoch from statement_timestamp()))::bigint),'UTF8')),'hex'),
   'recipient','axforge.qwen38.public-course.v1','notice','axforge-public-eea-pair-overnight-ram-v2',
   'funding_mode','single_use_no_rollover','no_rollover',true,'long_budget',false,'grant_tokens',3000000,'safe_cap',2700000,
   'public_and_nonpersonal',true,'public_processing_right',true,'controller_reviewed',true,'overnight_account_ram_accepted',true,
   'no_training_or_disk',true,'no_paid_or_bonus_balance',true,'no_auto_topup_or_paid_plan',true,'exclusive_or_fenced_account',true,
   'canonical_model_region_confirmed',true,'same_account_catalog_and_billing',true,'exclusive_current_writer',true,
   'no_outstanding_unknown_meter',true,'account_tag',a.account_tag,'key_sha256',a.key_sha,'edition',e.edition_id,
   'edition_sha',e.edition_sha,'edition_authority_sha',e.authority_sha,'notice_sha','{NOTICE}','max_input',7012,
   'reviewed_at',floor(extract(epoch from clock_timestamp()))::bigint,
   'expires_at',floor(extract(epoch from clock_timestamp()+interval '8 minutes'))::bigint,
   'outside_used_upper',0,'outside_holds_upper',0,'nonrenewing_cutoff',extract(epoch from a.cutoff)::bigint,
   'period_start',null,'period_end',null,'cycle_reset_date_only',(current_date+3)::text)::text raw
  from smartcampus_private.axp_account a cross join smartcampus_private.axp_edition e)
 insert into smartcampus_private.axp_authorization values('{DP}','revoke',1,false,'longfakepayload.longsig.fixture',null),
 ('{DP}','issue',1,false,'longfakepayload.longsig.fixture',(select raw from manifest));
 select set_config('fixture.guard',(select jsonb_build_object('dpl','{DP}','sha','{SHA}','ref','{REF}',
   'base_issue',1,'base_revoke',1,'base_expires',floor(extract(epoch from clock_timestamp()+interval '20 minutes'))::bigint,
   'ax_issue',1,'ax_revoke',1,'ax_expires',floor(extract(epoch from clock_timestamp()+interval '10 minutes'))::bigint,
   'approval_sha',encode(sha256(convert_to(q.manifest,'UTF8')),'hex'),'notice_sha','{NOTICE}')::text
  from smartcampus_private.axp_authorization q where purpose='issue'),false);
""")
G="current_setting('fixture.guard')::jsonb"
RG=f"""jsonb_build_object('dpl','{DP}','sha','{SHA}','ref','{REF}','base_revoke',1)"""
set_role=f"""set local role smartcampus_workspace_api;
 select set_config('request.jwt.claim.sub','{A}',true),
 set_config('request.jwt.claims',jsonb_build_object('sub','{A}',
 'session_id','99999999-9999-4999-8999-999999999999','role','authenticated','aud','authenticated',
 'iss','https://{REF}.supabase.co/auth/v1','iat',floor(extract(epoch from clock_timestamp())),
 'exp',floor(extract(epoch from clock_timestamp()))+120,'is_anonymous',false,
 'amr',jsonb_build_array(jsonb_build_object('method','oauth','timestamp',floor(extract(epoch from clock_timestamp())))))::text,true);"""
parts.append(set_role+assert_sql(f"""smartcampus_private.write_axforge_public_consent('{T}',
 '09819623-8e9e-4ed9-9f54-a389716d1ab0',true,{G})='route_unverified'""","missing explicit signed direct mode denies egress"))
parts.append(f"""insert into smartcampus_private.axp_authorization
  select dpl,purpose,2,false,capsule,(manifest::jsonb||'{{"delivery_mode":"explicit_public_direct_v1"}}'::jsonb)::text
  from smartcampus_private.axp_authorization where (dpl,purpose,sequence)=('{DP}','issue',1);
  select set_config('fixture.guard',(current_setting('fixture.guard')::jsonb||
     (select jsonb_build_object('ax_issue',2,'approval_sha',encode(sha256(convert_to(manifest,'UTF8')),'hex'))
      from smartcampus_private.axp_authorization where (dpl,purpose,sequence)=('{DP}','issue',2)))::text,false);
 """)
parts.append(assert_sql("""exists(select from smartcampus_personal.activation where singleton and allow_cloudflare and phase='active')
 and not (select paused from smartcampus_personal.lane_control where provider='cloudflare')""",
 "Production Cloudflare stays active and unpaused"))
parts.append(set_role+assert_sql(f"""(select result from smartcampus_private.claim_axforge_public_operation('{T}','{OP_KEY}',
 'objective','en',{G}))='route_unverified'""","no recipient opt-in no claim"))
parts.append(set_role+assert_sql(f"""smartcampus_private.write_axforge_public_consent('{T}',
 '09819623-8e9e-4ed9-9f54-a389716d1ab0',true,{G})='accepted'""","separate consent and exact V2 notice"))
PRE="423700ac-ca85-46d1-af6d-5519cac3f342"
parts.append(set_role+f"""do $premark$ declare o record; begin
 select * into o from smartcampus_private.claim_axforge_public_operation('{T}','{PRE}','objective','en',{G});
 if o.result<>'newly_claimed' then raise exception 'premark initial claim %',o.result; end if;
 if smartcampus_private.cancel_axforge_public_unmarked(o.operation_id,({G}||jsonb_build_object('approval_sha',repeat('f',64))))
       is distinct from 'route_unverified' then raise exception 'wrong original digest accepted'; end if;
 if smartcampus_private.cancel_axforge_public_unmarked(o.operation_id,{G}) is distinct from 'cancelled'
     or smartcampus_private.cancel_axforge_public_unmarked(o.operation_id,{G}) is distinct from 'cancelled'
     then raise exception 'owned premark cancellation/replay failed'; end if;
 if (select result from smartcampus_private.claim_axforge_public_operation('{T}','{PRE}','objective','en',{G}))<>'cancelled'
     then raise exception 'cancelled nonce can repeat'; end if;
 perform set_config('fixture.cancelled_op',o.operation_id::text,false);
 end $premark$;""")
parts.append(assert_sql("""exists(select from smartcampus_private.assistant_operations where
 id=current_setting('fixture.cancelled_op')::uuid and state='cancelled' and error_class='axforge_public_pre_mark_cancelled')
 and not exists(select from smartcampus_private.axp_charge)
 and not exists(select from smartcampus_personal.operation)""","owned deterministic premark closes slot and creates zero spend"))
parts.append(set_role+f"""do $claim$ declare r record; begin
 select * into r from smartcampus_private.claim_axforge_public_operation('{T}','{OP_KEY}','objective','en',{G});
 if r.result<>'newly_claimed' or r.operation_id is null then raise exception 'claim %',r.result; end if;
 perform set_config('fixture.op',r.operation_id::text,false); end $claim$;""")
OP="current_setting('fixture.op')::uuid"
parts.append(set_role+assert_sql(f"""smartcampus_private.prior_axforge_public_admission({OP},{G})=
 'explicit_public_route_before_any_mark'""","authoritative exact explicit direct route before any mark"))
parts.append(f"""do $mismatch$ begin
 begin
  insert into smartcampus_private.assistant_attempts(operation_id,attempt_no,provider,model,quota_scope,status,
    reserved_units,estimated_input_tokens,max_output_tokens) values({OP},1,'cloudflare',
    '@cf/zai-org/glm-4.7-flash','cloudflare-ordinary','sending',100,80,20);
  set constraints all immediate;
  raise exception 'generic attachment unexpectedly accepted';
 exception when insufficient_privilege then
  if sqlerrm<>'axforge_public_mixed_attempt_forbidden' then raise; end if;
 end; end $mismatch$;""")
parts.append(set_role+f"""do $mark$ declare r record; begin
 select * into r from smartcampus_private.mark_axforge_public({OP},{G},repeat('c',64),1012,384);
 if r.result<>'newly_marked' or r.receipt is null then raise exception 'mark %',r.result; end if;
 perform set_config('fixture.receipt',r.receipt::text,false);
 if not smartcampus_private.live_axforge_public({OP},r.receipt,{G},repeat('c',64)) then raise exception 'wire grant absent'; end if;
 end $mark$;""")
REC="current_setting('fixture.receipt')::uuid"
parts.append(assert_sql(f"""exists(select from smartcampus_private.axp_charge q
 join smartcampus_personal.attempt a on q.operation_id=a.operation_id and q.receipt=a.receipt
 where q.state='marked' and q.input_hold+q.output_hold=1396 and a.provider='axforge' and a.origin='assistant')
 and (select daily_used from smartcampus_personal.status('{A}'))=1""","vendor gross and shared actor unit commit together"))
parts.append(set_role+assert_sql(f"""(select result from smartcampus_private.mark_axforge_public({OP},{G},repeat('c',64),1012,384))=
 'already_marked'""","same operation cannot re-mark"))
parts.append(set_role+assert_sql(f"""smartcampus_private.cancel_axforge_public_unmarked({OP},{G})='send_pending'""",
 "marked operation cannot be cancelled"))
parts.append(f"""update smartcampus_private.assistant_operations set lease_until=clock_timestamp()-interval '1 second' where id={OP};
 insert into smartcampus_private.workspace_requests values('{A}','414c3aa8-1ca5-45e9-8811-db27ee17f702',repeat('b',64),
  '{{"assistant":true,"pending":true}}'::jsonb);
 insert into smartcampus_private.assistant_operations(id,owner_key,operation_key,thread_id,document_id,request_fingerprint,
  source_fingerprint,notice_version,consent_epoch,lease_until)
 select 'a5bbd88e-c45e-4a5f-99e2-e755caedd085','{A}','414c3aa8-1ca5-45e9-8811-db27ee17f702','{T}','{D}',
    repeat('b',64),repeat('f',64),'ordinary-v1',p.consent_accepted_at,clock_timestamp()-interval '1 second'
 from public.auth_profiles p where p.owner_key='{A}';""")
parts.append(set_role+assert_sql("""smartcampus_private.assistant_sweep()=2""","exact mixed sweep accounts generic and dedicated"))
parts.append(assert_sql(f"""exists(select from smartcampus_private.assistant_operations where id={OP}
 and state='uncertain' and error_class='axforge_public_expired_uncertain')
 and exists(select from smartcampus_private.assistant_operations where id='a5bbd88e-c45e-4a5f-99e2-e755caedd085'
           and state='cancelled' and error_class='lease_expired')
 and exists(select from smartcampus_private.axp_charge q join smartcampus_personal.attempt a
         on q.operation_id=a.operation_id and q.receipt=a.receipt where q.state='uncertain' and a.state='uncertain'
           and q.input_hold+q.output_hold=1396)
 and exists(select from smartcampus_private.workspace_requests where operation_id='{OP_KEY}'
           and result @> '{{"assistant":true,"public_axforge":true,"state":"uncertain"}}'::jsonb)
 and not exists(select from public.messages)""","expired marked Ax uncertain in both ledgers preserving gross; legacy CF kept old cancellation"))
parts.append(set_role+assert_sql("smartcampus_private.assistant_sweep()=0","second sweep does not refund or reclassify Ax"))
parts.append("select 'AX_PUBLIC_NATIVE_TEST_COMPLETE';")
def stage(s):
    if s.startswith("select 'AX_PUBLIC_NATIVE_TEST_COMPLETE'"):return s
    s = re.sub(r"^[ \t]*(?:begin|commit)[ \t]*;[ \t]*$","",s,flags=re.MULTILINE|re.IGNORECASE)
    return "DO $exact_batch$ BEGIN EXECUTE convert_from(decode('"+s.encode().hex()+"','hex'),'UTF8'); END $exact_batch$;"
input_blob="\n\n".join(stage(p) for p in parts)+"\n\n"
r=subprocess.run([str(PG),"--single","-j","-D",str(DATA),"postgres"],text=True,input=input_blob,
                 capture_output=True,check=False,timeout=90,env={"PATH":"/usr/bin:/bin"})
logs=r.stdout+"\n"+r.stderr
for line in logs.splitlines():
    if any(z in line for z in ("ERROR:","FATAL:","PANIC:","WARNING:  PASS","AX_PUBLIC_NATIVE_TEST_COMPLETE")):
        print(line)
if r.returncode or any(z in logs for z in ("ERROR:  ","FATAL:  ","PANIC:  ")) or "AX_PUBLIC_NATIVE_TEST_COMPLETE" not in logs:
    for line in r.stderr.splitlines():
        if "CONTEXT:" in line or "DETAIL:" in line: print(line[:2000])
    raise SystemExit(1)
