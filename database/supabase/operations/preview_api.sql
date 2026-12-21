-- Operator-run once, only for the dedicated protected Preview, after migrations.
-- A separate NOINHERIT LOGIN with no other memberships assumes this group per transaction.
-- No database passwords, table ownership, Auth/Storage writes, DDL or service_role membership.
begin;
set local lock_timeout='3s';
create role smartcampus_workspace_api nologin noinherit;
grant execute on function smartcampus_private.settle_processing_cpu(uuid,uuid,integer) to smartcampus_workspace_api;
grant execute on function smartcampus_private.start_syllabus_chat() to smartcampus_workspace_api;
grant execute on function smartcampus_private.chat_usage(),smartcampus_private.start_chat() to smartcampus_workspace_api;
grant usage on schema public, smartcampus_private, auth to smartcampus_workspace_api;
grant execute on function auth.uid(), auth.jwt(), public.workspace_session_access(),
  smartcampus_private.workspace_access_status(), public.current_user_has_active_consent(),
  public.current_verified_producer_release(), public.create_owned_document(uuid,text),
  public.create_document_upload_intent(uuid,uuid,uuid,text,text,bigint),
  public.read_context(uuid,text,integer), public.request_cleanup(text,uuid,uuid),
  public.create_metric_report_snapshot(uuid,text,timestamptz,timestamptz,timestamptz,text,text,text,timestamptz),
  public.summarize(uuid) to smartcampus_workspace_api;

create function smartcampus_private.api_operator() returns boolean
language sql stable security definer set search_path='' as $$
  select public.current_user_has_active_consent() and exists (
    select from public.operator_acl a join public.auth_profiles p using(owner_key)
    where p.owner_key=auth.uid() and p.is_admin and p.account_status='active'
      and a.active and a.revoked_at is null and (a.expires_at is null or a.expires_at>statement_timestamp()))
$$;
create function smartcampus_private.api_profile()
returns table(consent_version text,declined_version text,current_version text,admin boolean)
language sql security definer set search_path='' as $$
  select p.consent_version, p.declined_version, c.current_version, p.is_admin and exists (
    select from public.operator_acl a where a.owner_key=p.owner_key and a.active and a.revoked_at is null
      and (a.expires_at is null or a.expires_at>statement_timestamp()))
  from public.auth_profiles p join public.consent_policy c on c.policy_key=1 join auth.users u on u.id=p.owner_key
  where p.owner_key=auth.uid() and p.account_status='active' and u.email_confirmed_at<=statement_timestamp()
    and u.deleted_at is null and (u.banned_until is null or u.banned_until<=statement_timestamp())
    and smartcampus_private.workspace_access_status()='active'
  for update of p for share of c
$$;
revoke all on function smartcampus_private.api_operator(),smartcampus_private.api_profile()
  from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.api_operator(),smartcampus_private.api_profile()
  to smartcampus_workspace_api;
create view smartcampus_private.api_accounts with(security_barrier=true) as
  select id,email_confirmed_at,deleted_at from auth.users
  where (id=auth.uid() and public.current_user_has_active_consent()) or smartcampus_private.api_operator();
revoke all on smartcampus_private.api_accounts from public,anon,authenticated,service_role;
grant select on smartcampus_private.api_accounts to smartcampus_workspace_api;

grant select(owner_key,account_class,account_status,is_admin),update(verified_consent,consent_version,
  consent_accepted_at,declined_version,updated_at) on public.auth_profiles to smartcampus_workspace_api;
create policy api_profile_read on public.auth_profiles for select to smartcampus_workspace_api
  using ((owner_key=auth.uid() and smartcampus_private.workspace_access_status()='active')
          or smartcampus_private.api_operator());
create policy api_profile_consent on public.auth_profiles for update to smartcampus_workspace_api
  using (owner_key=auth.uid() and smartcampus_private.workspace_access_status()='active')
  with check (owner_key=auth.uid() and account_status='active');
grant select,insert(owner_key,title),update(title) on public.courses to smartcampus_workspace_api;
grant select,update(is_syllabus) on public.documents to smartcampus_workspace_api;
grant select,insert(owner_key,course_id,title,due_on,origin,source_document_id,source_locator),
  update(title,due_on,status,completed_at,deleted_at) on public.deadlines to smartcampus_workspace_api;
grant select,insert(owner_key,thread_id,role,content,locale,answer_kind,citation_count) on public.messages to smartcampus_workspace_api;
grant select,insert on public.message_citations,public.candidate_decisions to smartcampus_workspace_api;
grant select,insert(owner_key,course_id,title),update(title) on public.threads to smartcampus_workspace_api;
grant select,update(locator) on public.document_chunks to smartcampus_workspace_api;
grant select,update(updated_at) on public.upload_intents to smartcampus_workspace_api;
-- PostgreSQL requires UPDATE on at least one column for FOR SHARE / FOR UPDATE.
-- No UPDATE policy permitting a new row on the three lock-only tables.
do $$
declare t text;
begin
  foreach t in array array['courses','deadlines','documents','threads','messages','message_citations',
                           'candidate_decisions','document_chunks','upload_intents'] loop
    if not exists(select from pg_class where oid=('public.'||t)::regclass and relrowsecurity) then
      raise exception 'RLS required for %',t;
    end if;
    execute format('create policy api_select on public.%I for select to smartcampus_workspace_api
       using(owner_key=auth.uid() and (select public.current_user_has_active_consent()))',t);
    if t in ('courses','deadlines','threads','messages','message_citations','candidate_decisions') then
      execute format('create policy api_insert on public.%I for insert to smartcampus_workspace_api
        with check(owner_key=auth.uid() and (select public.current_user_has_active_consent()))',t);
    end if;
    if t in ('courses','deadlines','documents','threads','document_chunks','upload_intents') then
      execute format('create policy api_update on public.%I for update to smartcampus_workspace_api
        using(owner_key=auth.uid() and (select public.current_user_has_active_consent()))
        with check(%s)',t,case when t in ('courses','deadlines','documents') then 'owner_key=auth.uid()' else 'false' end);
    end if;
  end loop;
end $$;
grant select,insert,update(result) on smartcampus_private.workspace_requests to smartcampus_workspace_api;
create policy api_receipt on smartcampus_private.workspace_requests to smartcampus_workspace_api
  using (owner_key=auth.uid() and smartcampus_private.workspace_access_status()='active')
  with check (owner_key=auth.uid() and smartcampus_private.workspace_access_status()='active');

grant execute on function smartcampus_private.consume_upload_parts(uuid,uuid) to smartcampus_workspace_api;
grant select,insert on smartcampus_private.text_uploads,smartcampus_private.upload_parts to smartcampus_workspace_api;
create policy api_text on smartcampus_private.text_uploads to smartcampus_workspace_api
  using (exists (select from public.upload_intents i where i.id=intent_id and i.owner_key=auth.uid()));
create policy api_parts on smartcampus_private.upload_parts to smartcampus_workspace_api
  using (exists (select from smartcampus_private.text_uploads t where t.intent_id=upload_parts.intent_id));
create function smartcampus_private.api_sweep() returns void language sql security definer set search_path='' as $$
  select smartcampus_private.purge_expired_upload_parts() where public.current_user_has_active_consent();
$$;
revoke all on function smartcampus_private.api_sweep() from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.api_sweep() to smartcampus_workspace_api;
grant select(id,owner_key,target_type) on public.cleanup_jobs to smartcampus_workspace_api;
create policy api_jobs on public.cleanup_jobs for select to smartcampus_workspace_api
  using (owner_key=auth.uid() and public.current_user_has_active_consent());
grant select(job_id,bucket_id,object_key) on public.cleanup_job_objects to smartcampus_workspace_api;
create policy api_job_objects on public.cleanup_job_objects for select to smartcampus_workspace_api
  using (exists(select from public.cleanup_jobs j where j.id=job_id and j.owner_key=auth.uid()));

grant select(workspace_id,release_id,verified_at) on public.workspace_release_registry to smartcampus_workspace_api;
create policy api_release on public.workspace_release_registry for select to smartcampus_workspace_api
  using (release_id=public.current_verified_producer_release() and public.current_user_has_active_consent());
grant select(workspace_id,owner_key,verified_at) on public.workspace_release_accounts to smartcampus_workspace_api;
grant select(owner_key,role,run_id) on smartcampus_private.launch_participants to smartcampus_workspace_api;
grant select,insert(release_id,owner_key,operation_id,kind,syllabus,run_id)
  on smartcampus_private.activity_receipts to smartcampus_workspace_api;
create policy api_record on smartcampus_private.activity_receipts for insert to smartcampus_workspace_api
  with check(owner_key=auth.uid() and public.current_user_has_active_consent()
             and release_id=public.current_verified_producer_release());
create policy api_reports on smartcampus_private.activity_receipts for select to smartcampus_workspace_api
  using (smartcampus_private.api_operator());
create policy api_members on public.workspace_release_accounts for select to smartcampus_workspace_api
  using ((owner_key=auth.uid() and public.current_user_has_active_consent()) or smartcampus_private.api_operator());
create policy api_cohort on smartcampus_private.launch_participants for select to smartcampus_workspace_api
  using ((owner_key=auth.uid() and public.current_user_has_active_consent()) or smartcampus_private.api_operator());
grant select,insert on smartcampus_private.report_extensions,smartcampus_private.report_accounts to smartcampus_workspace_api;
create policy api_extensions on smartcampus_private.report_extensions to smartcampus_workspace_api
  using (smartcampus_private.api_operator()) with check (smartcampus_private.api_operator());
create policy api_accounts on smartcampus_private.report_accounts to smartcampus_workspace_api
  using (smartcampus_private.api_operator()) with check (smartcampus_private.api_operator());

-- Bind the ten audited routine signatures to this Preview actor without modifying
-- the public service routines or granting SET ROLE service_role. No caller SQL.
do $provision$
declare
  r record; def text; signature text; guard text;
  old_guard constant text := 'if current_setting(''role'', true) <> ''service_role'' then';
begin
  for r in select * from (values
    ('record_workspace_release_account(uuid,uuid,text)','p_owner_key=auth.uid()'),
    ('reserve_ai(uuid,text,uuid,integer)','p_subject_key=auth.uid() and p_actor_class=''registered'''),
    ('begin_ai_send(uuid)','exists(select from public.ai_usage_ledger a where a.operation_id=p_operation_id and a.subject_key=auth.uid())'),
    ('settle_ai(uuid,integer,text,boolean)','exists(select from public.ai_usage_ledger a where a.operation_id=p_operation_id and a.subject_key=auth.uid())'),
    ('claim_cleanup(uuid,uuid,integer)','exists(select from public.cleanup_jobs j where j.id=p_job_id and j.owner_key=auth.uid() and j.target_type in (''course'',''document''))'),
    ('verify_cleanup_storage(uuid,uuid)','exists(select from public.cleanup_jobs j where j.id=p_job_id and j.owner_key=auth.uid() and j.target_type in (''course'',''document''))'),
    ('complete_cleanup(uuid,uuid)','exists(select from public.cleanup_jobs j where j.id=p_job_id and j.owner_key=auth.uid() and j.target_type in (''course'',''document''))'),
    ('claim_document_upload(uuid,uuid,uuid,integer)',null),
    ('complete_document_upload(uuid,uuid,bigint,text,text,integer,jsonb)',null),
    ('fail_document_upload(uuid,uuid,text)',null)
  ) as specs(fn,owned)
  loop
    signature := 'smartcampus_private.'||r.fn;
    def:=pg_get_functiondef(('public.'||r.fn)::regprocedure);
    if position('SECURITY DEFINER' in def)=0 or to_regprocedure(signature) is not null then
      raise exception 'Unexpected function contract %',r.fn;
    end if;
    def:=replace(def,'FUNCTION public.','FUNCTION smartcampus_private.');
    guard:='if not coalesce(current_setting(''role'',true)=''smartcampus_workspace_api''
      and public.current_user_has_active_consent() and ('||coalesce(r.owned,
        'exists(select from public.upload_intents i join smartcampus_private.text_uploads m on m.intent_id=i.id
         where i.id=p_intent_id and i.owner_key=auth.uid())')||'),false) then';
    if r.owned is not null then
      if position(old_guard in def)=0 then raise exception 'Missing service guard %',r.fn; end if;
      def:=replace(def,old_guard,guard);
    else
      if position(E'\nbegin\n' in def)=0 then raise exception 'Missing upload body %',r.fn; end if;
      def:=replace(def,E'\nbegin\n',E'\nbegin\n'||guard||
        ' raise exception using errcode=''42501'',message=''actor_required''; end if; ');
    end if;
    if position('FUNCTION smartcampus_private.' in def)=0 then raise exception 'Unexpected routine schema'; end if;
    execute def;
    execute 'revoke all on function '||signature||' from public,anon,authenticated,service_role';
    execute 'grant execute on function '||signature||' to smartcampus_workspace_api';
  end loop;
end $provision$;
commit;
