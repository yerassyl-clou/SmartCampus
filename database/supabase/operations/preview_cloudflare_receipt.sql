-- Protected synthetic Preview only. No direct table grants or stored credentials.
begin;
create table smartcampus_private.preview_route_receipts (
 deployment_id text primary key check(deployment_id ~ '^dpl_[a-zA-Z0-9]{8,64}$'),
 fingerprint text not null check(fingerprint ~ '^[a-f0-9]{64}$'),
 received_at timestamptz not null default clock_timestamp()
);
alter table smartcampus_private.preview_route_receipts enable row level security;
revoke all on smartcampus_private.preview_route_receipts from public,anon,authenticated,service_role,smartcampus_workspace_api;
create function smartcampus_private.record_preview_route(p_deployment text,p_digest text)
returns void language plpgsql security definer set search_path='' as $$
begin
 if current_setting('role',true)='smartcampus_workspace_api' and exists(
  select from smartcampus_private.assistant_allowlist a
  join smartcampus_private.assistant_config c on c.config_key=1 and c.rollout='allowlist'
  where a.owner_key=auth.uid() and a.synthetic and a.expires_at>clock_timestamp()
 ) then
  insert into smartcampus_private.preview_route_receipts(deployment_id,fingerprint)
  values(p_deployment,p_digest) on conflict do nothing;
 end if;
end
$$;
revoke all on function smartcampus_private.record_preview_route(text,text) from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.record_preview_route(text,text) to smartcampus_workspace_api;
commit;
