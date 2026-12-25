-- HELD owner-static admission; no provider row, signer, admission or quota
-- changes are authorized by installing this source-only operation.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $guard$
declare sig regprocedure; pre text;
begin
 if current_user<>'postgres'
  or current_setting('smartcampus.gemini_owner_static_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
  or not exists(select from smartcampus_private.production_admission where singleton
     and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
  or to_regclass('smartcampus_private.preview_route_receipts') is not null
  or to_regprocedure('sc_gemini_main.standing_static_current(jsonb)') is null
  or exists(select 1 from pg_attribute where attrelid='sc_gemini_main.project'::regclass
      and attname='owner_static_admission' and not attisdropped)
 then raise exception 'gemini_owner_static_install_environment'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 sig:=to_regprocedure('sc_gemini_main.provider_base_current(jsonb,sc_gemini_main.project,sc_gemini_main.provider_authority)');
 if (select encode(sha256(convert_to(p.prosrc,'UTF8')),'hex') from pg_proc p
   where p.oid=sig and pg_get_userbyid(p.proowner)='postgres' and not p.prosecdef and p.provolatile='v')
    is distinct from '76e68aacb1dab67e8c5d247bd34b3080fe2c61eb3f0e1a5f3229e6db2f533147'
 then raise exception 'gemini_owner_static_base_preimage'; end if;
 if not exists(select from pg_constraint where conrelid='sc_gemini_main.project'::regclass
   and conname='project_check' and contype='c'
   and encode(sha256(convert_to(pg_get_constraintdef(oid),'UTF8')),'hex')
       ='a02a6bd6d9a33a0b87b18a9c8e3867dfc112fa7b273dd5893469d8aa145085e8')
 then raise exception 'gemini_owner_static_constraint_preimage'; end if;
end
$guard$;
-- All existing rows preserve the previous 24h check; their enrollment mode
-- cannot silently transition in place. As of this proposal production has
-- no project rows, so an initial V4 owner enrollment is possible separately.
alter table sc_gemini_main.project add column owner_static_admission boolean not null default false;
alter table sc_gemini_main.project drop constraint project_check;
alter table sc_gemini_main.project add constraint project_expiry_by_admission_mode
 check(valid_until>checked_at and valid_until<=checked_at+
   case when owner_static_admission then interval '366 days' else interval '24 hours' end);
create function sc_gemini_main.owner_static_mode_immutable() returns trigger
language plpgsql set search_path='' as $$
begin
 if new.owner_static_admission is distinct from old.owner_static_admission
 then raise exception 'gemini_owner_static_mode_retained'; end if;
 return new;
end
$$;
create trigger main_gemini_owner_static_mode_retained before update of owner_static_admission on sc_gemini_main.project
 for each row execute function sc_gemini_main.owner_static_mode_immutable();
revoke all on function sc_gemini_main.owner_static_mode_immutable() from public,anon,authenticated,service_role,smartcampus_workspace_api;
create or replace function sc_gemini_main.provider_base_current(p_standing jsonb,p_project sc_gemini_main.project,
 p_authority sc_gemini_main.provider_authority) returns boolean
language plpgsql volatile security invoker set search_path='' as $$
declare m jsonb:=p_authority.manifest::jsonb; allowed boolean:=false; selected boolean:=false;
begin
 -- Owner-static is a distinct signed enrollment mode; legacy short
 -- V1/V3 scopes cannot inherit its longer project expiry.
 if p_project.owner_static_admission then
  if p_standing is null
   or m->>'schema' is distinct from 'gemini-main-free-public-excerpts-v4-owner-static'
   or m->'owner_free_no_billing_attested' is distinct from 'true'::jsonb
   or m->'owner_single_writer_attested' is distinct from 'true'::jsonb
   or m->'recurring_admission_witness' is distinct from 'false'::jsonb
   or m->>'owner_scope_pin' is null or m->>'owner_scope_pin' !~ '^[a-f0-9]{64}$'
   or m->>'owner_scope_pin'=repeat('0',64)
   or m->'initial_checked_epoch' is distinct from to_jsonb(floor(extract(epoch from p_project.checked_at))::bigint)
   or m->'static_valid_until_epoch' is distinct from to_jsonb(floor(extract(epoch from p_project.valid_until))::bigint)
   or p_project.checked_at<>to_timestamp(floor(extract(epoch from p_project.checked_at)))
   or p_project.valid_until<>to_timestamp(floor(extract(epoch from p_project.valid_until)))
   or p_authority.valid_until is distinct from p_project.valid_until
   or p_project.valid_until>p_project.checked_at+interval '366 days'
  then return false; end if;
 elsif m->>'schema'='gemini-main-free-public-excerpts-v4-owner-static'
   or p_project.valid_until>p_project.checked_at+interval '24 hours'
 then return false; end if;
 if p_standing is not null then
  if m->>'schema' is distinct from (case when p_project.owner_static_admission then 'gemini-main-free-public-excerpts-v4-owner-static' else 'gemini-main-free-public-excerpts-v3-standing' end)
   or m->>'canonical_mode' is distinct from 'standing-v2'
   or (p_standing->>'deployment',p_standing->>'sha',p_standing->>'db',p_standing->>'issue',p_standing->>'revoke')
      is distinct from (p_project.deployment,p_project.source_sha,p_project.db_ref,p_project.issue_seq::text,p_project.revoke_seq::text)
   or (p_standing->>'issue_capsule',p_standing->>'revoke_capsule',p_standing->>'static_proof',
       p_standing->>'issue_kid',p_standing->>'revoke_kid')
      is distinct from (m->>'standing_issue_capsule_sha',m->>'standing_revoke_capsule_sha',m->>'standing_static_proof_sha',
                        m->>'standing_issue_kid',m->>'standing_revoke_kid')
   or to_regprocedure('sc_gemini_main.standing_static_current(jsonb)') is null
  then return false; end if;
  execute 'select sc_gemini_main.standing_static_current($1)' into allowed using p_standing;
  return allowed is true;
 end if;
 if m->>'schema' is distinct from 'gemini-main-free-public-excerpts-v2' then return false; end if;
 if to_regprocedure('smartcampus_private.standing_cf_v2_selected(text,bigint,bigint)') is not null then
  execute 'select smartcampus_private.standing_cf_v2_selected($1,$2,$3)' into selected
   using p_project.deployment,p_project.issue_seq,p_project.revoke_seq;
  if selected is distinct from false then return false; end if;
 end if;
 return true;
end
$$;

revoke all on function sc_gemini_main.provider_base_current(jsonb,sc_gemini_main.project,sc_gemini_main.provider_authority) from public,anon,authenticated,service_role,smartcampus_workspace_api;
commit;
