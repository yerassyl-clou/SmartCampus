-- Run as migration owner after preview_api.sql on a fresh database only.
-- On existing hosted installations the migration provisions grants itself.
begin;
set local lock_timeout='3s';
do $assistant$
begin
  if to_regrole('smartcampus_workspace_api') is null then
    raise exception 'smartcampus_workspace_api is not provisioned';
  end if;
end
$assistant$;
select smartcampus_private.configure_assistant_api_grants();
select smartcampus_private.configure_assistant_quota_grants();
select smartcampus_private.configure_assistant_history_grants();
select smartcampus_private.configure_assistant_backoff_grants();
select smartcampus_private.configure_assistant_synthetic_grants();
select smartcampus_private.configure_assistant_production_audience_grants();
select smartcampus_private.configure_assistant_release_approval_grants();
select smartcampus_private.configure_assistant_release_lock_grants();
select smartcampus_private.configure_document_text_manifest_grants();
commit;
