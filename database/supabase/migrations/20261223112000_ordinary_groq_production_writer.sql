-- Dormant single-writer enforcement. Keep the prior migration and ledgers.
-- No account, deployment, key fingerprint, paid approval or cap is seeded.
begin;
set local lock_timeout = '3s';
set local statement_timeout = '15s';

alter table smartcampus_private.ordinary_groq_policy
  add column production_deployment_id text check (production_deployment_id ~ '^dpl_[A-Za-z0-9]{8,64}$'),
  add column production_git_sha text check (production_git_sha ~ '^[a-f0-9]{40}$'),
  add column production_ref text check (production_ref ~ '^[a-z0-9]{20}$'),
  add column production_key_sha256 text check (production_key_sha256 ~ '^[a-f0-9]{64}$'),
  add column ordinary_privacy_verified boolean not null default false;

create index ordinary_groq_account_breaker on public.ai_usage_ledger(send_started_at)
  where state in ('sending','uncertain') or outcome_code in ('provider_rate_limit','provider_protocol_rejected');

-- Invokable only by the owner of the existing SECURITY DEFINER quota path.
-- Production-proof data is never accessible to an API/student/service role.
create function smartcampus_private.ordinary_groq_writer_ready(p smartcampus_private.ordinary_groq_policy)
returns boolean language sql stable set search_path='' as $ready$
  select coalesce(p.enforced and p.free_no_paid_verified and p.ordinary_privacy_verified
      and p.account_tag is not null
      and p.production_deployment_id is not null and p.production_git_sha is not null
      and p.production_ref is not null and p.production_key_sha256 is not null
      and p.account_tag = current_setting('smartcampus.groq_account_tag',true)
      and p.production_deployment_id = current_setting('smartcampus.groq_deployment_id',true)
      and p.production_git_sha = current_setting('smartcampus.groq_git_sha',true)
      and p.production_ref = current_setting('smartcampus.groq_production_ref',true)
      and p.production_key_sha256 = current_setting('smartcampus.groq_key_sha256',true),false)
$ready$;
revoke all on function smartcampus_private.ordinary_groq_writer_ready(smartcampus_private.ordinary_groq_policy)
  from public, anon, authenticated, service_role;

create or replace function smartcampus_private.ordinary_groq_gate(
  p_operation_id uuid, p_tokens integer
)
returns table(global_daily integer, registered_daily integer, personal_daily integer)
language plpgsql volatile
set search_path = ''
as $groq$
declare
  policy smartcampus_private.ordinary_groq_policy%rowtype;
  ts timestamptz;
  day_rpd integer;
  min_rpm integer;
  min_personal integer;
  day_tpd bigint;
  min_tpm bigint;
  cap_rpd integer;
  cap_rpm integer;
  cap_tpd integer;
  cap_tpm integer;
begin
  select * into strict policy
    from smartcampus_private.ordinary_groq_policy p where p.singleton for share;
  if not policy.enforced then
    -- Compatible dormant quotas for old non-provider callers. The new
    -- runtime's bound attempt cannot downgrade to the legacy send budget.
    if nullif(current_setting('smartcampus.groq_deployment_id',true),'') is not null then
      raise exception using errcode='P0001',message='groq_capacity_unverified';
    end if;
    return query select 110,90,6;
    return;
  end if;
  ts := clock_timestamp();
  if not smartcampus_private.ordinary_groq_writer_ready(policy)
      or policy.evidence_sha256 is null
      or policy.verified_at is null or policy.verified_at > ts
      or policy.valid_until is null or policy.valid_until <= ts + interval '12 seconds'
      or policy.verified_rpd is null or policy.verified_rpm is null
      or policy.verified_tpd is null or policy.verified_tpm is null
      or policy.external_rpd_bound is null or policy.external_rpm_bound is null
      or policy.external_tpd_bound is null or policy.external_tpm_bound is null
      or p_operation_id is null or p_tokens is null or p_tokens not between 1 and 1500 then
    raise exception using errcode='P0001',message='groq_capacity_unverified';
  end if;
  -- The lock held by reserve/begin is also the single-writer concurrency
  -- boundary. A possibly delivered call cannot overlap another call even
  -- while a 429 or interrupted settlement has not been persisted yet.
  if exists (
    select 1 from public.ai_usage_ledger l
    where l.operation_id<>p_operation_id
      and l.send_started_at >= ts - interval '24 hours 2 minutes 20 seconds'
      and greatest(l.send_started_at,coalesce(l.settled_at,l.send_started_at)) >= ts - interval '24 hours 20 seconds'
      and (l.state in ('sending','uncertain') or l.outcome_code in ('provider_rate_limit','provider_protocol_rejected'))
  ) then
    raise exception using errcode='P0001',message='ai_quota_reached';
  end if;
  cap_rpd := greatest(0,least(90,policy.verified_rpd)-policy.external_rpd_bound);
  cap_rpm := greatest(0,least(4,policy.verified_rpm)-policy.external_rpm_bound);
  cap_tpd := greatest(0,least(165000,policy.verified_tpd)-policy.external_tpd_bound);
  cap_tpm := greatest(0,least(6000,policy.verified_tpm)-policy.external_tpm_bound);

  -- Use 20 extra seconds beyond provider windows to bound mark-to-launch,
  -- connect/write and upstream-accounting lag. These remain dispatch-marker
  -- windows, not observations of the provider's receipt clock.
  select count(*)::integer,
         count(*) filter (where ledger.state='reserved'
             or ledger.send_started_at >= ts - interval '80 seconds')::integer,
         count(*) filter (where ledger.actor_class='registered' and ledger.subject_key=auth.uid()
             and (ledger.state='reserved' or ledger.send_started_at >= ts - interval '1 minute'))::integer,
         coalesce(sum(greatest(ledger.reserved_tokens,ledger.charged_tokens)),0),
         coalesce(sum(greatest(ledger.reserved_tokens,ledger.charged_tokens)) filter (
           where ledger.state='reserved' or ledger.send_started_at >= ts - interval '80 seconds'),0)
    into day_rpd,min_rpm,min_personal,day_tpd,min_tpm
  from public.ai_usage_ledger ledger
  where ledger.operation_id<>p_operation_id and smartcampus_private.ai_counted(ledger)
    and ((ledger.state='reserved' and ledger.reservation_expires_at>ts)
      or ledger.send_started_at >= ts - interval '24 hours 20 seconds');
  if day_rpd >= cap_rpd or min_rpm >= cap_rpm or min_personal >= 5
      or day_tpd + p_tokens > cap_tpd or min_tpm + p_tokens > cap_tpm then
    raise exception using errcode='P0001',message='ai_quota_reached';
  end if;
  -- This deployed writer serves registered chat only. Its personal limit is
  -- a ceiling, not fifteen guaranteed calls per student. There is no legacy
  -- anonymous holdback or cross-provider project quota in this pool.
  return query select cap_rpd,cap_rpd,15;
end
$groq$;
revoke all on function smartcampus_private.ordinary_groq_gate(uuid,integer)
  from public, anon, authenticated, service_role;
commit;
