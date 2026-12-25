-- Run as migration owner after preview_api.sql on a fresh database only.
-- On existing hosted installations the migration provisions grants itself.
begin;
set local lock_timeout='3s';
do $assistant$
begin
  if to_regrole('smartcampus_workspace_api') is null then
    raise exception 'smartcampus_workspace_api is not provisioned';
  end if;
  -- A fresh install can create the API role after the evidence migration.
  -- Older release-lock installations do not yet have the reader.
  if to_regprocedure('smartcampus_private.assistant_read_attestation(text)') is not null then
    revoke all on smartcampus_private.assistant_release_evidence from smartcampus_workspace_api;
    grant execute on function smartcampus_private.assistant_read_attestation(text) to smartcampus_workspace_api;
  end if;
  if to_regprocedure('smartcampus_private.configure_partial_pdf_ocr_grants()') is not null then
    perform smartcampus_private.configure_partial_pdf_ocr_grants();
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
