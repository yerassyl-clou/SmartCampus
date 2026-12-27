-- Install separately after account_lifecycle_held. Never opens admissions.
begin;
set local lock_timeout='3s';
do $guard$
begin
 if current_user <> 'postgres' or
    current_setting('smartcampus.account_worker_install',true) is distinct from 'account-worker-held-v1'
    or to_regprocedure('public.verify_account_cleanup_ready(uuid,uuid)') is null
    or to_regclass('smartcampus_private.account_lifecycle_jobs') is null
 then raise exception 'account_worker_preimage_required'; end if;
end $guard$;

-- Discovery only. Concurrent schedulers still contend on the original lease.
create function public.next_account_cleanup() returns uuid
language sql volatile security definer set search_path='' as $$
 select j.id from public.cleanup_jobs j
 join smartcampus_private.account_lifecycle_jobs a on a.job_id=j.id
 where current_setting('role',true)='service_role'
 and j.target_type='account' and j.owner_key=j.target_id
 and a.not_before<=clock_timestamp()
 and (j.state='pending'
      or (j.state='failed' and j.updated_at<=clock_timestamp()-interval '5 minutes')
      or (j.state='claimed' and j.lease_expires_at<=clock_timestamp()))
 order by j.updated_at,j.id limit 1
$$;

-- Revalidate the exact claimed owner and key before each external operation.
-- Missing objects after partial progress, or a lost Auth ACK, must not
-- trigger another destructive request. Completion still checks absence.
create function public.account_cleanup_step(p_job_id uuid, p_lease_token uuid,
 p_owner uuid, p_key text) returns text
language plpgsql volatile security definer set search_path='' as $$
begin
 if current_setting('role',true) is distinct from 'service_role' then
  raise exception using errcode='42501',message='trusted_service_required';
 end if;
 if not exists(select 1 from public.cleanup_jobs j
   join smartcampus_private.account_lifecycle_jobs a on a.job_id=j.id
   where j.id=p_job_id and j.owner_key=p_owner and j.target_type='account'
   and j.lease_token=p_lease_token and j.lease_expires_at>clock_timestamp()+interval '15 seconds'
   and a.not_before<=clock_timestamp() for update of j)
 then return 'hold'; end if;
 if p_key is null then
  if public.verify_account_cleanup_ready(p_job_id,p_lease_token) is not true then return 'hold'; end if;
  if exists(select from auth.users where id=p_owner) then return 'auth'; end if;
  return 'absent';
 end if;
 if public.verify_account_cleanup_scope(p_job_id,p_lease_token) is not true
    or not exists(select from public.cleanup_job_objects where job_id=p_job_id
      and bucket_id='smartcampus-documents' and object_key=p_key)
 then return 'hold'; end if;
 if exists(select from storage.objects where bucket_id='smartcampus-documents' and name=p_key)
 then return 'storage'; end if;
 return 'absent';
end $$;
revoke all on function public.next_account_cleanup(),public.account_cleanup_step(uuid,uuid,uuid,text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function public.next_account_cleanup(),public.account_cleanup_step(uuid,uuid,uuid,text)
 to service_role;
commit;
