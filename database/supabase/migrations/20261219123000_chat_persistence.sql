begin;

-- A transaction creates both halves of a turn with identical created_at.
alter table public.messages
  add column if not exists chat_seq bigint generated always as identity,
  add column if not exists locale text check (locale in ('en','ru','kk'));
create index if not exists messages_chat_order
  on public.messages(owner_key, thread_id, chat_seq) where deleted_at is null;

create table if not exists public.candidate_decisions (
  owner_key uuid not null,
  candidate_id uuid not null,
  document_id uuid not null,
  chunk_id uuid not null,
  confirmed boolean not null,
  primary key (owner_key, candidate_id),
  foreign key (owner_key, chunk_id, document_id)
    references public.document_chunks(owner_key, id, document_id) on delete cascade
);
alter table public.candidate_decisions enable row level security;
revoke all on public.candidate_decisions from public, anon, authenticated, service_role;

commit;
