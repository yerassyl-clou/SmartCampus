begin;
set local lock_timeout = '3s';

-- Completion metadata only. Ready documents already present at installation
-- deliberately have no manifest: current rows cannot attest to a lost suffix.
create table smartcampus_private.document_text_manifests (
  owner_key uuid not null,
  document_id uuid not null,
  chunk_count integer not null check (chunk_count between 1 and 500),
  text_sha256 text not null check (text_sha256 ~ '^[0-9a-f]{64}$'),
  primary key (owner_key, document_id),
  foreign key (owner_key, document_id)
    references public.documents(owner_key, id) on delete cascade
);
alter table smartcampus_private.document_text_manifests enable row level security;
revoke all on smartcampus_private.document_text_manifests
  from public, anon, authenticated, service_role;

-- The existing text-only completion writer inserts the entire validated JSON
-- chunk array by ordinality, sets the document Ready, and only then updates
-- the same upload intent to Ready, all in one transaction. Use this boundary,
-- not a read-time aggregate or a generic document Ready transition. An
-- idempotent completion of an already-Ready intent performs no update.
-- Invoker privileges come from the existing guarded definer writer, not from
-- a new callable definer routine or additional application write privileges.
create function smartcampus_private.capture_document_text_manifest() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  if not exists (
    select from smartcampus_private.text_uploads m
    join public.documents d on d.owner_key = new.owner_key and d.id = new.document_id
    where m.intent_id = new.id and d.course_id = new.course_id
      and d.deleted_at is null and d.ingestion_status = 'ready'
      and d.source_sha256 = new.sha256 and d.source_format = new.file_format
      and d.source_bytes = new.actual_bytes
  ) then
    return new;
  end if;

  insert into smartcampus_private.document_text_manifests(owner_key, document_id, chunk_count, text_sha256)
  select new.owner_key, new.document_id, count(*)::integer,
         pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(
           string_agg(x.excerpt, E'\n' order by x.chunk_index), 'UTF8')), 'hex')
  from public.document_chunks x
  where x.owner_key = new.owner_key and x.document_id = new.document_id and x.deleted_at is null
  having count(*) between 1 and 500
     and min(x.chunk_index) = 0 and max(x.chunk_index) = count(*) - 1
  on conflict (owner_key, document_id) do update
    set chunk_count = excluded.chunk_count, text_sha256 = excluded.text_sha256;
  return new;
end;
$$;
create trigger capture_document_text_manifest
after update of status on public.upload_intents
for each row when (old.status = 'processing' and new.status = 'ready')
execute function smartcampus_private.capture_document_text_manifest();

-- Remove even derived metadata on soft deletion. Hard deletion/account
-- cleanup already cascades through the composite document foreign key.
create function smartcampus_private.discard_document_text_manifest() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  delete from smartcampus_private.document_text_manifests
  where owner_key = new.owner_key and document_id = new.id;
  return new;
end;
$$;
create trigger discard_document_text_manifest
after update of deleted_at on public.documents
for each row when (old.deleted_at is null and new.deleted_at is not null)
execute function smartcampus_private.discard_document_text_manifest();
revoke all on function smartcampus_private.capture_document_text_manifest(),
  smartcampus_private.discard_document_text_manifest() from public, anon, authenticated, service_role;

-- On a fresh workspace the app group is created by preview_api.sql after the
-- migrations. The private provision operation calls this helper again then.
create function smartcampus_private.configure_document_text_manifest_grants() returns void
language plpgsql security invoker set search_path = '' as $$
begin
  if pg_catalog.to_regrole('smartcampus_workspace_api') is null then
    return;
  end if;
  revoke all on smartcampus_private.document_text_manifests from smartcampus_workspace_api;
  revoke all on function smartcampus_private.capture_document_text_manifest(),
    smartcampus_private.discard_document_text_manifest(),
    smartcampus_private.configure_document_text_manifest_grants() from smartcampus_workspace_api;
  grant select on smartcampus_private.document_text_manifests to smartcampus_workspace_api;
  if not exists (select from pg_catalog.pg_policies where schemaname = 'smartcampus_private'
      and tablename = 'document_text_manifests' and policyname = 'assistant_manifest_owner_read') then
    create policy assistant_manifest_owner_read on smartcampus_private.document_text_manifests
    for select to smartcampus_workspace_api
    using (owner_key = (select auth.uid()) and (select public.current_user_has_active_consent())
      and exists (
        select from public.documents d join public.courses c
          on c.owner_key = d.owner_key and c.id = d.course_id and c.deleted_at is null
        where d.owner_key = document_text_manifests.owner_key and d.id = document_text_manifests.document_id
          and d.deleted_at is null and d.ingestion_status = 'ready'
      ));
  end if;
end;
$$;
revoke all on function smartcampus_private.configure_document_text_manifest_grants()
  from public, anon, authenticated, service_role;
select smartcampus_private.configure_document_text_manifest_grants();
commit;
