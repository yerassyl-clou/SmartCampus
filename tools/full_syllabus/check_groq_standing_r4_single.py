"""Disposable native PostgreSQL 16 only. Fake signed-row labels here; real EdDSA tested separately."""
from hashlib import sha256
from pathlib import Path
from uuid import UUID
from runpy import run_path
import json
import re

Z=run_path(str(Path(__file__).with_name("check_groq_professional_help_r2_single.py")))
OPS=Z["OPS"]; parts=Z["parts"][:58]
A,B,CA,DA,XA,DP,SHA,REF,Q,H,N,E1,MARK,BAD_MARK=(Z[x] for x in
 ("A","B","CA","DA","XA","DP","SHA","REF","Q","H","N","E1","MARK","BAD_MARK"))
PRE="tuzspnktaesibhpecrzo"
check=Z["check"]; denied=Z["denied"]; grant=Z["grant"]; attach=Z["attach"]; scope=Z["scope"]; old_role=Z["role"]
digest=lambda x:sha256(x.encode()).hexdigest()
js=lambda v:"'"+json.dumps(v,separators=(",",":")).replace("'","''")+"'::jsonb"
r4=(OPS/"ordinary_groq_standing_v2_candidate.sql").read_text()
parts.extend([
 "SET smartcampus.personal_mark_lease_install_ref='xfixvobhhzdvxajjwjlj';",
 (OPS/"personal_external_mark_minimum_lease.sql").read_text(),
 "SET smartcampus.cf_fair_share_install_ref='xfixvobhhzdvxajjwjlj';",
 (OPS/"assistant_cloudflare_fair_share_v1.sql").read_text(),
 "SET smartcampus.standing_cf_v2_install_ref='xfixvobhhzdvxajjwjlj';",
 (OPS/"assistant_standing_cf_day_v2.sql").read_text(),
 (OPS/"assistant_standing_cf_runtime_v2.sql").read_text(),
 (OPS/"workspace_adult_audience_v1.sql").read_text(),
 "SET smartcampus.groq_professional_recovery_r3_install_ref='xfixvobhhzdvxajjwjlj';",
 (OPS/"ordinary_groq_professional_local_recovery_r3_candidate.sql").read_text(),
])
parts.append("DO $n$ BEGIN BEGIN EXECUTE convert_from(decode('"+Z["strip"](r4).encode().hex()+"','hex'),'UTF8'); RAISE EXCEPTION 'FAIL wrong target'; EXCEPTION WHEN insufficient_privilege THEN RAISE WARNING 'PASS standing wrong target denied'; END; END $n$;")
parts.extend(["SET smartcampus.groq_standing_install_ref='xfixvobhhzdvxajjwjlj';",r4,
 check("not exists(select from smartcampus_private.groq_consent_cursor) and not exists(select from smartcampus_private.ordinary_groq_dispatch_scope)","dormant bridge seeds no consent or dispatch"),
 check("encode(sha256(convert_to((select prosrc from pg_proc where oid='smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)'::regprocedure),'UTF8')),'hex')='ecfbb2f4af5c04952a889c768607b9492b7a30c837ae500c7ecbd4656a6cfcde'","CF generic mounted body unchanged"),
 check("not has_function_privilege('authenticated','smartcampus_private.ordinary_groq_standing_base(jsonb)','EXECUTE') and not has_function_privilege('smartcampus_workspace_api','smartcampus_private.ordinary_groq_write_consent_internal(boolean,text,text)','EXECUTE') and not has_table_privilege('smartcampus_workspace_api','smartcampus_private.groq_consent_operation','INSERT')","private direct authority and receipt writes denied")])

# Reuse only previously exact synthetic fixture seed, no V1 acceptance/charges.
seed=Z["parts"][59]
assert seed.count("interval '20 min',true,true)")==1
seed=seed.replace("interval '20 min',true,true)","interval '20 min',true,false)")
parts.extend([seed,grant(A,E1)])
# Synthetic native static proof (not actual production signature).
proof='{"schema":"ordinary-v2-standing-cf","synthetic":true}'
issue='aaa.bbbbb.cccc'; revoke='aaa.bbbbb.cccc'
reg=dict(deployment_id=DP,source_sha=SHA,prod_ref=REF,preview_ref=PRE,
        issue_sequence=1,revoke_sequence=1,account_id="b"*32,credential_fingerprint="c"*64,
        static_proof_sha256=digest(proof),issue_capsule_sha256=digest(issue),revoke_capsule_sha256=digest(revoke),
        issue_kid="fixture-issue",revoke_kid="fixture-revoke",writer_fence_id="synthetic-exclusive-groq-v2",
        free_dashboard_sha256=digest("synthetic-reviewed-free"),prior_prod_carry_floor=927,prior_preview_carry_floor=0)
base=dict(mode="groq-standing-v2",deployment=DP,sha=SHA,db=REF,issue=1,revoke=1,
          issue_capsule=digest(issue),revoke_capsule=digest(revoke), static_proof=digest(proof),
          issue_kid="fixture-issue",revoke_kid="fixture-revoke")
recipient2='aaa.groqStandingNew.signature'
parts.append(f"""
 insert into smartcampus_private.assistant_provider_policy
 (provider,model,operator,recipient_id,approved,synthetic_only,verified_free,privacy_verified,account_verified,
  valid_until,quota_scope,max_input_tokens,context_tokens,max_output_tokens,requests_minute,requests_day,input_tokens_minute,units_day)
 values('cloudflare','@cf/zai-org/glm-4.7-flash','cloudflare','cloudflare.glm47.flash.production-v1',true,false,true,true,true,
  now()+interval '30 minutes','cloudflare-free',80000,131072,2000,5,100,250000,7000);
 insert into smartcampus_private.assistant_release_evidence(deployment_id,sequence,proof) values('{DP}',1,'{proof}');
 insert into smartcampus_private.standing_cf_v2_keys values('fixture-issue','issue','active'),('fixture-revoke','revoke','active');
 select smartcampus_private.register_standing_cf_v2({js(reg)}||jsonb_build_object(
 'issue_not_before',floor(extract(epoch from now()))::bigint-10,'issue_accept_by',floor(extract(epoch from now()))::bigint+500,
 'revoke_not_before',floor(extract(epoch from now()))::bigint-15,'revoke_accept_by',floor(extract(epoch from now()))::bigint+490,
 'dashboard_checked_at',floor(extract(epoch from now()))::bigint-30,'exclusive_until',floor(extract(epoch from now()))::bigint+3600));
 update smartcampus_private.assistant_config set rollout='off';
 select smartcampus_private.bind_standing_cf_runtime_v2('{DP}',1,1);
 update smartcampus_private.assistant_config set rollout='all';
 select set_config('fixture.expiry',floor(extract(epoch from clock_timestamp()+interval '8 min'))::bigint::text,false);
 insert into smartcampus_private.ordinary_groq_recipient_approvals
 select deployment,2,false,'{recipient2}',(manifest::jsonb||jsonb_build_object('canonical_standing',{js(base)},'canonical_expires_epoch',current_setting('fixture.expiry')::bigint))::text
 from smartcampus_private.ordinary_groq_recipient_approvals where deployment='{DP}' and sequence=1;
 select set_config('fixture.manifest',(select encode(sha256(convert_to(manifest,'UTF8')),'hex') from smartcampus_private.ordinary_groq_recipient_approvals where deployment='{DP}' and sequence=2),false);
 select set_config('fixture.groq_standing_pin',jsonb_build_object('base',{js(base)},'sequence',2,'capsule','{digest(recipient2)}',
  'manifest',current_setting('fixture.manifest'),'expiry',current_setting('fixture.expiry')::bigint)::text,false);
 -- Synthetic CF day expired/absent; Groq independent current proof remains.
 update smartcampus_personal.activation set valid_until=clock_timestamp()-interval '20 seconds' where singleton;
 """)
pin="current_setting('fixture.groq_standing_pin')::jsonb"
def role(actor=A,*,override=None):
    v=old_role(actor)
    v=re.sub(r"floor\(extract\(epoch from clock_timestamp\(\)\+interval '(?:25|10) min'\)\)::text", "current_setting('fixture.expiry')",v)
    v=v.replace("set_config('smartcampus.groq_recipient_seq','1',true)","set_config('smartcampus.groq_recipient_seq','2',true)")
    v=v.replace("'aaa.groqA.signature'",f"'{recipient2}'")
    return v+f"SELECT set_config('smartcampus.groq_standing_pin',({override or pin})::text,true);"

parts.extend([role()+check(f"not smartcampus_private.ordinary_groq_standing_base({pin})","whole adult gate dormant denies"),
 f"""update smartcampus_private.workspace_adult_audience set enabled=true,cohort_sha=repeat('d',64),authority_sha=repeat('e',64),
   cohort_count=2,owner_attested_cutoff=clock_timestamp(),activated_at=clock_timestamp() where singleton;
   insert into smartcampus_private.workspace_adult_attestation(actor,notice_version,basis,affirmed_at)
   values('{A}','workspace-adult-v1','owner_verified_existing',clock_timestamp()),('{B}','workspace-adult-v1','owner_verified_existing',clock_timestamp());""",
 role()+check(f"smartcampus_private.ordinary_groq_standing_base({pin})","static exact Groq current without CF day or lease"),
 role()+check(f"not smartcampus_private.ordinary_groq_standing_base({pin}||jsonb_build_object('sequence',1)) and not smartcampus_private.ordinary_groq_standing_base({pin}||jsonb_build_object('expiry',1)) and not smartcampus_private.ordinary_groq_standing_base({pin}||jsonb_build_object('base',({pin}->'base')||jsonb_build_object('sha',repeat('0',40))))","wrong head, expiry, source static denied"),
 role()+check(f"not smartcampus_private.ordinary_groq_standing_base({pin}||jsonb_build_object('base',({pin}->'base')||jsonb_build_object('generation',1)))","injected CF generation denied"),
 role(B)+check(attach(CA)+"='unavailable'","other actor absent professional entitlement"),
 role(override="jsonb_build_object('base',null)")+check(attach(CA)+"='unavailable'","wrong pin cannot use legacy path"),
 role()+check(attach(CA)+"='linked'","exact reviewed owner public help links on static scope"),
 role()+check("smartcampus_private.ordinary_groq_consent_available() and "+scope+" is null","link not consent"),
])
rev="smartcampus_private.ordinary_groq_consent_revision()"
K1="a1111111-1111-4111-8111-111111111111";K2="b1111111-1111-4111-8111-111111111111";K3="c1111111-1111-4111-8111-111111111111";K4="d1111111-1111-4111-8111-111111111111";K5="e1111111-1111-4111-8111-111111111111";K6="f1111111-1111-4111-8111-111111111111"
def consent(key,expected,accepted=True):
    return f"smartcampus_private.ordinary_groq_write_consent_revision({str(accepted).lower()},"+("'ordinary-groq-professional-public-help-v2','"+N+"'" if accepted else "null,null")+f",{expected},'{key}')"
parts.extend([
 role()+check("smartcampus_private.ordinary_groq_write_consent(true,'ordinary-groq-professional-public-help-v2','"+N+"')='unavailable'","old direct positive disabled"),
 role()+check(consent(K1,0)+"='accepted'","first ordered acceptance")+check(rev+"=1","first durable cursor"),
 role()+check(consent(K2,1,False)+"='revoked'","ordered withdrawal")+check(rev+"=2","withdrawal durable cursor"),
 role()+check(consent(K1,0)+"='replayed'","same old accept receipt replay")+check(scope+" is null","replay does not restore"),
 role()+check(consent(K3,0)+"='operation_conflict'","unseen delayed positive denied")+check(scope+" is null","delayed positive leaves no consent"),
 role()+check(consent(K1,0,False)+"='operation_conflict'","same operation conflicting acceptance denied"),
 role()+check(consent(K4,2)+"='accepted'","fresh explicit accept with current revision")+check(scope+" is not null","fresh epoch can claim"),
 # A second exact eligible actor already used all 15 personal requests on other
 # lanes. No Groq/CF budget refund or day-wide reset from this denial.
 f"""update public.documents set source_sha256='{Z["ORIG"]}' where id='{Z["DBB"]}';""",
 grant(B,Z["E2"]),
 role(B)+check(attach(Z["CB"])+"='linked'","second eligible own source links"),
 role(B)+check(consent(K6,0)+"='accepted'","second eligible actor consents"),
 f"""insert into smartcampus_personal.actor_lock(actor) values('{B}') on conflict do nothing;
 insert into smartcampus_personal.operation(actor,origin,operation_id,marked_at,fallback_permitted)
 select '{B}','assistant',gen_random_uuid(),date_trunc('day',clock_timestamp(),'Asia/Almaty'),false from generate_series(1,15);
 insert into smartcampus_personal.attempt(actor,origin,operation_id,ordinal,receipt,provider,model,marked_at,state)
 select actor,origin,operation_id,1,gen_random_uuid(),'cloudflare','@cf/zai-org/glm-4.7-flash',marked_at,'terminal'
 from smartcampus_personal.operation where actor='{B}';""",
 role(B)+f"""DO $n$ DECLARE resolution text; BEGIN BEGIN
 PERFORM smartcampus_private.reserve_ai('{BAD_MARK}','registered','{B}',1500);
 SELECT result into resolution from smartcampus_private.ordinary_begin_with_personal('{BAD_MARK}');
 IF resolution is distinct from 'assistant_daily_limit' THEN RAISE EXCEPTION 'unexpected shared cap'; END IF;
 RAISE EXCEPTION USING ERRCODE='PZ005',MESSAGE='fixture_rollback';
 EXCEPTION WHEN SQLSTATE 'PZ005' THEN RAISE WARNING 'PASS existing 15 cross-provider units deny Groq'; END; END $n$;""",
 check(f"not exists(select from public.ai_usage_ledger where operation_id='{BAD_MARK}') and (select count(*) from smartcampus_personal.operation where actor='{B}')=15","cap rejection preserves exactly 15 existing units and no vendor charge"),
 role()+denied(f"PERFORM smartcampus_private.reserve_ai('{BAD_MARK}','registered','{A}',1500); PERFORM smartcampus_private.ordinary_begin_with_personal('{BAD_MARK}'); SET CONSTRAINTS ALL IMMEDIATE;","insufficient_privilege","unbound standing marker rolls back"),
 check(f"not exists(select from public.ai_usage_ledger where operation_id='{BAD_MARK}') and not exists(select from smartcampus_personal.attempt where operation_id='{BAD_MARK}')","no durable fee for unbound marker"),
 role()+check(f"(select created from smartcampus_private.reserve_ai('{MARK}','registered','{A}',1500))","gross vendor reserve")+
   check(f"(select result from smartcampus_private.ordinary_begin_with_personal('{MARK}'))='newly_marked'","native atomic shared personal mark despite CF day expiry")+
   check(f"smartcampus_private.ordinary_groq_bind_recipient('{MARK}',{scope},'{DA}','{XA}','en','{Q}','{H}')","exact consent/recipient/static snapshot bound")+
   "SET CONSTRAINTS ALL IMMEDIATE;",
 check(f"(select standing_pin from smartcampus_private.ordinary_groq_dispatch_scope where operation_id='{MARK}')={pin} and (select count(*) from smartcampus_personal.attempt where operation_id='{MARK}')=1","single canonical mark and retained static snapshot"),
 role()+check(f"smartcampus_private.ordinary_groq_recipient_live('{MARK}')","native receipt live under independent grant"),
 "update smartcampus_personal.lane_control set paused=true where provider='groq';",
 role()+check(f"not smartcampus_private.ordinary_groq_standing_base({pin}) and not smartcampus_private.ordinary_groq_recipient_live('{MARK}')","independent Groq pause denies prewire and publication"),
 role()+check("smartcampus_private.ordinary_groq_write_consent(false,null,null)='revoked'","own revocation with provider OFF"),
 role()+check(f"smartcampus_private.ordinary_groq_settle_owned('{MARK}',null,'provider_error')='settled'","unknown settlement retained without live proof"),
 check(f"(select state='uncertain' and charged_tokens=1500 from public.ai_usage_ledger where operation_id='{MARK}') and (select state='uncertain' from smartcampus_personal.attempt where operation_id='{MARK}')","unknown retains gross and one canonical debit"),
 "update smartcampus_personal.lane_control set paused=false where provider='groq';",
 role()+check(f"smartcampus_private.ordinary_groq_standing_base({pin}) and {scope} is null","unpause never restores old consent or unknown operation"),
 role()+check(consent(K5,4)+"='accepted'","fresh opt-in after unknown")+check(scope+" is null","fresh opt-in cannot retry unknown"),
 role()+check(attach(Z["CA2"])+"='linked'","second exact copy links without spend"),
 role()+check(f"smartcampus_private.ordinary_groq_find_consent('{Z['DA2']}','{Z['XA2']}','en','{Q}','{H}') is null","unknown retained across exact duplicate owned source"),
 f"INSERT INTO smartcampus_private.ordinary_groq_recipient_approvals VALUES('{DP}',3,true,null,null);",
 role()+check(f"not smartcampus_private.ordinary_groq_standing_base({pin}) and not smartcampus_private.ordinary_groq_recipient_live('{MARK}')","rotated disabled recipient head denies prior grant and history AI publication"),

 check("not exists(select from smartcampus_private.standing_cf_v2_days) and encode(sha256(convert_to((select prosrc from pg_proc where oid='smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)'::regprocedure),'UTF8')),'hex')='ecfbb2f4af5c04952a889c768607b9492b7a30c837ae500c7ecbd4656a6cfcde'","CF day ledger untouched and generic CF predicate exact"),
])
if __name__=="__main__":
    Z["run"](parts,prefix="sc-groq-standing-r4.",minimum=22,label="Groq standing exact native synthetic assertions:")
