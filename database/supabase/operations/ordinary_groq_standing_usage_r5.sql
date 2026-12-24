-- R5: read-only canonical personal usage for ordinary UI on current Standing V2.
-- No provider authority, reservation, daily lease renewal, meter or data writes.
begin;
set local lock_timeout='3s';
set local statement_timeout='12s';
do $guard$
declare v record;
begin
 if current_user<>'postgres'
  or current_setting('smartcampus.groq_standing_usage_install_ref',true) is distinct from 'xfixvobhhzdvxajjwjlj'
  or not exists(select from smartcampus_private.production_admission where singleton
      and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
  or to_regclass('smartcampus_private.preview_route_receipts') is not null
  or to_regprocedure('smartcampus_private.ordinary_groq_standing_base(jsonb)') is null
  or to_regprocedure('smartcampus_private.ordinary_standing_personal_usage(text,text,text)') is not null
 then raise exception using errcode='42501',message='groq_standing_usage_install_environment'; end if;
 for v in select * from (values
  ('smartcampus_private.personal_usage()','8d723c0db4d7cca27eb8ee76e6994feb57d68b6e85257546915c94a96b22d588',true,true),
  ('smartcampus_personal.status(uuid)','a43503bf70c40a167af6e3ab5233f4b8ab8030cde86603c4334bef9617978be6',false,false),
  ('smartcampus_private.groq_standing_selected()','70d0c6a1f7070da233d2767518f8d4e05d4479ba8eb77448a053ea40c92532f4',false,false),
  ('smartcampus_private.standing_cf_v2_mounted(smartcampus_private.standing_cf_v2_binding)','68ca307bb24798f3799eb762084ff98c62c2c114e94de9b236c5dac0690c7cfe',false,false)
 ) x(signature,body_sha,definer,api) loop
  if not exists(select from pg_proc p where p.oid=to_regprocedure(v.signature)
       and encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')=v.body_sha
       and p.proowner=(select oid from pg_roles where rolname=current_user)
       and p.proconfig=array['search_path=""'] and p.provolatile='s' and p.prosecdef=v.definer
       and has_function_privilege('smartcampus_workspace_api',p.oid,'EXECUTE')=v.api
       and not has_function_privilege('anon',p.oid,'EXECUTE')
       and not has_function_privilege('authenticated',p.oid,'EXECUTE')
       and not has_function_privilege('service_role',p.oid,'EXECUTE'))
  then raise exception using errcode='42501',message='groq_standing_usage_preimage'; end if;
 end loop;
end $guard$;

-- User-owned informational read, not a provider-ready or launch predicate.
-- A paused/expired day does not erase past marks. No arguments can select
-- another actor. Exact currently selected host tuple avoids stale builds.
create function smartcampus_private.ordinary_standing_personal_usage(
 p_deployment text,p_sha text,p_ref text
) returns table(daily_used bigint,daily_limit integer,rolling_used bigint,
                rolling_limit integer,resets_at timestamptz)
language sql stable security definer set search_path='' as $$
 select u.* from smartcampus_personal.status(auth.uid()) u
 where current_setting('role',true)='smartcampus_workspace_api'
   and auth.uid() is not null
   and current_setting('request.jwt.claim.sub',true)=auth.uid()::text
   and auth.jwt()->>'sub'=auth.uid()::text
   and auth.jwt()->>'iss'='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1'
   and smartcampus_private.workspace_access_status()='active'
   and public.current_user_has_active_consent() is true
   and p_ref='xfixvobhhzdvxajjwjlj'
   and p_deployment ~ '^dpl_[A-Za-z0-9]{8,64}$' and p_sha ~ '^[a-f0-9]{40}$'
   and exists(select from smartcampus_personal.activation x
     join smartcampus_private.standing_cf_v2_binding b
       on (b.deployment_id,b.issue_sequence,b.revoke_sequence)=(x.deployment,x.issue_seq,x.revoke_seq)
     where x.singleton and x.phase in ('active','paused')
       and (x.deployment,x.source_sha,x.db_ref)=(p_deployment,p_sha,p_ref)
       and smartcampus_private.groq_standing_selected()
       and smartcampus_private.standing_cf_v2_mounted(b))
$$;
revoke all on function smartcampus_private.ordinary_standing_personal_usage(text,text,text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.ordinary_standing_personal_usage(text,text,text)
 to smartcampus_workspace_api;
commit;
