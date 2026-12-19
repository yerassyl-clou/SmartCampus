begin;

-- Marker only. Never infer text-only provenance from a missing object.
-- Existing intents have no marker and are not migrated or removed.
create table smartcampus_private.text_uploads (
  intent_id uuid primary key references public.upload_intents(id) on delete cascade
);

-- Crash recovery intentionally discards in-flight transfers. HEAD will
-- return offset zero. Exclude this table's data from dumps and snapshots.
create unlogged table smartcampus_private.upload_parts (
  intent_id uuid not null references smartcampus_private.text_uploads(intent_id) on delete cascade,
  start_byte integer not null check (start_byte >= 0),
  payload bytea not null check (octet_length(payload) between 1 and 3145728),
  primary key (intent_id, start_byte),
  check (start_byte + octet_length(payload) <= 10000000)
);
alter table smartcampus_private.text_uploads enable row level security;
alter table smartcampus_private.upload_parts enable row level security;
revoke all on smartcampus_private.text_uploads, smartcampus_private.upload_parts
  from public, anon, authenticated, service_role;

-- Even when the deployment-wide switch is off, a text-only intent must
-- never be usable for a direct Storage upload.
create or replace function public.can_write_document_upload(p_bucket_id text, p_object_key text)
returns boolean language sql stable security definer set search_path = '' as $$
  select exists (
    select 1 from public.upload_intents i
    join public.documents d on d.owner_key = i.owner_key and d.id = i.document_id
    where i.owner_key = auth.uid() and i.bucket_id = p_bucket_id and i.object_key = p_object_key
      and i.status in ('reserved','uploading') and i.expires_at > now()
      and d.deleted_at is null and (select public.current_user_has_active_consent())
      and not exists (select from smartcampus_private.text_uploads t where t.intent_id = i.id)
  );
$$;

-- Serialize appends against the same intent lock as claim/finalization.
create function smartcampus_private.check_upload_part() returns trigger
language plpgsql set search_path = '' as $$
declare
  capacity bigint;
  expected integer;
begin
  select i.reserved_bytes into capacity from public.upload_intents i
  where i.id = new.intent_id and i.status in ('reserved','uploading')
    and i.expires_at > clock_timestamp() for update;
  select p.start_byte + octet_length(p.payload) into expected
  from smartcampus_private.upload_parts p where p.intent_id = new.intent_id
  order by p.start_byte desc limit 1;
  if capacity is null or new.start_byte <> coalesce(expected, 0)
    or new.start_byte + octet_length(new.payload) > capacity then
    raise exception using errcode = '23514', message = 'invalid_upload_part';
  end if;
  return new;
end;
$$;
create trigger check_upload_part before insert or update on smartcampus_private.upload_parts
for each row execute function smartcampus_private.check_upload_part();

create function smartcampus_private.discard_upload_parts() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if tg_table_name = 'documents' then
    delete from smartcampus_private.upload_parts p using public.upload_intents i
    where i.document_id = new.id and i.owner_key = new.owner_key and p.intent_id = i.id;
  else
    delete from smartcampus_private.upload_parts where intent_id = new.id;
  end if;
  return new;
end;
$$;
create trigger discard_completed_parts after update of status on public.upload_intents
for each row when (new.status in ('failed','ready','expired'))
execute function smartcampus_private.discard_upload_parts();
create trigger discard_deleted_parts after update of deleted_at on public.documents
for each row when (new.deleted_at is not null)
execute function smartcampus_private.discard_upload_parts();

-- Also callable by a trusted scheduler when no clients are active.
create function smartcampus_private.purge_expired_upload_parts() returns void
language sql set search_path = '' as $$
  delete from smartcampus_private.upload_parts p using public.upload_intents i
  where p.intent_id = i.id and i.expires_at <= statement_timestamp();
$$;
revoke all on function smartcampus_private.check_upload_part(),
  smartcampus_private.discard_upload_parts(), smartcampus_private.purge_expired_upload_parts()
  from public, anon, authenticated, service_role;
commit;
