begin;
set local lock_timeout = '3s';

-- Incomplete text is not ordinary document_chunks. Older deployments still
-- see a failed upload and cannot use these excerpts for AI, deadlines or
-- citations. No existing document, source proof or manifest is rewritten.
create table smartcampus_private.partial_pdf_ocr (
  owner_key uuid not null,
  document_id uuid not null,
  intent_id uuid not null unique references public.upload_intents(id) on delete cascade,
  source_sha256 text not null check (source_sha256 ~ '^[a-f0-9]{64}$'),
  page_count integer not null check (page_count between 2 and 500),
  missing_pages integer[] not null check (cardinality(missing_pages) between 1 and page_count - 1),
  chunks jsonb not null check (jsonb_typeof(chunks) = 'array' and jsonb_array_length(chunks) between 1 and 500),
  stored_bytes integer generated always as (octet_length(chunks::text)) stored
    check (stored_bytes between 1 and 2500000),
  primary key (owner_key, document_id),
  foreign key (owner_key, document_id) references public.documents(owner_key,id) on delete cascade
);
alter table smartcampus_private.partial_pdf_ocr enable row level security;
revoke all on smartcampus_private.partial_pdf_ocr from public, anon, authenticated, service_role;

-- Only the dedicated trusted worker may write after owning the same
-- current lease as ordinary completion. No direct write grant is needed.
create function smartcampus_private.finish_partial_pdf_ocr(
  p_intent_id uuid, p_lease uuid, p_bytes bigint, p_sha256 text,
  p_page_count integer, p_missing_pages integer[], p_chunks jsonb
) returns void
language plpgsql security definer set search_path = '' as $$
declare
  owned public.upload_intents%rowtype;
  pages integer[];
  incoming_bytes integer;
  owner_bytes bigint;
  total_bytes bigint;
begin
  if current_setting('role', true) is distinct from 'smartcampus_workspace_api'
      or public.current_user_has_active_consent() is not true or auth.uid() is null then
    raise exception using errcode='42501', message='actor_required';
  end if;
  select i.* into owned from public.upload_intents i
    join smartcampus_private.text_uploads t on t.intent_id=i.id
    join public.documents d on (d.owner_key,d.id,d.course_id)=(i.owner_key,i.document_id,i.course_id)
    join public.courses c on (c.owner_key,c.id)=(i.owner_key,i.course_id)
    where i.id=p_intent_id and i.owner_key=auth.uid()
      and i.status='processing' and i.media_type='application/pdf' and i.lease_token=p_lease
      and i.lease_expires_at>clock_timestamp() and d.ingestion_status='processing'
      and d.deleted_at is null and c.deleted_at is null
      and (t.expected_sha256 is null or t.expected_sha256=p_sha256)
      and not exists (select from smartcampus_private.upload_parts s where s.intent_id=i.id)
    for update of i,d for share of c;
  if not found then
    raise exception using errcode='42501', message='processing_lease_required';
  end if;
  if p_bytes is distinct from owned.reserved_bytes or p_sha256 is null or p_sha256 !~ '^[a-f0-9]{64}$'
      or p_page_count is null or p_page_count not between 2 and 500
      or p_missing_pages is null or coalesce(array_ndims(p_missing_pages),0)<>1
      or cardinality(p_missing_pages) not between 1 and p_page_count-1
      or p_missing_pages is distinct from array(
        select distinct p from unnest(p_missing_pages) p where p between 1 and p_page_count order by p
      )
      or jsonb_typeof(p_chunks) is distinct from 'array' then
    raise exception using errcode='22023', message='invalid_partial_ocr';
  end if;
  if jsonb_array_length(p_chunks) not between 1 and 500
      or exists (
        select from jsonb_array_elements(p_chunks) as r(c)
        where (case when jsonb_typeof(c)='object' then (c - array['locator','excerpt']) <> '{}'::jsonb else true end)
          or jsonb_typeof(c->'locator') is distinct from 'string'
          or jsonb_typeof(c->'excerpt') is distinct from 'string'
          or coalesce(c->>'locator','') !~ '^page:[1-9][0-9]{0,2}(,row:[1-9][0-9]{0,5})?$'
          or char_length(c->>'excerpt') not between 1 and 1200
          or (c->>'excerpt') !~ '[^[:space:]]'
      ) then
    raise exception using errcode='22023', message='invalid_partial_ocr';
  end if;
  select array_agg(distinct p order by p) into pages
    from (select substring(c->>'locator' from '^page:([0-9]+)')::integer as p
          from jsonb_array_elements(p_chunks) r(c)) q;
  if pages is distinct from array(
      select p from generate_series(1,p_page_count) p where p<>all(p_missing_pages) order by p
    ) or exists (
      select from (select p,lag(p) over (order by n) AS prev
        from (select n,substring(c->>'locator' from '^page:([0-9]+)')::integer as p
              from jsonb_array_elements(p_chunks) with ordinality r(c,n)) z) q where q.p<q.prev
    ) or exists (
      select from smartcampus_private.document_text_manifests m
        where (m.owner_key,m.document_id)=(owned.owner_key,owned.document_id)
    ) or exists (
      select from public.document_chunks x
        where (x.owner_key,x.document_id)=(owned.owner_key,owned.document_id) and x.deleted_at is null
    ) then
    raise exception using errcode='22023', message='invalid_partial_ocr';
  end if;

  -- Once the original upload expires its capacity hold can be released;
  -- retained derived text has an independent conservative ledger. A single
  -- serialized cap avoids double reservation, while deletes/retries only
  -- lower the total. No other path takes this lock.
  if current_setting('transaction_isolation') is distinct from 'read committed' then
    raise exception using errcode='22023', message='partial_ocr_isolation_required';
  end if;
  incoming_bytes := octet_length(p_chunks::text);
  perform public.acquire_quota_lock('upload:partial-pdf:capacity');
  select coalesce(sum(x.stored_bytes) filter (where x.owner_key=owned.owner_key),0),
         coalesce(sum(x.stored_bytes),0) into owner_bytes,total_bytes
    from smartcampus_private.partial_pdf_ocr x;
  if incoming_bytes>2500000 or owner_bytes+incoming_bytes>10000000 or total_bytes+incoming_bytes>50000000 then
    perform smartcampus_private.fail_document_upload(p_intent_id,p_lease,'document_ocr_partial_capacity');
    return;
  end if;

  -- Keep the ordinary terminal history and worker accounting: no second
  -- claim/settlement, no generated document_ready and no Ready trigger.
  perform smartcampus_private.fail_document_upload(p_intent_id,p_lease,'document_ocr_partial');
  insert into smartcampus_private.partial_pdf_ocr(owner_key,document_id,intent_id,source_sha256,page_count,missing_pages,chunks)
    values (owned.owner_key,owned.document_id,owned.id,p_sha256,p_page_count,p_missing_pages,p_chunks);
end;
$$;
revoke all on function smartcampus_private.finish_partial_pdf_ocr(uuid,uuid,bigint,text,integer,integer[],jsonb)
  from public, anon, authenticated, service_role;

create function smartcampus_private.discard_partial_pdf_ocr() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  delete from smartcampus_private.partial_pdf_ocr
    where owner_key=new.owner_key and document_id=new.id;
  return new;
end;
$$;
create trigger discard_partial_pdf_ocr
after update of deleted_at,ingestion_status on public.documents
for each row when ((old.deleted_at is null and new.deleted_at is not null)
  or (old.ingestion_status='failed' and new.ingestion_status<>'failed'))
execute function smartcampus_private.discard_partial_pdf_ocr();
revoke all on function smartcampus_private.discard_partial_pdf_ocr()
  from public, anon, authenticated, service_role;

create function smartcampus_private.configure_partial_pdf_ocr_grants() returns void
language plpgsql security invoker set search_path = '' as $$
begin
  if pg_catalog.to_regrole('smartcampus_workspace_api') is null then
    return;
  end if;
  grant select on smartcampus_private.partial_pdf_ocr to smartcampus_workspace_api;
  grant execute on function smartcampus_private.finish_partial_pdf_ocr(uuid,uuid,bigint,text,integer,integer[],jsonb)
    to smartcampus_workspace_api;
  if not exists (select from pg_catalog.pg_policies
     where schemaname='smartcampus_private' and tablename='partial_pdf_ocr' and policyname='partial_pdf_ocr_owner_read') then
    create policy partial_pdf_ocr_owner_read on smartcampus_private.partial_pdf_ocr
      for select to smartcampus_workspace_api
      using (owner_key=(select auth.uid()) and (select public.current_user_has_active_consent())
        and exists (
          select from public.documents d join public.courses c on (c.owner_key,c.id)=(d.owner_key,d.course_id)
          join public.upload_intents i on (i.owner_key,i.document_id,i.course_id)=(d.owner_key,d.id,d.course_id)
          where (d.owner_key,d.id)=(partial_pdf_ocr.owner_key,partial_pdf_ocr.document_id)
            and i.id=partial_pdf_ocr.intent_id and i.error_code='document_ocr_partial'
            and (i.status='failed' or (i.status='expired' and i.object_absent_at is not null))
            and d.ingestion_status='failed' and d.deleted_at is null and c.deleted_at is null
        ));
  end if;
end;
$$;
revoke all on function smartcampus_private.configure_partial_pdf_ocr_grants()
  from public, anon, authenticated, service_role;
select smartcampus_private.configure_partial_pdf_ocr_grants();
commit;
