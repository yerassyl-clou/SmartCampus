begin;
set local lock_timeout='3s';

-- Canonical response labels outlive idempotency receipts and the dispatch ledger.
-- Never store a question, document text, provider response, or dispatch ID here.
create table smartcampus_private.assistant_message_metadata (
  message_id uuid primary key references public.messages(id) on delete cascade,
  owner_key uuid not null,
  thread_id uuid not null,
  document_id uuid,
  provider text not null,
  model text not null,
  outcome text not null check (outcome in ('grounded','partial','conflict','missing','clarify','social')),
  foreign key (owner_key,thread_id) references public.threads(owner_key,id) on delete cascade,
  foreign key (owner_key,document_id) references public.documents(owner_key,id) on delete set null (document_id),
  check (
    (provider='openrouter' and model in ('z-ai/glm-5.3:free','nvidia/nemotron-3.5-super-vl:free'))
    or (provider='gemini' and model='gemini-3.1-flash-lite')
    or (provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash')
    or (provider='groq' and model='openai/gpt-oss-120b')
  )
);
create index assistant_message_metadata_thread_idx
  on smartcampus_private.assistant_message_metadata(owner_key,thread_id);
create index assistant_message_metadata_document_idx
  on smartcampus_private.assistant_message_metadata(owner_key,document_id) where document_id is not null;
alter table smartcampus_private.assistant_message_metadata enable row level security;
revoke all on smartcampus_private.assistant_message_metadata from public,anon,authenticated,service_role;

create function smartcampus_private.configure_assistant_history_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is null then return; end if;
  grant select,insert on smartcampus_private.assistant_message_metadata to smartcampus_workspace_api;
  if not exists(select 1 from pg_catalog.pg_policies where schemaname='smartcampus_private'
      and tablename='assistant_message_metadata' and policyname='assistant_history_read') then
    create policy assistant_history_read on smartcampus_private.assistant_message_metadata
      for select to smartcampus_workspace_api using (
        owner_key=(select auth.uid()) and (select public.current_user_has_active_consent())
        and exists(select 1 from public.messages m where m.id=message_id
          and m.owner_key=assistant_message_metadata.owner_key
          and m.thread_id=assistant_message_metadata.thread_id
          and m.role='assistant' and m.deleted_at is null)
      );
    create policy assistant_history_publish on smartcampus_private.assistant_message_metadata
      for insert to smartcampus_workspace_api with check (
        owner_key=(select auth.uid()) and (select public.current_user_has_active_consent())
        and exists(
          select 1 from public.messages m
          join public.threads t on (t.owner_key,t.id)=(m.owner_key,m.thread_id)
          join public.courses c on (c.owner_key,c.id)=(t.owner_key,t.course_id)
          join public.documents d on (d.owner_key,d.course_id)=(c.owner_key,c.id)
          where (m.owner_key,m.thread_id,m.id)=(assistant_message_metadata.owner_key,
            assistant_message_metadata.thread_id,assistant_message_metadata.message_id)
            and d.id=assistant_message_metadata.document_id and d.deleted_at is null and d.ingestion_status='ready'
            and t.deleted_at is null and c.deleted_at is null and m.deleted_at is null and m.role='assistant'
            and case when outcome in ('grounded','partial','conflict')
              then m.answer_kind='grounded' and m.citation_count>0
              else m.answer_kind='insufficient' and m.citation_count=0 end
        )
      );
  end if;
end
$$;
revoke all on function smartcampus_private.configure_assistant_history_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_assistant_history_grants();
commit;
