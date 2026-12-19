begin;
-- Keep the original cohort on a receipt even if a participant changes groups.
alter table smartcampus_private.activity_receipts add column if not exists run_id text;
alter table smartcampus_private.report_extensions add column if not exists run_id text;
alter table smartcampus_private.report_extensions add column if not exists has_roster boolean not null default false;

-- No FK to mutable profiles, documents or messages. Only removing the snapshot
-- removes its frozen projection. Membership and operation IDs remain private.
create table if not exists smartcampus_private.report_accounts (
    snapshot_id uuid not null references public.metric_report_snapshots(snapshot_id) on delete cascade,
    account_id uuid not null,
    document_uploaded bigint check (document_uploaded >= 0),
    user_messages bigint check (user_messages >= 0),
    primary key (snapshot_id, account_id)
);
alter table smartcampus_private.report_accounts enable row level security;
revoke all on smartcampus_private.report_accounts from public, anon, authenticated, service_role;
commit;
