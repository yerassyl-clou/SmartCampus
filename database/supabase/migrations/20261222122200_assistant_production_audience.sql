begin;
set local lock_timeout = '3s';

-- Internal audience gate. Keep the selected rollout and exact fixture stable
-- through the existing app claim, reserve, dispatch-marker and finish transaction.
create function smartcampus_private.assistant_production_audience(
  p_document uuid,p_expected_rollout text
) returns boolean language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  live text;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
       and actor is not null and public.current_user_has_active_consent()
       and p_expected_rollout in ('allowlist','all') and p_document is not null,false)
  then return false; end if;
  select rollout into live from smartcampus_private.assistant_config
    where config_key=1 for share;
  if live is distinct from p_expected_rollout then return false; end if;
  perform 1 from public.documents d
    join public.courses c on (c.owner_key,c.id)=(d.owner_key,d.course_id)
    join smartcampus_private.document_text_manifests m
      on (m.owner_key,m.document_id)=(d.owner_key,d.id)
    where d.owner_key=actor and d.id=p_document and d.is_syllabus is true
      and d.ingestion_status='ready' and d.deleted_at is null and c.deleted_at is null
    for share of d,c,m;
  if not found then return false; end if;
  if live='all' then return true; end if;
  perform 1 from smartcampus_private.assistant_allowlist a
    join smartcampus_private.assistant_synthetic_documents f on f.owner_key=a.owner_key
    join public.documents d on (d.owner_key,d.id)=(f.owner_key,f.document_id)
    where a.owner_key=actor and f.document_id=p_document and a.synthetic
      and a.expires_at>clock_timestamp() and f.expires_at>clock_timestamp()
      and f.source_sha256 is not null and f.source_sha256=d.source_sha256
    for share of a,f;
  return found;
end
$$;
revoke all on function smartcampus_private.assistant_production_audience(uuid,text)
  from public,anon,authenticated,service_role;

create function smartcampus_private.configure_assistant_production_audience_grants()
returns void language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    grant execute on function smartcampus_private.assistant_production_audience(uuid,text)
      to smartcampus_workspace_api;
  end if;
end
$$;
revoke all on function smartcampus_private.configure_assistant_production_audience_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_assistant_production_audience_grants();
commit;
