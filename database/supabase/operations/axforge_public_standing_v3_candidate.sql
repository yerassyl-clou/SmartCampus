-- Dormant forward-only overlay: independent Ax owner registration with current
-- native gross evidence, never a fresh vendor wallet or new cycle. No seeded
-- authorities, roles with LOGIN, provider requests, balances, or consent.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';
do $preimage$
begin
 if current_setting('smartcampus.axforge_standing_v3_install_ref',true)
       is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or not exists(select from smartcampus_private.production_admission
        where singleton and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or (select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc
      where oid='smartcampus_private.axp_guard(jsonb,smartcampus_private.axp_edition)'::regprocedure)
       is distinct from '7493fe5954a2f534abaae06001f86489fe208b562bcd1ed29fcbaa48f08ee015'
 then raise exception using errcode='42501',message='axforge_standing_v3_exact_required'; end if;
end $preimage$;

create table smartcampus_private.axp_standing_registration_v3 (
 dpl text not null,
 purpose text not null check(purpose in ('issue','revoke')),
 sequence bigint not null,
 kid text not null check(kid ~ '^axforge-public-v1-(issue|revoke)-[A-Za-z0-9._/-]{1,64}$'
    and kid like 'axforge-public-v1-'||purpose||'-%'),
 capsule_sha smartcampus_private.axp_digest not null,
 accepted_at bigint not null,
 not_after bigint not null check(not_after between 1 and 4102444800),
 primary key(dpl,purpose,sequence),
 foreign key(dpl,purpose,sequence) references smartcampus_private.axp_authorization(dpl,purpose,sequence),
 check(accepted_at<not_after and not_after<=accepted_at+2678400)
);
alter table smartcampus_private.axp_standing_registration_v3 enable row level security;
revoke all on smartcampus_private.axp_standing_registration_v3 from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.axp_standing_register_v3() returns trigger
language plpgsql security invoker set search_path='' as $$
declare q smartcampus_private.axp_authorization%rowtype;
begin
 if current_user<>(select pg_get_userbyid(relowner) from pg_class where oid=tg_relid)
    or current_setting('transaction_isolation',true) is distinct from 'read committed'
    or current_setting('smartcampus.axforge_standing_v3_register_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
 then raise exception using errcode='42501',message='axforge_standing_owner_registration_required'; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select a.* into q from smartcampus_private.axp_heads h join smartcampus_private.axp_authorization a using(dpl,purpose,sequence)
 where (h.dpl,h.purpose,h.sequence)=(new.dpl,new.purpose,new.sequence) and not a.disabled for share of h;
 new.accepted_at:=floor(extract(epoch from clock_timestamp()))::bigint;
 if q.capsule is null or new.capsule_sha<>encode(sha256(convert_to(q.capsule,'UTF8')),'hex')
    or (new.purpose='issue' and (q.manifest::jsonb->>'schema' is distinct from 'signed-public-edition-standing-v3'
      or (q.manifest::jsonb->>'expires_at')::bigint is distinct from new.not_after))
 then raise exception using errcode='42501',message='axforge_standing_registration_mismatch'; end if;
 return new;
end $$;
create trigger axp_standing_registration_insert_v3 before insert on smartcampus_private.axp_standing_registration_v3
 for each row execute function smartcampus_private.axp_standing_register_v3();
create trigger axp_standing_registration_keep_v3 before update or delete or truncate on smartcampus_private.axp_standing_registration_v3
 for each statement execute function smartcampus_private.keep_assistant_release_approval_history();

-- Only authenticated observer of unchanged approved *public* contract
-- evidence. It receives neither wallet-write nor issue/revoke authority.
create role smartcampus_ax_contract_v3_reader nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
-- A distinct schema bridge below prevents the observer inheriting any
-- PUBLIC-executable private-schema functions.
create role sc_ax_contract_v3_reader_login nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant smartcampus_ax_contract_v3_reader to sc_ax_contract_v3_reader_login with admin false, inherit false, set true;
create table smartcampus_private.axp_standing_contract_v3 (
 dpl text not null, purpose text not null default 'issue' check(purpose='issue'),
 sequence bigint not null,
 contract_sha smartcampus_private.axp_digest not null,
 checked_at bigint not null check(checked_at between 1 and 4102444800),
 valid boolean not null default true,
 mismatch boolean not null default false,
 check(not (valid and mismatch)),
 primary key(dpl,sequence),
 foreign key(dpl,purpose,sequence) references smartcampus_private.axp_standing_registration_v3(dpl,purpose,sequence)
);
alter table smartcampus_private.axp_standing_contract_v3 enable row level security;
revoke all on smartcampus_private.axp_standing_contract_v3
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_ax_contract_v3_reader;
create function smartcampus_private.refresh_axp_public_contract_v3(p_dpl text,p_sequence bigint,p_observed_contract_sha text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare q smartcampus_private.axp_authorization%rowtype; r smartcampus_private.axp_standing_registration_v3%rowtype; now_epoch bigint;
begin
 if current_setting('role',true) is distinct from 'smartcampus_ax_contract_v3_reader'
    or current_setting('transaction_isolation',true) is distinct from 'read committed'
    or p_dpl is null or p_dpl !~ '^dpl_[A-Za-z0-9]{8,64}$'
    or p_sequence is null or p_sequence<1 or p_observed_contract_sha is null
    or p_observed_contract_sha !~ '^[a-f0-9]{64}$' or p_observed_contract_sha=repeat('0',64)
 then return false; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select a.* into q from smartcampus_private.axp_heads h join smartcampus_private.axp_authorization a using(dpl,purpose,sequence)
 where (h.dpl,h.purpose,h.sequence)=(p_dpl,'issue',p_sequence) and not a.disabled for share of h;
 if not found then return false; end if;
 select * into r from smartcampus_private.axp_standing_registration_v3
 where (dpl,purpose,sequence)=(p_dpl,'issue',p_sequence) for share;
 now_epoch:=floor(extract(epoch from clock_timestamp()))::bigint;
 if not found or r.not_after<=now_epoch or q.manifest::jsonb->>'schema' is distinct from 'signed-public-edition-standing-v3'
    or not exists(select from smartcampus_personal.activation where singleton and phase='active' and deployment=p_dpl for share)
 then return false; end if;
 if q.manifest::jsonb->>'contract_sha' is distinct from p_observed_contract_sha then
    -- A different successfully observed public contract is not a network
    -- outage. This registration is irreversibly held, even if the old
    -- bytes return later; only a newly reviewed owner sequence may reopen.
    insert into smartcampus_private.axp_standing_contract_v3(dpl,sequence,contract_sha,checked_at,valid,mismatch)
      values(p_dpl,p_sequence,(q.manifest::jsonb->>'contract_sha')::smartcampus_private.axp_digest,now_epoch,false,true)
    on conflict(dpl,sequence) do update set valid=false,mismatch=true;
    return false;
 end if;
 insert into smartcampus_private.axp_standing_contract_v3(dpl,sequence,contract_sha,checked_at)
 values(p_dpl,p_sequence,p_observed_contract_sha,now_epoch)
 on conflict(dpl,sequence) do update set checked_at=excluded.checked_at,valid=true
 where axp_standing_contract_v3.contract_sha=excluded.contract_sha
   and not axp_standing_contract_v3.mismatch
   and axp_standing_contract_v3.checked_at<=excluded.checked_at;
 return found;
end $$;
revoke all on function smartcampus_private.refresh_axp_public_contract_v3(text,bigint,text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;


create function smartcampus_private.invalidate_axp_public_contract_v3(p_dpl text,p_sequence bigint)
returns boolean language plpgsql volatile security definer set search_path='' as $$
begin
 if current_setting('role',true) is distinct from 'smartcampus_ax_contract_v3_reader'
    or current_setting('transaction_isolation',true) is distinct from 'read committed'
 then return false; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 if not exists(select from smartcampus_private.axp_heads h join smartcampus_private.axp_authorization q using(dpl,purpose,sequence)
   where (h.dpl,h.purpose,h.sequence)=(p_dpl,'issue',p_sequence) and not q.disabled
       and q.manifest::jsonb->>'schema'='signed-public-edition-standing-v3' for share of h)
 then return false; end if;
 update smartcampus_private.axp_standing_contract_v3 set valid=false where (dpl,sequence)=(p_dpl,p_sequence);
 return found;
end $$;
revoke all on function smartcampus_private.invalidate_axp_public_contract_v3(text,bigint)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;


-- Dedicated observer interface. No private-schema USAGE, no table grants,
-- no user identity, account/wallet, provider credential, owner signature,
-- or caller-supplied target selection. Current registered deployment is
-- discovered from native static release metadata, never the CF daily room.
create schema smartcampus_ax_contract_operator_v3;
revoke all on schema smartcampus_ax_contract_operator_v3
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_ax_contract_v3_reader,sc_ax_contract_v3_reader_login;
grant usage on schema smartcampus_ax_contract_operator_v3 to smartcampus_ax_contract_v3_reader;

create function smartcampus_ax_contract_operator_v3.current_target()
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare f smartcampus_personal.activation%rowtype; b smartcampus_private.standing_cf_v2_binding%rowtype;
 s smartcampus_private.standing_cf_v2_scope%rowtype;
 i smartcampus_private.axp_authorization%rowtype; r smartcampus_private.axp_authorization%rowtype; t bigint;
begin
 if current_setting('role',true) is distinct from 'smartcampus_ax_contract_v3_reader'
    or current_setting('transaction_isolation',true) is distinct from 'read committed' then return null; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select * into f from smartcampus_personal.activation where singleton for share;
 if not found or f.phase is distinct from 'active'
    or f.db_ref is distinct from 'xfixvobhhzdvxajjwjlj'
    or not smartcampus_private.standing_cf_v2_selected(f.deployment,f.issue_seq,f.revoke_seq)
 then return null; end if;
 select * into b from smartcampus_private.standing_cf_v2_binding where singleton for share;
 if not found or (b.deployment_id,b.issue_sequence,b.revoke_sequence) is distinct from (f.deployment,f.issue_seq,f.revoke_seq)
    or not smartcampus_private.standing_cf_v2_mounted(b) then return null; end if;
 select * into s from smartcampus_private.standing_cf_v2_scope q
 where (q.deployment_id,q.issue_sequence,q.revoke_sequence)=(f.deployment,f.issue_seq,f.revoke_seq);
 if not found or (s.source_sha,s.prod_ref) is distinct from (f.source_sha,f.db_ref)
    or not smartcampus_private.standing_cf_v2_heads(f.deployment,f.issue_seq,f.revoke_seq,
         s.issue_capsule_sha256,s.revoke_capsule_sha256,s.static_proof_sha256)
    or not exists(select from smartcampus_private.standing_cf_v2_keys k where k.kid=s.issue_kid and k.purpose='issue'
         and k.key_state in ('active','retired') for share)
    or not exists(select from smartcampus_private.standing_cf_v2_keys k where k.kid=s.revoke_kid and k.purpose='revoke'
         and k.key_state in ('active','retired') for share)
 then return null; end if;
 select q.* into i from smartcampus_private.axp_heads h join smartcampus_private.axp_authorization q using(dpl,purpose,sequence)
 where (h.dpl,h.purpose)=(f.deployment,'issue') and not q.disabled for share of h;
 select q.* into r from smartcampus_private.axp_heads h join smartcampus_private.axp_authorization q using(dpl,purpose,sequence)
 where (h.dpl,h.purpose)=(f.deployment,'revoke') and not q.disabled for share of h;
 t:=floor(extract(epoch from clock_timestamp()))::bigint;
 if i.capsule is null or r.capsule is null or i.manifest::jsonb->>'schema' is distinct from 'signed-public-edition-standing-v3'
    or not exists(select from smartcampus_private.axp_standing_registration_v3 q
       where (q.dpl,q.purpose,q.sequence)=(i.dpl,'issue',i.sequence) and q.not_after>t and q.accepted_at<=t
       and q.capsule_sha=encode(sha256(convert_to(i.capsule,'UTF8')),'hex') for share)
    or not exists(select from smartcampus_private.axp_standing_registration_v3 q
       where (q.dpl,q.purpose,q.sequence)=(r.dpl,'revoke',r.sequence) and q.not_after>t and q.accepted_at<=t
       and q.capsule_sha=encode(sha256(convert_to(r.capsule,'UTF8')),'hex') for share)
 then return null; end if;
 return jsonb_build_object('dpl',i.dpl,'sequence',i.sequence);
exception when invalid_text_representation or numeric_value_out_of_range then return null;
end $$;

create function smartcampus_ax_contract_operator_v3.observe_contract(p_dpl text,p_sequence bigint,p_contract_sha text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare target jsonb;
begin
 target:=smartcampus_ax_contract_operator_v3.current_target();
 if target is null or (target->>'dpl',target->>'sequence') is distinct from (p_dpl,p_sequence::text) then return false; end if;
 return smartcampus_private.refresh_axp_public_contract_v3(p_dpl,p_sequence,p_contract_sha);
end $$;

create function smartcampus_ax_contract_operator_v3.invalidate_contract(p_dpl text,p_sequence bigint)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare target jsonb;
begin
 target:=smartcampus_ax_contract_operator_v3.current_target();
 if target is null or (target->>'dpl',target->>'sequence') is distinct from (p_dpl,p_sequence::text) then return false; end if;
 return smartcampus_private.invalidate_axp_public_contract_v3(p_dpl,p_sequence);
end $$;

revoke all on function smartcampus_ax_contract_operator_v3.current_target(),
 smartcampus_ax_contract_operator_v3.observe_contract(text,bigint,text),
 smartcampus_ax_contract_operator_v3.invalidate_contract(text,bigint)
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_ax_contract_v3_reader,sc_ax_contract_v3_reader_login;
grant execute on function smartcampus_ax_contract_operator_v3.current_target(),
 smartcampus_ax_contract_operator_v3.observe_contract(text,bigint,text),
 smartcampus_ax_contract_operator_v3.invalidate_contract(text,bigint) to smartcampus_ax_contract_v3_reader;
-- The login remains NOLOGIN and cannot assume the group until the owner
-- deliberately establishes a dedicated password in the protected workflow.

-- No externally supplied balance/count, no call, no reusable bearer. Under the
-- existing native global writer lock this computes the current lower-bound
-- capacity from ALL holds, known terminal spend and the immutable Free anchor.
-- A live marked operation may still settle; its already-held capacity must
-- not require headroom for a second request. New admissions need unused lane.
create function smartcampus_private.axp_standing_proof_v3(
 p_dpl text,p_edition smartcampus_private.axp_edition,p_available boolean)
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare qi smartcampus_private.axp_authorization%rowtype; qr smartcampus_private.axp_authorization%rowtype;
 i smartcampus_private.axp_standing_registration_v3%rowtype; r smartcampus_private.axp_standing_registration_v3%rowtype;
 c smartcampus_private.axp_standing_contract_v3%rowtype; a smartcampus_private.axp_account%rowtype;
 b smartcampus_private.axp_bounded_account%rowtype; d jsonb; f jsonb; stamp timestamptz;
 t bigint; gross bigint; lim bigint; remaining bigint; expiry bigint; cutoff bigint;
begin
 if p_edition.edition_id is null or p_available is null
 then return null; end if;
 perform pg_catalog.pg_advisory_xact_lock(11706031,1);
 select q.* into qi from smartcampus_private.axp_heads h join smartcampus_private.axp_authorization q using(dpl,purpose,sequence)
 where (h.dpl,h.purpose)=(p_dpl,'issue') and not q.disabled for share of h;
 select q.* into qr from smartcampus_private.axp_heads h join smartcampus_private.axp_authorization q using(dpl,purpose,sequence)
 where (h.dpl,h.purpose)=(p_dpl,'revoke') and not q.disabled for share of h;
 if qi.capsule is null or qr.capsule is null then return null; end if;
 select * into i from smartcampus_private.axp_standing_registration_v3 where (dpl,purpose,sequence)=(p_dpl,'issue',qi.sequence) for share;
 select * into r from smartcampus_private.axp_standing_registration_v3 where (dpl,purpose,sequence)=(p_dpl,'revoke',qr.sequence) for share;
 select * into c from smartcampus_private.axp_standing_contract_v3 where (dpl,sequence)=(p_dpl,qi.sequence) for share;
 select * into a from smartcampus_private.axp_account where singleton for share;
 select * into b from smartcampus_private.axp_bounded_account where singleton for share;
 stamp:=clock_timestamp(); t:=floor(extract(epoch from stamp))::bigint;
 if i.sequence is null or r.sequence is null or c.sequence is null or a.account_tag is null or b.account_tag is null
    or a.paused or b.paused or not smartcampus_personal.lane_open('axforge')
    or i.capsule_sha<>encode(sha256(convert_to(qi.capsule,'UTF8')),'hex')
    or r.capsule_sha<>encode(sha256(convert_to(qr.capsule,'UTF8')),'hex')
    or i.accepted_at>t or r.accepted_at>t or i.not_after<=t or r.not_after<=t
    or not c.valid or c.mismatch or c.checked_at<i.accepted_at or c.checked_at>t or c.checked_at+86400<=t
 then return null; end if;
 d:=qi.manifest::jsonb;
 if not d @> '{"schema":"signed-public-edition-standing-v3","delivery_mode":"explicit_public_direct_v1","model":"qwen3.8-27b-nvfp4","wire_model":"qwen3.8-27b","operator":"AxForge","region":"eu-se-1+eu-es-1","terms_profile":"axforge-terms-2026-12-21-privacy-2026-12-22-dpa-regions-2026-12-18","recipient":"axforge.qwen38.public-course.v1","notice":"axforge-public-eea-pair-overnight-ram-v2","notice_sha":"1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94","funding_mode":"bounded_nonrenewing","no_rollover":true,"long_budget":false,"grant_tokens":3000000,"safe_cap":2700000,"public_and_nonpersonal":true,"public_processing_right":true,"controller_reviewed":true,"overnight_account_ram_accepted":true,"no_training_or_disk":true,"no_paid_or_bonus_balance":true,"no_auto_topup_or_paid_plan":true,"exclusive_or_fenced_account":true,"canonical_model_region_confirmed":true,"same_account_catalog_and_billing":true,"exclusive_current_writer":true,"no_outstanding_unknown_meter":true,"recurring_authorized":true,"wallet_basis":"initial-free-wallet-plus-native-gross-v1"}'::jsonb
    or (d->>'account_tag',d->>'key_sha256',d->>'edition',d->>'edition_sha',d->>'edition_authority_sha',
        d->>'aggregate_policy_sha',d->>'account_evidence_sha',d->>'controller_approval_ref_sha',d->>'contract_sha')
       is distinct from (a.account_tag::text,a.key_sha::text,p_edition.edition_id::text,p_edition.edition_sha::text,
          p_edition.authority_sha::text,b.policy_sha::text,b.initial_wallet_evidence_sha::text,b.recurring_authority_sha::text,c.contract_sha::text)
    or exists(select from unnest(array['region_evidence_sha','region_binding_sha','vendor_terms_snapshot_sha','wire_binding_sha','catalog_sha','token_bound_sha']) k
        where jsonb_typeof(d->k) is distinct from 'string' or d->>k !~ '^[a-f0-9]{64}$' or d->>k=repeat('0',64))
    or d->>'region_binding_sha' is distinct from encode(sha256(convert_to(concat_ws('|',
       'axforge-public-region-pair-v2',d->>'account_tag',d->>'key_sha256',d->>'model',d->>'wire_model',
       d->>'region',d->>'terms_profile',d->>'region_evidence_sha',d->>'vendor_terms_snapshot_sha',
       d->>'region_reviewed_at',d->>'terms_reviewed_at'),'UTF8')),'hex')
    or exists(select from unnest(array['max_input','reviewed_at','expires_at','outside_used_upper','outside_holds_upper','nonrenewing_cutoff',
        'region_reviewed_at','terms_reviewed_at','actual_vendor_used']) k where jsonb_typeof(d->k) is distinct from 'number' or d->>k !~ '^[0-9]{1,10}$')
    or (d->>'max_input')::bigint not between 1 and 7012
    or (d->>'actual_vendor_used')::bigint>(d->>'outside_used_upper')::bigint
    or (d->>'region_reviewed_at')::bigint not between 1 and (d->>'reviewed_at')::bigint
    or (d->>'terms_reviewed_at')::bigint not between 1 and (d->>'reviewed_at')::bigint
    or (d->>'reviewed_at')::bigint>i.accepted_at
    or i.accepted_at>least((d->>'reviewed_at')::bigint,(d->>'region_reviewed_at')::bigint,(d->>'terms_reviewed_at')::bigint)+900
    or (d->>'expires_at')::bigint is distinct from i.not_after or r.not_after<i.not_after
    or (d->'period_start',d->'period_end') is distinct from ('null'::jsonb,'null'::jsonb)
    or d->>'cycle_reset_date_only' is null or d->>'cycle_reset_date_only' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
 then return null; end if;
 f:=smartcampus_private.axp_bind_funding(d,a,stamp);
 if f is null then return null; end if;
 cutoff:=floor(extract(epoch from (f->>'axp_funding_cutoff')::timestamptz))::bigint;
 if cutoff is distinct from (d->>'nonrenewing_cutoff')::bigint
    or to_timestamp(cutoff)>(((d->>'cycle_reset_date_only')::date-1)::timestamp at time zone 'UTC')
    or i.not_after>=cutoff or p_edition.valid_until<=stamp
    or not smartcampus_private.axp_other_native_writer_quiet()
    or exists(select from smartcampus_private.axp_charge q where q.account_tag=a.account_tag and q.state='uncertain')
    or (p_available and not smartcampus_private.axp_account_unused(a.account_tag))
 then return null; end if;
 select coalesce(sum(q.input_hold+q.output_hold),0) into gross from smartcampus_private.axp_charge q where q.account_tag=a.account_tag;
 lim:=(f->>'axp_gross_limit')::bigint;
 remaining:=lim-gross-(d->>'outside_used_upper')::bigint-(d->>'outside_holds_upper')::bigint;
 expiry:=least(t+900,c.checked_at+86400,i.not_after,r.not_after,cutoff-1,
     floor(extract(epoch from p_edition.valid_until))::bigint);
 if gross<b.carried_native_gross or remaining<(case when p_available then 897 else 0 end) or expiry<=t then return null; end if;
 return jsonb_build_object('issue',jsonb_build_object('purpose','issue','sequence',i.sequence,'kid',i.kid,'capsule_sha',i.capsule_sha,
           'accepted_at',i.accepted_at,'not_after',i.not_after),
        'revoke',jsonb_build_object('purpose','revoke','sequence',r.sequence,'kid',r.kid,'capsule_sha',r.capsule_sha,
           'accepted_at',r.accepted_at,'not_after',r.not_after),
        'lease',jsonb_build_object('schema','axforge-public-native-ledger-v3','dpl',p_dpl,'issue',i.sequence,'revoke',r.sequence,
          'approval_sha',encode(sha256(convert_to(qi.manifest,'UTF8')),'hex'),'aggregate_policy_sha',b.policy_sha,
          'account_tag',a.account_tag,'key_sha256',a.key_sha,'contract_sha',c.contract_sha,'checked_at',t,'expires_at',expiry,
          'contract_checked_at',c.checked_at,'contract_expires_at',c.checked_at+86400,'wallet_basis','initial-free-wallet-plus-native-gross-v1',
          'wallet_reviewed_at',floor(extract(epoch from b.reviewed_at))::bigint,'initial_wallet_evidence_sha',b.initial_wallet_evidence_sha,
          'carried_native_gross',b.carried_native_gross,'native_gross',gross,'outside_used_upper',(d->>'outside_used_upper')::bigint,
          'outside_holds_upper',(d->>'outside_holds_upper')::bigint,'initial_free_remaining_lower',b.free_remaining_lower,
          'gross_limit',lim,'remaining_lower',remaining,'cutoff',cutoff));
exception when invalid_text_representation or numeric_value_out_of_range or datetime_field_overflow then return null;
end $$;

-- Scoped API reader has no table grants, account access or registration
-- rights; exact actor, current mounted static base, and owned source only.
create function smartcampus_private.read_axp_public_standing_v3(p_thread uuid,p_base jsonb)
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); e smartcampus_private.axp_edition%rowtype;
begin
 if who is null or not smartcampus_private.axp_static_pair_current(p_base) then return null; end if;
 e:=smartcampus_private.axp_owned_edition(who,p_thread);
 return smartcampus_private.axp_standing_proof_v3(p_base->>'dpl',e,false);
end $$;

create function smartcampus_private.axp_standing_guard_v3(p_guard jsonb,p_edition smartcampus_private.axp_edition)
returns jsonb language plpgsql volatile security invoker set search_path='' as $$
declare native jsonb; l jsonb; d jsonb; expiry bigint; t bigint;
begin
 if not smartcampus_private.axp_base_authorized(p_guard) or p_guard->>'base_mode' is distinct from 'standing-v2-static'
    or p_guard->>'notice_sha' is distinct from '1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94'
    or exists(select from unnest(array['ax_issue','ax_revoke','ax_expires']) k
              where jsonb_typeof(p_guard->k) is distinct from 'number' or p_guard->>k !~ '^[1-9][0-9]{0,17}$')
 then return null; end if;
 native:=smartcampus_private.axp_standing_proof_v3(p_guard->>'dpl',p_edition,false);
 l:=native->'lease';
 if l is null or (p_guard->>'ax_issue',p_guard->>'ax_revoke',p_guard->>'approval_sha')
          is distinct from (l->>'issue',l->>'revoke',l->>'approval_sha') then return null; end if;
 expiry:=(p_guard->>'ax_expires')::bigint; t:=floor(extract(epoch from clock_timestamp()))::bigint;
 if expiry<=t or expiry>(l->>'expires_at')::bigint then return null; end if;
 select q.manifest::jsonb into d from smartcampus_private.axp_authorization q
 where (q.dpl,q.purpose,q.sequence)=(p_guard->>'dpl','issue',(l->>'issue')::bigint) and not q.disabled;
 if not found then return null; end if;
 return d||jsonb_build_object('axp_funding_cutoff',to_timestamp((l->>'cutoff')::bigint),
    'axp_gross_limit',(l->>'gross_limit')::bigint,'hard_until',to_timestamp(expiry));
exception when invalid_text_representation or numeric_value_out_of_range or datetime_field_overflow then return null;
end $$;

-- No rewrite of historical V1 semantics; exact latest provider-specific
-- static schema unconditionally chooses its own guard and never falls back.
do $overlay$
declare d text; old text:=$a$begin
 if not smartcampus_private.axp_base_authorized(p_guard) then return null; end if;$a$;
begin
 select pg_get_functiondef('smartcampus_private.axp_guard(jsonb,smartcampus_private.axp_edition)'::regprocedure) into d;
 if length(d)-length(replace(d,old,''))<>length(old) then raise exception 'axforge_standing_v3_preimage'; end if;
 execute replace(d,old,$b$begin
 if not smartcampus_private.axp_base_authorized(p_guard) then return null; end if;
 if exists(select from smartcampus_private.axp_heads h join smartcampus_private.axp_authorization q_static using(dpl,purpose,sequence)
     where (h.dpl,h.purpose)=(p_guard->>'dpl','issue') and not q_static.disabled
       and q_static.manifest::jsonb->>'schema'='signed-public-edition-standing-v3')
 then return smartcampus_private.axp_standing_guard_v3(p_guard,p_edition); end if;$b$);
end $overlay$;

revoke all on function smartcampus_private.axp_standing_register_v3(),
 smartcampus_private.axp_standing_proof_v3(text,smartcampus_private.axp_edition,boolean),
 smartcampus_private.axp_standing_guard_v3(jsonb,smartcampus_private.axp_edition),
 smartcampus_private.read_axp_public_standing_v3(uuid,jsonb)
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_ax_contract_v3_reader;
grant execute on function smartcampus_private.read_axp_public_standing_v3(uuid,jsonb) to smartcampus_workspace_api;
commit;
