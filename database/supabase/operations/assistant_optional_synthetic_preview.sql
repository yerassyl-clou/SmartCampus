-- Optional synthetic Preview only. Never apply to Production; no seed or credential.
begin;
set local lock_timeout='3s';

-- Production has neither of these Preview-only route-receipt objects.
-- This is defense in depth; the operator must still verify the exact project.
do $preview_only$
begin
  if to_regclass('smartcampus_private.preview_route_receipts') is null
     or to_regprocedure('smartcampus_private.record_preview_route(text,text)') is null then
    raise exception 'optional synthetic routes require the isolated Preview tenant';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  perform 1 from smartcampus_private.assistant_config where config_key=1 and rollout='off' for update;
  if not found then raise exception 'disable Preview issuance before installing optional routes'; end if;
end $preview_only$;

alter table smartcampus_private.assistant_provider_policy
  drop constraint assistant_provider_policy_provider_check,
  drop constraint assistant_provider_policy_check2,
  add constraint assistant_provider_policy_provider_check
     check (provider in ('openrouter','gemini','cloudflare','groq','zai','axforge')),
  add constraint assistant_provider_policy_exact_model_check check (
    ((provider='openrouter' and model in ('z-ai/glm-5.3:free','nvidia/nemotron-3.5-super-vl:free'))
     or (provider='gemini' and model='gemini-3.1-flash-lite' and synthetic_only)
     or (provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash')
     or (provider='groq' and model='openai/gpt-oss-120b'))
    or (provider='zai' and model='glm-4.7-flash' and synthetic_only)
    or (provider='axforge' and model='qwen3.8-27b' and synthetic_only)),
  add constraint assistant_provider_policy_optional_pin check (
    case when provider in ('zai','axforge')
         or recipient_id in ('zai.glm47.flash.v2qa','axforge.qwen38.27b.v2qa',
                              'gemini.flash-lite.v2qa','openrouter.glm53.decart.v2qa')
         or quota_scope like 'optional-v2-%'
    then synthetic_only and quota_scope like 'optional-v2-%' and
      (provider,model,operator,recipient_id) in (
        ('zai','glm-4.7-flash','Z.AI','zai.glm47.flash.v2qa'),
        ('axforge','qwen3.8-27b','AxForge','axforge.qwen38.27b.v2qa'),
        ('gemini','gemini-3.1-flash-lite','google','gemini.flash-lite.v2qa'),
        ('openrouter','z-ai/glm-5.3:free','decart/fp4','openrouter.glm53.decart.v2qa'))
    else true end) not valid;
-- NOT VALID preserves previously present dormant Gemini rows; they cannot
-- enter the new path without the exact reserved recipient and reviewed proof.

alter table smartcampus_private.assistant_message_metadata
  drop constraint assistant_message_metadata_check,
  add constraint assistant_message_metadata_exact_model_check check (
    (provider='openrouter' and model in ('z-ai/glm-5.3:free','nvidia/nemotron-3.5-super-vl:free'))
    or (provider='gemini' and model='gemini-3.1-flash-lite')
    or (provider='cloudflare' and model='@cf/zai-org/glm-4.7-flash')
    or (provider='groq' and model='openai/gpt-oss-120b')
    or (provider='zai' and model='glm-4.7-flash')
    or (provider='axforge' and model='qwen3.8-27b'));

create table smartcampus_private.assistant_optional_preview_review (
  proof_digest text primary key check (proof_digest ~ '^[a-f0-9]{64}$' and proof_digest<>repeat('0',64)),
  deployment text not null check (deployment ~ '^dpl_[A-Za-z0-9]{8,64}$'),
  build_sha text not null check (build_sha ~ '^[a-f0-9]{40}$'),
  tenant text not null check (tenant ~ '^[a-z0-9]{20}$'),
  permit_sha256 bytea not null check (octet_length(permit_sha256)=32 and permit_sha256<>sha256(convert_to(repeat('0',64),'UTF8'))),
  key_sha256 text not null check (key_sha256 ~ '^[a-f0-9]{64}$' and key_sha256<>repeat('0',64)),
  owner_key uuid not null,
  document_id uuid not null,
  original_sha text not null check (original_sha ~ '^[a-f0-9]{64}$'),
  text_sha text not null check (text_sha ~ '^[a-f0-9]{64}$'),
  source_format text not null,
  chunk_count integer not null,
  check ((source_format,chunk_count) in (('docx',222),('pdf',26))),
  provider text not null check (provider in ('zai','axforge','gemini','openrouter')),
  model text not null,
  operator text not null,
  recipient text not null,
  quota_scope text not null check (quota_scope ~ '^optional-v2-[a-z0-9._-]{1,52}$'),
  max_input_tokens integer not null check (max_input_tokens between 1 and 2000000),
  max_output_tokens integer not null check (max_output_tokens between 1 and 2000),
  context_tokens integer not null check (context_tokens between max_input_tokens+max_output_tokens and 2000000),
  reviewed_at timestamptz not null,
  expires_at timestamptz not null check (expires_at>reviewed_at and expires_at<=reviewed_at+interval '15 minutes'),
  revoked_at timestamptz,
  window_lo timestamptz not null,
  window_hi timestamptz not null check (window_hi>window_lo and window_hi<=window_lo+interval '31 days'),
  check (expires_at<=window_hi-interval '30 seconds'),
  -- Account outside usage, including every other environment, is reviewed
  -- into the base. Double counting a known local use only denies capacity.
  base_tokens bigint not null check (base_tokens>=0),
  cap_tokens bigint not null check (cap_tokens between 1 and 1000000000),
  token_margin integer not null check (token_margin>0),
  base_requests bigint not null check (base_requests>=0),
  cap_requests bigint not null check (cap_requests between 1 and 1000000),
  request_margin integer not null check (request_margin>0),
  max_rpm integer not null check (max_rpm between 1 and 100000),
  max_tpm integer not null check (max_tpm between 1 and 100000000),
  outside_rpm integer not null check (outside_rpm>=0),
  outside_tpm integer not null check (outside_tpm>=0),
  rpm_margin integer not null check (rpm_margin>0),
  tpm_margin integer not null check (tpm_margin>0),
  check (outside_rpm::bigint+rpm_margin<max_rpm and outside_tpm::bigint+tpm_margin<max_tpm),
  check (base_tokens+token_margin<cap_tokens and base_requests+request_margin<cap_requests),
  check (provider<>'axforge' or cap_tokens<=150000)
);
create function smartcampus_private.assistant_optional_freeze_review() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
  if tg_op<>'UPDATE' then raise exception using errcode='42501',message='immutable_preview_review'; end if;
  if old.revoked_at is not null or new.revoked_at is null
     or to_jsonb(old)-'revoked_at' is distinct from to_jsonb(new)-'revoked_at' then
    raise exception using errcode='42501',message='immutable_preview_review';
  end if;
  return new;
end $$;
revoke all on function smartcampus_private.assistant_optional_freeze_review()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
create trigger assistant_optional_freeze_review_row before update or delete
  on smartcampus_private.assistant_optional_preview_review for each row
  execute function smartcampus_private.assistant_optional_freeze_review();
create trigger assistant_optional_freeze_review_truncate before truncate
  on smartcampus_private.assistant_optional_preview_review for each statement
  execute function smartcampus_private.assistant_optional_freeze_review();
create index assistant_optional_review_provider on smartcampus_private.assistant_optional_preview_review(provider,quota_scope);
create index assistant_optional_review_same_preview
  on smartcampus_private.assistant_optional_preview_review(deployment,owner_key,document_id,provider);

-- Many independently immutable reviewed slots may coexist. An operator
-- selects exactly one document+recipient for an actor in this deployment.
-- Retain revoked tombstones so expiry/removal cannot switch the recipient.
create table smartcampus_private.assistant_optional_preview_selection (
  deployment text not null check (deployment ~ '^dpl_[A-Za-z0-9]{8,64}$'),
  owner_key uuid not null,
  proof_digest text not null references smartcampus_private.assistant_optional_preview_review,
  notice_version text not null check (notice_version ~ '^[A-Za-z0-9._-]{1,48}$'),
  revoked_at timestamptz,
  primary key (deployment,owner_key)
);
alter table smartcampus_private.assistant_optional_preview_selection enable row level security;
revoke all on smartcampus_private.assistant_optional_preview_selection
  from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.assistant_optional_preview_order_lock() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
  -- A BEFORE STATEMENT trigger takes the shared route lock before seizing
  -- a pointer row; a BEFORE ROW lock could invert order and deadlock mark.
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  if tg_table_name='assistant_optional_preview_selection' and tg_op in ('DELETE','TRUNCATE') then
    raise exception using errcode='42501',message='keep_optional_selection_tombstone';
  end if;
  return null;
end $$;
revoke all on function smartcampus_private.assistant_optional_preview_order_lock()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
create trigger assistant_optional_preview_selection_lock before insert or update or delete or truncate
  on smartcampus_private.assistant_optional_preview_selection for each statement
  execute function smartcampus_private.assistant_optional_preview_order_lock();
create trigger assistant_optional_preview_review_lock before insert or update or delete or truncate
  on smartcampus_private.assistant_optional_preview_review for each statement
  execute function smartcampus_private.assistant_optional_preview_order_lock();

create function smartcampus_private.assistant_optional_preview_selection_check() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
  if (tg_op='UPDATE' and (old.deployment,old.owner_key) is distinct from (new.deployment,new.owner_key))
      or not exists(select from smartcampus_private.assistant_optional_preview_review v
        where (v.proof_digest,v.deployment,v.owner_key)=(new.proof_digest,new.deployment,new.owner_key))
    then raise exception using errcode='42501',message='mismatched_optional_selection'; end if;
  return new;
end $$;
revoke all on function smartcampus_private.assistant_optional_preview_selection_check()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
create trigger assistant_optional_preview_selection_scope before insert or update
  on smartcampus_private.assistant_optional_preview_selection for each row
  execute function smartcampus_private.assistant_optional_preview_selection_check();

-- Anonymous reservation evidence survives account deletion and never stores
-- source text, answers, owner or live credentials. Each review buys at most one hold.
create table smartcampus_private.assistant_optional_preview_charge (
  proof_digest text primary key references smartcampus_private.assistant_optional_preview_review,
  provider text not null,
  quota_scope text not null,
  operation_id uuid not null unique,
  reserved_at timestamptz not null,
  window_lo timestamptz not null,
  window_hi timestamptz not null,
  input_estimate integer not null,
  charged_tokens bigint not null,
  scope_blocked boolean not null default false
);
create index assistant_optional_charge_account
  on smartcampus_private.assistant_optional_preview_charge(provider,quota_scope,reserved_at);
alter table smartcampus_private.assistant_optional_preview_review enable row level security;
alter table smartcampus_private.assistant_optional_preview_charge enable row level security;
revoke all on smartcampus_private.assistant_optional_preview_review,smartcampus_private.assistant_optional_preview_charge
  from public,anon,authenticated,service_role,smartcampus_workspace_api;

alter table smartcampus_private.assistant_attempts
  drop constraint assistant_attempts_provider_check,
  add constraint assistant_attempts_provider_check check (provider in ('openrouter','gemini','cloudflare','groq','zai','axforge')),
  add column optional_preview_digest text references smartcampus_private.assistant_optional_preview_review,
  add column optional_preview_mark timestamptz,
  add constraint assistant_attempts_optional_preview_check check (
    ((quota_scope like 'optional-v2-%') = (optional_preview_digest is not null))
    and (provider not in ('zai','axforge') or optional_preview_digest is not null)
    and (optional_preview_digest is not null or optional_preview_mark is null)
    and (optional_preview_digest is null or dispatch_marked_at is not distinct from optional_preview_mark));
-- The constraint bars the old reserve and the old mark from using the new
-- scope. Old authenticated callers cannot set optional columns directly.

-- Frozen archive evidence, not a general native PDF or OCR attestation.
-- Recompute the narrow stored-text digest even if an old manifest remained
-- after a chunk update. Python independently verifies original/manifest/count
-- against its compiled archive pins and all locator-bearing fingerprints.
create function smartcampus_private.assistant_optional_preview_archive(
  p_v smartcampus_private.assistant_optional_preview_review, p_now timestamptz)
returns boolean language plpgsql security invoker set search_path='' as $$
declare actor uuid:=auth.uid(); n integer; low integer; high integer; observed text; sane boolean;
begin
  if p_v.owner_key is distinct from actor then return false; end if;
  perform 1 from smartcampus_private.assistant_config where config_key=1 and rollout='allowlist' for share;
  if not found then return false; end if;
  perform 1 from smartcampus_private.assistant_allowlist l
    join smartcampus_private.assistant_synthetic_documents f using(owner_key)
    where l.owner_key=actor and l.synthetic and l.expires_at>p_now and f.document_id=p_v.document_id
      and f.source_sha256=p_v.original_sha and f.expires_at>p_now for share of l,f;
  if not found or not smartcampus_private.assistant_synthetic_fixture_allowed(p_v.document_id)
    then return false; end if;
  -- The document is the chunk FK parent: FOR UPDATE also fences a new chunk
  -- insert to this exact document while the marker transaction is open.
  perform 1 from public.documents d
    join public.courses c on (d.owner_key,d.course_id)=(c.owner_key,c.id)
    where d.owner_key=actor and d.id=p_v.document_id and d.source_sha256=p_v.original_sha
      and d.source_format=p_v.source_format and d.is_syllabus is true and d.ingestion_status='ready'
      and d.deleted_at is null and c.deleted_at is null for update of d for share of c;
  if not found then return false; end if;
  perform 1 from smartcampus_private.document_text_manifests m
    where (m.owner_key,m.document_id,m.text_sha256,m.chunk_count)
        =(actor,p_v.document_id,p_v.text_sha,p_v.chunk_count) for share;
  if not found then return false; end if;
  select count(*)::integer,min(r.chunk_index),max(r.chunk_index),
      encode(sha256(convert_to(string_agg(r.excerpt,E'\n' order by r.chunk_index),'UTF8')),'hex'),
      bool_and(char_length(r.excerpt) between 1 and 1200 and char_length(r.locator) between 1 and 200
               and r.excerpt !~ '^[[:space:]]*$' and r.locator !~ '^[[:space:]]*$')
    into n,low,high,observed,sane from (
      select d.chunk_index,d.excerpt,d.locator from public.document_chunks d
        where d.owner_key=actor and d.document_id=p_v.document_id and d.deleted_at is null
        order by d.chunk_index limit 223 for share
    ) r;
  return coalesce(sane and n=p_v.chunk_count and low=0 and high=n-1 and observed=p_v.text_sha,false);
end $$;

-- Recheck elapsed time after row-lock waits. Audited identity/source and
-- amount checks were done while holding these same rows; no extra authority.
create function smartcampus_private.assistant_optional_preview_time_gate(
  p_v smartcampus_private.assistant_optional_preview_review, p_now timestamptz)
returns boolean language sql stable security invoker set search_path='' as $$
  select coalesce(
    p_v.revoked_at is null and p_v.reviewed_at<=p_now and p_v.expires_at>p_now
    and p_v.window_lo<=p_now and p_v.window_hi>p_now+interval '30 seconds'
    and exists(select from smartcampus_private.assistant_provider_policy q
               where q.provider=p_v.provider and q.valid_until>p_now)
    and exists(select from smartcampus_private.assistant_allowlist l
      join smartcampus_private.assistant_synthetic_documents f using(owner_key)
      where l.owner_key=p_v.owner_key and l.synthetic and l.expires_at>p_now
        and f.document_id=p_v.document_id and f.expires_at>p_now),false)
$$;

-- Pre-catalog resolver: claim has not happened yet and the new notice may
-- not yet have been accepted. Expose no credentials or other actor's rows.
-- ZERO means no pointer at this deployment. Tombstoned/stale is exactly one
-- revoked row. An enclosing consent transaction retains the shared lock.
create function smartcampus_private.assistant_optional_preview_select(p_deployment text,p_sha text,p_tenant text)
returns table(route_state text,provider text,model text,operator text,recipient text,document_id uuid,
  quota_scope text,evidence_digest text,key_sha256 text,notice_version text,verified_at bigint,expires_at bigint,
  max_input_tokens integer,max_output_tokens integer,context_tokens integer)
language plpgsql volatile security definer set search_path='' as $$
declare
  actor uuid:=auth.uid(); ts timestamptz;
  pick smartcampus_private.assistant_optional_preview_selection%rowtype;
  v smartcampus_private.assistant_optional_preview_review%rowtype;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and actor is not null and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=clock_timestamp();
  select s.* into pick from smartcampus_private.assistant_optional_preview_selection s
    where s.deployment=p_deployment and s.owner_key=actor for share;
  if not found then return; end if;
  select x.* into v from smartcampus_private.assistant_optional_preview_review x
    where (x.proof_digest,x.owner_key,x.deployment,x.build_sha,x.tenant)
        =(pick.proof_digest,actor,p_deployment,p_sha,p_tenant)
      and x.revoked_at is null and x.reviewed_at<=ts and x.expires_at>ts
      and x.window_lo<=ts and x.window_hi>ts+interval '30 seconds' for share;
  route_state:='revoked';
  if not found or pick.revoked_at is not null or not public.current_user_has_active_consent()
      or not smartcampus_private.assistant_optional_preview_archive(v,ts) then
    return next; return;
  end if;
  perform 1 from smartcampus_private.assistant_provider_policy q
    where (q.provider,q.model,q.operator,q.recipient_id,q.quota_scope)
       =(v.provider,v.model,v.operator,v.recipient,v.quota_scope)
      and (q.max_input_tokens,q.max_output_tokens,q.context_tokens)
          =(v.max_input_tokens,v.max_output_tokens,v.context_tokens)
      and q.synthetic_only and q.approved and q.verified_free and q.privacy_verified and q.account_verified
      and q.valid_until>ts for share;
  if not found or not smartcampus_private.assistant_optional_preview_time_gate(v,clock_timestamp())
       or exists(select from smartcampus_private.assistant_optional_preview_charge c
         where c.provider=v.provider and c.quota_scope=v.quota_scope and c.scope_blocked)
    then return next; return; end if;
  route_state:='active';
  provider:=v.provider; model:=v.model; operator:=v.operator; recipient:=v.recipient;
  document_id:=v.document_id; quota_scope:=v.quota_scope; evidence_digest:=v.proof_digest;
  key_sha256:=v.key_sha256; notice_version:=pick.notice_version;
  verified_at:=floor(extract(epoch from v.reviewed_at))::bigint;
  expires_at:=floor(extract(epoch from v.expires_at))::bigint;
  max_input_tokens:=v.max_input_tokens; max_output_tokens:=v.max_output_tokens; context_tokens:=v.context_tokens;
  return next;
end $$;

create function smartcampus_private.assistant_optional_preview_gate(
  p_operation uuid,p_provider text,p_model text,p_operator text,p_recipient text,p_notice text,
  p_source text,p_deployment text,p_sha text,p_tenant text,p_scope text,p_proof text,
  p_permit text,p_now timestamptz)
returns text language plpgsql security invoker set search_path='' as $$
declare
  o smartcampus_private.assistant_operations%rowtype;
  v smartcampus_private.assistant_optional_preview_review%rowtype;
  actor uuid:=auth.uid();
begin
  if (p_permit is null or p_permit !~ '^[a-f0-9]{64}$' or p_proof is null
      or p_proof !~ '^[a-f0-9]{64}$' or p_proof=repeat('0',64) or p_permit=repeat('0',64) or p_scope is null or p_scope not like 'optional-v2-%')
    then return 'route_unverified'; end if;
  select * into v from smartcampus_private.assistant_optional_preview_review
   where proof_digest=p_proof and (provider,model,operator,recipient,deployment,build_sha,tenant,quota_scope,owner_key)
     =(p_provider,p_model,p_operator,p_recipient,p_deployment,p_sha,p_tenant,p_scope,actor)
     and permit_sha256=pg_catalog.sha256(pg_catalog.convert_to(p_permit,'UTF8'))
     and revoked_at is null and reviewed_at<=p_now and expires_at>p_now
     and window_lo<=p_now and window_hi>p_now+interval '30 seconds' for share;
  if not found then return 'route_unverified'; end if;
  perform 1 from smartcampus_private.assistant_optional_preview_selection s
    where (s.deployment,s.owner_key,s.proof_digest,s.notice_version)=(p_deployment,actor,p_proof,p_notice)
      and s.revoked_at is null for share;
  if not found then return 'route_unverified'; end if;
  -- Do not let changed scope labels or an overlapping provider window reset
  -- charges or a sticky unknown/overage block, even after a new review.
  if exists(select from smartcampus_private.assistant_optional_preview_charge c where c.provider=p_provider
     and (c.quota_scope<>p_scope or c.scope_blocked
          or (c.window_lo<v.window_hi and v.window_lo<c.window_hi
              and (c.window_lo,c.window_hi)<>(v.window_lo,v.window_hi)))) then return 'capacity_unverified'; end if;
  select * into o from smartcampus_private.assistant_operations where id=p_operation and owner_key=actor for update;
  if not found then return 'resource_missing'; end if;
  if o.routing_policy_version<>2 or o.routing_fallback_permitted or o.lease_until<=p_now
       or o.state not in ('pending','sending')
       or (o.created_at at time zone 'Asia/Almaty')::date<>(p_now at time zone 'Asia/Almaty')::date
    then return 'operation_conflict'; end if;
  if o.consent_epoch is null or o.notice_version is distinct from p_notice
       or o.source_fingerprint is distinct from p_source then return 'assistant_notice_changed'; end if;
  if o.document_id is distinct from v.document_id then return 'skipped_policy'; end if;
  if not smartcampus_private.assistant_optional_preview_archive(v,p_now) then return 'skipped_policy'; end if;
  perform 1 from public.documents d join public.threads t on (d.owner_key,d.course_id)=(t.owner_key,t.course_id)
    where d.owner_key=actor and d.id=o.document_id and t.id=o.thread_id and t.deleted_at is null for share of t;
  if not found then return 'resource_missing'; end if;
  perform 1 from smartcampus_private.assistant_provider_policy q
    where (q.provider,q.model,q.operator,q.recipient_id,q.quota_scope)=(p_provider,p_model,p_operator,p_recipient,p_scope)
    and (q.max_input_tokens,q.max_output_tokens,q.context_tokens)
      =(v.max_input_tokens,v.max_output_tokens,v.context_tokens)
    and q.synthetic_only and q.approved and q.verified_free and q.privacy_verified and q.account_verified
    and q.valid_until>p_now for share;
  if not found then return 'route_unverified'; end if;
  perform 1 from smartcampus_private.assistant_consents c
    where c.owner_key=actor and c.notice_version=p_notice and c.accepted_at=o.consent_epoch
      and c.revoked_at is null and c.recipients=array[p_recipient]::text[]
      and not c.include_recent_context and not c.include_tasks for share;
  if not found then return 'assistant_consent_required'; end if;
  if (select count(*) from smartcampus_private.assistant_operations r where r.owner_key=actor
      and r.first_sent_at is not null and r.day_almaty=(p_now at time zone 'Asia/Almaty')::date)>=15
    then return 'assistant_daily_limit'; end if;
  return 'ok';
end
$$;

create function smartcampus_private.assistant_optional_preview_reserve(
  p_operation uuid,p_provider text,p_model text,p_operator text,p_recipient text,p_notice text,p_source text,
  p_input integer,p_output integer,p_deployment text,p_sha text,p_tenant text,p_scope text,p_proof text,p_permit text)
returns text language plpgsql security definer set search_path='' as $$
declare
  ts timestamptz;
  v smartcampus_private.assistant_optional_preview_review%rowtype;
  q smartcampus_private.assistant_provider_policy%rowtype;
  token_units bigint;
  outcome text;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and auth.uid() is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=clock_timestamp();
  outcome:=smartcampus_private.assistant_optional_preview_gate(
    p_operation,p_provider,p_model,p_operator,p_recipient,p_notice,p_source,p_deployment,p_sha,p_tenant,
    p_scope,p_proof,p_permit,ts);
  if outcome<>'ok' then return outcome; end if;
  select * into strict v from smartcampus_private.assistant_optional_preview_review where proof_digest=p_proof;
  select * into strict q from smartcampus_private.assistant_provider_policy where provider=p_provider;
  ts:=clock_timestamp();
  if not smartcampus_private.assistant_optional_preview_time_gate(v,ts) then return 'route_unverified'; end if;
  if not exists(select from smartcampus_private.assistant_operations o where o.id=p_operation and o.lease_until>ts
      and (o.created_at at time zone 'Asia/Almaty')::date=(ts at time zone 'Asia/Almaty')::date)
    then return 'operation_conflict'; end if;
  if p_input is null or p_output is null or p_input not between 1 and q.max_input_tokens
     or p_output not between 1 and q.max_output_tokens or p_input+p_output>q.context_tokens
    then return 'skipped_context_limit'; end if;
  if exists(select from smartcampus_private.assistant_operations where id=p_operation and first_sent_at is not null)
     or exists(select from smartcampus_private.assistant_attempts where operation_id=p_operation)
     or exists(select from smartcampus_private.assistant_optional_preview_charge where proof_digest=p_proof)
    then return 'operation_conflict'; end if;
  token_units:=p_input::bigint+p_output;
  if exists(select from smartcampus_private.assistant_optional_preview_charge c
      where c.provider=p_provider and c.quota_scope=p_scope and c.reserved_at>ts-interval '2 minutes'
      group by c.provider having count(*)+1+v.outside_rpm+v.rpm_margin>v.max_rpm
            or sum(c.charged_tokens)+token_units+v.outside_tpm+v.tpm_margin>v.max_tpm)
       or token_units+v.outside_tpm+v.tpm_margin>v.max_tpm
       then return 'skipped_minute_limit'; end if;
  if v.base_requests+v.request_margin+1+(select count(*) from smartcampus_private.assistant_optional_preview_charge c
      where (c.provider,c.quota_scope,c.window_lo,c.window_hi)=(p_provider,p_scope,v.window_lo,v.window_hi))>v.cap_requests
     or v.base_tokens+v.token_margin+token_units+coalesce((select sum(c.charged_tokens)
       from smartcampus_private.assistant_optional_preview_charge c
       where (c.provider,c.quota_scope,c.window_lo,c.window_hi)=(p_provider,p_scope,v.window_lo,v.window_hi)),0)>v.cap_tokens
    then return 'skipped_daily_limit'; end if;
  insert into smartcampus_private.assistant_optional_preview_charge
    (proof_digest,provider,quota_scope,operation_id,reserved_at,window_lo,window_hi,input_estimate,charged_tokens)
    values(p_proof,p_provider,p_scope,p_operation,ts,v.window_lo,v.window_hi,p_input,token_units);
  insert into smartcampus_private.assistant_attempts
    (operation_id,attempt_no,provider,model,quota_scope,status,sent_at,reserved_units,estimated_input_tokens,
     max_output_tokens,optional_preview_digest)
    values(p_operation,1,p_provider,p_model,p_scope,'sending',ts,token_units,p_input,p_output,p_proof);
  update smartcampus_private.assistant_operations set state='sending' where id=p_operation and owner_key=auth.uid();
  return 'ok';
end
$$;

create function smartcampus_private.assistant_optional_preview_mark(
  p_operation uuid,p_provider text,p_model text,p_operator text,p_recipient text,p_notice text,p_source text,
  p_deployment text,p_sha text,p_tenant text,p_scope text,p_proof text,p_permit text)
returns text language plpgsql security definer set search_path='' as $$
declare
  ts timestamptz;
  a smartcampus_private.assistant_attempts%rowtype;
  q smartcampus_private.assistant_provider_policy%rowtype;
  v smartcampus_private.assistant_optional_preview_review%rowtype;
  outcome text;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and auth.uid() is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=clock_timestamp();
  outcome:=smartcampus_private.assistant_optional_preview_gate(
    p_operation,p_provider,p_model,p_operator,p_recipient,p_notice,p_source,p_deployment,p_sha,p_tenant,
    p_scope,p_proof,p_permit,ts);
  if outcome<>'ok' then return outcome; end if;
  select * into a from smartcampus_private.assistant_attempts
    where operation_id=p_operation and provider=p_provider and model=p_model and quota_scope=p_scope
      and optional_preview_digest=p_proof for update;
  if not found then return 'resource_missing'; end if;
  if a.dispatch_marked_at is not null then return 'already_marked'; end if;
  if a.status<>'sending' then return 'operation_conflict'; end if;
  select * into strict q from smartcampus_private.assistant_provider_policy where provider=p_provider;
  if a.estimated_input_tokens>q.max_input_tokens or a.max_output_tokens>q.max_output_tokens
     or a.estimated_input_tokens+a.max_output_tokens>q.context_tokens then return 'skipped_context_limit'; end if;
  perform 1 from smartcampus_private.assistant_optional_preview_charge
    where proof_digest=p_proof and operation_id=p_operation and not scope_blocked for update;
  if not found then return 'capacity_unverified'; end if;
  select * into strict v from smartcampus_private.assistant_optional_preview_review where proof_digest=p_proof;
  ts:=clock_timestamp();
  if not smartcampus_private.assistant_optional_preview_time_gate(v,ts) then return 'route_unverified'; end if;
  if not exists(select from smartcampus_private.assistant_operations o where o.id=p_operation
                   and o.state='sending' and o.first_sent_at is null and o.lease_until>ts)
     or ts<a.sent_at or date_trunc('minute',ts,'UTC')<>date_trunc('minute',a.sent_at,'UTC')
    then return 'hold_expired'; end if;
  update smartcampus_private.assistant_attempts set dispatch_marked_at=ts,optional_preview_mark=ts
    where operation_id=p_operation and attempt_no=a.attempt_no;
  update smartcampus_private.assistant_operations set first_sent_at=ts
    where id=p_operation and owner_key=auth.uid() and state='sending';
  if not found then raise exception using errcode='P0001',message='assistant_hold_incomplete'; end if;
  return 'ok';
end
$$;

-- Existing settlement cannot close an optional record: it cannot write the
-- terminal witness, and its partial quota writes roll back with the check.
alter table smartcampus_private.assistant_attempts
  add column optional_preview_terminal text,
  add constraint assistant_attempts_optional_terminal_check check (
    optional_preview_digest is null or
    (status='sending' and optional_preview_terminal is null) or
    (status<>'sending' and optional_preview_terminal is not distinct from status));

create function smartcampus_private.assistant_optional_preview_abandon(p_operation uuid,p_provider text)
returns text language plpgsql security definer set search_path='' as $$
declare a smartcampus_private.assistant_attempts%rowtype;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and auth.uid() is not null
      and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  select t.* into a from smartcampus_private.assistant_attempts t
    join smartcampus_private.assistant_operations o on o.id=t.operation_id
    where o.owner_key=auth.uid() and t.operation_id=p_operation and t.provider=p_provider
      and t.optional_preview_digest is not null for update of t;
  if not found then return 'resource_missing'; end if;
  if a.dispatch_marked_at is not null then return 'already_marked'; end if;
  if a.status='rejected' and a.error_class='not_dispatched' then return 'abandoned'; end if;
  if a.status<>'sending' then return 'operation_conflict'; end if;
  -- No rebate: proof stays spent and the independent account cap is conservative.
  update smartcampus_private.assistant_attempts set
    status='rejected',optional_preview_terminal='rejected',settled_at=clock_timestamp(),error_class='not_dispatched'
    where operation_id=p_operation and attempt_no=a.attempt_no;
  return 'abandoned';
end
$$;

create function smartcampus_private.assistant_optional_preview_settle(
  p_operation uuid,p_provider text,p_state text,p_input integer,p_output integer,p_error text,p_latency integer)
returns text language plpgsql security definer set search_path='' as $$
declare
  a smartcampus_private.assistant_attempts%rowtype;
  ts timestamptz;
  safe_state text;
  safe_error text;
  overrun boolean;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and auth.uid() is not null
      and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_state is null or p_state not in ('succeeded','rejected','blocked','invalid','uncertain')
     or (p_input is null)<>(p_output is null) or p_input not between 0 and 4000000 or p_output not between 0 and 4000000
     or p_latency not between 0 and 600000
     or (p_state='succeeded' and p_error is not null)
     or (p_state<>'succeeded' and (p_error is null or p_error not in
       ('rate_limit','provider_unavailable','auth','skipped_billing','provider_blocked','invalid_output','uncertain')))
    then return 'invalid_settlement'; end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=clock_timestamp();
  select t.* into a from smartcampus_private.assistant_attempts t
    join smartcampus_private.assistant_operations o on o.id=t.operation_id
    where o.owner_key=auth.uid() and t.operation_id=p_operation and t.provider=p_provider
      and t.optional_preview_digest is not null for update of t;
  if not found then return 'resource_missing'; end if;
  if a.dispatch_marked_at is null then return 'operation_conflict'; end if;
  if a.status<>'sending' then return a.status; end if;
  overrun:=coalesce(p_input>a.estimated_input_tokens or p_output>a.max_output_tokens,false);
  safe_state:=case when overrun or (p_state='succeeded' and coalesce(p_input,0)=0) then 'uncertain' else p_state end;
  safe_error:=case when safe_state='uncertain' then 'uncertain' else p_error end;
  -- Never refund ambiguous or metered sends. Safety stop is sticky across
  -- review/key rotations until operator reconciles and explicitly clears.
  update smartcampus_private.assistant_optional_preview_charge
    set charged_tokens=greatest(charged_tokens,coalesce(p_input::bigint+p_output,0)),
        scope_blocked=scope_blocked or safe_state='uncertain'
          or (p_input is null and safe_state<>'rejected')
          or coalesce(safe_error in ('auth','skipped_billing','provider_blocked'),false)
    where proof_digest=a.optional_preview_digest and operation_id=p_operation;
  if not found then raise exception using errcode='P0001',message='assistant_hold_incomplete'; end if;
  update smartcampus_private.assistant_attempts set
    status=safe_state,optional_preview_terminal=safe_state,settled_at=ts,error_class=safe_error,
    input_tokens=p_input,output_tokens=p_output,actual_units=p_input::bigint+p_output,latency_ms=p_latency
    where operation_id=p_operation and attempt_no=a.attempt_no;
  return safe_state;
end
$$;

-- Original cleanup is preserved for legacy/Cloudflare. Optional marked
-- stale operations retain budget and block the scope; unmarked do not count
-- as student sends even though their reviewed budget is conservatively held.
create or replace function smartcampus_private.assistant_sweep() returns integer
language plpgsql security definer set search_path='' as $$
declare
  a record;
  picked uuid[];
  at_time timestamptz;
  changed integer;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api' and auth.uid() is not null
      and smartcampus_private.workspace_access_status()='active',false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  at_time:=clock_timestamp();
  select array_agg(x.id) into picked from (
    select id from smartcampus_private.assistant_operations
    where state in ('pending','sending') and lease_until<=at_time
    order by lease_until,id limit 50 for update skip locked
  ) x;
  if picked is null then return 0; end if;
  for a in select operation_id,provider from smartcampus_private.assistant_attempts
    where operation_id=any(picked) and optional_preview_digest is null
      and provider in ('openrouter','gemini','cloudflare')
      and status='sending' and dispatch_marked_at is null
  loop
    perform smartcampus_private.assistant_reverse_unmarked_hold(a.operation_id,a.provider);
  end loop;
  update smartcampus_private.assistant_attempts set
    status='rejected',optional_preview_terminal='rejected',settled_at=at_time,error_class='not_dispatched'
    where operation_id=any(picked) and optional_preview_digest is not null
      and status='sending' and dispatch_marked_at is null;
  update smartcampus_private.assistant_optional_preview_charge c set scope_blocked=true
    from smartcampus_private.assistant_attempts ax
    where ax.operation_id=any(picked) and c.proof_digest=ax.optional_preview_digest
      and ax.status='sending' and ax.dispatch_marked_at is not null;
  with settled as (
    update smartcampus_private.assistant_attempts t
    set status='uncertain',settled_at=at_time,error_class='dispatch_interrupted',
        optional_preview_terminal=case when t.optional_preview_digest is not null then 'uncertain' end
    where t.operation_id=any(picked) and t.status='sending'
    returning t.operation_id
  )
  update smartcampus_private.assistant_operations o
  set state=case when exists(select 1 from settled t where t.operation_id=o.id) then 'uncertain' else 'cancelled' end,
      error_class=case when exists(select 1 from settled t where t.operation_id=o.id)
                  then 'dispatch_interrupted' else 'lease_expired' end
  where o.id=any(picked);
  get diagnostics changed=ROW_COUNT;
  return changed;
end
$$;

revoke all on function
  smartcampus_private.assistant_optional_preview_archive(smartcampus_private.assistant_optional_preview_review,timestamptz),
  smartcampus_private.assistant_optional_preview_time_gate(smartcampus_private.assistant_optional_preview_review,timestamptz)
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
revoke all on function smartcampus_private.assistant_optional_preview_select(text,text,text)
  from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.assistant_optional_preview_select(text,text,text)
  to smartcampus_workspace_api;
revoke all on function smartcampus_private.assistant_optional_preview_gate(
    uuid,text,text,text,text,text,text,text,text,text,text,text,text,timestamptz)
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
revoke all on function
  smartcampus_private.assistant_optional_preview_reserve(uuid,text,text,text,text,text,text,integer,integer,text,text,text,text,text,text),
  smartcampus_private.assistant_optional_preview_mark(uuid,text,text,text,text,text,text,text,text,text,text,text,text),
  smartcampus_private.assistant_optional_preview_abandon(uuid,text),
  smartcampus_private.assistant_optional_preview_settle(uuid,text,text,integer,integer,text,integer)
  from public,anon,authenticated,service_role;
grant execute on function
  smartcampus_private.assistant_optional_preview_reserve(uuid,text,text,text,text,text,text,integer,integer,text,text,text,text,text,text),
  smartcampus_private.assistant_optional_preview_mark(uuid,text,text,text,text,text,text,text,text,text,text,text,text),
  smartcampus_private.assistant_optional_preview_abandon(uuid,text),
  smartcampus_private.assistant_optional_preview_settle(uuid,text,text,integer,integer,text,integer)
  to smartcampus_workspace_api;

-- Ordinary/direct history publication retains its old shape. Optional
-- witnessed history is inserted only by the exact post-settlement RPC.
alter policy assistant_history_publish on smartcampus_private.assistant_message_metadata with check (
  provider not in ('zai','axforge')
  and owner_key=(select auth.uid()) and (select public.current_user_has_active_consent())
  and not exists (
    select from smartcampus_private.assistant_operations o
    join smartcampus_private.assistant_attempts a on a.operation_id=o.id
    where o.owner_key=assistant_message_metadata.owner_key and o.message_id=assistant_message_metadata.message_id
      and a.optional_preview_digest is not null
  )
  and exists(
    select 1 from public.messages m
    join public.threads t on (t.owner_key,t.id)=(m.owner_key,m.thread_id)
    join public.courses c on (c.owner_key,c.id)=(t.owner_key,t.course_id)
    join public.documents d on (d.owner_key,d.course_id)=(c.owner_key,c.id)
    where (m.owner_key,m.thread_id,m.id)=(assistant_message_metadata.owner_key,
      assistant_message_metadata.thread_id,assistant_message_metadata.message_id)
      and d.id=assistant_message_metadata.document_id and d.deleted_at is null and d.ingestion_status='ready'
      and t.deleted_at is null and c.deleted_at is null and m.deleted_at is null and m.role='assistant'
      and case when outcome in ('grounded','partial','conflict')
        then m.answer_kind='grounded' and m.citation_count>0
        else m.answer_kind='insufficient' and m.citation_count=0 end
  )
);

-- An optional Gemini/OpenRouter pair must not preinsert an unassociated
-- ordinary metadata label, then associate it with a witnessed operation.
create function smartcampus_private.assistant_optional_no_prelabel() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  if new.state='succeeded' and (old.state,old.message_id) is distinct from (new.state,new.message_id)
    and exists(select from smartcampus_private.assistant_attempts a
        where a.operation_id=new.id and a.optional_preview_digest is not null)
    and exists(select from smartcampus_private.assistant_message_metadata m where m.message_id=new.message_id)
    then raise exception using errcode='42501',message='optional_history_requires_witness'; end if;
  return new;
end $$;
revoke all on function smartcampus_private.assistant_optional_no_prelabel()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
create trigger assistant_optional_no_prelabel before update of state,message_id
  on smartcampus_private.assistant_operations for each row
  execute function smartcampus_private.assistant_optional_no_prelabel();

-- The final write happens in the same transaction as success/settlement.
-- Enforce history and settlement atomicity, even if the API forgot the RPC.
create function smartcampus_private.assistant_optional_history_required() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  if new.state='succeeded' and exists(
    select from smartcampus_private.assistant_attempts a
    where a.operation_id=new.id and a.optional_preview_digest is not null
    and (a.status<>'succeeded' or a.optional_preview_mark is null or not exists (
      select from smartcampus_private.assistant_message_metadata m
       where (m.message_id,m.owner_key,m.thread_id,m.document_id,m.provider,m.model)=
             (new.message_id,new.owner_key,new.thread_id,new.document_id,a.provider,a.model)
    ))) then raise exception using errcode='42501',message='optional_history_requires_witness'; end if;
  return null;
end $$;
revoke all on function smartcampus_private.assistant_optional_history_required()
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
create constraint trigger assistant_optional_history_required after update of state,message_id
  on smartcampus_private.assistant_operations deferrable initially deferred for each row when (
    new.state='succeeded' and (old.state is distinct from new.state
      or (new.message_id is not null and old.message_id is distinct from new.message_id))
  ) execute function smartcampus_private.assistant_optional_history_required();

create function smartcampus_private.assistant_record_optional_message(
  p_operation uuid,p_message uuid,p_provider text,p_model text,p_outcome text)
returns text language plpgsql security definer set search_path='' as $$
declare
  actor uuid:=auth.uid();
  ts timestamptz;
  o smartcampus_private.assistant_operations%rowtype;
  a smartcampus_private.assistant_attempts%rowtype;
  v smartcampus_private.assistant_optional_preview_review%rowtype;
  m public.messages%rowtype;
  n integer;
  high integer;
  sane boolean;
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
      and actor is not null and public.current_user_has_active_consent(),false) then
    raise exception using errcode='42501',message='actor_required';
  end if;
  if p_message is null or p_provider is null or p_model is null or p_outcome is null
     or p_outcome not in ('grounded','partial','conflict','missing','clarify','social')
    then return 'operation_conflict'; end if;
  perform pg_catalog.pg_advisory_xact_lock(11706031,1);
  ts:=clock_timestamp();
  select * into o from smartcampus_private.assistant_operations x
    where x.id=p_operation and x.owner_key=actor and x.message_id=p_message and x.state='succeeded'
      and x.routing_policy_version=2 and not x.routing_fallback_permitted
      and x.consent_epoch is not null and x.lease_until>ts for update;
  if not found then return 'operation_conflict'; end if;
  select * into a from smartcampus_private.assistant_attempts x
    where x.operation_id=o.id and (x.provider,x.model)=(p_provider,p_model)
      and x.optional_preview_digest is not null and x.status='succeeded'
      and x.optional_preview_mark is not null and x.optional_preview_mark=x.dispatch_marked_at
      and x.settled_at>=x.dispatch_marked_at and x.error_class is null
      and x.input_tokens between 1 and x.estimated_input_tokens
      and x.output_tokens between 1 and x.max_output_tokens for share;
  if not found or a.dispatch_marked_at is distinct from o.first_sent_at then return 'operation_conflict'; end if;
  perform 1 from smartcampus_private.assistant_optional_preview_charge c
    where (c.proof_digest,c.operation_id,c.provider,c.quota_scope)
        =(a.optional_preview_digest,o.id,a.provider,a.quota_scope)
      and not c.scope_blocked for share;
  if not found then return 'operation_conflict'; end if;
  select x.* into v from smartcampus_private.assistant_optional_preview_review x
    join smartcampus_private.assistant_optional_preview_selection s
      on (s.deployment,s.owner_key,s.proof_digest)=(x.deployment,x.owner_key,x.proof_digest)
    where (x.proof_digest,x.owner_key,x.document_id,x.provider,x.model,x.quota_scope)
        =(a.optional_preview_digest,actor,o.document_id,a.provider,a.model,a.quota_scope)
      and s.notice_version=o.notice_version and s.revoked_at is null and x.revoked_at is null for share of x,s;
  if not found or not smartcampus_private.assistant_optional_preview_time_gate(v,ts)
       or not smartcampus_private.assistant_optional_preview_archive(v,ts) then return 'route_unverified'; end if;
  perform 1 from smartcampus_private.assistant_provider_policy q
    where (q.provider,q.model,q.operator,q.recipient_id,q.quota_scope)
       =(v.provider,v.model,v.operator,v.recipient,v.quota_scope)
      and (q.max_input_tokens,q.max_output_tokens,q.context_tokens)
        =(v.max_input_tokens,v.max_output_tokens,v.context_tokens)
      and q.synthetic_only and q.approved and q.verified_free and q.privacy_verified and q.account_verified
      and q.valid_until>ts for share;
  if not found then return 'route_unverified'; end if;
  perform 1 from smartcampus_private.assistant_consents c
    where c.owner_key=actor and c.notice_version=o.notice_version and c.accepted_at=o.consent_epoch
      and c.revoked_at is null and c.recipients=array[v.recipient]::text[]
      and not c.include_recent_context and not c.include_tasks for share;
  if not found then return 'assistant_consent_required'; end if;
  perform 1 from smartcampus_private.workspace_requests r
    where (r.owner_key,r.operation_id,r.fingerprint)=(actor,o.operation_key,o.request_fingerprint)
      and r.result @> '{"assistant":true,"pending":true}'::jsonb for update;
  if not found then return 'operation_conflict'; end if;
  select x.* into m from public.messages x
    join public.threads t on (t.owner_key,t.id)=(x.owner_key,x.thread_id)
    join public.documents d on (d.owner_key,d.course_id)=(t.owner_key,t.course_id)
    where (x.owner_key,x.thread_id,x.id,d.id)=(actor,o.thread_id,p_message,o.document_id)
      and t.deleted_at is null and x.deleted_at is null and x.role='assistant' and x.locale='en'
      and x.created_at>=o.created_at for share of x,t;
  if not found or not coalesce(case when p_outcome in ('grounded','partial','conflict')
      then m.answer_kind='grounded' and m.citation_count between 1 and 32
      else m.answer_kind='insufficient' and m.citation_count=0 end,false)
    then return 'operation_conflict'; end if;
  if not exists(select 1 from public.messages u where u.owner_key=actor and u.thread_id=o.thread_id
      and u.role='user' and u.deleted_at is null and u.created_at=m.created_at and u.chat_seq<m.chat_seq
      and u.locale='en' and u.content=
       'Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable.')
    then return 'operation_conflict'; end if;
  select count(*)::integer,max(c.ordinal),bool_and(coalesce(x.id is not null and c.document_id=o.document_id
      and c.ordinal>=1 and c.quote_start>=0 and c.quote_end>c.quote_start
      and c.quote_end<=char_length(x.excerpt)
      and c.quote_hash=encode(sha256(convert_to(x.locator,'UTF8')||decode('00','hex')
         ||convert_to(substring(x.excerpt from c.quote_start+1 for c.quote_end-c.quote_start),'UTF8')),'hex'),false))
    into n,high,sane from public.message_citations c
      left join public.document_chunks x
        on (x.owner_key,x.document_id,x.id)=(c.owner_key,c.document_id,c.chunk_id) and x.deleted_at is null
    where c.owner_key=actor and c.message_id=m.id;
  if n<>m.citation_count or (n>0 and (high<>n or sane is not true)) then return 'operation_conflict'; end if;
  ts:=clock_timestamp();
  if not smartcampus_private.assistant_optional_preview_time_gate(v,ts) or o.lease_until<=ts
     then return 'route_unverified'; end if;
  insert into smartcampus_private.assistant_message_metadata(message_id,owner_key,thread_id,document_id,provider,model,outcome)
    values(p_message,actor,o.thread_id,o.document_id,a.provider,a.model,p_outcome) on conflict do nothing;
  if not found then return 'operation_conflict'; end if;
  return 'ok';
end $$;
revoke all on function smartcampus_private.assistant_record_optional_message(uuid,uuid,text,text,text)
  from public,anon,authenticated,service_role;
grant execute on function smartcampus_private.assistant_record_optional_message(uuid,uuid,text,text,text)
  to smartcampus_workspace_api;
commit;
