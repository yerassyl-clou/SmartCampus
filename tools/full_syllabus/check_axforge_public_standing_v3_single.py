"""Socketless disposable native PostgreSQL exercise; no provider or hosted access."""
from tools.full_syllabus.check_axforge_standing_v2_postgres import (
    DB, REF, fixture_parts, installation, standalone, final_parts)
import sys

INSTALL_REF="set smartcampus.axforge_standing_v3_install_ref='xfixvobhhzdvxajjwjlj';"
OVERLAY=(DB/"operations/axforge_public_standing_v3_candidate.sql").read_text()
parts,role,check,t,sg,rg,op=fixture_parts()
# Keep exact old source and mounted static pair; incumbent CF day explicitly
# invalidated in the reused fixture, no Ax hold or active operation exists.
cut=next(i for i,s in enumerate(parts) if "CF invalidated/expired independent Ax admission" in s)+1
parts=parts[:cut]+[INSTALL_REF,OVERLAY]
parts.append(check("not exists(select from smartcampus_private.axp_standing_registration_v3) and not exists(select from smartcampus_private.axp_standing_contract_v3)","dormant v3 seeds no authority or witness"))
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check("smartcampus_ax_contract_operator_v3.current_target() is null","observer has no target before distinct owner registration"))
parts.append(role+check(f"smartcampus_private.axforge_public_admission_available('{t}',{sg})","v1 grant unchanged after dormant v3 overlay"))
dp="dpl_SyntheticAxStanding42"
parts.append(f"""
 set smartcampus.axforge_bounded_adopt_ref='{REF}';
 update smartcampus_private.axp_account set paused=true;
 with args as (
 select a.*,date_trunc('second',clock_timestamp())-interval '2 seconds' reviewed from smartcampus_private.axp_account a
 ), manifest as(
 select *,jsonb_build_object('schema','axforge-public-bounded-account-v1','mode','bounded_nonrenewing',
  'account_tag',account_tag,'key_sha256',key_sha,'initial_wallet_evidence_sha',repeat('5',64),
  'recurring_authority_sha',repeat('9',64),'vendor_terms_sha',repeat('3',64),
  'reviewed_epoch',extract(epoch from reviewed)::bigint,'cutoff_epoch',extract(epoch from cutoff)::bigint,
  'carried_native_gross',0,'outside_used_floor',outside_used,'outside_holds_floor',outside_holds,
  'free_remaining_lower',20000,'max_cumulative_gross',2700000,'verified_free_wallet_only',true,
  'verified_billing_disabled',true,'recurring_authorized',true,'verified_no_auto_topup',true,
  'verified_no_paid_continuation',true,'verified_sole_writer',true,'prior_meter_reconciled',true,'no_rollover',true)::text raw
  from args)
 insert into smartcampus_private.axp_bounded_account
 select true,account_tag,key_sha,encode(sha256(convert_to(raw,'UTF8')),'hex'),raw,
        repeat('5',64),repeat('9',64),repeat('3',64),reviewed,cutoff,0,outside_used,outside_holds,20000,false from manifest;
 update smartcampus_private.axp_account set paused=false;
 insert into smartcampus_private.axp_authorization
 select '{dp}','issue',3,false,'newstaticcapsule.synthetic.issue',
  (q.manifest::jsonb||jsonb_build_object('schema','signed-public-edition-standing-v3',
    'funding_mode','bounded_nonrenewing','recurring_authorized',true,'aggregate_policy_sha',b.policy_sha,
    'account_evidence_sha',b.initial_wallet_evidence_sha,'controller_approval_ref_sha',b.recurring_authority_sha,
    'reviewed_at',floor(extract(epoch from clock_timestamp()))::bigint,
    'expires_at',floor(extract(epoch from clock_timestamp()))::bigint+1700,'actual_vendor_used',0,
    'wire_binding_sha',repeat('1',64),'catalog_sha',repeat('2',64),'token_bound_sha',repeat('6',64),
    'contract_sha',repeat('8',64),'wallet_basis','initial-free-wallet-plus-native-gross-v1'))::text
 from smartcampus_private.axp_authorization q cross join smartcampus_private.axp_bounded_account b
 where (q.dpl,q.purpose,q.sequence)=('{dp}','issue',2);
 insert into smartcampus_private.axp_authorization values('{dp}','revoke',2,false,'newstaticcapsule.synthetic.revoke',null);
 set smartcampus.axforge_standing_v3_register_ref='{REF}';
 insert into smartcampus_private.axp_standing_registration_v3
 select a.dpl,a.purpose,a.sequence,'axforge-public-v1-'||a.purpose||'-fixture',
    encode(sha256(convert_to(a.capsule,'UTF8')),'hex'),1,
    (select (manifest::jsonb->>'expires_at')::bigint from smartcampus_private.axp_authorization q
      where (q.dpl,q.purpose,q.sequence)=('{dp}','issue',3))
 from smartcampus_private.axp_authorization a where a.dpl='{dp}'
   and ((a.purpose='issue' and a.sequence=3) or (a.purpose='revoke' and a.sequence=2));
 """)
base=f"({sg}-array['base_expires','ax_issue','ax_revoke','ax_expires','approval_sha','notice_sha'])"
read=f"smartcampus_private.read_axp_public_standing_v3('{t}',{base})"
parts.append(role+check(f"{read} is null", "registered owner static pair without current contract does not admit"))
parts.append(check("not has_table_privilege('smartcampus_workspace_api','smartcampus_private.axp_standing_registration_v3','INSERT,UPDATE,DELETE') and not has_table_privilege('smartcampus_ax_contract_v3_reader','smartcampus_private.axp_account','UPDATE') and not has_table_privilege('smartcampus_ax_contract_v3_reader','smartcampus_private.axp_standing_contract_v3','INSERT,UPDATE,DELETE') and not has_function_privilege('smartcampus_workspace_api','smartcampus_private.refresh_axp_public_contract_v3(text,bigint,text)','EXECUTE') and not has_schema_privilege('smartcampus_ax_contract_v3_reader','smartcampus_private','USAGE') and not has_function_privilege('smartcampus_ax_contract_v3_reader','smartcampus_private.refresh_axp_public_contract_v3(text,bigint,text)','EXECUTE') and has_schema_privilege('smartcampus_ax_contract_v3_reader','smartcampus_ax_contract_operator_v3','USAGE') and has_function_privilege('smartcampus_ax_contract_v3_reader','smartcampus_ax_contract_operator_v3.current_target()','EXECUTE') and (select not rolcanlogin from pg_roles where rolname='sc_ax_contract_v3_reader_login')","separate machine reader no private schema, wallet, registration, table, login or workspace privilege"))
refresh=f"smartcampus_ax_contract_operator_v3.observe_contract('{dp}',3,repeat('8',64))"
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(f"smartcampus_ax_contract_operator_v3.current_target()=jsonb_build_object('dpl','{dp}','sequence',3)","observer discovers only current exact target"))
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(refresh,"machine observes exactly approved public contract"))
parts.append(role+check(f"{read}->'lease'->>'wallet_basis'='initial-free-wallet-plus-native-gross-v1' and ({read}->'lease'->>'native_gross')::bigint=0 and ({read}->'lease'->>'remaining_lower')::bigint=20000","native ledger proof is bounded by initial wallet lower bound, not 3M fresh balance"))
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(f"not smartcampus_ax_contract_operator_v3.observe_contract('{dp}',3,repeat('7',64))","changed contract sticky invalidates current witness"))
parts.append(role+check(f"{read} is null","changed contract blocks scope"))
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(f"not ({refresh})","reappearing old bytes do not clear sticky mismatch"))
parts.append(check(f"(select mismatch and not valid from smartcampus_private.axp_standing_contract_v3 where dpl='{dp}' and sequence=3)","sticky mismatch preserved"))
parts.append(f"""insert into smartcampus_private.axp_authorization
 select dpl,purpose,4,false,'newreviewedstaticcapsule.synthetic.issue',manifest from smartcampus_private.axp_authorization
 where (dpl,purpose,sequence)=('{dp}','issue',3);
 set smartcampus.axforge_standing_v3_register_ref='{REF}';
 insert into smartcampus_private.axp_standing_registration_v3
 select dpl,purpose,sequence,'axforge-public-v1-issue-fixture',encode(sha256(convert_to(capsule,'UTF8')),'hex'),
    1,(manifest::jsonb->>'expires_at')::bigint from smartcampus_private.axp_authorization
 where (dpl,purpose,sequence)=('{dp}','issue',4);""")
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(f"smartcampus_ax_contract_operator_v3.current_target()=jsonb_build_object('dpl','{dp}','sequence',4) and not ({refresh})","new owner registration reached automatically, old target sealed"))
refresh=f"smartcampus_ax_contract_operator_v3.observe_contract('{dp}',4,repeat('8',64))"
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(refresh,"new owner registration can observe newly reviewed exact contract"))
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(f"smartcampus_ax_contract_operator_v3.invalidate_contract('{dp}',4)","unavailable public contract explicitly invalidates"))
parts.append(role+check(f"{read} is null","failed contract observation denies before TTL expires"))
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(refresh,"renew after genuine same public contract observed"))
parts.append("update smartcampus_private.axp_standing_contract_v3 set checked_at=checked_at-86401 where sequence=4")
parts.append(role+check(f"{read} is null","stale contract denies despite unexpired owner grant"))
parts.append("set local role smartcampus_ax_contract_v3_reader;"+check(refresh,"fresh contract proof after stale interval"))
# A real second boundary changes the rolling V3 lease expiry. Two separate
# volatile reads can produce unequal guard expiries even with unchanged
# account/authority. Exercise the real reader and admission fence, not a
# mocked clock or a relaxation of the native equal-expiry rule.
parts.append(role+f"""do $lease_boundary$ declare first_lease jsonb; second_lease jsonb; coherent jsonb; mixed jsonb; begin
 first_lease:={read}->'lease';
 if first_lease is null or (first_lease->>'expires_at')::bigint is distinct from (first_lease->>'checked_at')::bigint+900
 then raise exception 'fixture expected a rolling V3 lease'; end if;
 perform pg_sleep_until(to_timestamp((first_lease->>'checked_at')::bigint+1)+interval '50 milliseconds');
 second_lease:={read}->'lease';
 if second_lease is null or (second_lease->>'expires_at')::bigint<=(first_lease->>'expires_at')::bigint
   or (first_lease->>'approval_sha') is distinct from (second_lease->>'approval_sha')
 then raise exception 'fixture did not cross the rolling V3 lease boundary'; end if;
 coherent:={base}||jsonb_build_object('base_expires',(first_lease->>'expires_at')::bigint,
   'ax_expires',(first_lease->>'expires_at')::bigint,'ax_issue',4,'ax_revoke',2,
   'approval_sha',first_lease->>'approval_sha','notice_sha',{sg}->>'notice_sha');
 mixed:=coherent||jsonb_build_object('ax_expires',(second_lease->>'expires_at')::bigint);
 if smartcampus_private.axforge_public_admission_available('{t}',coherent) is distinct from true
   or smartcampus_private.axforge_public_admission_available('{t}',mixed) is distinct from false
 then raise exception 'fixture rolling V3 lease coherence fence failed'; end if;
 raise warning 'PASS real V3 lease across a second: split expiry denied, coherent expiry admitted';
 end$lease_boundary$;""")
# Save one native lease snapshot only (no wallet claim from the reader).
# MATERIALIZED prevents multiple volatile reads from straddling a second.
parts.append(role+f"""with one as materialized(select {read} as value)
 select set_config('fixture.static_v3',({base}||jsonb_build_object(
 'base_expires',(value->'lease'->>'expires_at')::bigint,'ax_expires',(value->'lease'->>'expires_at')::bigint,
 'ax_issue',4,'ax_revoke',2,'approval_sha',value->'lease'->>'approval_sha',
 'notice_sha',{sg}->>'notice_sha'))::text,false) from one;""")
g="current_setting('fixture.static_v3')::jsonb"
parts.append(role+check(f"jsonb_typeof({g}->'base_expires')='number' and {g}->'base_expires'={g}->'ax_expires'","V3 fixture guard uses one coherent lease snapshot"))
parts.append(role+check(f"smartcampus_private.axforge_public_admission_available('{t}',{g}) and not smartcampus_private.axforge_public_admission_available('{t}',{g}||jsonb_build_object('ax_expires',4102444800,'base_expires',4102444800))","V3 native current ledger admits, unbounded caller expiry denies"))
parts.append(role+check(f"smartcampus_private.write_axforge_public_consent_revision('{t}','09819623-8e9e-4ed9-9f54-a389716d1ab2',true,{g},1)='accepted'","fresh explicit independent consent"))
parts.append(role+f"""do $c$ declare r record; begin
 select * into r from smartcampus_private.claim_axforge_public_operation('{t}','3537c6e5-0b97-4834-98d6-3464a10260cf','objective','en',{g});
 if r.result<>'newly_claimed' then raise exception 'claim %',r.result; end if;
 perform set_config('fixture.op',r.operation_id::text,false); end$c$;""")
op="current_setting('fixture.op')::uuid"
parts.append(role+f"""do $mark$ declare r record; begin
 select * into r from smartcampus_private.mark_axforge_public({op},{g},repeat('c',64),1012,384);
 if r.result<>'newly_marked' then raise exception 'mark %',r.result; end if;
 perform set_config('fixture.receipt',r.receipt::text,false);
 if not smartcampus_private.live_axforge_public({op},r.receipt,{g},repeat('c',64)) then raise exception 'wire grant absent';end if;
 end$mark$;""")
r="current_setting('fixture.receipt')::uuid"
parts.append(role+check(f"not smartcampus_private.axforge_public_admission_available('{t}',{g}) and ({read}->'lease'->>'remaining_lower')::bigint=18604","physical mark reserves gross and blocks simultaneous next mark"))
parts.append(role+check(f"smartcampus_private.settle_axforge_public({op},{r},'invalid',100,25,750)='invalid'","known invalid terminal retained"))
parts.append(role+check(f"({read}->'lease'->>'native_gross')::bigint=1396 and ({read}->'lease'->>'remaining_lower')::bigint=18604 and smartcampus_private.axforge_public_admission_available('{t}',{g})","current proof carries terminal gross without refund and no owner re-sign"))
parts.append(role+check(f"(select result from smartcampus_private.mark_axforge_public({op},{g},repeat('c',64),1012,384))<>'newly_marked'","same operation never repeats"))
parts.append(role+f"""do $c$ declare r record; m record; begin
 select * into r from smartcampus_private.claim_axforge_public_operation('{t}','3537c6e5-0b97-4834-98d6-3464a10260ce','assessment','en',{g});
 if r.result<>'newly_claimed' then raise exception 'second claim %',r.result;end if;
 perform set_config('fixture.op2',r.operation_id::text,false);
 select * into m from smartcampus_private.mark_axforge_public(r.operation_id,{g},repeat('d',64),1012,384);
 if m.result<>'newly_marked' then raise exception 'distinct mark %',m.result;end if;
 perform set_config('fixture.receipt2',m.receipt::text,false);end$c$;""")
parts.append(role+check(f"smartcampus_private.settle_axforge_public(current_setting('fixture.op2')::uuid,current_setting('fixture.receipt2')::uuid,'uncertain',null,null,900)='uncertain'","unknown settlement retained without retry"))
parts.append(role+check(f"{read} is null and not smartcampus_private.axforge_public_admission_available('{t}',{g})","unresolved uncertainty closes current native proof and positive route"))
parts.append(role+check(f"smartcampus_private.write_axforge_public_consent_revision('{t}','09819623-8e9e-4ed9-9f54-a389716d1ab3',false,{rg},2)='revoked'","withdrawal independent of denied native proof"))
parts.append(check("(select count(*) from smartcampus_private.axp_charge)=2 and (select sum(input_hold+output_hold) from smartcampus_private.axp_charge)=2792 and (select count(*) from smartcampus_personal.attempt)=2 and not exists(select from smartcampus_private.assistant_attempts)","exact two distinct native marks; gross unchanged; no generic external attempts"))
standalone(installation()+parts)
