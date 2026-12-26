begin;
set local lock_timeout='3s';
-- Empty until an operator binds a verified synthetic original. No naked
-- document ID grant can authorize a replaced or otherwise changed fixture.
alter table smartcampus_private.assistant_synthetic_documents
  add column source_sha256 text check (source_sha256 ~ '^[a-f0-9]{64}$');

-- Owner-only helper. A null document is used by the opt-in/status projection
-- only; the dispatcher always checks the exact selected fixture before use.
create function smartcampus_private.assistant_synthetic_scope(p_document uuid)
returns boolean language sql stable security invoker set search_path='' as $$
  select coalesce(
    current_setting('role',true)='smartcampus_workspace_api'
    and auth.uid() is not null
    and public.current_user_has_active_consent()
    and exists(
      select 1
      from smartcampus_private.assistant_config cfg
      join smartcampus_private.assistant_allowlist a on a.owner_key=auth.uid()
      join smartcampus_private.assistant_synthetic_documents f on f.owner_key=a.owner_key
      join public.documents d on (d.owner_key,d.id)=(f.owner_key,f.document_id)
      join public.courses c on (c.owner_key,c.id)=(d.owner_key,d.course_id)
      where cfg.config_key=1 and cfg.rollout='allowlist'
        and a.synthetic and a.expires_at>statement_timestamp()
        and f.expires_at>statement_timestamp()
        and d.ingestion_status='ready' and d.deleted_at is null and c.deleted_at is null
        and f.source_sha256 is not null and f.source_sha256=d.source_sha256
        and (p_document is null or f.document_id=p_document)
    ),false)
$$;

-- Exact request gate. Passing no ID cannot authorize a dispatch.
create function smartcampus_private.assistant_synthetic_fixture_allowed(p_document uuid)
returns boolean language sql stable security definer set search_path='' as $$
  select p_document is not null and smartcampus_private.assistant_synthetic_scope(p_document)
$$;

-- Settings/status only, not a substitute for checking the requested document.
-- It deliberately reveals no rows, IDs, names or other users' fixtures.
create function smartcampus_private.assistant_has_synthetic_fixture()
returns boolean language sql stable security definer set search_path='' as $$
  select smartcampus_private.assistant_synthetic_scope(null::uuid)
$$;

revoke all on function
  smartcampus_private.assistant_synthetic_scope(uuid),
  smartcampus_private.assistant_synthetic_fixture_allowed(uuid),
  smartcampus_private.assistant_has_synthetic_fixture()
  from public,anon,authenticated,service_role;

create function smartcampus_private.configure_assistant_synthetic_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    grant execute on function smartcampus_private.assistant_synthetic_fixture_allowed(uuid),
      smartcampus_private.assistant_has_synthetic_fixture() to smartcampus_workspace_api;
  end if;
end
$$;
revoke all on function smartcampus_private.configure_assistant_synthetic_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_assistant_synthetic_grants();
commit;
