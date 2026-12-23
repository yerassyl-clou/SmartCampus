begin;
set local lock_timeout='3s';

-- Only the operator inserts canonical provider proofs. The release authority
-- signs their digest separately and the server checks the signature each time.
create table smartcampus_private.assistant_release_evidence (
  deployment_id text not null,
  purpose text not null default 'issue' check (purpose='issue'),
  sequence bigint not null,
  proof text not null check (octet_length(proof) between 1 and 12000),
  primary key (deployment_id,sequence),
  foreign key (deployment_id,purpose,sequence)
    references smartcampus_private.assistant_release_approvals(deployment_id,purpose,sequence)
);
alter table smartcampus_private.assistant_release_evidence enable row level security;
revoke all on smartcampus_private.assistant_release_evidence from public,anon,authenticated,service_role;
create trigger keep_release_evidence before update or delete or truncate
  on smartcampus_private.assistant_release_evidence for each statement
  execute function smartcampus_private.keep_assistant_release_approval_history();

create function smartcampus_private.assistant_read_attestation(p_deployment_id text)
returns text language sql stable security definer set search_path='' as $$
  select e.proof from smartcampus_private.assistant_read_release_approval(p_deployment_id,'issue') a
  join smartcampus_private.assistant_release_evidence e on e.deployment_id=p_deployment_id
    and e.sequence=a.sequence where not a.disabled and a.capsule is not null
$$;
revoke all on function smartcampus_private.assistant_read_attestation(text)
  from public,anon,authenticated,service_role;
do $grants$
begin
 if to_regrole('smartcampus_workspace_api') is not null then
   revoke all on smartcampus_private.assistant_release_evidence from smartcampus_workspace_api;
   grant execute on function smartcampus_private.assistant_read_attestation(text) to smartcampus_workspace_api;
 end if;
end
$grants$;
commit;
