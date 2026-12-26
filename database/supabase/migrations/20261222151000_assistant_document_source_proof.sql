begin;
set local lock_timeout='3s';

-- No backfill: persisted text or a Ready document alone does not prove source
-- extraction completeness. Ordinary reads and old completion continue as-is.
alter table smartcampus_private.document_text_manifests
  add column source_proof jsonb
  check (source_proof is null or jsonb_typeof(source_proof)='object');

-- An old writer overwriting counts/hashes, including identical bytes, never
-- retains a stronger claim made for a previous ingestion.
create function smartcampus_private.clear_replaced_source_proof()
returns trigger language plpgsql security invoker set search_path='' as $$
begin
  new.source_proof:=null;
  return new;
end
$$;
revoke all on function smartcampus_private.clear_replaced_source_proof()
  from public,anon,authenticated,service_role;
create trigger clear_replaced_source_proof
  before update of chunk_count,text_sha256 on smartcampus_private.document_text_manifests
  for each row execute function smartcampus_private.clear_replaced_source_proof();

-- Locator version edits are normal and remain allowed. If app/docs change
-- evidence-bearing fields, do not leave the previous attestation attached.
create function smartcampus_private.clear_source_proof_on_chunk_change()
returns trigger language plpgsql security definer set search_path='' as $$
begin
  if tg_op='UPDATE' and (
    old.owner_key,old.document_id,old.chunk_index,old.locator,old.excerpt,old.deleted_at
  ) is not distinct from (
    new.owner_key,new.document_id,new.chunk_index,new.locator,new.excerpt,new.deleted_at
  ) then return null; end if;
  if tg_op<>'INSERT' then
    update smartcampus_private.document_text_manifests set source_proof=null
      where owner_key=old.owner_key and document_id=old.document_id and source_proof is not null;
  end if;
  if tg_op<>'DELETE' then
    update smartcampus_private.document_text_manifests set source_proof=null
      where owner_key=new.owner_key and document_id=new.document_id and source_proof is not null;
  end if;
  return null;
end
$$;
revoke all on function smartcampus_private.clear_source_proof_on_chunk_change()
  from public,anon,authenticated,service_role;
create trigger clear_source_proof_on_chunk_change
  after insert or update or delete on public.document_chunks
  for each row execute function smartcampus_private.clear_source_proof_on_chunk_change();

create function smartcampus_private.clear_source_proof_on_document_change()
returns trigger language plpgsql security definer set search_path='' as $$
begin
  update smartcampus_private.document_text_manifests set source_proof=null
    where owner_key=old.owner_key and document_id=old.id and source_proof is not null;
  return null;
end
$$;
revoke all on function smartcampus_private.clear_source_proof_on_document_change()
  from public,anon,authenticated,service_role;
create trigger clear_source_proof_on_document_change
  after update of source_sha256,source_format,page_count,ingestion_status,deleted_at on public.documents
  for each row when (
    (old.source_sha256,old.source_format,old.page_count,old.ingestion_status,old.deleted_at)
      is distinct from
    (new.source_sha256,new.source_format,new.page_count,new.ingestion_status,new.deleted_at)
  ) execute function smartcampus_private.clear_source_proof_on_document_change();

-- Only the same private workspace API role and active exact owner may
-- submit an attestation, paired with the original still-live processing lease.
-- The public writer and guarded legacy text writer retain their signatures.
-- This narrow version intentionally cannot authorize OCR, blanks or DOCX.
create function smartcampus_private.complete_document_upload_with_source_proof(
  p_intent_id uuid,p_lease_token uuid,p_actual_bytes bigint,p_sha256 text,p_file_format text,
  p_page_count integer,p_chunks jsonb,p_source_proof jsonb)
returns public.upload_intents language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  current_upload public.upload_intents%rowtype;
  result public.upload_intents%rowtype;
  expected_sha text;
  ordinal_pages integer;
  wrong_pages integer;
  smallest integer;
  largest integer;
  count_rows integer;
  exact_text_hash text;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  select i.* into current_upload
    from public.upload_intents i
    join smartcampus_private.text_uploads t on t.intent_id=i.id
    join public.documents d on (d.owner_key,d.id,d.course_id)=(i.owner_key,i.document_id,i.course_id)
    join public.courses c on (c.owner_key,c.id)=(i.owner_key,i.course_id)
    where i.id=p_intent_id and i.owner_key=actor and d.deleted_at is null and c.deleted_at is null
    for update of i;
  if not found then raise exception using errcode='42501',message='actor_required'; end if;
  if current_upload.status='ready' then
    return current_upload;  -- A replay can never create/backfill a proof.
  end if;
  if current_upload.status<>'processing' or p_lease_token is null
    or current_upload.lease_token is distinct from p_lease_token
    or not coalesce(current_upload.lease_expires_at>clock_timestamp(),false)
  then raise exception using errcode='55P03',message='processing_lease_lost'; end if;
  select t.expected_sha256 into expected_sha
    from smartcampus_private.text_uploads t where t.intent_id=p_intent_id for share;
  if not found or p_actual_bytes is distinct from current_upload.reserved_bytes
    or (expected_sha is not null and expected_sha is distinct from p_sha256)
    or current_upload.media_type is distinct from 'application/pdf'
    or p_file_format is distinct from 'pdf' or p_sha256 is null or p_sha256 !~ '^[0-9a-f]{64}$'
    or p_page_count is null or p_page_count not between 1 and 500
    or jsonb_typeof(p_source_proof) is distinct from 'object'
    or p_source_proof->'version' is distinct from '1'::jsonb
    or p_source_proof->>'format' is distinct from 'pdf'
    or p_source_proof->>'source_sha256' is distinct from p_sha256
    or jsonb_typeof(p_source_proof->'pages') is distinct from 'array'
    or jsonb_typeof(p_chunks) is distinct from 'array'
  then raise exception using errcode='22023',message='invalid_source_proof'; end if;
  if (select count(*) from jsonb_object_keys(p_source_proof))<>4
    or jsonb_array_length(p_source_proof->'pages')<>p_page_count
    or jsonb_array_length(p_chunks) not between 1 and 500
    or exists (select from jsonb_array_elements(p_source_proof->'pages') modes(value)
      where modes.value is distinct from '"native_text"'::jsonb)
  then raise exception using errcode='22023',message='invalid_source_proof'; end if;

  -- Validate exact pages, sequence and persisted locators, not just count.
  with parsed as (
    select case when (value->>'locator') ~ '^page:[1-9][0-9]{0,2}(,row:[1-9][0-9]{0,5})?$'
       then substring(value->>'locator' from '^page:([1-9][0-9]{0,2})')::integer end as page,
       case when (value->>'locator') ~ ',row:[1-9][0-9]{0,5}$'
         then substring(value->>'locator' from ',row:([1-9][0-9]{0,5})$')::integer end as line_ref,
       value->>'excerpt' as excerpt, ordinality
    from jsonb_array_elements(p_chunks) with ordinality as j(value,ordinality)
  ), ordered as (
    select page,excerpt,ordinality,line_ref,lag(page) over (order by ordinality) as prior,
        max(line_ref) over (partition by page order by ordinality
          rows between unbounded preceding and 1 preceding) as previous_line
      from parsed
  )
  select count(distinct page),count(*) filter(where page is null or prior>page or excerpt is null
      or previous_line>line_ref or excerpt !~ '[^[:space:]]'),min(page),max(page),count(*),
      encode(sha256(convert_to(string_agg(excerpt,E'\n' order by ordinality),'UTF8')),'hex')
    into ordinal_pages,wrong_pages,smallest,largest,count_rows,exact_text_hash from ordered;
  if wrong_pages<>0 or ordinal_pages<>p_page_count or smallest<>1 or largest<>p_page_count
  then raise exception using errcode='22023',message='invalid_source_proof'; end if;
  if not coalesce(current_upload.lease_expires_at>clock_timestamp(),false)
    then raise exception using errcode='55P03',message='processing_lease_lost'; end if;

  select r.* into result from smartcampus_private.complete_document_upload(
      p_intent_id,p_lease_token,p_actual_bytes,p_sha256,p_file_format,p_page_count,p_chunks) as r;
  if result.id is distinct from current_upload.id or result.document_id is distinct from current_upload.document_id
     or result.owner_key is distinct from actor or result.status is distinct from 'ready'
     or result.sha256 is distinct from p_sha256 then
    raise exception using errcode='22023',message='invalid_source_proof';
  end if;
  update smartcampus_private.document_text_manifests m
   set source_proof=jsonb_build_object('version',1,'format','pdf','source_sha256',p_sha256,'pages',p_source_proof->'pages')
   where m.owner_key=actor and m.document_id=result.document_id
     and m.chunk_count=count_rows and m.text_sha256=exact_text_hash
     and exists (
       select from public.documents d join public.courses c on (c.owner_key,c.id)=(d.owner_key,d.course_id)
       where d.owner_key=actor and d.id=result.document_id and d.course_id=current_upload.course_id
         and d.source_sha256=p_sha256 and d.source_bytes=p_actual_bytes and d.source_format='pdf'
         and d.page_count=p_page_count and d.ingestion_status='ready' and d.deleted_at is null and c.deleted_at is null
     );
  if not found then
    raise exception using errcode='22023',message='invalid_source_proof';
  end if;
  return result;
end
$$;
revoke all on function smartcampus_private.complete_document_upload_with_source_proof(
  uuid,uuid,bigint,text,text,integer,jsonb,jsonb) from public,anon,authenticated,service_role;

-- Repeat this owner-only provisioning helper on a fresh workspace whose
-- restricted API role was created after migration. No table write grant.
create function smartcampus_private.configure_document_source_proof_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    grant execute on function smartcampus_private.complete_document_upload_with_source_proof(
      uuid,uuid,bigint,text,text,integer,jsonb,jsonb) to smartcampus_workspace_api;
  end if;
end
$$;
revoke all on function smartcampus_private.configure_document_source_proof_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_document_source_proof_grants();
commit;
