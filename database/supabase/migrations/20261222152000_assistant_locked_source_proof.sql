begin;
set local lock_timeout='3s';

-- Owner-only proof read for exact approved synthetic Preview documents.
-- Hold the manifest lock for the caller's claim, mark or publication
-- transaction; no UPDATE grant on the proof table and no new public RPC.
create function smartcampus_private.assistant_lock_document_source_proof(p_document uuid)
returns table(chunk_count integer,text_sha256 text,source_proof jsonb)
language plpgsql security definer set search_path='' as $$
declare actor uuid:=auth.uid();
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if not smartcampus_private.assistant_synthetic_fixture_allowed(p_document) then
    return;
  end if;
  return query
    select m.chunk_count,m.text_sha256,m.source_proof
    from smartcampus_private.document_text_manifests m
    join public.documents d on (d.owner_key,d.id)=(m.owner_key,m.document_id)
    join public.courses c on (c.owner_key,c.id)=(d.owner_key,d.course_id)
    where m.owner_key=actor and m.document_id=p_document
      and d.ingestion_status='ready' and d.source_format='pdf' and d.deleted_at is null and c.deleted_at is null
      and m.source_proof is not null and m.source_proof->>'source_sha256'=d.source_sha256
    for share of m;
end
$$;
revoke all on function smartcampus_private.assistant_lock_document_source_proof(uuid)
  from public,anon,authenticated,service_role;

create function smartcampus_private.configure_locked_source_proof_grants() returns void
language plpgsql security invoker set search_path='' as $$
begin
  if to_regrole('smartcampus_workspace_api') is not null then
    grant execute on function smartcampus_private.assistant_lock_document_source_proof(uuid)
      to smartcampus_workspace_api;
  end if;
end
$$;
revoke all on function smartcampus_private.configure_locked_source_proof_grants()
  from public,anon,authenticated,service_role;
select smartcampus_private.configure_locked_source_proof_grants();
commit;
