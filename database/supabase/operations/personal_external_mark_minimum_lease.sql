-- Exact b7fbe release candidate owner-forward operation, no activation.
-- Existing Preview/Production mark functions remain ABI- and ACL-identical.
-- This never extends any native UTC, provider, or signed authorization limit.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
do $check$
declare x record; r text:=current_setting('smartcampus.personal_mark_lease_install_ref',true);
begin
 if r is null or r not in ('xfixvobhhzdvxajjwjlj','tuzspnktaesibhpecrzo')
    or (r='xfixvobhhzdvxajjwjlj' and
        (to_regclass('smartcampus_private.production_admission') is null
         or to_regclass('smartcampus_private.preview_route_receipts') is not null))
    or (r='tuzspnktaesibhpecrzo' and
        (to_regclass('smartcampus_private.preview_route_receipts') is null
         or to_regclass('smartcampus_private.production_admission') is not null))
 then raise exception using errcode='42501',message='personal_mark_lease_exact_workspace_required'; end if;
 if r='xfixvobhhzdvxajjwjlj' then
   if not exists(select from smartcampus_private.production_admission
       where singleton and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
   then raise exception using errcode='42501',message='personal_mark_lease_exact_workspace_required'; end if;
 end if;
 for x in select * from (values
 ('smartcampus_private.assistant_mark_with_personal(uuid,text,text,text,text,text,text,bigint,bigint,bigint)','99c7454de9e4ea54c6a2fb3913f087039fb1ab32c1b0da76fc62854b0e7b79e8'),
 ('smartcampus_private.ordinary_begin_with_personal(uuid)','0dfc13298f614dd6ab4ffa928444d4a3634e08b27ca87dbdd3d8d50ebb863389')
 ) v(sig,sha) loop
   if (select encode(sha256(convert_to(p.prosrc,'UTF8')),'hex') from pg_proc p
       where p.oid=to_regprocedure(x.sig)) is distinct from x.sha
   then raise exception using errcode='42501',message='personal_mark_lease_preimage_mismatch'; end if;
 end loop;
end
$check$;

create or replace function smartcampus_private.assistant_mark_with_personal(
  p_operation uuid,p_provider text,p_notice text,p_source text,
  p_deployment text,p_sha text,p_ref text,p_issue bigint,p_revoke bigint,p_proof_expires bigint
)
returns table(result text,launch_not_after timestamptz)
language plpgsql security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
  v_outcome text;
  o smartcampus_private.assistant_operations%rowtype;
  a smartcampus_private.assistant_attempts%rowtype;
  v_marker record;
  v_deadline timestamptz;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and v_actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_provider is distinct from 'cloudflare' or p_issue is null or p_revoke is null then
    return query select 'route_unverified'::text,null::timestamptz; return;
  end if;
  begin
    v_outcome:=smartcampus_private.assistant_mark_external_dispatch(p_operation,p_provider,p_notice,p_source);
    if v_outcome is distinct from 'ok' then return query select v_outcome,null::timestamptz; return; end if;
    if not smartcampus_personal.require_release(p_provider,p_deployment,p_sha,p_ref,p_issue,p_revoke,p_proof_expires) then
      raise exception using errcode='PZ001',message='assistant_disabled';
    end if;
    select * into strict o from smartcampus_private.assistant_operations op
      where op.id=p_operation and op.owner_key=v_actor;
    select * into strict a from smartcampus_private.assistant_attempts ar
      where ar.operation_id=o.id and ar.provider=p_provider and ar.dispatch_marked_at is not null;
    if a.model<>'@cf/zai-org/glm-4.7-flash' or o.routing_policy_version<>1 or exists(
      select from smartcampus_private.assistant_attempts x
      where x.operation_id=o.id and x.attempt_no<>a.attempt_no and x.dispatch_marked_at is not null
    ) then raise exception using errcode='PZ001',message='operation_conflict'; end if;
    select * into v_marker from smartcampus_personal.mark(v_actor,'assistant',o.id,1,
      gen_random_uuid(),a.provider,a.model,false);
    if v_marker.result is distinct from 'newly_marked' then
      raise exception using errcode='PZ001',message=coalesce(v_marker.result,'operation_conflict');
    end if;
    v_deadline:=least(v_marker.launch_not_after,
      (select valid_until from smartcampus_personal.activation where singleton),
      date_trunc('minute',a.dispatch_marked_at,'UTC')+interval '1 minute',
      (select p.valid_until from smartcampus_private.assistant_provider_policy p
       where (p.provider,p.model,p.quota_scope)=(a.provider,a.model,a.quota_scope)),
      to_timestamp(p_proof_expires));
    -- Refuse in this wrapper's subtransaction, not after durable commit.
    -- Both the provider timestamp and canonical mark roll back together.
    if v_deadline is null or v_deadline < clock_timestamp()+interval '3 seconds' then
      raise exception using errcode='PZ001',message='personal_window_refresh';
    end if;
    insert into smartcampus_personal.mark_binding values('assistant',o.id,a.attempt_no,a.dispatch_marked_at,v_actor,1);
    return query select 'newly_marked'::text,v_deadline;
  exception when sqlstate 'PZ001' then return query select sqlerrm,null::timestamptz;
  end;
end
$$;

create or replace function smartcampus_private.ordinary_begin_with_personal(p_operation uuid)
returns table(result text,launch_not_after timestamptz)
language plpgsql security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
  v_marker record;
  ledger public.ai_usage_ledger%rowtype;
  v_deadline timestamptz;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
    and v_actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  begin
    if smartcampus_private.begin_ai_send(p_operation) is distinct from true then
      return query select 'operation_conflict'::text,null::timestamptz; return;
    end if;
    if not exists(select from smartcampus_private.ordinary_groq_policy p
         where p.singleton and smartcampus_private.ordinary_groq_writer_ready(p))
       or not smartcampus_personal.require_release('groq',current_setting('smartcampus.groq_deployment_id',true),
            current_setting('smartcampus.groq_git_sha',true),current_setting('smartcampus.groq_production_ref',true),
            case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
              then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
            case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
              then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
            case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
              then current_setting('smartcampus.personal_expires_epoch',true)::bigint end) then
      raise exception using errcode='PZ001',message='provider_unavailable';
    end if;
    select * into strict ledger from public.ai_usage_ledger l where l.operation_id=p_operation
      and l.subject_key=v_actor and l.actor_class='registered' and l.state='sending' and l.send_started_at is not null;
    select * into v_marker from smartcampus_personal.mark(v_actor,'ordinary',p_operation,1,p_operation,
      'groq','openai/gpt-oss-20b',false);
    if v_marker.result is distinct from 'newly_marked' then
      raise exception using errcode='PZ001',message=coalesce(v_marker.result,'operation_conflict');
    end if;
    v_deadline:=least(v_marker.launch_not_after,
      (select valid_until from smartcampus_personal.activation where singleton),
      (select valid_until from smartcampus_private.ordinary_groq_policy where singleton),
      to_timestamp(current_setting('smartcampus.personal_expires_epoch',true)::bigint));
    -- Refuse in this wrapper's subtransaction, not after durable commit.
    -- Both the provider timestamp and canonical mark roll back together.
    if v_deadline is null or v_deadline < clock_timestamp()+interval '3 seconds' then
      raise exception using errcode='PZ001',message='personal_window_refresh';
    end if;
    insert into smartcampus_personal.mark_binding values('ordinary',p_operation,1,ledger.send_started_at,v_actor,1);
    return query select 'newly_marked'::text,v_deadline;
  exception when sqlstate 'PZ001' then return query select sqlerrm,null::timestamptz;
  end;
end
$$;

-- CREATE OR REPLACE preserves the existing exact function ACL and grants.
commit;
