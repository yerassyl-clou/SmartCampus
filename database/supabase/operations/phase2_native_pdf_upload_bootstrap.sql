-- Preview operator-only composition. This never touches extraction proof or ingestion rows.
begin;
set local lock_timeout='3s';
set local statement_timeout='12s';
do $$
begin
 if current_setting('smartcampus.phase2_preview_install_ref',true) is distinct from 'tuzspnktaesibhpecrzo'
    or to_regclass('smartcampus_private.preview_route_receipts') is null
    or to_regclass('smartcampus_private.production_admission') is not null
    or to_regprocedure('smartcampus_private.complete_document_upload_with_source_proof(uuid,uuid,bigint,text,text,integer,jsonb,jsonb)') is null
    or not coalesce(has_function_privilege('smartcampus_workspace_api',
          to_regprocedure('smartcampus_private.complete_document_upload_with_source_proof(uuid,uuid,bigint,text,text,integer,jsonb,jsonb)'),
          'EXECUTE'),false)
 then raise exception 'exact_phase2_native_pdf_preview_required'; end if;
end $$;
create table smartcampus_private.phase2_native_pdf_upload (
 deployment text primary key check(deployment~'^dpl_[A-Za-z0-9]{8,64}$'),
 git_sha text not null check(git_sha~'^[a-f0-9]{40}$'),
 owner_key uuid not null,
 course_id uuid not null,
 document_id uuid not null,
 capsule text not null check(octet_length(capsule) between 64 and 6000 and capsule~'^[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+$'),
 created_at timestamptz not null default clock_timestamp() check(isfinite(created_at)),
 valid_until timestamptz not null check(isfinite(valid_until) and valid_until>created_at and valid_until<=created_at+interval '15 minutes'),
 disabled boolean not null default true
);
alter table smartcampus_private.phase2_native_pdf_upload enable row level security;
revoke all on smartcampus_private.phase2_native_pdf_upload
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
create function smartcampus_private.phase2_native_pdf_upload_capsule(
 p_deployment text,p_sha text,p_tenant text,p_course uuid,p_document uuid)
returns text language sql volatile security definer set search_path='' as $$
 select f.capsule from smartcampus_private.phase2_native_pdf_upload f
 join public.documents d on (d.owner_key,d.course_id,d.id)=(f.owner_key,f.course_id,f.document_id)
 join public.courses c on (c.owner_key,c.id)=(f.owner_key,f.course_id)
 where current_setting('role',true)='smartcampus_workspace_api'
   and p_tenant='tuzspnktaesibhpecrzo'
   and to_regclass('smartcampus_private.preview_route_receipts') is not null
   and to_regclass('smartcampus_private.production_admission') is null
   and public.current_user_has_active_consent()
   and f.owner_key=auth.uid()
   and (f.deployment,f.git_sha,f.course_id,f.document_id)=(p_deployment,p_sha,p_course,p_document)
   and d.is_syllabus and d.deleted_at is null and c.deleted_at is null
   and not f.disabled and f.created_at<=clock_timestamp() and f.valid_until>clock_timestamp()+interval '5 seconds'
 for share of f,d,c
$$;
revoke all on function smartcampus_private.phase2_native_pdf_upload_capsule(text,text,text,uuid,uuid)
 from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.phase2_native_pdf_upload_capsule(text,text,text,uuid,uuid)
 to smartcampus_workspace_api;
commit;
