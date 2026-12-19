begin;
-- An explicit declaration is required. Legacy/unclassified files stay unknown.
alter table public.documents add column if not exists is_syllabus boolean;
create table if not exists smartcampus_private.activity_receipts (
  release_id text not null references public.workspace_release_registry(release_id),
  owner_key uuid not null references public.auth_profiles(owner_key) on delete cascade,
  operation_id uuid not null,
  kind text not null check(kind in ('document_uploaded','document_ready','user_messages','assistant_messages','deadline_saved','grounded_chat')),
  syllabus boolean,
  occurred_at timestamptz not null default clock_timestamp(),
  primary key (release_id,owner_key,operation_id,kind)
);
alter table smartcampus_private.activity_receipts enable row level security;
revoke all on smartcampus_private.activity_receipts from public,anon,authenticated,service_role;
create table if not exists smartcampus_private.report_extensions (
  snapshot_id uuid primary key references public.metric_report_snapshots(snapshot_id) on delete cascade,
  counts jsonb not null
);
alter table smartcampus_private.report_extensions enable row level security;
revoke all on smartcampus_private.report_extensions from public,anon,authenticated,service_role;
commit;
