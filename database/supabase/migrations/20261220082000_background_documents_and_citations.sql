begin;

-- A browser can resume the same in-flight upload after a reload without
-- persisting a file, bearer token or operation key in browser storage.
alter table smartcampus_private.text_uploads add column expected_sha256 text
  check (expected_sha256 ~ '^[0-9a-f]{64}$');

-- Claim and consume in one short transaction. A rollback restores the parts
-- and removes the claim and its quota receipt together. Older API versions
-- may still read and discard their own parts synchronously as before.
create function smartcampus_private.consume_upload_parts(p_intent uuid, p_lease uuid)
returns bytea language plpgsql security definer set search_path = '' as $$
declare
  payload bytea;
begin
  if public.current_user_has_active_consent() is not true or not exists (
    select from public.upload_intents i
    join smartcampus_private.text_uploads t on t.intent_id=i.id
    join public.documents d on d.id=i.document_id and d.owner_key=i.owner_key
    join public.courses c on c.id=d.course_id and c.owner_key=d.owner_key
    where i.owner_key=auth.uid() and i.id=p_intent and i.lease_token=p_lease
      and i.status='processing' and i.lease_expires_at>clock_timestamp()
      and d.deleted_at is null and c.deleted_at is null
    for update of i
  ) then
    raise exception using errcode='42501', message='processing_lease_required';
  end if;
  with consumed as (
    delete from smartcampus_private.upload_parts p where p.intent_id=p_intent
    returning p.start_byte, p.payload
  )
  select string_agg(c.payload, ''::bytea order by c.start_byte) into payload from consumed c;
  return payload;
end;
$$;
revoke all on function smartcampus_private.consume_upload_parts(uuid,uuid)
  from public,anon,authenticated,service_role;

-- A process may be terminated after acknowledgement. Never re-claim or
-- charge that document on a retry. Expire only text-only worker leases.
create or replace function smartcampus_private.purge_expired_upload_parts() returns void
language sql set search_path = '' as $$
  delete from smartcampus_private.upload_parts p using public.upload_intents i
  where p.intent_id=i.id and i.expires_at<=statement_timestamp();
  with stale as (
    select i.id from public.upload_intents i
    join smartcampus_private.text_uploads t on t.intent_id=i.id
    where i.status='processing' and i.lease_expires_at<=statement_timestamp()
    for update of i skip locked
  ), failed as (
    update public.upload_intents i set status='failed',lease_token=null,lease_expires_at=null,
      error_code='document_processing_timeout',updated_at=clock_timestamp()
    from stale where i.id=stale.id
    returning i.owner_key,i.document_id
  )
  update public.documents d set ingestion_status='failed' from failed f
    where d.owner_key=f.owner_key and d.id=f.document_id
      and d.deleted_at is null and d.ingestion_status='processing';
$$;

-- Store offsets rather than extra copies of private text. NULL denotes
-- historical single-quote messages, which remain readable on upgrade.
alter table public.messages
  add column answer_kind text check (answer_kind in ('grounded','insufficient','processing','failed')),
  add column citation_count smallint check (citation_count between 0 and 32);
alter table public.message_citations
  add column ordinal smallint,
  add column quote_start smallint,
  add column quote_end smallint,
  add column quote_hash text,
  add constraint valid_evidence_span check (
    num_nonnulls(ordinal,quote_start,quote_end,quote_hash)=0 or (
      num_nonnulls(ordinal,quote_start,quote_end,quote_hash)=4 and
      ordinal between 1 and 32 and quote_start>=0 and quote_start<quote_end
      and quote_end<=1200 and quote_hash ~ '^[0-9a-f]{64}$'
    )
  );
create unique index message_evidence_order on public.message_citations(owner_key,message_id,ordinal)
  where ordinal is not null;

-- The API role is installed after migrations on a clean database.
do $$
begin
  if exists (select from pg_roles where rolname='smartcampus_workspace_api') then
    grant execute on function smartcampus_private.consume_upload_parts(uuid,uuid) to smartcampus_workspace_api;
    grant insert(answer_kind,citation_count) on public.messages to smartcampus_workspace_api;
  end if;
end $$;
commit;
