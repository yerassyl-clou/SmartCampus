-- Held production operation. Not a migration. Requires gemini_synthetic_quota.sql
-- and gemini_synthetic_runtime.sql, exact #121 descendant release and explicit approval.
begin;
create table sc_gemini_trial.production_gate (
    project_pin text primary key references sc_gemini_trial.project_policy(project_pin),
    owner_id uuid not null,
    document_id uuid not null,
    policy_digest text not null check (policy_digest ~ '^[a-f0-9]{64}$'),
    credential_sha256 text not null check (credential_sha256 ~ '^[a-f0-9]{64}$'),
    evidence_digest text not null check (evidence_digest ~ '^[a-f0-9]{64}$'),
    deployment_id text not null check (deployment_id ~ '^dpl_[A-Za-z0-9]{8,64}$'),
    issue_sequence bigint not null check (issue_sequence>0),
    revoke_sequence bigint not null check (revoke_sequence>0),
    verified_adult_synthetic boolean not null check (verified_adult_synthetic),
    valid_until timestamptz not null
);
alter table sc_gemini_trial.production_gate enable row level security;
revoke all on sc_gemini_trial.production_gate from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.assistant_gemini_synthetic_mark(
 p_operation uuid,p_project text,p_policy text,p_key_digest text,p_evidence text,p_wire text,
 p_input int,p_output int,p_deployment text,p_issue bigint,p_revoke bigint,p_release_until bigint)
returns timestamptz language plpgsql security definer set search_path='' as $$
declare
  actor uuid := auth.uid();
  op smartcampus_private.assistant_operations%rowtype;
  receipt record;
  deadline timestamptz;
  notice_policy_until timestamptz;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null
       and public.current_user_has_active_consent(),false) then return null; end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  if not coalesce(smartcampus_private.assistant_lock_release_approvals(p_deployment,p_issue,p_revoke),false)
       or clock_timestamp()>=to_timestamp(p_release_until) then return null; end if;
  select * into op from smartcampus_private.assistant_operations
    where id=p_operation and owner_key=actor and state='sending' and routing_policy_version=1
      and not routing_fallback_permitted and lease_until>clock_timestamp() for update;
  if not found or not smartcampus_private.assistant_synthetic_fixture_allowed(op.document_id)
      or not exists(select 1 from smartcampus_private.assistant_config where config_key=1 and rollout='allowlist')
      or not exists(select 1 from smartcampus_private.assistant_attempts
        where operation_id=op.id and provider='gemini' and model='gemini-3.1-flash-lite' and status='sending'
          and dispatch_marked_at is null and estimated_input_tokens=p_input and max_output_tokens=p_output)
      then return null; end if;
  select valid_until into notice_policy_until from smartcampus_private.assistant_provider_policy
    where recipient_id='gemini.flash-lite.v1qa' and provider='gemini' and model='gemini-3.1-flash-lite'
      and operator='Google' and synthetic_only and approved and verified_free and privacy_verified
      and account_verified and valid_until>clock_timestamp() for share;
  if not found then return null; end if;
  perform 1 from sc_gemini_trial.production_gate g where g.project_pin=p_project and g.owner_id=actor
    and g.document_id=op.document_id and g.policy_digest=p_policy and g.credential_sha256=p_key_digest
    and g.evidence_digest=p_evidence and g.deployment_id=p_deployment
    and g.issue_sequence=p_issue and g.revoke_sequence=p_revoke
    and g.verified_adult_synthetic and g.valid_until>clock_timestamp()
    for share;
  if not found or not sc_gemini_trial.runtime_open(p_project,actor,p_policy) then return null; end if;
  select * into receipt from sc_gemini_trial.commit_mark(
    p_project,'gemini-3.1-flash-lite','interactions',actor,op.id,p_policy,
    pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(op.notice_version,'UTF8')),'hex'),
    op.source_fingerprint,p_input,p_output);
  if receipt.outcome is distinct from 'marked' then return null; end if;
  select least(receipt.receipt_write_before,g.valid_until,op.lease_until,notice_policy_until,to_timestamp(p_release_until))
    into deadline from sc_gemini_trial.production_gate g where g.project_pin=p_project;
  if not sc_gemini_trial.runtime_arm(op.id,op.id,actor,p_project,p_evidence,p_wire,deadline) then
    -- Force rollback; an inserted vendor mark cannot survive a failed arm.
    raise exception using errcode='P0001',message='assistant_gemini_hold';
  end if;
  return deadline;
end
$$;

create function smartcampus_private.assistant_gemini_synthetic_settle(
 p_operation uuid,p_project text,p_wire text,p_phase text,p_input int,p_output int)
returns boolean language plpgsql security definer set search_path='' as $$
declare actor uuid:=auth.uid();
begin
  -- Settlement of an existing mark can retain spend after consent/release revocation.
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and actor is not null,false)
     then return false; end if;
  return sc_gemini_trial.runtime_settle(p_operation,p_operation,actor,p_project,p_wire,p_phase,p_input,p_output);
end
$$;
revoke all on function smartcampus_private.assistant_gemini_synthetic_mark(
 uuid,text,text,text,text,text,int,int,text,bigint,bigint,bigint) from public,anon,authenticated,service_role;
revoke all on function smartcampus_private.assistant_gemini_synthetic_settle(
 uuid,text,text,text,int,int) from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.assistant_gemini_synthetic_mark(
 uuid,text,text,text,text,text,int,int,text,bigint,bigint,bigint) to smartcampus_workspace_api;
grant execute on function smartcampus_private.assistant_gemini_synthetic_settle(
 uuid,text,text,text,int,int) to smartcampus_workspace_api;
commit;
