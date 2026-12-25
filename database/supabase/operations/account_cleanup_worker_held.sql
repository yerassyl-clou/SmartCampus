-- Separate, dormant #140 worker candidate. Not a migration or deployment.
-- Install only after owner verifies exact intended project and #140 preimages.
-- No authority rows, credential changes, app admission or worker activation.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';

-- Pin the actual #140 native cleanup procedures, not merely their names.
create function smartcampus_private.account_cleanup_worker_preimages()
returns boolean language sql stable set search_path='' as $$
 select not exists(select from (values
 ('public.claim_cleanup(uuid,uuid,integer)','9f19fe5c0586be16e81e458a8af932f6559869fe13808ac7d266c7f60ee2ec70','search_path=pg_catalog, public'),
 ('public.verify_cleanup_storage(uuid,uuid)','5fd1bf7a1a356a12c9ac4f2c87d15670ea750867d37aaef6dda6c296a0633b19','search_path=pg_catalog, public, storage'),
 ('public.complete_cleanup(uuid,uuid)','fe51ce3beba12d3db46ec3c88e86cee4ffc6cc7f56812b43d966beb88ae5bb9c','search_path=pg_catalog, public, storage, auth'),
 ('public.fail_cleanup(uuid,uuid,text)','010eede2d96cf47dff842041bb28c3b884fbe52374c0a3e85a49b887c8c77ffc','search_path=pg_catalog, public'),
 ('public.verify_account_cleanup_scope(uuid,uuid)','e5c9902ff1adcc8cafa6d95cb8b0a69e4cd6f7530963218617556e39077fa04b','search_path=""'),
 ('public.verify_account_cleanup_ready(uuid,uuid)','c99ebf19f705577f4444db4da941cadc2cf520d7134a33b4f0fea9aeb736b6a6','search_path=""'),
 ('smartcampus_private.account_lifecycle_retention_safe()','0612bb16d606a747580aa7d0342c999d56f27a6472f33a320adff225772c1fba','search_path=""'),
 ('smartcampus_private.account_lifecycle_not_before(uuid)','4a4fb6723afb5d36a71248297ea5634d956161071ace41361c2f36b103b5b70e','search_path=""'),
 ('smartcampus_private.account_lifecycle_busy(uuid)','85005dc3a17474660742ad3aed31d6eb0c5e73b0aab2a38f61e3d48e83339053','search_path=""'),
 ('smartcampus_private.account_lifecycle_storage_safe(uuid)','212d7c28b33d67161e5b0afb65c3314945e9e25e45c3bfdb952524de8128f4c9','search_path=""')
 ) as v(signature,digest,config) where not exists(select from pg_proc p
   where p.oid=to_regprocedure(v.signature) and pg_get_userbyid(p.proowner)='postgres'
     and p.prokind='f' and p.prosecdef and p.proconfig=array[v.config]
     and p.provolatile=case when v.signature in ('smartcampus_private.account_lifecycle_retention_safe()',
       'smartcampus_private.account_lifecycle_storage_safe(uuid)') then 's'::"char" else 'v'::"char" end
     and encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')=v.digest))
$$;
revoke all on function smartcampus_private.account_cleanup_worker_preimages() from public,anon,authenticated,service_role,smartcampus_workspace_api;

do $guard$
begin
 if current_user<>'postgres'
   or current_setting('smartcampus.account_cleanup_worker_install',true) is distinct from 'account-cleanup-worker-held-v1'
   or current_setting('smartcampus.account_cleanup_worker_project_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
   or to_regclass('smartcampus_private.production_admission') is null
   or to_regclass('smartcampus_private.account_lifecycle_jobs') is null
   or smartcampus_private.account_cleanup_worker_preimages() is distinct from true
 then raise exception 'account_worker_preimage_required'; end if;
 if not exists(select from smartcampus_private.production_admission where singleton
       and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or smartcampus_private.account_lifecycle_retention_safe() is distinct from true
 then raise exception 'account_worker_project_required'; end if;
end $guard$;

-- An exact operator-approved worker/release witness, absent by default.
-- Separate from account admission: pausing new deletion requests must not
-- revive/touch already accepted accounts. No UI or API reads this table.
create table smartcampus_private.account_cleanup_worker_authority(
 singleton boolean primary key default true check(singleton),
 project_ref text not null check(project_ref='xfixvobhhzdvxajjwjlj'),
 release_sha text not null check(release_sha collate "C" ~ '^[a-f0-9]{40}$' and release_sha<>repeat('0',40)),
 worker_pin text not null check(worker_pin collate "C" ~ '^[a-f0-9]{64}$' and worker_pin<>repeat('0',64)),
 approval_pin text not null check(approval_pin collate "C" ~ '^[a-f0-9]{64}$' and approval_pin<>repeat('0',64)),
 enabled boolean not null default false,
 approved_at timestamptz not null check(isfinite(approved_at)),
 valid_until timestamptz not null check(valid_until>approved_at and valid_until<=approved_at+interval '24 hours')
);
alter table smartcampus_private.account_cleanup_worker_authority enable row level security;
revoke all on smartcampus_private.account_cleanup_worker_authority from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- One irreversible API attempt per exact target, after positive native
-- admission. An unknown ACK is retained even across lease expiry. An exact
-- native absence allows continuation, but a still-present mark never grants
-- a second automatic DELETE. No raw owner/key/object/credential is retained.
create table smartcampus_private.account_cleanup_worker_attempts(
 job_id uuid not null references public.cleanup_jobs(id) on delete cascade,
 stage text not null check(stage in ('storage','auth')),
 slot text not null check(slot collate "C" ~ '^[a-f0-9]{64}$'),
 attempt_token uuid not null unique check(attempt_token<>'00000000-0000-0000-0000-000000000000'::uuid),
 marked_at timestamptz not null default clock_timestamp(),
 primary key(job_id,stage,slot)
);
alter table smartcampus_private.account_cleanup_worker_attempts enable row level security;
revoke all on smartcampus_private.account_cleanup_worker_attempts from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- Never reveal authority pins or credential diagnostics to a caller. The
-- service-only positive witness must be current and project/release exact.
create function smartcampus_private.account_cleanup_worker_authorized(
 p_project_ref text,p_release_sha text,p_worker_pin text,p_approval_pin text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
begin
 if current_setting('role',true) is distinct from 'service_role'
   or p_project_ref is distinct from 'xfixvobhhzdvxajjwjlj'
   or smartcampus_private.account_cleanup_worker_preimages() is distinct from true
   or smartcampus_private.account_lifecycle_retention_safe() is distinct from true
 then return false; end if;
 perform 1 from smartcampus_private.production_admission where singleton
     and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1' for share;
 if not found then return false; end if;
 perform 1 from smartcampus_private.account_cleanup_worker_authority where singleton and enabled
   and (project_ref,release_sha,worker_pin,approval_pin)=(p_project_ref,p_release_sha,p_worker_pin,p_approval_pin)
   and approved_at<=clock_timestamp() and valid_until>clock_timestamp()+interval '20 seconds' for share;
 return found;
end $$;
revoke all on function smartcampus_private.account_cleanup_worker_authorized(text,text,text,text) from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- Select exactly one due #140 account job, never accept owner or target IDs
-- from the worker's caller. The subsequent existing lease claim is atomic;
-- races may fail, but cannot cause a second physical attempt.
create function public.account_cleanup_worker_next(
 p_project_ref text,p_release_sha text,p_worker_pin text,p_approval_pin text)
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare job uuid;
begin
 if current_setting('role',true) is distinct from 'service_role' then
   raise exception using errcode='42501',message='trusted_service_required'; end if;
 if smartcampus_private.account_cleanup_worker_authorized(p_project_ref,p_release_sha,p_worker_pin,p_approval_pin) is distinct from true
 then return jsonb_build_object('status','held'); end if;
 select j.id into job from public.cleanup_jobs j join smartcampus_private.account_lifecycle_jobs a on a.job_id=j.id
 where j.target_type='account' and j.owner_key is not null and j.target_id=j.owner_key
   and a.not_before<=clock_timestamp()
   and (j.state in ('pending','failed') or (j.state='claimed' and j.lease_expires_at<=clock_timestamp()))
   and smartcampus_private.account_lifecycle_not_before(j.owner_key)<=clock_timestamp()
   and smartcampus_private.account_lifecycle_busy(j.owner_key) is false
   and (not exists(select from auth.users u where u.id=j.owner_key)
        or exists(select from public.auth_profiles p where p.owner_key=j.owner_key and p.account_status='deleting'))
 order by j.updated_at,j.id limit 1;
 if not found then return jsonb_build_object('status','empty'); end if;
 return jsonb_build_object('status','selected','job_id',job);
end $$;

-- Positive same-project/worker/lease proof before *every* stage. The public
-- RPCs are service_role-only, not app API routes. Only the marked job and
-- its registered exact object are admissible; no arbitrary Auth user input.
create function public.account_cleanup_worker_probe(
 p_project_ref text,p_release_sha text,p_worker_pin text,p_approval_pin text,
 p_job_id uuid,p_stage text,p_lease_token uuid,p_bucket text,p_object_key text,p_attempt_token uuid)
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare j public.cleanup_jobs%rowtype; slot_pin text; marked uuid; present boolean;
 denied constant jsonb:='{"status":"held"}'::jsonb;
begin
 if current_setting('role',true) is distinct from 'service_role' then
   raise exception using errcode='42501',message='trusted_service_required'; end if;
 if smartcampus_private.account_cleanup_worker_authorized(p_project_ref,p_release_sha,p_worker_pin,p_approval_pin) is distinct from true
    or p_job_id is null or p_job_id='00000000-0000-0000-0000-000000000000'::uuid
    or p_lease_token='00000000-0000-0000-0000-000000000000'::uuid
    or p_stage is null or p_stage not in ('claim','lease','storage','auth','complete')
    or (p_stage='claim') is distinct from (p_lease_token is null)
    or (p_stage in ('storage','auth')) is distinct from (p_attempt_token is not null)
    or p_attempt_token='00000000-0000-0000-0000-000000000000'::uuid
    or (p_stage='storage' and (p_bucket is null or p_object_key is null))
    or (p_stage<>'storage' and (p_bucket is not null or p_object_key is not null))
 then return denied; end if;
 select * into j from public.cleanup_jobs where id=p_job_id for update;
 if not found or j.target_type<>'account' or j.owner_key is null or j.target_id is distinct from j.owner_key
   or not exists(select from smartcampus_private.account_lifecycle_jobs a where a.job_id=j.id and a.not_before<=clock_timestamp())
   or smartcampus_private.account_lifecycle_not_before(j.owner_key)>clock_timestamp()
 then return denied; end if;
 if p_stage='claim' then
   if not (j.state in ('pending','failed') or (j.state='claimed' and j.lease_expires_at<=clock_timestamp()))
      or smartcampus_private.account_lifecycle_busy(j.owner_key) is distinct from false
      or (exists(select from auth.users u where u.id=j.owner_key) and not exists(
         select from public.auth_profiles p where p.owner_key=j.owner_key and p.account_status='deleting'))
   then return denied; end if;
   return jsonb_build_object('status','ready','owner',j.owner_key);
 end if;
 if j.state<>'claimed' or j.lease_token is distinct from p_lease_token
    or j.lease_expires_at<=clock_timestamp() then return denied; end if;
 if p_stage='lease' then return jsonb_build_object('status','ready','owner',j.owner_key); end if;
 -- Real transport remains out of scope: minimum native slack is 20s; any
 -- future wire must additionally have a proven bounded physical deadline.
 if j.lease_expires_at<=clock_timestamp()+interval '20 seconds' then return denied; end if;
 if p_stage='storage' then
   if p_bucket is distinct from 'smartcampus-documents'
     or p_object_key collate "C" !~ ('^'||j.owner_key::text||'/[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}/[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}/[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}\.(pdf|docx)$')
     or not exists(select from public.cleanup_job_objects k where k.job_id=j.id and (k.bucket_id,k.object_key)=(p_bucket,p_object_key))
     or public.verify_account_cleanup_scope(j.id,p_lease_token) is distinct from true
   then return denied; end if;
   select exists(select from storage.objects o where (o.bucket_id,o.name)=(p_bucket,p_object_key)) into present;
   if present and not exists(select from storage.objects o where (o.bucket_id,o.name)=(p_bucket,p_object_key)
       and o.owner_id::text=j.owner_key::text) then return denied; end if;
   slot_pin:=encode(sha256(convert_to(j.id::text,'UTF8')||decode('00','hex')||convert_to(p_bucket,'UTF8')||decode('00','hex')||convert_to(p_object_key,'UTF8')),'hex');
 else
   if public.verify_account_cleanup_ready(j.id,p_lease_token) is distinct from true then return denied; end if;
   select exists(select from auth.users u where u.id=j.owner_key) into present;
   if p_stage='complete' then
     if present or exists(select from auth.sessions s where s.user_id=j.owner_key) then return denied; end if;
     return jsonb_build_object('status','ready','owner',j.owner_key);
   end if;
   slot_pin:=encode(sha256(convert_to(j.id::text||':auth','UTF8')),'hex');
 end if;
 -- A previous ambiguous call may have removed the item; prove exact current
 -- absence without any further DELETE. A previous mark + presence = HOLD.
 if not present then return jsonb_build_object('status','absent','owner',j.owner_key); end if;
 if j.lease_expires_at<=clock_timestamp()+interval '20 seconds'
    or smartcampus_private.account_cleanup_worker_authorized(p_project_ref,p_release_sha,p_worker_pin,p_approval_pin) is distinct from true
 then return denied; end if;
 insert into smartcampus_private.account_cleanup_worker_attempts(job_id,stage,slot,attempt_token)
 values(j.id,p_stage,slot_pin,p_attempt_token) on conflict do nothing returning attempt_token into marked;
 if marked is distinct from p_attempt_token then return denied; end if;
 return jsonb_build_object('status','marked','owner',j.owner_key,'attempt_token',marked);
end $$;

-- Clear job-salted attempt pins with terminal scrub, not at failure or lease
-- expiry. The existing receipt retains its own non-identifying evidence.
create function smartcampus_private.account_cleanup_worker_scrub()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if new.target_type='account' and old.state<>'completed' and new.state='completed' then
   delete from smartcampus_private.account_cleanup_worker_attempts where job_id=new.id;
 end if;
 return new;
end $$;
revoke all on function smartcampus_private.account_cleanup_worker_scrub() from public,anon,authenticated,service_role,smartcampus_workspace_api;
create trigger account_cleanup_worker_scrub after update of state on public.cleanup_jobs
 for each row execute function smartcampus_private.account_cleanup_worker_scrub();
revoke all on function public.account_cleanup_worker_next(text,text,text,text),
 public.account_cleanup_worker_probe(text,text,text,text,uuid,text,uuid,text,text,uuid)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function public.account_cleanup_worker_next(text,text,text,text),
 public.account_cleanup_worker_probe(text,text,text,text,uuid,text,uuid,text,text,uuid) to service_role;
commit;
