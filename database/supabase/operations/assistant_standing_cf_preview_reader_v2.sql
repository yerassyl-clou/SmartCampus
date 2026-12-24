-- Held Preview-only operator aggregate; cannot write any provider, scope, key
-- or user data. Install only after independently verifying isolated DB tenant.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $guard$
begin
 if current_setting('smartcampus.standing_cf_v2_preview_install_ref',true) is distinct from 'tuzspnktaesibhpecrzo'
   or to_regclass('smartcampus_private.preview_route_receipts') is null
   or to_regclass('smartcampus_private.production_admission') is not null
   or to_regrole('smartcampus_cf_day_v2_preview_reader') is not null
 then raise exception using errcode='42501',message='standing_v2_exact_preview_required';end if;
end $guard$;
create role smartcampus_cf_day_v2_preview_reader nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant usage on schema smartcampus_private to smartcampus_cf_day_v2_preview_reader;
create function smartcampus_private.read_standing_cf_preview_v2()
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare t timestamptz:=statement_timestamp(); d timestamptz:=date_trunc('day',t,'UTC');
 gross bigint; carry bigint; pending bigint; off boolean; expired boolean; data jsonb;
begin
 if current_setting('role',true) is distinct from 'smartcampus_cf_day_v2_preview_reader'
   or current_setting('transaction_isolation')<>'read committed'
   or current_setting('transaction_read_only')<>'on' then return null;end if;
 select coalesce(sum(a.reserved_units),0) into gross from smartcampus_private.assistant_usage_daily a
 where a.provider='cloudflare' and a.resource='neurons' and a.window_start=d;
 select coalesce(sum(greatest(a.reserved_units,coalesce(a.actual_units,0))),0) into carry
 from smartcampus_private.assistant_attempts a where a.provider='cloudflare'
 and a.dispatch_marked_at<d and (a.status in ('sending','uncertain') or a.actual_units is null
   or a.settled_at>=d or a.settled_at is null);
 select (select count(*) from smartcampus_private.assistant_operations where state in ('pending','sending'))
      +(select count(*) from smartcampus_private.assistant_attempts where status='sending')
      +(select count(*) from public.ai_usage_ledger where state in ('reserved','sending')) into pending;
 select coalesce((select rollout='off' from smartcampus_private.assistant_config where config_key=1),false) into off;
 select not exists(select from smartcampus_private.assistant_provider_policy
 where provider='cloudflare' and approved and valid_until>t) into expired;
 data:=jsonb_build_object('preview_ref','tuzspnktaesibhpecrzo','observed_at',floor(extract(epoch from t))::bigint,
    'window_start',floor(extract(epoch from d))::bigint,'preview_gross',gross,'preview_carry',carry,
    'preview_pending',pending,'preview_off',off,'preview_expired',expired);
 return data||jsonb_build_object('preview_receipt_sha256',encode(sha256(convert_to(data::text,'UTF8')),'hex'));
end $$;
revoke all on function smartcampus_private.read_standing_cf_preview_v2()
 from public,anon,authenticated,service_role,smartcampus_workspace_api,smartcampus_cf_day_v2_preview_reader;
grant execute on function smartcampus_private.read_standing_cf_preview_v2()
 to smartcampus_cf_day_v2_preview_reader;
commit;
