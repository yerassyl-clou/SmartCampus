begin;

revoke all on table public.auth_profiles from anon, authenticated, service_role;
revoke all on table public.consent_policy from anon, authenticated, service_role;
revoke all on table public.courses from anon, authenticated, service_role;
revoke all on table public.documents from anon, authenticated, service_role;
revoke all on table public.document_chunks from anon, authenticated, service_role;
revoke all on table public.deadlines from anon, authenticated, service_role;
revoke all on table public.threads from anon, authenticated, service_role;
revoke all on table public.messages from anon, authenticated, service_role;

grant select (
  owner_key,
  display_name,
  account_status,
  account_class,
  verified_consent,
  consent_version,
  consent_accepted_at,
  created_at,
  updated_at
) on public.auth_profiles to authenticated;

grant select on public.courses, public.documents, public.document_chunks,
  public.deadlines, public.threads, public.messages to authenticated;

grant update (title) on public.courses, public.documents, public.threads to authenticated;
grant insert (owner_key, course_id, title, due_on),
  update (title, due_on, status, completed_at)
  on public.deadlines to authenticated;
grant insert (owner_key, course_id, title, due_on, origin, source_document_id, source_locator)
  on public.deadlines to service_role;
grant insert (owner_key, course_id, title) on public.threads to authenticated;

grant insert (owner_key, document_id, chunk_index, locator, excerpt)
  on public.document_chunks to service_role;
grant insert (owner_key, thread_id, role, content)
  on public.messages to service_role;

revoke all on function public.provision_auth_profile() from public, anon, authenticated, service_role;
revoke all on function public.current_user_has_active_consent() from public, anon, authenticated;
revoke all on function public.accept_current_user_consent(text) from public, anon, authenticated, service_role;
revoke all on function public.create_owned_course(text) from public, anon, authenticated, service_role;
revoke all on function public.create_owned_document(uuid, text) from public, anon, authenticated, service_role;
revoke all on function public.delete_owned_document(uuid) from public, anon, authenticated, service_role;
revoke all on function public.delete_owned_course(uuid) from public, anon, authenticated, service_role;
revoke all on function public.delete_owned_deadline(uuid) from public, anon, authenticated, service_role;

grant execute on function public.current_user_has_active_consent() to authenticated;
grant execute on function public.accept_current_user_consent(text) to authenticated;
grant execute on function public.create_owned_course(text) to authenticated;
grant execute on function public.create_owned_document(uuid, text) to authenticated;
grant execute on function public.delete_owned_document(uuid) to authenticated;
grant execute on function public.delete_owned_course(uuid) to authenticated;
grant execute on function public.delete_owned_deadline(uuid) to authenticated;

commit;
