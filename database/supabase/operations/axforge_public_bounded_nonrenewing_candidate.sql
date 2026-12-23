-- Separately reviewed production R6 add-on atop exact R5. Default off and
-- empty; no account, key, cohort, consent, authority, spend or repeat seeded.
-- The existing one-shot file/role/receipt semantics remain unchanged before
-- a distinct, immutable, explicitly owner-reviewed same-account adoption.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';

do $exact$
declare q record;
begin
 if current_setting('smartcampus.axforge_bounded_install_ref',true)
       is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.production_admission') is null
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or to_regprocedure('smartcampus_private.axp_sweep_expired(timestamptz,int)') is null
    or to_regprocedure('smartcampus_private.complete_axforge_public(uuid,uuid,uuid,jsonb,text,text,int,int,int)') is null
    or not exists(select from smartcampus_private.production_admission where singleton
          and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or not exists(select from pg_index where indexrelid='smartcampus_private.axp_charge_account'::regclass
                       and indisunique and indisvalid and indpred is null)
 then raise exception using errcode='42501',message='axforge_bounded_exact_r5_production_required'; end if;
 for q in select * from (values
  ('smartcampus_private.axp_guard(jsonb,smartcampus_private.axp_edition)','5b4eded1761d00198263e0ba26d1aca19dca0bc9455ab347ea187166ee0ed08e'),
  ('smartcampus_private.axp_account_unused(text)','46a4912eb351d91795bfd4e674bc711e01fa37c617b9abbd820ede9c79ecd947'),
  ('smartcampus_private.mark_axforge_public(uuid,jsonb,text,int,int)','8e25aff751a2f4329c51565764b0a4a1cf76bd28cfb68e5ea8bafb61175e28ca')
 ) v(sig,sha)
 loop
  if (select encode(sha256(convert_to(prosrc,'UTF8')),'hex') from pg_proc where oid=q.sig::regprocedure)
    is distinct from q.sha then
      raise exception using errcode='42501',message='axforge_bounded_r5_preimage_mismatch';
  end if;
 end loop;
end
$exact$;

-- This policy anchor can be adopted exactly once, on the original R5
-- account and key while paused. There is no current/signed status by row
-- presence alone, no period rollover and no ability to re-arm a veto.
create table smartcampus_private.axp_bounded_account (
 singleton boolean primary key check(singleton),
 account_tag smartcampus_private.axp_digest not null,
 key_sha smartcampus_private.axp_digest not null,
 policy_sha smartcampus_private.axp_digest not null unique,
 policy_manifest text not null check(octet_length(policy_manifest) between 400 and 4200
    and policy_manifest collate "C" ~ '^[ -~]+$'
    and policy_sha=encode(sha256(convert_to(policy_manifest,'UTF8')),'hex')),
 initial_wallet_evidence_sha smartcampus_private.axp_digest not null,
 recurring_authority_sha smartcampus_private.axp_digest not null,
 vendor_terms_sha smartcampus_private.axp_digest not null,
 reviewed_at timestamptz not null check(isfinite(reviewed_at) and date_trunc('second',reviewed_at)=reviewed_at),
 cutoff timestamptz not null check(isfinite(cutoff) and date_trunc('second',cutoff)=cutoff),
 carried_native_gross bigint not null check(carried_native_gross between 0 and 2699999),
 outside_used_floor int not null check(outside_used_floor between 0 and 2699999),
 outside_holds_floor int not null check(outside_holds_floor between 0 and 2699999),
 free_remaining_lower int not null check(free_remaining_lower between 897 and 3000000),
 paused boolean not null default true,
 check(cutoff>reviewed_at and carried_native_gross+outside_used_floor+outside_holds_floor+897<=2700000),
 check(policy_manifest::jsonb=jsonb_build_object(
   'schema','axforge-public-bounded-account-v1','mode','bounded_nonrenewing',
   'account_tag',account_tag::text,'key_sha256',key_sha::text,
   'initial_wallet_evidence_sha',initial_wallet_evidence_sha::text,
   'recurring_authority_sha',recurring_authority_sha::text,'vendor_terms_sha',vendor_terms_sha::text,
   'reviewed_epoch',extract(epoch from reviewed_at)::bigint,'cutoff_epoch',extract(epoch from cutoff)::bigint,
   'carried_native_gross',carried_native_gross,'outside_used_floor',outside_used_floor,'outside_holds_floor',outside_holds_floor,
   'free_remaining_lower',free_remaining_lower,'max_cumulative_gross',2700000,
   'verified_free_wallet_only',true,'verified_billing_disabled',true,'recurring_authorized',true,
   'verified_no_auto_topup',true,'verified_no_paid_continuation',true,'verified_sole_writer',true,
   'prior_meter_reconciled',true,'no_rollover',true))
);
alter table smartcampus_private.axp_bounded_account enable row level security;
revoke all on smartcampus_private.axp_bounded_account from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- The old production-only synthetic reserve physically INSERTs here.
-- If present, install the R6-only future HOLD veto in the same transaction.
-- Existing old rows/updates/settlements are not rewritten or blocked.
create function smartcampus_private.axp_bounded_legacy_no_new_hold() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 -- Without a preexisting anchor row, an old RR snapshot could observe
 -- absence even after the adopter committed behind the global lock.
 -- The existing production old reserve uses READ COMMITTED; require it.
 if current_setting('transaction_isolation',true) is distinct from 'read committed'
 then raise exception using errcode='42501',message='axforge_bounded_legacy_requires_read_committed'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 if exists(select from smartcampus_private.axp_bounded_account where singleton for share)
 then raise exception using errcode='42501',message='axforge_bounded_legacy_new_hold_forbidden'; end if;
 return new;
end
$$;
do $legacy_veto$
declare tab regclass:=to_regclass('smartcampus_private.axforge_prod_period_charge');
begin
 if tab is not null then
   if not exists(select from pg_class where oid=tab and relkind='r')
     or (select count(*) from pg_attribute where attrelid=tab
           and attname in ('operation','account_tag','marked_at','status') and not attisdropped)<>4
   then raise exception using errcode='42501',message='axforge_bounded_legacy_shape_unknown'; end if;
   create trigger axp_bounded_legacy_veto before insert on smartcampus_private.axforge_prod_period_charge
     for each row execute function smartcampus_private.axp_bounded_legacy_no_new_hold();
   alter table smartcampus_private.axforge_prod_period_charge enable always trigger axp_bounded_legacy_veto;
 end if;
end
$legacy_veto$;
create function smartcampus_private.axp_bounded_legacy_fenced()
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare tab regclass:=to_regclass('smartcampus_private.axforge_prod_period_charge');
begin
 if current_setting('session_replication_role',true) is distinct from 'origin' then return false; end if;
 if tab is null then
   return not exists(select from pg_proc q join pg_namespace n on n.oid=q.pronamespace
        where n.nspname='smartcampus_private' and q.proname in
          ('assistant_axforge_prod_reserve','assistant_axforge_prod_mark'));
 end if;
 -- ROW EXCLUSIVE is compatible with ordinary legacy row settlement, and
 -- conflicts with ALTER TABLE ENABLE/DISABLE TRIGGER. Keep this short
 -- native scope through mark, fresh wire read, or publication transaction.
 lock table smartcampus_private.axforge_prod_period_charge in row exclusive mode;
 return exists(select from pg_trigger t where t.tgrelid=tab and t.tgname='axp_bounded_legacy_veto'
       and t.tgtype=7 and not t.tgisinternal and t.tgenabled='A' and t.tgqual is null and t.tgnargs=0
       and t.tgfoid='smartcampus_private.axp_bounded_legacy_no_new_hold()'::regprocedure);
exception when undefined_table or insufficient_privilege then return false;
end
$$;

-- Known old physical rows are still gross, never discounted by their
-- billed counts. The owner may conservatively carry more but cannot omit
-- this same-account minimum; other environments still need external proof.
create function smartcampus_private.axp_bounded_old_gross(p_account text)
returns bigint language plpgsql volatile security invoker set search_path='' as $$
declare total bigint;
begin
 if to_regclass('smartcampus_private.axforge_prod_period_charge') is null then return 0; end if;
 execute 'select coalesce(sum(input_hold::bigint+output_hold::bigint),0)
          from smartcampus_private.axforge_prod_period_charge where account_tag=$1'
 into total using p_account;
 return total;
exception when undefined_table or undefined_column or insufficient_privilege or datatype_mismatch then return null;
end
$$;

create function smartcampus_private.axp_bounded_anchor_insert() returns trigger
language plpgsql security invoker set search_path='' as $$
declare a smartcampus_private.axp_account%rowtype; current_gross bigint; old_gross bigint; ts timestamptz;
begin
 if current_user<>(select pg_get_userbyid(relowner) from pg_class where oid=tg_relid)
    or current_setting('transaction_isolation',true) is distinct from 'read committed'
    or current_setting('smartcampus.axforge_bounded_adopt_ref',true)
       is distinct from 'xfixvobhhzdvxajjwjlj'
 then raise exception using errcode='42501',message='axforge_bounded_owner_adoption_required'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select * into a from smartcampus_private.axp_account where singleton for update;
 ts:=clock_timestamp();
 if not found or not a.paused or (a.account_tag,a.key_sha) is distinct from (new.account_tag,new.key_sha)
    or new.cutoff>a.cutoff or new.cutoff<=ts or new.reviewed_at>ts or new.reviewed_at<ts-interval '15 minutes'
    or new.outside_used_floor<a.outside_used or new.outside_holds_floor<a.outside_holds
    or exists(select from smartcampus_private.axp_charge where state in ('marked','uncertain'))
    or exists(select from smartcampus_private.axp_turn q join smartcampus_private.assistant_operations o
       on (o.id,o.owner_key)=(q.operation_id,q.actor) where o.state in ('pending','sending','uncertain'))
    or not smartcampus_private.axp_other_native_writer_quiet()
    or not smartcampus_private.axp_bounded_legacy_fenced()
 then raise exception using errcode='42501',message='axforge_bounded_original_account_not_drained'; end if;
 old_gross:=smartcampus_private.axp_bounded_old_gross(a.account_tag);
 if old_gross is null or new.outside_used_floor<old_gross
 then raise exception using errcode='42501',message='axforge_bounded_legacy_gross_must_carry'; end if;
 select coalesce(sum(q.input_hold+q.output_hold),0) into current_gross
   from smartcampus_private.axp_charge q where q.account_tag=a.account_tag;
 if new.carried_native_gross is distinct from current_gross
 then raise exception using errcode='42501',message='axforge_bounded_prior_gross_must_carry'; end if;
 return new;
end
$$;
create trigger axp_bounded_anchor_insert before insert on smartcampus_private.axp_bounded_account
 for each row execute function smartcampus_private.axp_bounded_anchor_insert();

create function smartcampus_private.axp_bounded_anchor_keep() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 if tg_op='UPDATE' and new.paused and (to_jsonb(new)-'paused')=(to_jsonb(old)-'paused')
 then return new; end if;
 raise exception using errcode='42501',message='axforge_bounded_anchor_immutable';
end
$$;
create trigger axp_bounded_anchor_keep before update or delete on smartcampus_private.axp_bounded_account
 for each row execute function smartcampus_private.axp_bounded_anchor_keep();
create trigger axp_bounded_anchor_no_truncate before truncate on smartcampus_private.axp_bounded_account
 for each statement execute function smartcampus_private.axp_bounded_anchor_keep();

-- Preserve every existing receipt byte/amount, give it the default fixed
-- R5 label, and preserve its partial unique one-shot constraint permanently.
alter table smartcampus_private.axp_charge
 add column funding_mode text not null default 'single_use_no_rollover',
 add column aggregate_policy_sha smartcampus_private.axp_digest,
 add constraint axp_charge_exact_funding check(
    (funding_mode='single_use_no_rollover' and aggregate_policy_sha is null)
    or (funding_mode='bounded_nonrenewing' and aggregate_policy_sha is not null));
create unique index axp_charge_one_shot_kept on smartcampus_private.axp_charge(account_tag)
 where funding_mode='single_use_no_rollover';
create index axp_charge_bounded_by_account on smartcampus_private.axp_charge(account_tag)
 where funding_mode='bounded_nonrenewing';
drop index smartcampus_private.axp_charge_account;

create function smartcampus_private.axp_bounded_limit(p_r smartcampus_private.axp_bounded_account)
returns bigint language sql immutable security invoker set search_path='' as $$
 select least(2700000,p_r.carried_native_gross+p_r.outside_used_floor+p_r.outside_holds_floor+p_r.free_remaining_lower)
$$;

-- Called while holding account row share lock. No mode inference from env,
-- HTTP errors, privilege classification or expiry: separate reviewed policy
-- digest is required for an explicitly typed repeat route.
create function smartcampus_private.axp_bind_funding(
 p_d jsonb,p_account smartcampus_private.axp_account,p_now timestamptz)
returns jsonb language plpgsql volatile security invoker set search_path='' as $$
declare r smartcampus_private.axp_bounded_account%rowtype; deadline timestamptz;
begin
 if p_account.account_tag is null or p_account.paused then return null; end if;
 select * into r from smartcampus_private.axp_bounded_account where singleton for share;
 if not found then
   if p_d->>'funding_mode' is distinct from 'single_use_no_rollover' or p_d ? 'aggregate_policy_sha'
      or p_d ? 'recurring_authorized' or p_account.cutoff<=p_now
   then return null; end if;
   return jsonb_build_object('axp_funding_cutoff',p_account.cutoff,'axp_gross_limit',2700000);
 end if;
 if r.paused or not smartcampus_private.axp_bounded_legacy_fenced()
    or not coalesce(smartcampus_private.axp_bounded_old_gross(p_account.account_tag)<=r.outside_used_floor,false)
    or (r.account_tag,r.key_sha) is distinct from (p_account.account_tag,p_account.key_sha)
    or p_d->>'funding_mode' is distinct from 'bounded_nonrenewing'
    or p_d->'recurring_authorized' is distinct from 'true'::jsonb
    or p_d->>'aggregate_policy_sha' is distinct from r.policy_sha
    or p_d->>'vendor_terms_snapshot_sha' is distinct from r.vendor_terms_sha
    or p_d->>'account_evidence_sha' is null or p_d->>'account_evidence_sha' !~ '^[a-f0-9]{64}$'
    or p_d->>'account_evidence_sha'=repeat('0',64)
    or p_d->>'outside_used_upper' !~ '^[0-9]{1,10}$'
    or p_d->>'outside_holds_upper' !~ '^[0-9]{1,10}$'
    or p_d->>'reviewed_at' !~ '^[0-9]{1,10}$'
    or to_timestamp((p_d->>'reviewed_at')::bigint)<r.reviewed_at
    -- A shorter refreshed signed review may not refund an earlier outside
    -- debit. A reviewed increase is first recorded on the monotone account.
    or (p_d->>'outside_used_upper')::bigint is distinct from greatest(p_account.outside_used,r.outside_used_floor)::bigint
    or (p_d->>'outside_holds_upper')::bigint is distinct from greatest(p_account.outside_holds,r.outside_holds_floor)::bigint
 then return null; end if;
 deadline:=least(r.cutoff,p_account.cutoff);
 if deadline<=p_now then return null; end if;
 return jsonb_build_object('axp_funding_cutoff',deadline,'axp_gross_limit',smartcampus_private.axp_bounded_limit(r));
exception when invalid_text_representation or numeric_value_out_of_range or datetime_field_overflow then return null;
end
$$;

-- DB-level aggregate gate also guards owner/alternative inserts: no new
-- physical receipt can commit from the same account while another is
-- outstanding. Lock uses the existing global writer ordering, not merely
-- isolation/sampled SUM. Existing R5 deferred physical/canonical guard
-- remains attached, requires exact ordinal 1 and never refunds.
create function smartcampus_private.axp_gross_before_insert() returns trigger
language plpgsql security invoker set search_path='' as $$
declare a smartcampus_private.axp_account%rowtype; r smartcampus_private.axp_bounded_account%rowtype;
 gross bigint; allowed bigint; cutoff timestamptz;
 outside_used bigint; outside_holds bigint; ts timestamptz;
begin
 if current_setting('transaction_isolation',true) is distinct from 'read committed'
 then raise exception using errcode='42501',message='axforge_bounded_requires_read_committed'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select * into a from smartcampus_private.axp_account where singleton for update;
 if not found or a.paused or a.account_tag is distinct from new.account_tag or new.state<>'marked'
 then raise exception using errcode='42501',message='axforge_bounded_account_closed'; end if;
 select * into r from smartcampus_private.axp_bounded_account where singleton for share;
 if not found then
   if new.funding_mode is distinct from 'single_use_no_rollover' or new.aggregate_policy_sha is not null
      or exists(select from smartcampus_private.axp_charge where account_tag=a.account_tag)
   then raise exception using errcode='42501',message='axforge_bounded_account_closed'; end if;
   allowed:=2700000; cutoff:=a.cutoff; outside_used:=a.outside_used; outside_holds:=a.outside_holds;
 else
   if r.paused or not smartcampus_private.axp_bounded_legacy_fenced()
      or not coalesce(smartcampus_private.axp_bounded_old_gross(a.account_tag)<=r.outside_used_floor,false)
      or new.funding_mode is distinct from 'bounded_nonrenewing' or new.aggregate_policy_sha is distinct from r.policy_sha
      or (r.account_tag,r.key_sha) is distinct from (a.account_tag,a.key_sha)
   then raise exception using errcode='42501',message='axforge_bounded_account_closed'; end if;
   allowed:=smartcampus_private.axp_bounded_limit(r); cutoff:=least(a.cutoff,r.cutoff);
   outside_used:=greatest(a.outside_used,r.outside_used_floor); outside_holds:=greatest(a.outside_holds,r.outside_holds_floor);
 end if;
 ts:=clock_timestamp();
 select coalesce(sum(c.input_hold+c.output_hold),0) into gross
  from smartcampus_private.axp_charge c where c.account_tag=a.account_tag;
 if ts>=cutoff or new.launch_not_after>cutoff or new.launch_not_after<=ts
    or exists(select from smartcampus_private.axp_charge c where c.account_tag=a.account_tag
                                                   and c.state in ('marked','uncertain'))
    or not smartcampus_private.axp_other_native_writer_quiet()
    or gross+outside_used+outside_holds+new.input_hold+new.output_hold>allowed
 then raise exception using errcode='42501',message='axforge_bounded_gross_unavailable'; end if;
 return new;
end
$$;
create trigger axp_gross_locked_gate before insert on smartcampus_private.axp_charge
 for each row execute function smartcampus_private.axp_gross_before_insert();

-- Exact R5 preimage and only funding-specific changes, retaining signatures,
-- permissions, outlet scope, mark hold, actor 15/5 and all existing receipts.
do $overlay$
declare d text; b text;
begin
 select pg_get_functiondef('smartcampus_private.axp_guard(jsonb,smartcampus_private.axp_edition)'::regprocedure) into d;
 d:=replace(d,' d jsonb; i bigint;', ' d jsonb; funding jsonb; i bigint;');
 d:=replace(d,$a$ t:=clock_timestamp();
 if not found or a.paused$a$,
 $b$ t:=clock_timestamp();
 funding:=smartcampus_private.axp_bind_funding(d,a,t);
 t:=clock_timestamp();
 if a.account_tag is null or a.paused or funding is null$b$);
 d:=replace(d,',"funding_mode":"single_use_no_rollover"','');
 d:=replace(d,'is distinct from a.cutoff','is distinct from (funding->>''axp_funding_cutoff'')::timestamptz');
 d:=replace(d,$a$    or a.cutoff>(((d->>'cycle_reset_date_only')::date-1)::timestamp at time zone 'UTC')$a$,
              $b$    or (funding->>'axp_funding_cutoff')::timestamptz>
              (((d->>'cycle_reset_date_only')::date-1)::timestamp at time zone 'UTC')$b$);
 d:=replace(d,'p_edition.valid_until,a.cutoff','p_edition.valid_until,(funding->>''axp_funding_cutoff'')::timestamptz');
 d:=replace(d,$a$   or to_timestamp((d->>'expires_at')::bigint)>=a.cutoff$a$,
              $b$   or to_timestamp((d->>'expires_at')::bigint)>=(funding->>'axp_funding_cutoff')::timestamptz$b$);
 d:=replace(d,' return d||jsonb_build_object',' return d||funding||jsonb_build_object');
 if position('funding:=smartcampus_private.axp_bind_funding' in d)=0 or position('return d||funding' in d)=0
 then raise exception using errcode='42501',message='axforge_bounded_overlay_mismatch'; end if;
 execute d;

 select pg_get_functiondef('smartcampus_private.mark_axforge_public(uuid,jsonb,text,int,int)'::regprocedure) into d;
 d:=replace(d,'+p_input+p_output>2700000','+p_input+p_output>(f->>''axp_gross_limit'')::bigint');
 d:=replace(d,$a$     output_hold,marked_at,launch_not_after,state)
   values(p_operation,r,a.account_tag,x.approval_sha,p_wire_sha,p_input,p_output,t,deadline,'marked');$a$,
 $b$     output_hold,marked_at,launch_not_after,state,funding_mode,aggregate_policy_sha)
   values(p_operation,r,a.account_tag,x.approval_sha,p_wire_sha,p_input,p_output,t,deadline,'marked',
          f->>'funding_mode',(f->>'aggregate_policy_sha')::smartcampus_private.axp_digest);$b$);
 if position('aggregate_policy_sha' in d)=0 or position('axp_gross_limit' in d)=0
 then raise exception using errcode='42501',message='axforge_bounded_overlay_mismatch'; end if;
 execute d;

 select q.prosrc,pg_get_functiondef(q.oid) into b,d from pg_proc q
  where q.oid='smartcampus_private.axp_current_mark(uuid,uuid,jsonb,text,text)'::regprocedure;
 if encode(sha256(convert_to(b,'UTF8')),'hex')<>'6cc7b12ba07db66cce1ad58eb95e0b059d996897d28a807ee26e4326a7784c06'
 then raise exception using errcode='42501',message='axforge_bounded_r5_preimage_mismatch'; end if;
 d:=replace(d,$a$    and q.state='marked' and q.account_tag=f->>'account_tag' for share;$a$,
              $b$    and q.state='marked' and q.account_tag=f->>'account_tag'
    and q.funding_mode=f->>'funding_mode'
    and q.aggregate_policy_sha is not distinct from f->>'aggregate_policy_sha' for share;$b$);
 if position('q.aggregate_policy_sha' in d)=0 then raise exception 'axforge_bounded_overlay_mismatch'; end if;
 execute d;

 select q.prosrc into b from pg_proc q
  where q.oid='smartcampus_private.axforge_public_admission_available(uuid,jsonb)'::regprocedure;
 if encode(sha256(convert_to(b,'UTF8')),'hex')<>'2c9443664440088fafab644ee92e0fef2eab5d849cb0a3575bf2f96ef9ccdc90'
 then raise exception using errcode='42501',message='axforge_bounded_r5_preimage_mismatch'; end if;
end
$overlay$;

create or replace function smartcampus_private.axp_account_unused(p_tag text)
returns boolean language sql volatile security invoker set search_path='' as $$
 select exists(select from smartcampus_private.axp_account a
      where a.singleton and a.account_tag=p_tag and not a.paused and a.cutoff>clock_timestamp() for share)
   and not exists(select from smartcampus_private.axp_turn t join smartcampus_private.assistant_operations o
        on (o.id,o.owner_key)=(t.operation_id,t.actor) where o.state='uncertain')
   and not exists(select from smartcampus_private.axp_charge c
        where c.account_tag=p_tag and c.state in ('marked','uncertain'))
   and (
     (not exists(select from smartcampus_private.axp_bounded_account)
      and not exists(select from smartcampus_private.axp_charge q where q.account_tag=p_tag))
    or exists(select from smartcampus_private.axp_bounded_account r where r.singleton
                and r.account_tag=p_tag and not r.paused and r.cutoff>clock_timestamp() for share)
   )
$$;

create or replace function smartcampus_private.axforge_public_admission_available(p_thread uuid,p_guard jsonb)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); e smartcampus_private.axp_edition%rowtype;
 f jsonb; a smartcampus_private.axp_account%rowtype; gross bigint;
begin
 if who is null then return false; end if;
 e:=smartcampus_private.axp_owned_edition(who,p_thread);
 f:=smartcampus_private.axp_guard(p_guard,e);
 if f is null or not smartcampus_private.axp_account_unused(f->>'account_tag')
    or not smartcampus_private.axp_other_native_writer_quiet()
 then return false; end if;
 select * into a from smartcampus_private.axp_account where singleton for share;
 select coalesce(sum(c.input_hold+c.output_hold),0) into gross
  from smartcampus_private.axp_charge c where c.account_tag=a.account_tag;
 return (f->>'axp_funding_cutoff')::timestamptz>clock_timestamp()
    and gross+greatest(a.outside_used,(f->>'outside_used_upper')::bigint)
           +greatest(a.outside_holds,(f->>'outside_holds_upper')::bigint)
           +case when f->>'funding_mode'='bounded_nonrenewing' then 897 else 385 end
           <= (f->>'axp_gross_limit')::bigint;
end
$$;

-- Only permanent owner-side pause for the new mode. Existing credential,
-- amount, dates, charge references, authority and pilot status never reset.
create function smartcampus_private.axp_pause_bounded() returns void
language sql volatile security invoker set search_path='' as $$
 update smartcampus_private.axp_bounded_account set paused=true where singleton
$$;
revoke all on function
 smartcampus_private.axp_bounded_anchor_insert(),smartcampus_private.axp_bounded_anchor_keep(),
 smartcampus_private.axp_bounded_limit(smartcampus_private.axp_bounded_account),
 smartcampus_private.axp_bind_funding(jsonb,smartcampus_private.axp_account,timestamptz),
 smartcampus_private.axp_gross_before_insert(),smartcampus_private.axp_pause_bounded(),
 smartcampus_private.axp_bounded_legacy_no_new_hold(),smartcampus_private.axp_bounded_legacy_fenced(),
 smartcampus_private.axp_bounded_old_gross(text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
commit;
