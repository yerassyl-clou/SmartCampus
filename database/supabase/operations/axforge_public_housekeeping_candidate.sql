-- Exact 4b / R5 public AxForge-only cleanup. Owner operation, default-off.
-- Apply after R5 native and witnessed publication definitions, before arming.
-- No provider grant/notice/usage is seeded; canonical/gross holds never refund.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';

do $guard$
begin
 if current_setting('smartcampus.axforge_public_install_ref',true)
       is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.production_admission') is null
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or to_regprocedure('smartcampus_private.axforge_public_admission_available(uuid,jsonb)') is null
    or to_regprocedure('smartcampus_private.complete_axforge_public(uuid,uuid,uuid,jsonb,text,text,int,int,int)') is null
    or not exists(select from pg_index where
          indexrelid='smartcampus_private.axp_charge_account'::regclass and indisunique and indisvalid)
 then raise exception using errcode='42501',message='axforge_public_exact_r5_production_required'; end if;
end
$guard$;

-- Any trace, including a generic reserved or potentially sent attempt, is
-- deliberately *not* releaseable even if an RPC response was unobservable.
-- Helper is private; caller already holds shared assistant advisory lock.
create function smartcampus_private.axp_never_marked(
 p_operation uuid,p_actor uuid,p_workspace_key uuid)
returns boolean language sql volatile security invoker set search_path='' as $$
 select p_operation is not null and p_actor is not null and p_workspace_key is not null
  and not exists(select from smartcampus_private.axp_charge c where c.operation_id=p_operation)
  and not exists(select from smartcampus_private.assistant_attempts a where a.operation_id=p_operation)
  and not exists(select from smartcampus_personal.operation o where o.operation_id=p_operation)
  and not exists(select from smartcampus_personal.attempt a where a.operation_id=p_operation)
  and not exists(select from smartcampus_personal.mark_binding b where b.operation_id=p_operation)
  and not exists(select from public.ai_usage_ledger l where l.operation_id in (p_operation,p_workspace_key))
$$;

create function smartcampus_private.cancel_axforge_public_unmarked(p_operation uuid,p_guard jsonb)
returns text language plpgsql volatile security definer set search_path='' as $$
declare
 who uuid:=smartcampus_private.axp_actor(false);
 o smartcampus_private.assistant_operations%rowtype;
 x smartcampus_private.axp_turn%rowtype;
begin
 -- No positive recipient, issuer authorization or current approval is
 -- minted by cancellation. Strict role/actor/current application session,
 -- same original approved digest, and exact workspace pending record needed.
 if who is null or p_operation is null or jsonb_typeof(p_guard) is distinct from 'object'
    or p_guard->>'ref' is distinct from 'xfixvobhhzdvxajjwjlj'
    or p_guard->>'notice_sha' is distinct from '1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94'
 then return 'route_unverified'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select q.* into o from smartcampus_private.assistant_operations q where (q.id,q.owner_key)=(p_operation,who) for update;
 select q.* into x from smartcampus_private.axp_turn q where (q.operation_id,q.actor)=(p_operation,who) for share;
 if o.id is null or x.operation_id is null or x.approval_sha is distinct from p_guard->>'approval_sha'
    or o.notice_version is distinct from 'axforge-public-eea-pair-overnight-ram-v2'
 then return 'route_unverified'; end if;
 if o.first_sent_at is not null or o.message_id is not null
    or not smartcampus_private.axp_never_marked(p_operation,who,o.operation_key)
 then return 'send_pending'; end if;
 if o.state='cancelled' and o.error_class='axforge_public_pre_mark_cancelled' then return 'cancelled'; end if;
 if o.state<>'pending' then return 'send_pending'; end if;
 update smartcampus_private.workspace_requests r
 set result='{"assistant":true,"public_axforge":true,"state":"cancelled"}'::jsonb
 where (r.owner_key,r.operation_id,r.fingerprint)=(who,o.operation_key,o.request_fingerprint)
   and r.result @> '{"assistant":true,"pending":true,"public_axforge":true}'::jsonb;
 if not found then return 'send_pending'; end if;
 update smartcampus_private.assistant_operations q set state='cancelled',error_class='axforge_public_pre_mark_cancelled'
 where (q.id,q.owner_key)=(p_operation,who);
 return 'cancelled';
end
$$;

-- Existing generic sweeper authorizes/serializes before calling this helper.
-- It never releases reserved tokens, never sends, and never revives an op.
-- Classification is cautious when ledger relationships are damaged: retain
-- all evidence and make the operation uncertain, not falsely cancelled.
create function smartcampus_private.axp_sweep_expired(p_at timestamptz,p_limit int)
returns integer language plpgsql volatile security invoker set search_path='' as $$
declare
 row_op record;
 q smartcampus_private.axp_charge%rowtype;
 z record;
 state_value text;
 changed int:=0;
 n int:=0;
begin
 if p_at is null or not isfinite(p_at) or p_at>clock_timestamp()
    or p_limit is null or p_limit not between 1 and 50 then return 0; end if;
 for row_op in select o.* from smartcampus_private.assistant_operations o
    join smartcampus_private.axp_turn x on (x.operation_id,x.actor)=(o.id,o.owner_key)
    where o.state in ('pending','sending') and o.lease_until<=p_at
    order by o.lease_until,o.id limit p_limit for update of o skip locked
 loop
   select c.* into q from smartcampus_private.axp_charge c where c.operation_id=row_op.id for update;
   if row_op.state='pending' and row_op.first_sent_at is null and row_op.message_id is null
      and smartcampus_private.axp_never_marked(row_op.id,row_op.owner_key,row_op.operation_key)
   then state_value:='cancelled';
   else
     state_value:='uncertain';
     if q.state='marked' then
       update smartcampus_private.axp_charge c set state='uncertain',outcome='uncertain'
        where c.operation_id=row_op.id and c.state='marked';
     end if;
     -- Only this dedicated actor/ordinal/model. A missing/incompatible
     -- association is not manufactured or moved into a different provider.
     for z in select a.receipt from smartcampus_personal.attempt a
      where (a.actor,a.origin,a.operation_id,a.ordinal,a.provider,a.model,a.state)=
        (row_op.owner_key,'assistant',row_op.id,1,'axforge','qwen3.8-27b-nvfp4','marked')
        and (q.receipt is null or q.receipt=a.receipt)
      for update
     loop
       perform smartcampus_personal.settle(row_op.owner_key,'assistant',row_op.id,1,z.receipt,'uncertain');
     end loop;
   end if;
   update smartcampus_private.assistant_operations o set state=state_value,
     error_class=case when state_value='cancelled' then 'axforge_public_pre_mark_cancelled'
                      else 'axforge_public_expired_uncertain' end
    where (o.id,o.owner_key)=(row_op.id,row_op.owner_key);
   update smartcampus_private.workspace_requests r
    set result=jsonb_build_object('assistant',true,'public_axforge',true,'state',state_value)
    where (r.owner_key,r.operation_id,r.fingerprint)=(row_op.owner_key,row_op.operation_key,row_op.request_fingerprint)
      and r.result @> '{"assistant":true,"pending":true,"public_axforge":true}'::jsonb;
   changed:=changed+1;
 end loop;

 -- Accounting rows deliberately outlive an erased actor/source; update only
 -- the anonymous charge after the original bounded response grace. Preserve
 -- full reserve and reference, even when no current canonical row can exist.
 with orphans as (
  select c.operation_id from smartcampus_private.axp_charge c
  where c.state='marked' and c.launch_not_after+interval '60 seconds'<=p_at
    and not exists(select from smartcampus_private.assistant_operations o where o.id=c.operation_id)
  order by c.launch_not_after,c.operation_id limit greatest(p_limit-changed,0) for update skip locked
 )
 update smartcampus_private.axp_charge c set state='uncertain',outcome='uncertain'
 from orphans x where c.operation_id=x.operation_id and c.state='marked';
 get diagnostics n=ROW_COUNT;
 return changed+n;
end
$$;

-- Guard exact preimage: the generic provider behavior and its authorization,
-- locks, sweeper caps, ability to continue CF/Groq, and legacy revocation
-- remain unchanged. Process legacy first, and spend only the remainder of
-- its existing 50-row batch on separate scoped Ax reconciliation.
do $sweep_overlay$
declare d text; old_body text;
begin
 select p.prosrc,pg_get_functiondef(p.oid) into strict old_body,d from pg_proc p
  where p.oid='smartcampus_private.assistant_sweep()'::regprocedure;
 if encode(sha256(convert_to(old_body,'UTF8')),'hex') is distinct from
       'e0e073aec1ec8b3add19dcb9695055a2d5c06458f864c2b4af08d80f23ee1575'
    or cardinality(string_to_array(d,'    where state in (''pending'',''sending'') and lease_until<=at_time'))<>2
    or cardinality(string_to_array(d,'  if picked is null then return 0; end if;'))<>2
    or cardinality(string_to_array(d,'  return changed;'))<>2
 then raise exception using errcode='42501',message='axforge_public_sweep_preimage_mismatch'; end if;
 d:=replace(d,'    where state in (''pending'',''sending'') and lease_until<=at_time',
    E'    where state in (\'pending\',\'sending\') and lease_until<=at_time\n      and not exists(select from smartcampus_private.axp_turn z where z.operation_id=assistant_operations.id)');
 d:=replace(d,'  if picked is null then return 0; end if;',
    '  if picked is null then return smartcampus_private.axp_sweep_expired(at_time,50); end if;');
 d:=replace(d,'  return changed;',
    '  return changed+smartcampus_private.axp_sweep_expired(at_time,greatest(50-changed,0));');
 execute d;
end
$sweep_overlay$;

revoke all on function
 smartcampus_private.cancel_axforge_public_unmarked(uuid,jsonb),
 smartcampus_private.axp_never_marked(uuid,uuid,uuid),
 smartcampus_private.axp_sweep_expired(timestamptz,int)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.cancel_axforge_public_unmarked(uuid,jsonb) to smartcampus_workspace_api;
commit;
