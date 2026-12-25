-- Operator-reviewed candidate ONLY; never auto-applied / enabled. No Auth
-- administration role or credentials granted to the workspace/client.
-- Installation requires the current 007 cleanup preimage and managed Auth
-- session created_at semantics. The gate starts closed.
begin;
set local lock_timeout='3s';
do $install$
begin
 if current_user <> 'postgres'
   or current_setting('smartcampus.account_lifecycle_install',true) is distinct from 'account-lifecycle-held-v1'
   or not exists(select from pg_attribute where attrelid='auth.sessions'::regclass
       and attname='created_at' and not attisdropped
       and atttypid='timestamp with time zone'::regtype)
   or to_regprocedure('smartcampus_private.api_profile()') is null
 then raise exception 'account_lifecycle_preimage_required'; end if;
end $install$;

create table smartcampus_private.account_lifecycle_gate(
 singleton boolean primary key default true check(singleton),
 enabled boolean not null default false
);
insert into smartcampus_private.account_lifecycle_gate default values;
alter table smartcampus_private.account_lifecycle_gate enable row level security;
revoke all on smartcampus_private.account_lifecycle_gate from public,anon,authenticated,service_role,smartcampus_workspace_api;
-- No extra identity data: distinguish accepted newer account jobs from old
-- jobs with no fresh-session/budget proof. Removed with expiry of receipts.
create table smartcampus_private.account_lifecycle_jobs(
 job_id uuid primary key references public.cleanup_jobs(id) on delete cascade,
 -- Known settled personal/registration/upload windows expire before reuse of
 -- the same Google identity is possible. No identity or provider data here.
 not_before timestamptz not null check(isfinite(not_before))
);
alter table smartcampus_private.account_lifecycle_jobs enable row level security;
revoke all on smartcampus_private.account_lifecycle_jobs from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- Protected Preview may retain immutable, identity-linked QA receipts and
-- capsules. An old partial Groq permit overlay has no actor cascade either.
-- These schema identities are not approved for ordinary-account erasure:
-- disable admission / hold the worker, never alter an immutable audit row.
create function smartcampus_private.account_lifecycle_retention_safe()
returns boolean language sql stable security definer set search_path='' as $$
 select to_regclass('smartcampus_private.preview_route_receipts') is null
    and to_regclass('smartcampus_private.groq_preview_one_shot') is null
    and to_regclass('smartcampus_private.groq_preview_dispatch') is null
    and to_regclass('smartcampus_private.phase2_native_pdf_upload') is null
    and to_regclass('smartcampus_private.phase2_preview_axforge_policy') is null
    and to_regclass('smartcampus_private.phase2_preview_axforge_attempt') is null
    and to_regclass('smartcampus_private.workspace_adult_preview_s8_scope') is null
    and (to_regclass('smartcampus_private.ordinary_groq_payload_permits') is null
      or exists(select from pg_constraint c join pg_attribute a on a.attrelid=c.conrelid and a.attname='actor'
          join pg_attribute p on p.attrelid=c.confrelid and p.attname='owner_key'
          where c.conrelid=to_regclass('smartcampus_private.ordinary_groq_payload_permits')
          and c.confrelid='public.auth_profiles'::regclass and c.contype='f' and c.convalidated
          and c.confdeltype='c' and c.conkey=array[a.attnum] and c.confkey=array[p.attnum]))
$$;

create function smartcampus_private.account_lifecycle_mounted()
returns boolean language sql stable security definer set search_path='' as $$
 select current_setting('role',true)='smartcampus_workspace_api' and smartcampus_private.account_lifecycle_retention_safe() and exists(
   select from smartcampus_private.account_lifecycle_gate where singleton and enabled)
$$;

-- Capability is independent of recent reauthentication and base notice
-- consent. Existing verified adult/workspace identity is still mandatory.
-- Native production admission admits ordinary registered students without an
-- explicit launch roster row; the workspace status already proves identity.
create function smartcampus_private.account_lifecycle_available()
returns boolean language sql stable security definer set search_path='' as $$
 select smartcampus_private.account_lifecycle_mounted() and
    smartcampus_private.workspace_access_status()='active' and exists(
      select from public.auth_profiles p where p.owner_key=auth.uid()
        and p.account_status='active' and p.account_class='registered' and not p.is_admin
        and not exists(select from smartcampus_private.workspace_owner w where w.owner_key=p.owner_key)
        and not exists(select from public.operator_acl a where a.owner_key=p.owner_key)
        and not exists(select from smartcampus_private.launch_participants l where l.owner_key=p.owner_key and l.role<>'student'))
$$;

-- Signed session_id + server-created session, never a freshly refreshed JWT
-- iat, client clock, user metadata or a caller-provided identity.
create function smartcampus_private.account_lifecycle_fresh()
returns boolean language sql volatile security definer set search_path='' as $$
 select smartcampus_private.account_lifecycle_available() and exists(
   select from auth.sessions s where s.user_id=auth.uid()
    and s.id::text=auth.jwt()->>'session_id' and auth.jwt()->>'sub'=s.user_id::text
    and s.created_at between clock_timestamp()-interval '5 minutes' and clock_timestamp()
    and (s.not_after is null or s.not_after>clock_timestamp()))
$$;

-- Deny rather than release any potential spend. Known terminal personal
-- windows use the separate not_before fence below, not a refusal to accept
-- a privacy request. Shared provider gross/ledger rows are NEVER deleted.
-- Unknown/pending states are held regardless of age; operator reconciliation
-- of an expired worker / ambiguous charge is deliberately separate.
create function smartcampus_private.account_lifecycle_busy(p_actor uuid)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare found_hold boolean;
begin
 if p_actor is null then return true; end if;
 if exists(select from smartcampus_private.auto_chat_turns t where t.owner_key=p_actor
             and t.state in ('generating','uncertain'))
   or exists(select from smartcampus_private.assistant_operations o where o.owner_key=p_actor
             and o.state in ('pending','sending','uncertain'))
   or exists(select from smartcampus_private.assistant_attempts a
      join smartcampus_private.assistant_operations o on o.id=a.operation_id
      where o.owner_key=p_actor and (a.status in ('sending','uncertain')
       or (a.actual_units is null and not (a.status='rejected' and a.error_class is not distinct from 'not_dispatched'))))
   or exists(select from public.ai_usage_ledger a where a.actor_class='registered' and a.subject_key=p_actor
       and (a.state in ('reserved','sending','uncertain') or a.overage_status='pending'))
   or exists(select from public.upload_intents i where i.owner_key=p_actor and
        (i.status='processing' or (i.status in ('reserved','uploading') and i.expires_at>clock_timestamp())))
   or exists(select from public.cleanup_jobs j where j.owner_key=p_actor
        and j.target_type in ('course','document') and j.state<>'completed')
 then return true; end if;
 -- Optional held provider schemas: no table access is granted to callers;
 -- fixed query strings only, and an incompatible installed schema fails closed.
 if to_regclass('smartcampus_personal.operation') is not null then
   execute 'select exists(select from smartcampus_personal.attempt a where a.actor=$1 and a.state in (''marked'',''uncertain''))
       or exists(select from smartcampus_personal.operation o where o.actor=$1 and not exists(
          select from smartcampus_personal.attempt a where (a.actor,a.origin,a.operation_id)=(o.actor,o.origin,o.operation_id)))'
       into found_hold using p_actor;
   if found_hold is distinct from false then return true; end if;
 end if;
 if to_regclass('smartcampus_private.axp_charge') is not null then
   execute 'select exists(select from smartcampus_private.axp_charge a
          join smartcampus_private.assistant_operations o on o.id=a.operation_id
          where o.owner_key=$1 and a.state in (''marked'',''uncertain''))'
       into found_hold using p_actor;
   if found_hold is distinct from false then return true; end if;
 end if;
 if to_regclass('smartcampus_private.axforge_prod_period_charge') is not null then
   execute 'select exists(select from smartcampus_private.axforge_prod_period_charge a
       join smartcampus_private.assistant_operations o on o.id=a.operation
       where o.owner_key=$1 and a.status in (''held'',''marked'',''uncertain''))'
       into found_hold using p_actor;
   if found_hold is distinct from false then return true; end if;
 end if;
 if to_regclass('sc_gemini_main.egress') is not null then
   execute 'select exists(select from sc_gemini_main.egress e
          join smartcampus_private.auto_chat_turns t on t.id=e.turn
          where t.owner_key=$1 and e.phase in (''marked'',''claimed'',''unknown''))'
       into found_hold using p_actor;
   if found_hold is distinct from false then return true; end if;
 end if;
 return false;
end $$;

-- 48h exceeds every known personal minute/day window (Almaty, UTC and
-- Pacific). Keep the Auth identity/tombstoned profile until then so logout
-- cannot reset personal allowances by re-registering mid-window. The
-- immutable shared provider gross/financial accounting remains untouched.
-- Hosted same-Google-identity continuity still needs independent review.
create function smartcampus_private.account_lifecycle_not_before(p_actor uuid)
returns timestamptz language plpgsql volatile security definer set search_path='' as $$
declare latest timestamptz; extra timestamptz;
begin
 select max(stamp) into latest from (
   select first_sent_at as stamp from smartcampus_private.assistant_operations where owner_key=p_actor
   union all select greatest(a.sent_at,a.settled_at) from smartcampus_private.assistant_attempts a
       join smartcampus_private.assistant_operations o on o.id=a.operation_id where o.owner_key=p_actor
   union all select greatest(created_at,send_started_at,settled_at) from public.ai_usage_ledger
       where actor_class='registered' and subject_key=p_actor and state<>'rejected'
   union all select admitted_at from public.signup_admissions where identity_key=p_actor
   union all select admitted_at from public.upload_admission_receipts where owner_key=p_actor
   union all select started_at from public.upload_processing_attempts where owner_key=p_actor
 ) receipts;
 if to_regclass('smartcampus_personal.operation') is not null then
   execute 'select max(marked_at) from smartcampus_personal.operation where actor=$1' into extra using p_actor;
   latest:=greatest(latest,extra);
 end if;
 if to_regclass('smartcampus_private.axp_charge') is not null then
   execute 'select max(a.marked_at) from smartcampus_private.axp_charge a join smartcampus_private.assistant_operations o
          on o.id=a.operation_id where o.owner_key=$1' into extra using p_actor;
   latest:=greatest(latest,extra);
 end if;
 if to_regclass('smartcampus_private.axforge_prod_period_charge') is not null then
   execute 'select max(a.marked_at) from smartcampus_private.axforge_prod_period_charge a
       join smartcampus_private.assistant_operations o on o.id=a.operation where o.owner_key=$1'
       into extra using p_actor;
   latest:=greatest(latest,extra);
 end if;
 if to_regclass('sc_gemini_main.egress') is not null then
   execute 'select max(greatest(e.marked_at,e.settled_at)) from sc_gemini_main.egress e
          join smartcampus_private.auto_chat_turns t on t.id=e.turn where t.owner_key=$1' into extra using p_actor;
   latest:=greatest(latest,extra);
 end if;
 return coalesce(latest+interval '48 hours','-infinity'::timestamptz);
end $$;

-- Exact text-upload registration + canonical own key is the only supported
-- Storage provenance. Unknown legacy/orphan/foreign objects stay HOLD.
create function smartcampus_private.account_lifecycle_storage_safe(p_actor uuid)
returns boolean language sql stable security definer set search_path='' as $$
 select p_actor is not null and not exists(
   select from public.upload_intents i
   where i.owner_key=p_actor and not exists(
       select from smartcampus_private.text_uploads t where t.intent_id=i.id))
 and not exists(select from public.documents d where d.owner_key=p_actor and d.source_key is not null
   and not exists(select from public.upload_intents i join smartcampus_private.text_uploads t on t.intent_id=i.id
     where i.owner_key=d.owner_key and i.document_id=d.id and i.bucket_id=d.source_bucket and i.object_key=d.source_key))
 and not exists(select from public.upload_intents i where i.owner_key=p_actor and
    (i.bucket_id<>'smartcampus-documents' or i.object_key<>p_actor::text||'/'||i.course_id::text||'/'||
       i.document_id::text||'/'||i.id::text||case when i.media_type='application/pdf' then '.pdf' else '.docx' end
     or exists(select from public.documents d where d.source_bucket=i.bucket_id and d.source_key=i.object_key
                  and d.owner_key<>p_actor)))
 and not exists(select from storage.objects o where (o.owner_id::text=p_actor::text
    or left(o.name,length(p_actor::text)+1)=p_actor::text||'/') and not (
     coalesce(o.owner_id::text=p_actor::text,false) and exists(
       select from public.upload_intents i join smartcampus_private.text_uploads t on t.intent_id=i.id
       join storage.buckets b on b.id=i.bucket_id and not b.public
       where i.owner_key=p_actor and (i.bucket_id,i.object_key)=(o.bucket_id,o.name))))
$$;

create function smartcampus_private.account_lifecycle_preflight(p_target uuid,p_operation uuid)
returns timestamptz language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=auth.uid();
begin
 if not smartcampus_private.account_lifecycle_mounted() then
   raise exception using errcode='P0001',message='cleanup_unavailable'; end if;
 if p_target is distinct from who or p_operation is null or p_operation=who
    or p_operation='00000000-0000-0000-0000-000000000000'::uuid then
   raise exception using errcode='42501',message='student_required'; end if;
 -- Same owner lock used by the workspace API and native provider actors.
 perform 1 from public.auth_profiles p where p.owner_key=who for update;
 if not found or not smartcampus_private.account_lifecycle_available() then
   raise exception using errcode='42501',message='student_required'; end if;
 if not smartcampus_private.account_lifecycle_fresh() then
   raise exception using errcode='42501',message='reauthentication_required'; end if;
 if exists(select from smartcampus_private.workspace_requests r where r.owner_key=who and r.operation_id=p_operation)
  or exists(select from public.cleanup_jobs j where j.owner_key=who and j.operation_id=p_operation
           and (j.target_type<>'account' or j.target_id<>who)) then
   raise exception using errcode='23505',message='idempotency_conflict'; end if;
 -- Fence existing app-native meters while inspecting. These locks change no
 -- limits/counters. A contention/deadlock rolls back the whole request.
 perform pg_advisory_xact_lock(11706031,1);
 perform public.acquire_quota_lock('ai:admission:global');
 perform public.acquire_quota_lock('ai:dispatch:global');
 perform 1 from public.upload_intents i where i.owner_key=who for update;
 if not smartcampus_private.account_lifecycle_storage_safe(who) then
   raise exception using errcode='P0001',message='cleanup_unavailable'; end if;
 if smartcampus_private.account_lifecycle_busy(who) then
   raise exception using errcode='P0001',message='account_cleanup_busy'; end if;
 return greatest(clock_timestamp(),smartcampus_private.account_lifecycle_not_before(who));
end $$;

-- Exact existing procedure preimage: account-only additions, no change to
-- document/course behavior or grants. Reuse its tombstone, scrub, object
-- capture, cleanup job, completion receipt and idempotency transaction.
do $overlay$
declare d text;
 a constant text:=$a$  select * into v_existing
  from public.cleanup_jobs job$a$;
 b constant text:=$b$  if not public.current_user_has_active_consent() then$b$;
 c constant text:=$c$    update public.product_events event
    set owner_key = null, actor_class = 'automated', mode = 'ops',$c$;
 e constant text:=$e$  return query select v_job_id, 'pending'::text, true;$e$;
 f constant text:=$f$  v_job_id uuid;$f$;
begin
 select pg_get_functiondef('public.request_cleanup(text,uuid,uuid)'::regprocedure) into strict d;
 if length(d)-length(replace(d,a,''))<>length(a)
  or length(d)-length(replace(d,b,''))<>length(b)
  or length(d)-length(replace(d,c,''))<>length(c)
  or length(d)-length(replace(d,e,''))<>length(e)
  or length(d)-length(replace(d,f,''))<>length(f)
 then raise exception 'account_cleanup_preimage_mismatch'; end if;
 d:=replace(d,f,$f$  v_job_id uuid;
  v_account_not_before timestamptz;$f$);
 d:=replace(d,a,$a$  if p_target_type='account' then
    v_account_not_before:=smartcampus_private.account_lifecycle_preflight(p_target_id,p_operation_id);
  end if;
  select * into v_existing
  from public.cleanup_jobs job$a$);
 d:=replace(d,b,$b$  if p_target_type<>'account' and not public.current_user_has_active_consent() then$b$);
 d:=replace(d,c,$c$    -- Workspace tombstone is already written; revoke every current session
    -- and erase private per-account report projections, not aggregate values.
    delete from auth.sessions where user_id=v_owner_key;
    delete from smartcampus_private.report_accounts where account_id=v_owner_key;
    delete from public.metric_report_snapshot_accounts where owner_key=v_owner_key;
    update public.product_events event
    set owner_key = null, actor_class = 'automated', mode = 'ops',$c$);
 d:=replace(d,e,$e$  if p_target_type='account' then
    insert into smartcampus_private.account_lifecycle_jobs(job_id,not_before) values(v_job_id,v_account_not_before);
  end if;
  return query select v_job_id, 'pending'::text, true;$e$);
 execute d;
end $overlay$;

-- Service-only leased fence before any irreversible Storage adapter call.
-- New admission gate may be shut after acceptance; a safe accepted job must
-- remain retryable. Never permit a legacy/mismatched job to delete Auth.
create function public.verify_account_cleanup_scope(p_job_id uuid,p_lease_token uuid)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare j public.cleanup_jobs%rowtype;
begin
 if current_setting('role',true) is distinct from 'service_role' then
    raise exception using errcode='42501',message='trusted_service_required'; end if;
 select * into j from public.cleanup_jobs where id=p_job_id for update;
 if not found or not smartcampus_private.account_lifecycle_retention_safe()
    or j.target_type<>'account' or j.owner_key is null or j.owner_key<>j.target_id
    or j.state<>'claimed' or j.lease_token is distinct from p_lease_token or j.lease_expires_at<=clock_timestamp()
    or not exists(select from smartcampus_private.account_lifecycle_jobs a where a.job_id=j.id)
 then return false; end if;
 perform 1 from public.auth_profiles p where p.owner_key=j.owner_key for update;
 if exists(select from auth.users u where u.id=j.owner_key)
    and not exists(select from public.auth_profiles p where p.owner_key=j.owner_key and p.account_status='deleting')
 then return false; end if;
 if exists(select from public.auth_profiles p where p.owner_key=j.owner_key and p.account_status<>'deleting')
    or smartcampus_private.account_lifecycle_busy(j.owner_key)
    or not smartcampus_private.account_lifecycle_storage_safe(j.owner_key)
    or exists(select from storage.objects o where (o.owner_id::text=j.owner_key::text
          or left(o.name,length(j.owner_key::text)+1)=j.owner_key::text||'/')
          and not exists(select from public.cleanup_job_objects k where k.job_id=j.id
                      and (k.bucket_id,k.object_key)=(o.bucket_id,o.name)))
 then return false; end if;
 -- If Auth deletion was already committed on a previous attempt, its FK
 -- cascades may have removed the registration. Only positively verified
 -- absent keys are admissible in that case; no new object may be deleted.
 if exists(select from auth.users where id=j.owner_key) then
   if exists(select from public.cleanup_job_objects k where k.job_id=j.id and not exists(
      select from public.upload_intents i join smartcampus_private.text_uploads t on t.intent_id=i.id
      where i.owner_key=j.owner_key and (i.bucket_id,i.object_key)=(k.bucket_id,k.object_key))) then return false; end if;
 elsif exists(select from public.cleanup_job_objects k where k.job_id=j.id and k.verified_absent_at is null)
       or exists(select from storage.objects o where o.owner_id::text=j.owner_key::text
                or left(o.name,length(j.owner_key::text)+1)=j.owner_key::text||'/') then
   return false;
 end if;
 -- A new OAuth login against the still-deleting Auth identity has no
 -- workspace rights; revoke that session too on each trusted worker claim.
 delete from auth.sessions where user_id=j.owner_key;
 return true;
end $$;

create function public.verify_account_cleanup_ready(p_job_id uuid,p_lease_token uuid)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare j public.cleanup_jobs%rowtype;
begin
 if not public.verify_account_cleanup_scope(p_job_id,p_lease_token) then return false; end if;
 select * into strict j from public.cleanup_jobs where id=p_job_id for update;
 if not exists(select from smartcampus_private.account_lifecycle_jobs a where a.job_id=j.id and a.not_before<=clock_timestamp())
   or smartcampus_private.account_lifecycle_not_before(j.owner_key)>clock_timestamp()
   or exists(select from public.cleanup_job_objects o where o.job_id=j.id and o.verified_absent_at is null)
   or exists(select from storage.objects o where o.owner_id::text=j.owner_key::text
            or left(o.name,length(j.owner_key::text)+1)=j.owner_key::text||'/') then return false; end if;
 return true;
end $$;

revoke all on function smartcampus_private.account_lifecycle_retention_safe(),smartcampus_private.account_lifecycle_mounted(),
 smartcampus_private.account_lifecycle_available(),smartcampus_private.account_lifecycle_fresh(),
 smartcampus_private.account_lifecycle_busy(uuid),smartcampus_private.account_lifecycle_storage_safe(uuid),
 smartcampus_private.account_lifecycle_not_before(uuid),
 smartcampus_private.account_lifecycle_preflight(uuid,uuid),public.verify_account_cleanup_scope(uuid,uuid),
 public.verify_account_cleanup_ready(uuid,uuid)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.account_lifecycle_mounted(),
 smartcampus_private.account_lifecycle_available() to smartcampus_workspace_api;
grant execute on function public.verify_account_cleanup_scope(uuid,uuid),public.verify_account_cleanup_ready(uuid,uuid) to service_role;
commit;
