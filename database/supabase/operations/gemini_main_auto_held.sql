-- Additive, dormant. Requires the exact adult-client gate, existing shared
-- personal meter and Auto parent installer. No rows/config, provider keys,
-- issuer enrollment, or live changes are created by this operation.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';
create schema sc_gemini_main;
revoke all on schema sc_gemini_main from public,anon,authenticated,service_role,smartcampus_workspace_api;
create table sc_gemini_main.project(
 singleton boolean primary key default true check(singleton),
 project_pin text not null unique check(project_pin collate "C" ~ '^[0-9a-f]{64}$'),
 credential_pin text not null check(credential_pin collate "C" ~ '^[0-9a-f]{64}$'),
 approval_pin text not null check(approval_pin collate "C" ~ '^[0-9a-f]{64}$'),
 deployment text not null, source_sha text not null, db_ref text not null,
 issue_seq bigint not null, revoke_seq bigint not null,
 enabled boolean not null default false,
 whole_client_adult_professional_verified boolean not null,
 free_unbilled_verified boolean not null,
 single_project_writer_verified boolean not null,
 prior_usage_reconciled boolean not null,
 terms_version text not null check(terms_version='google-gemini-api-2026-03-23'),
 checked_at timestamptz not null,
 valid_until timestamptz not null check(valid_until>checked_at and valid_until<=checked_at+interval '24 hours'),
 opened_at timestamptz not null,
 opening_day date not null check(opening_day=(opened_at at time zone 'America/Los_Angeles')::date),
 opening_used_upper integer not null check(opening_used_upper between 0 and 450),
 opening_65s_quiet_verified boolean not null check(opening_65s_quiet_verified),
 rpm integer not null default 13 check(rpm between 1 and 13),
 input_tpm integer not null default 225000 check(input_tpm between 1 and 225000),
 rpd integer not null default 450 check(rpd between 1 and 450),
 fence bigint not null default 0,
 check(opened_at<=checked_at),
 check(project_pin<>repeat('0',64) and credential_pin<>repeat('0',64) and approval_pin<>repeat('0',64))
);
-- Latest separate signed Gemini provider manifest. The application
-- verifies the owner EdDSA signature/type/audience and exact canonical V1 or separately verified V2 static
-- host before using it; the native boundary pins the exact newest row and
-- both digests, preventing mutable approval text from inheriting authority.
create table sc_gemini_main.provider_authority(
 singleton boolean primary key default true check(singleton),
 deployment text not null, sequence bigint not null check(sequence>0),
 disabled boolean not null default true,
 capsule text not null check(length(capsule) between 1 and 32768),
 manifest text not null check(length(manifest) between 1 and 16000),
 capsule_sha text not null check(capsule_sha=encode(sha256(convert_to(capsule,'UTF8')),'hex')),
 manifest_sha text not null check(manifest_sha=encode(sha256(convert_to(manifest,'UTF8')),'hex')),
 valid_until timestamptz not null
);
-- A catalogue approval is for exact public/right-cleared source revision and
-- extracted text, not for each arbitrary upload. Identical owned copies can
-- match. No source bytes or private course title are stored here.
create table sc_gemini_main.edition(
 source_sha text not null check(source_sha collate "C" ~ '^[0-9a-f]{64}$'),
 text_sha text not null check(text_sha collate "C" ~ '^[0-9a-f]{64}$'),
 rights_pin text not null check(rights_pin collate "C" ~ '^[0-9a-f]{64}$' and rights_pin<>repeat('0',64)),
 approval_pin text not null check(approval_pin collate "C" ~ '^[0-9a-f]{64}$' and approval_pin<>repeat('0',64)),
 public_nonpersonal_nonconfidential_verified boolean not null,
 valid_until timestamptz not null,
 revoked_at timestamptz,
 primary key(source_sha,text_sha)
);
create table sc_gemini_main.fact(
 source_sha text not null, text_sha text not null,
 ordinal smallint not null check(ordinal between 1 and 24),
 topic text not null check(topic in ('objective','grading','deadlines','overview','deliverable')),
 chunk_index integer not null check(chunk_index between 0 and 499),
 locator text not null check(locator collate "C" ~ '^(page|paragraph):[1-9][0-9]{0,4}$'),
 quote_start integer not null check(quote_start between 0 and 1199),
 quote_end integer not null check(quote_end between quote_start+1 and least(1200,quote_start+750)),
 quote_hash text not null check(quote_hash collate "C" ~ '^[0-9a-f]{64}$'),
 primary key(source_sha,text_sha,ordinal),
 foreign key(source_sha,text_sha) references sc_gemini_main.edition,
 unique(source_sha,text_sha,topic,chunk_index)
);
-- One verified edge assertion belongs to exactly one current Auto parent,
-- authenticated Supabase session and reviewed frontend/backend deployment.
-- Only the restricted server binder below can write it; no public RPC.
create table sc_gemini_main.region(
 turn uuid primary key references smartcampus_private.auto_chat_turns(id) on delete cascade,
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 session_id uuid not null, deployment text not null,
 frontend_deployment text not null, frontend_sha text not null,
 country text not null check(country='KZ'),
 evidence_pin text not null unique check(evidence_pin collate "C" ~ '^[0-9a-f]{64}$' and evidence_pin<>repeat('0',64)),
 checked_at timestamptz not null, valid_until timestamptz not null
 check(valid_until>checked_at and valid_until<=checked_at+interval '120 seconds')
);
create table sc_gemini_main.consent(
 actor uuid primary key references public.auth_profiles(owner_key) on delete cascade,
 notice text not null check(notice='workspace-gemini-free-v1'),
 base_epoch timestamptz not null, epoch uuid not null,
 accepted_at timestamptz not null, revoked_at timestamptz
);
-- Consent operation receipts are actor-scoped and strictly ordered. The
-- cursor exists even after a first withdrawal and is never reset/reused while
-- the account exists; a lost ACK can replay only its prior operation, not
-- reapply an old acceptance over a later withdrawal. No document or raw input.
create table sc_gemini_main.consent_cursor(
 actor uuid primary key references public.auth_profiles(owner_key) on delete cascade,
 revision bigint not null check(revision between 1 and 9007199254740991)
);
create table sc_gemini_main.consent_operation(
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 operation_key uuid not null, notice text not null check(notice='workspace-gemini-free-v1'),
 accepted boolean not null, expected_revision bigint not null check(expected_revision between 0 and 9007199254740990),
 applied_revision bigint not null check(applied_revision>expected_revision and applied_revision<=9007199254740991
   and (not accepted or applied_revision=expected_revision+1)),
 applied_at timestamptz not null default clock_timestamp(),
 primary key(actor,operation_key), unique(actor,applied_revision)
);
-- No user ID or content stored in the project budget. The opaque parent UUID
-- is sufficient to bind the current owned parent and retain spend after account
-- cleanup. A lost ACK / unknown spend is never automatically refunded.
create table sc_gemini_main.egress(
 turn uuid primary key, project_pin text not null references sc_gemini_main.project(project_pin),
 receipt uuid not null unique, capability_pin text not null unique,
 wire_pin text not null, scope_pin text not null,
 reserved_input integer not null check(reserved_input between 1 and 64000),
 reserved_output integer not null check(reserved_output between 1 and 512),
 marked_at timestamptz not null,
 pacific_day date generated always as ((marked_at at time zone 'America/Los_Angeles')::date) stored,
 launch_not_after timestamptz not null check(launch_not_after between marked_at+interval '3 seconds' and marked_at+interval '5 seconds'),
 phase text not null check(phase in ('marked','claimed','known','not_sent','unknown','reconciled')),
 claimed_at timestamptz, settled_at timestamptz, settlement_pin text,
 reconciled_at timestamptz, reconciliation_pin text,
 check((phase='reconciled')=(reconciled_at is not null and reconciliation_pin is not null)),
 check(reconciliation_pin is null or reconciliation_pin collate "C" ~ '^[0-9a-f]{64}$'),
 local_closed boolean not null default false,
 check(capability_pin collate "C" ~ '^[0-9a-f]{64}$' and wire_pin collate "C" ~ '^[0-9a-f]{64}$'
   and scope_pin collate "C" ~ '^[0-9a-f]{64}$')
);
create index main_gemini_recent on sc_gemini_main.egress(project_pin,marked_at) include(reserved_input);
create index main_gemini_day on sc_gemini_main.egress(project_pin,pacific_day);
create index main_gemini_unknown on sc_gemini_main.egress(project_pin) where phase in ('marked','claimed','unknown');
do $acl$
declare n text;
begin
 foreach n in array array['project','provider_authority','edition','fact','region','consent','consent_cursor','consent_operation','egress'] loop
  execute format('alter table sc_gemini_main.%I enable row level security',n);
  execute format('revoke all on table sc_gemini_main.%I from public,anon,authenticated,service_role,smartcampus_workspace_api',n);
 end loop;
end
$acl$;
create function sc_gemini_main.authority_revision() returns trigger
language plpgsql set search_path='' as $$
begin
 if tg_op<>'UPDATE' or new.sequence<=old.sequence then raise exception 'gemini_main_authority_retained'; end if;
 return new;
end
$$;
create trigger main_gemini_authority_revision before update or delete on sc_gemini_main.provider_authority
 for each row execute function sc_gemini_main.authority_revision();
create trigger main_gemini_authority_no_truncate before truncate on sc_gemini_main.provider_authority
 for each statement execute function sc_gemini_main.authority_revision();
create function sc_gemini_main.prevent_reset() returns trigger
language plpgsql set search_path='' as $$
begin
 if tg_op<>'UPDATE' then raise exception 'gemini_main_meter_retained'; end if;
 if tg_table_name='project' then
  if (new.project_pin,new.opened_at,new.opening_day,new.opening_used_upper,new.opening_65s_quiet_verified)
     is distinct from (old.project_pin,old.opened_at,old.opening_day,old.opening_used_upper,old.opening_65s_quiet_verified)
     or new.fence<old.fence then raise exception 'gemini_main_meter_retained'; end if;
 elsif (new.turn,new.project_pin,new.receipt,new.capability_pin,new.wire_pin,new.scope_pin,new.reserved_input,
     new.reserved_output,new.marked_at,new.launch_not_after) is distinct from
    (old.turn,old.project_pin,old.receipt,old.capability_pin,old.wire_pin,old.scope_pin,old.reserved_input,
     old.reserved_output,old.marked_at,old.launch_not_after)
   or (old.local_closed and not new.local_closed)
   or (old.reconciled_at is not null and (new.reconciled_at,new.reconciliation_pin) is distinct from (old.reconciled_at,old.reconciliation_pin))
   or not (new.phase=old.phase or (old.phase='marked' and new.phase in ('claimed','not_sent','unknown'))
       or (old.phase='claimed' and new.phase in ('known','not_sent','unknown'))
       or (old.phase='unknown' and new.phase='reconciled'))
 then raise exception 'gemini_main_meter_retained'; end if;
 return new;
end
$$;
create trigger main_gemini_project_immutable before update or delete on sc_gemini_main.project
 for each row execute function sc_gemini_main.prevent_reset();
create trigger main_gemini_egress_immutable before update or delete on sc_gemini_main.egress
 for each row execute function sc_gemini_main.prevent_reset();
create trigger main_gemini_project_no_truncate before truncate on sc_gemini_main.project
 for each statement execute function sc_gemini_main.prevent_reset();
create trigger main_gemini_egress_no_truncate before truncate on sc_gemini_main.egress
 for each statement execute function sc_gemini_main.prevent_reset();

create function sc_gemini_main.actor() returns uuid language plpgsql stable security invoker set search_path='' as $$
declare a uuid:=auth.uid();
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api' or a is null
    or current_setting('request.jwt.claim.sub',true) is distinct from a::text
    or auth.jwt()->>'sub' is distinct from a::text or auth.jwt()->>'role' is distinct from 'authenticated'
    or auth.jwt()->'is_anonymous' is distinct from 'false'::jsonb
 then return null; end if;
 return a;
end
$$;
-- Separate native provider/base coupling. The optional Standing helper
-- is installed only after exact shared static V2 mount code. V1 stays exact
-- and cannot inherit a selected standing pair. No generic CF guard changes.
create function sc_gemini_main.provider_base_current(p_standing jsonb,p_project sc_gemini_main.project,
 p_authority sc_gemini_main.provider_authority) returns boolean
language plpgsql volatile security invoker set search_path='' as $$
declare m jsonb:=p_authority.manifest::jsonb; allowed boolean:=false; selected boolean:=false;
begin
 if p_standing is not null then
  if m->>'schema' is distinct from 'gemini-main-free-public-excerpts-v3-standing'
   or m->>'canonical_mode' is distinct from 'standing-v2'
   or (p_standing->>'deployment',p_standing->>'sha',p_standing->>'db',p_standing->>'issue',p_standing->>'revoke')
      is distinct from (p_project.deployment,p_project.source_sha,p_project.db_ref,p_project.issue_seq::text,p_project.revoke_seq::text)
   or (p_standing->>'issue_capsule',p_standing->>'revoke_capsule',p_standing->>'static_proof',
       p_standing->>'issue_kid',p_standing->>'revoke_kid')
      is distinct from (m->>'standing_issue_capsule_sha',m->>'standing_revoke_capsule_sha',m->>'standing_static_proof_sha',
                        m->>'standing_issue_kid',m->>'standing_revoke_kid')
   or to_regprocedure('sc_gemini_main.standing_static_current(jsonb)') is null
  then return false; end if;
  execute 'select sc_gemini_main.standing_static_current($1)' into allowed using p_standing;
  return allowed is true;
 end if;
 if m->>'schema' is distinct from 'gemini-main-free-public-excerpts-v2' then return false; end if;
 if to_regprocedure('smartcampus_private.standing_cf_v2_selected(text,bigint,bigint)') is not null then
  execute 'select smartcampus_private.standing_cf_v2_selected($1,$2,$3)' into selected
   using p_project.deployment,p_project.issue_seq,p_project.revoke_seq;
  if selected is distinct from false then return false; end if;
 end if;
 return true;
end
$$;
create function sc_gemini_main.parent(p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text)
returns smartcampus_private.auto_chat_turns language plpgsql volatile security invoker set search_path='' as $$
declare a uuid:=sc_gemini_main.actor(); o smartcampus_private.auto_chat_turns%rowtype;
begin
 if a is null or public.current_user_has_active_consent() is not true then return null; end if;
 select * into o from smartcampus_private.auto_chat_turns t
 where (t.owner_key,t.id,t.thread_id,t.child_key,t.document_id,t.source_fingerprint,t.child_fingerprint)
  =(a,p_turn,p_thread,p_child,p_doc,p_source,p_request)
 and t.state='generating' and t.route='external' and t.check_until>clock_timestamp() for update;
 if not found then return null; end if;
 -- Never compete with the existing canonical CF/other child writer.
 if exists(select from smartcampus_private.assistant_operations z where z.owner_key=a and z.operation_key=p_child)
 then return null; end if;
 return o;
end
$$;
create function smartcampus_private.main_gemini_authority()
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare a uuid:=sc_gemini_main.actor(); v sc_gemini_main.provider_authority%rowtype;
begin
 if a is null or public.current_user_has_active_consent() is not true then return null; end if;
 select q.* into v from sc_gemini_main.provider_authority q join sc_gemini_main.project j
 on q.singleton=j.singleton and q.deployment=j.deployment and q.manifest_sha=j.approval_pin
 where q.singleton and not q.disabled and q.valid_until>clock_timestamp() and j.enabled
 and j.valid_until>clock_timestamp() for share of j,q;
 if not found then return null; end if;
 return jsonb_build_object('sequence',v.sequence,'disabled',v.disabled,'capsule',v.capsule,'manifest',v.manifest);
end
$$;
-- The server has already verified the HMAC over direct edge country, bearer
-- digest and the exact frontend/backend/parent. Native binds that opaque
-- proof to CURRENT authenticated session and exact parent, once. The proof
-- itself, token, IP and user-agent are never stored.
create function smartcampus_private.main_gemini_bind_region(
 p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,p_target jsonb,p_region jsonb)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare a uuid:=sc_gemini_main.actor(); o smartcampus_private.auto_chat_turns%rowtype;
 j sc_gemini_main.project%rowtype; q sc_gemini_main.provider_authority%rowtype;
 checked timestamptz; expires timestamptz; sid uuid; r sc_gemini_main.region%rowtype;
begin
 if a is null or p_region is null or jsonb_typeof(p_region) is distinct from 'object'
   or p_region->>'country' is distinct from 'KZ' or p_region->>'proof' is null
   or p_region->>'proof' !~ '^[0-9a-f]{64}$' or p_region->>'session' is distinct from auth.jwt()->>'session_id'
   or p_region->>'proof' is distinct from p_target->>'region_proof'
   or p_region->>'checked' is null or p_region->>'checked' !~ '^[0-9]{1,10}$'
   or p_region->>'expires' is null or p_region->>'expires' !~ '^[0-9]{1,10}$'
 then return false; end if;
 checked:=to_timestamp((p_region->>'checked')::bigint); expires:=to_timestamp((p_region->>'expires')::bigint);
 if checked>clock_timestamp() or expires<=clock_timestamp() or expires>checked+interval '120 seconds' then return false; end if;
 sid:=(auth.jwt()->>'session_id')::uuid;
 perform pg_advisory_xact_lock(11706031,1);
 select * into j from sc_gemini_main.project where singleton and enabled and valid_until>clock_timestamp() for share;
 if not found then return false; end if;
 select * into q from sc_gemini_main.provider_authority where singleton and not disabled and valid_until>clock_timestamp()
 and deployment=j.deployment and manifest_sha=j.approval_pin for share;
 if not found or q.sequence::text is distinct from p_target->>'provider_seq'
  or q.manifest_sha is distinct from p_target->>'provider_manifest'
  or q.capsule_sha is distinct from p_target->>'provider_capsule'
  or j.deployment is distinct from p_target->>'deployment'
  or p_region->>'frontend' is distinct from q.manifest::jsonb->>'frontend_deployment'
  or p_region->>'frontend_sha' is distinct from q.manifest::jsonb->>'frontend_sha'
  or not sc_gemini_main.provider_base_current(p_target->'standing',j,q)
 then return false; end if;
 o:=sc_gemini_main.parent(p_turn,p_thread,p_child,p_doc,p_source,p_request);
 if o.id is null or not exists(select from auth.sessions x where x.id=sid and x.user_id=a) then return false; end if;
 insert into sc_gemini_main.region values(p_turn,a,sid,j.deployment,p_region->>'frontend',p_region->>'frontend_sha',
  'KZ',p_region->>'proof',checked,expires) on conflict(turn) do nothing;
 select * into r from sc_gemini_main.region x where x.turn=p_turn for share;
 return (r.actor,r.session_id,r.deployment,r.frontend_deployment,r.frontend_sha,r.country,r.evidence_pin,r.checked_at,r.valid_until)
 is not distinct from (a,sid,j.deployment,p_region->>'frontend',p_region->>'frontend_sha','KZ'::text,p_region->>'proof',checked,expires);
end
$$;
create function sc_gemini_main.scope(
 p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,p_target jsonb
) returns jsonb language plpgsql volatile security invoker set search_path='' as $$
declare a uuid:=sc_gemini_main.actor(); j sc_gemini_main.project%rowtype; q sc_gemini_main.provider_authority%rowtype;
 o smartcampus_private.auto_chat_turns%rowtype; ad record; g record; r record; v record; rev text; txt text;
 p_epoch timestamptz; c record; counts integer; matched integer; fs jsonb; trial_overlap boolean:=false;
 t timestamptz:=clock_timestamp(); expiry timestamptz;
begin
 if a is null or p_target is null or jsonb_typeof(p_target->'expires') is distinct from 'number'
  or p_target->>'expires' !~ '^[0-9]{1,10}$' then return null; end if;
 -- Existing common runtime lock order, then project, parent and source.
 perform pg_advisory_xact_lock(11706031,1);
 select * into j from sc_gemini_main.project where singleton for share;
 if not found or not(j.enabled and j.whole_client_adult_professional_verified and j.free_unbilled_verified
   and j.single_project_writer_verified and j.prior_usage_reconciled and j.opening_65s_quiet_verified
   and j.checked_at<=t and t<j.valid_until and j.opened_at<=t)
   then return null; end if;
 select * into q from sc_gemini_main.provider_authority where singleton and not disabled and deployment=j.deployment
 and manifest_sha=j.approval_pin and valid_until>clock_timestamp() for share;
 if not found or p_target is distinct from (jsonb_build_object('deployment',j.deployment,'sha',j.source_sha,'db',j.db_ref,
      'issue',j.issue_seq,'revoke',j.revoke_seq,'expires',p_target->'expires','provider_seq',q.sequence,
      'provider_manifest',q.manifest_sha,'provider_capsule',q.capsule_sha,'region_proof',p_target->'region_proof')
      || case when p_target ? 'standing' then jsonb_build_object('standing',p_target->'standing') else '{}'::jsonb end)
    or not sc_gemini_main.provider_base_current(p_target->'standing',j,q)
 then return null; end if;
 expiry:=least(to_timestamp((p_target->>'expires')::bigint),q.valid_until);
 if expiry<=t or not smartcampus_private.assistant_lock_release_approvals(j.deployment,j.issue_seq,j.revoke_seq)
 then return null; end if;
 select * into c from smartcampus_personal.activation where singleton for share;
 if not found or c.phase<>'active' or (not(p_target ? 'standing') and c.valid_until<=t) or (c.deployment,c.source_sha,c.db_ref,c.issue_seq,c.revoke_seq)
    is distinct from (j.deployment,j.source_sha,j.db_ref,j.issue_seq,j.revoke_seq) then return null; end if;
 -- Existing held synthetic/private ledgers using the same stable vendor
 -- project must be retired/reconciled before this writer can ever open.
 if to_regclass('sc_gemini_trial.project_policy') is not null then
  execute 'select exists(select from sc_gemini_trial.project_policy where project_pin=$1)' into trial_overlap using j.project_pin;
  if trial_overlap then return null; end if;
 end if;
 if to_regclass('sc_gemini_professional.project') is not null then
  execute 'select exists(select from sc_gemini_professional.project where project_pin=$1)' into trial_overlap using j.project_pin;
  if trial_overlap then return null; end if;
 end if;
 o:=sc_gemini_main.parent(p_turn,p_thread,p_child,p_doc,p_source,p_request);
 if o.id is null then return null; end if;
 perform 1 from public.auth_profiles x where x.owner_key=a and x.account_status='active' and x.account_class='registered' for share;
 if not found then return null; end if;
 select consent_accepted_at into p_epoch from public.auth_profiles where owner_key=a;
 perform 1 from public.consent_policy where policy_key=1 for share;
 perform 1 from auth.users where id=a for share;
 perform 1 from auth.sessions where user_id=a and id::text=auth.jwt()->>'session_id' for share;
 if not found or public.current_user_has_active_consent() is not true then return null; end if;
 select m.basis,m.affirmed_at,aa.authority_sha into ad from smartcampus_private.workspace_adult_audience aa
 join smartcampus_private.workspace_adult_attestation m on m.notice_version=aa.notice_version
 where aa.singleton and aa.enabled and m.actor=a and m.revoked_at is null and m.affirmed_at<=clock_timestamp()
 and ((m.basis='owner_verified_existing' and aa.cohort_count=29) or
      (m.basis='self_declared_18plus' and m.terms_accepted_at=m.affirmed_at))
 for share of aa,m;
 if not found then return null; end if;
 select * into g from sc_gemini_main.consent where actor=a and revoked_at is null and base_epoch=p_epoch for share;
 if not found or g.accepted_at>t then return null; end if;
 -- Google opt-in is separate from previously granted Cloudflare consent.
 select * into r from sc_gemini_main.region where turn=p_turn and actor=a and deployment=j.deployment and country='KZ'
 and session_id::text=auth.jwt()->>'session_id' and evidence_pin=p_target->>'region_proof'
 and frontend_deployment=q.manifest::jsonb->>'frontend_deployment' and frontend_sha=q.manifest::jsonb->>'frontend_sha'
 and checked_at<=t and valid_until>t for share;
 if not found then return null; end if;
 select d.source_sha256,m.text_sha256 into rev,txt from public.threads h
 join public.courses u on (u.owner_key,u.id)=(h.owner_key,h.course_id)
 join public.documents d on (d.owner_key,d.course_id)=(u.owner_key,u.id)
 join smartcampus_private.document_text_manifests m on (m.owner_key,m.document_id)=(d.owner_key,d.id)
 where h.owner_key=a and h.id=p_thread and d.id=p_doc and h.deleted_at is null and u.deleted_at is null
 and d.deleted_at is null and d.ingestion_status='ready' and d.is_syllabus is true for share of h,u,d,m;
 if not found then return null; end if;
 select * into v from sc_gemini_main.edition where (source_sha,text_sha)=(rev,txt)
 and public_nonpersonal_nonconfidential_verified and revoked_at is null and valid_until>t for share;
 if not found then return null; end if;
 perform 1 from sc_gemini_main.fact f where (f.source_sha,f.text_sha)=(rev,txt) for share;
 select count(*) into counts from sc_gemini_main.fact f where (f.source_sha,f.text_sha)=(rev,txt);
 perform 1 from public.document_chunks x join sc_gemini_main.fact f on x.chunk_index=f.chunk_index
 where (f.source_sha,f.text_sha)=(rev,txt) and x.owner_key=a and x.document_id=p_doc and x.deleted_at is null for share of x;
 select count(*),jsonb_agg(jsonb_build_object('ordinal',f.ordinal,'topic',f.topic,'chunk_id',x.id,'chunk_index',f.chunk_index,'locator',f.locator,
   'start',f.quote_start,'end',f.quote_end,'hash',f.quote_hash,'quote',substring(x.excerpt from f.quote_start+1 for f.quote_end-f.quote_start))
   order by f.ordinal)
 into matched,fs from sc_gemini_main.fact f join public.document_chunks x on x.chunk_index=f.chunk_index
 where (f.source_sha,f.text_sha)=(rev,txt) and x.owner_key=a and x.document_id=p_doc and x.deleted_at is null
 and x.locator=f.locator and f.quote_end<=char_length(x.excerpt)
 and f.quote_hash=encode(sha256(convert_to(f.locator,'UTF8')||decode('00','hex')||convert_to(substring(x.excerpt from f.quote_start+1 for f.quote_end-f.quote_start),'UTF8')),'hex');
 if counts not between 1 and 24 or counts<>matched then return null; end if;
 expiry:=least(expiry,case when p_target ? 'standing' then j.valid_until else c.valid_until end,j.valid_until,r.valid_until,v.valid_until,o.check_until);
 if expiry<=clock_timestamp() then return null; end if;
 return jsonb_build_object('project',j.project_pin,'credential',j.credential_pin,'approval',j.approval_pin,
  'adult_basis',ad.basis,'adult_epoch',ad.affirmed_at,'cohort_authority',ad.authority_sha,'consent_epoch',g.epoch,
  'region_pin',r.evidence_pin,'source_sha',rev,'text_sha',txt,'rights',v.rights_pin,'edition',v.approval_pin,
  'expiry',expiry,'facts',fs,'rpm',j.rpm,'input_tpm',j.input_tpm,'rpd',j.rpd,
  'opening_epoch',floor(extract(epoch from j.opened_at))::bigint,'opening_day',j.opening_day,'opening_used_upper',j.opening_used_upper)
  || case when p_target ? 'standing' then jsonb_build_object('standing',p_target->'standing') else '{}'::jsonb end;
end
$$;
-- All consent reads/writes are own-subject via the verified workspace
-- server role and still-current authenticated session. Base-consent false
-- does not prevent explicit withdrawal, and age-pending users retain
-- the separate workspace privacy-rights path.
create function sc_gemini_main.consent_actor() returns uuid
language plpgsql volatile security invoker set search_path='' as $$
declare a uuid:=sc_gemini_main.actor();
begin
 if a is null or smartcampus_private.workspace_access_status() is distinct from 'active'
 or not exists(select from auth.sessions x where x.user_id=a and x.id::text=auth.jwt()->>'session_id')
 or not exists(select from public.auth_profiles x where x.owner_key=a and x.account_status='active')
 then return null; end if;
 return a;
end
$$;
create function sc_gemini_main.consent_current(p_actor uuid)
returns jsonb language plpgsql volatile security invoker set search_path='' as $$
declare base timestamptz; ready boolean; rev bigint;
begin
 if p_actor is null or sc_gemini_main.consent_actor() is distinct from p_actor then return null; end if;
 select coalesce((select x.revision from sc_gemini_main.consent_cursor x where x.actor=p_actor),0) into rev;
 if public.current_user_has_active_consent() is not true then
  return jsonb_build_object('ready',false,'accepted',false,'notice','workspace-gemini-free-v1','revision',rev); end if;
 select consent_accepted_at into base from public.auth_profiles where owner_key=p_actor and account_status='active';
 if base is null then return null; end if;
 ready:=exists(select from sc_gemini_main.project where singleton and enabled and whole_client_adult_professional_verified
   and free_unbilled_verified and single_project_writer_verified and prior_usage_reconciled and valid_until>clock_timestamp()
   and exists(select from sc_gemini_main.provider_authority q where q.singleton and not q.disabled and q.deployment=sc_gemini_main.project.deployment
     and q.manifest_sha=sc_gemini_main.project.approval_pin and q.valid_until>clock_timestamp()))
   and exists(select from smartcampus_private.workspace_adult_audience aa join smartcampus_private.workspace_adult_attestation m
   on m.notice_version=aa.notice_version where aa.singleton and aa.enabled and m.actor=p_actor and m.revoked_at is null);
 return jsonb_build_object('ready',ready,'accepted',exists(select from sc_gemini_main.consent
    where actor=p_actor and base_epoch=base and revoked_at is null),'notice','workspace-gemini-free-v1','revision',rev);
end
$$;
-- Same actor lock for read/replay and write. A never-seen request carrying
-- an older observed revision is a conflict, even if it was delayed until
-- after a newer withdrawal. Replaying a known request compares exact
-- body+observed revision then returns the current state without reapplying.
create function sc_gemini_main.consent_receipt(p_notice text,p_accept boolean,p_key uuid,p_expected bigint)
returns jsonb language plpgsql volatile security invoker set search_path='' as $$
declare a uuid:=sc_gemini_main.consent_actor(); o sc_gemini_main.consent_operation%rowtype; s jsonb;
begin
 if a is null or p_notice is distinct from 'workspace-gemini-free-v1' or p_accept is null
 or p_key is null or p_key='00000000-0000-0000-0000-000000000000'::uuid or p_expected is null
 or p_expected not between 0 and 9007199254740990 then return jsonb_build_object('result','denied'); end if;
 perform pg_advisory_xact_lock(hashtextextended('gemini-main-consent-v1/'||a::text,936177));
 s:=sc_gemini_main.consent_current(a);
 if s is null then return jsonb_build_object('result','denied'); end if;
 select * into o from sc_gemini_main.consent_operation x where x.actor=a and x.operation_key=p_key for share;
 if found then
  if (o.notice,o.accepted,o.expected_revision) is distinct from (p_notice,p_accept,p_expected) then
   return jsonb_build_object('result','conflict'); end if;
  return jsonb_build_object('result','replayed','state',s);
 end if;
 if (s->>'revision')::bigint>=9007199254740991 or p_expected>(s->>'revision')::bigint
 or (p_accept and (s->>'revision')::bigint is distinct from p_expected)
 then return jsonb_build_object('result','conflict'); end if;
 -- A fresh explicit withdrawal is always safe to apply to the currently
 -- active permission even if its UI revision was stale (e.g. accept ACK
 -- was lost). A known old withdrawal replay still never reapplies.

 return jsonb_build_object('result','unseen','state',s);
end
$$;
create function smartcampus_private.main_gemini_consent_receipt(p_notice text,p_accept boolean,p_key uuid,p_expected bigint)
returns jsonb language sql volatile security definer set search_path='' as $$
 select sc_gemini_main.consent_receipt(p_notice,p_accept,p_key,p_expected)
$$;
-- Positive new writes must carry exact already cryptographically verified
-- provider registry pins. False-only withdrawal needs no current provider
-- authorization, base consent or active lane. Receipt + cursor + consent
-- epoch commit together; retries and conflicting stale generations never
-- rearm permission. Existing explicit new key after current withdrawal can
-- opt in only with the newly observed revision and current provider proof.
create function smartcampus_private.main_gemini_consent(
 p_notice text,p_accept boolean,p_key uuid,p_expected bigint,p_authority jsonb)
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare a uuid:=sc_gemini_main.consent_actor(); base timestamptz; rec jsonb;
 j sc_gemini_main.project%rowtype; q sc_gemini_main.provider_authority%rowtype; s jsonb; current_revision bigint;
begin
 rec:=sc_gemini_main.consent_receipt(p_notice,p_accept,p_key,p_expected);
 if rec->>'result' is distinct from 'unseen' then return rec; end if;
 current_revision:=(rec->'state'->>'revision')::bigint;
 if p_accept then
  -- Consistent common lock order, before project/provider rows. The
  -- optional static helper re-enters this lock but never reads a CF day.
  perform pg_advisory_xact_lock(11706031,1);
  if public.current_user_has_active_consent() is not true
  or not exists(select from smartcampus_private.workspace_adult_audience aa join smartcampus_private.workspace_adult_attestation m
   on m.notice_version=aa.notice_version where aa.singleton and aa.enabled and m.actor=a and m.revoked_at is null)
  then return jsonb_build_object('result','denied'); end if;
  select * into j from sc_gemini_main.project where singleton and enabled and whole_client_adult_professional_verified
   and free_unbilled_verified and single_project_writer_verified and prior_usage_reconciled and valid_until>clock_timestamp() for share;
  if not found then return jsonb_build_object('result','denied'); end if;
  select * into q from sc_gemini_main.provider_authority where singleton and not disabled
   and deployment=j.deployment and manifest_sha=j.approval_pin and valid_until>clock_timestamp() for share;
  if not found or p_authority is distinct from (jsonb_build_object('sequence',q.sequence,'manifest',q.manifest_sha,'capsule',q.capsule_sha)
      || case when p_authority ? 'standing' then jsonb_build_object('standing',p_authority->'standing') else '{}'::jsonb end)
    or not sc_gemini_main.provider_base_current(p_authority->'standing',j,q)
  then return jsonb_build_object('result','denied'); end if;
  select consent_accepted_at into base from public.auth_profiles where owner_key=a and account_status='active' for share;
  if base is null then return jsonb_build_object('result','denied'); end if;
  insert into sc_gemini_main.consent(actor,notice,base_epoch,epoch,accepted_at)
  values(a,p_notice,base,gen_random_uuid(),clock_timestamp())
  on conflict(actor) do update set base_epoch=excluded.base_epoch,epoch=excluded.epoch,accepted_at=excluded.accepted_at,revoked_at=null
  where sc_gemini_main.consent.base_epoch is distinct from excluded.base_epoch or sc_gemini_main.consent.revoked_at is not null;
 else
  if p_authority is not null then return jsonb_build_object('result','denied'); end if;
  update sc_gemini_main.consent set revoked_at=clock_timestamp() where actor=a and revoked_at is null;
 end if;
 insert into sc_gemini_main.consent_cursor(actor,revision) values(a,current_revision+1)
 on conflict(actor) do update set revision=excluded.revision where sc_gemini_main.consent_cursor.revision=current_revision;
 if not found then raise exception 'gemini_main_consent_order_conflict'; end if;
 insert into sc_gemini_main.consent_operation(actor,operation_key,notice,accepted,expected_revision,applied_revision)
 values(a,p_key,p_notice,p_accept,p_expected,current_revision+1);
 s:=sc_gemini_main.consent_current(a);
 if s is null then raise exception 'gemini_main_consent_order_conflict'; end if;
 return jsonb_build_object('result','applied','state',s);
end
$$;
create function smartcampus_private.main_gemini_consent_state()
returns jsonb language plpgsql volatile security definer set search_path='' as $$
declare a uuid:=sc_gemini_main.consent_actor();
begin
 if a is null then return null; end if;
 perform pg_advisory_xact_lock(hashtextextended('gemini-main-consent-v1/'||a::text,936177));
 return sc_gemini_main.consent_current(a);
end
$$;
create function smartcampus_private.main_gemini_scope(
 p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,p_target jsonb)
returns jsonb language sql volatile security definer set search_path='' as $$
 select sc_gemini_main.scope(p_turn,p_thread,p_child,p_doc,p_source,p_request,p_target)
$$;
create function sc_gemini_main.pacific_window(p_at timestamptz)
returns table(starts_at timestamptz,ends_at timestamptz) language sql stable strict set search_path='' as $$
 select d at time zone 'America/Los_Angeles',(d+interval '1 day') at time zone 'America/Los_Angeles'
 from (select date_trunc('day',p_at at time zone 'America/Los_Angeles') d) x
$$;
create function sc_gemini_main.snapshot_pin(p jsonb) returns text language sql immutable strict set search_path='' as $$
 select encode(sha256(convert_to(p::text,'UTF8')),'hex')
$$;
-- Atomically mark project AND existing shared personal operation; no separate
-- student counter. Native time and Pacific calendar, 65s rolling lookback.
create function smartcampus_private.main_gemini_mark(
 p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,p_target jsonb,
 p_expected jsonb,p_cap text,p_wire text,p_input integer,p_output integer)
returns table(result text,receipt uuid,launch_not_after timestamptz)
language plpgsql volatile security definer set search_path='' as $$
declare j sc_gemini_main.project%rowtype; s jsonb; t timestamptz; e timestamptz; d timestamptz;
 r bigint; i bigint; day_used bigint; issued uuid; cut timestamptz; personal record;
begin
 begin
  if sc_gemini_main.actor() is null or p_cap is null or p_cap collate "C" !~ '^[0-9a-f]{64}$'
    or p_wire is null or p_wire collate "C" !~ '^[0-9a-f]{64}$' or p_input not between 1 and 64000
    or p_output not between 1 and 512 then raise exception using errcode='PZ003',message='unverified'; end if;
  perform pg_advisory_xact_lock(11706031,1);
  update sc_gemini_main.project set fence=fence+1 where singleton returning * into j;
  if not found then raise exception using errcode='PZ003',message='unverified'; end if;
  if exists(select from sc_gemini_main.egress x where x.turn=p_turn)
    then raise exception using errcode='PZ003',message='already_marked'; end if;
  s:=sc_gemini_main.scope(p_turn,p_thread,p_child,p_doc,p_source,p_request,p_target);
  if s is null or s is distinct from p_expected then raise exception using errcode='PZ003',message='unverified'; end if;
  if exists(select from sc_gemini_main.egress x where x.project_pin=j.project_pin and (x.phase='unknown'
      or (x.phase='marked' and x.launch_not_after<=clock_timestamp())
      or (x.phase='claimed' and x.claimed_at+interval '45 seconds'<=clock_timestamp())))
    then raise exception using errcode='PZ003',message='project_unresolved'; end if;
  t:=clock_timestamp(); select w.starts_at,w.ends_at into d,e from sc_gemini_main.pacific_window(t) w;
  cut:=least(t+interval '5 seconds',e-interval '65 seconds',(s->>'expiry')::timestamptz);
  if cut<t+interval '3 seconds' or t<j.opened_at
    or exists(select from sc_gemini_main.egress x where x.marked_at>t)
    then raise exception using errcode='PZ003',message='provider_window_refresh'; end if;
  select count(*) filter(where x.marked_at>=t-interval '65 seconds'),
   coalesce(sum(x.reserved_input) filter(where x.marked_at>=t-interval '65 seconds'),0),
   count(*) filter(where x.pacific_day=(t at time zone 'America/Los_Angeles')::date)
   into r,i,day_used from sc_gemini_main.egress x
   where x.project_pin=j.project_pin and x.marked_at>=least(d,t-interval '65 seconds');
  if j.opening_day=(t at time zone 'America/Los_Angeles')::date then day_used:=day_used+j.opening_used_upper; end if;
  if r>=j.rpm or i+p_input>j.input_tpm or day_used>=j.rpd then raise exception using errcode='PZ003',message='project_limit'; end if;
  issued:=gen_random_uuid();
  select * into personal from smartcampus_personal.mark(sc_gemini_main.actor(),'assistant',p_turn,1,issued,
    'gemini','gemini-3.1-flash-lite',false);
  if personal.result is distinct from 'newly_marked' then raise exception using errcode='PZ003',message=coalesce(personal.result,'operation_conflict'); end if;
  cut:=least(cut,personal.launch_not_after);
  if cut<clock_timestamp()+interval '3 seconds' then raise exception using errcode='PZ003',message='personal_window_refresh'; end if;
  insert into sc_gemini_main.egress(turn,project_pin,receipt,capability_pin,wire_pin,scope_pin,reserved_input,reserved_output,marked_at,launch_not_after,phase)
  values(p_turn,j.project_pin,issued,encode(sha256(convert_to(p_cap,'UTF8')),'hex'),p_wire,sc_gemini_main.snapshot_pin(s),p_input,p_output,t,cut,'marked');
  return query select 'newly_marked'::text,issued,cut;
 exception when sqlstate 'PZ003' then return query select sqlerrm,null::uuid,null::timestamptz;
 end;
end
$$;
create function sc_gemini_main.current_mark(p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,
 p_target jsonb,p_expected jsonb,p_receipt uuid,p_cap text,p_wire text)
returns sc_gemini_main.egress language plpgsql volatile security invoker set search_path='' as $$
declare s jsonb; e sc_gemini_main.egress%rowtype;
begin
 s:=sc_gemini_main.scope(p_turn,p_thread,p_child,p_doc,p_source,p_request,p_target);
 if s is null or s is distinct from p_expected or p_cap is null then return null; end if;
 select * into e from sc_gemini_main.egress x where x.turn=p_turn and x.receipt=p_receipt
 and x.capability_pin=encode(sha256(convert_to(p_cap,'UTF8')),'hex') and x.wire_pin=p_wire
 and x.scope_pin=sc_gemini_main.snapshot_pin(s) and not x.local_closed for update;
 return e;
end
$$;
create function smartcampus_private.main_gemini_claim(p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,
 p_target jsonb,p_expected jsonb,p_receipt uuid,p_cap text,p_wire text)
returns timestamptz language plpgsql volatile security definer set search_path='' as $$
declare e sc_gemini_main.egress%rowtype;
begin
 e:=sc_gemini_main.current_mark(p_turn,p_thread,p_child,p_doc,p_source,p_request,p_target,p_expected,p_receipt,p_cap,p_wire);
 if e.turn is null or e.phase<>'marked' or e.launch_not_after<=clock_timestamp() then return null; end if;
 update sc_gemini_main.egress set phase='claimed',claimed_at=clock_timestamp() where turn=p_turn;
 return e.launch_not_after;
end
$$;
create function smartcampus_private.main_gemini_live(p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,
 p_target jsonb,p_expected jsonb,p_receipt uuid,p_cap text,p_wire text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare e sc_gemini_main.egress%rowtype;
begin
 e:=sc_gemini_main.current_mark(p_turn,p_thread,p_child,p_doc,p_source,p_request,p_target,p_expected,p_receipt,p_cap,p_wire);
 return coalesce(e.turn is not null and e.phase='claimed' and e.launch_not_after>clock_timestamp(),false);
end
$$;
-- Settle exact owned prior mark even if release/recipient was revoked. No
-- refund, new wire or second external provider. Unknown retained indefinitely.
create function smartcampus_private.main_gemini_settle(p_turn uuid,p_receipt uuid,p_cap text,p_wire text,p_phase text,p_proof text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare e sc_gemini_main.egress%rowtype; a uuid:=sc_gemini_main.actor(); k text;
begin
 if a is null or p_cap is null or p_phase not in ('known','not_sent','unknown')
   or p_proof is null or p_proof collate "C" !~ '^[0-9a-f]{64}$' then return false; end if;
 perform pg_advisory_xact_lock(11706031,1);
 perform 1 from smartcampus_private.auto_chat_turns t where t.id=p_turn and t.owner_key=a for update;
 if not found then return false; end if;
 select * into e from sc_gemini_main.egress x where x.turn=p_turn and x.receipt=p_receipt
 and x.capability_pin=encode(sha256(convert_to(p_cap,'UTF8')),'hex') and x.wire_pin=p_wire for update;
 if not found or not(e.phase='claimed' or (e.phase='marked' and p_phase='not_sent')) then return false; end if;
 k:=smartcampus_personal.settle(a,'assistant',p_turn,1,p_receipt,case when p_phase='unknown' then 'uncertain' else 'terminal' end);
 if k not in ('settled','already_settled') then return false; end if;
 update sc_gemini_main.egress set phase=p_phase,settled_at=clock_timestamp(),settlement_pin=p_proof where turn=p_turn;
 return true;
end
$$;
create function smartcampus_private.main_gemini_publishable(p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,
 p_target jsonb,p_expected jsonb,p_receipt uuid,p_cap text,p_wire text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare e sc_gemini_main.egress%rowtype;
begin
 e:=sc_gemini_main.current_mark(p_turn,p_thread,p_child,p_doc,p_source,p_request,p_target,p_expected,p_receipt,p_cap,p_wire);
 return coalesce(e.turn is not null and e.phase='known',false);
end
$$;
-- A marked child can make a local history pair, but never another provider.
-- Must run in the SAME transaction as local pair and parent completion.
create function smartcampus_private.main_gemini_close_local(p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,
 p_parent_key uuid,p_parent_fp text)
returns text language plpgsql volatile security definer set search_path='' as $$
declare o smartcampus_private.auto_chat_turns%rowtype; e sc_gemini_main.egress%rowtype;
begin
 perform pg_advisory_xact_lock(11706031,1);
 o:=sc_gemini_main.parent(p_turn,p_thread,p_child,p_doc,p_source,p_request);
 if o.id is null or o.request_key is distinct from p_parent_key or o.fingerprint is distinct from p_parent_fp
 then return null; end if;
 select * into e from sc_gemini_main.egress x where x.turn=p_turn for update;
 -- Never turn mere marked/claimed or ambiguous in-flight ACK into a
 -- second authoritative message. Explicit settled unknown remains held
 -- externally but may publish exactly one first-party local assessment.
 if not found or e.local_closed or e.phase not in ('known','not_sent','unknown','reconciled') then return null; end if;
 update sc_gemini_main.egress set local_closed=true where turn=p_turn;
 return case when e.phase in ('known','not_sent','reconciled') then 'external_metered' else 'unknown' end;
end
$$;
-- Prevent accidental/replayed canonical external child creation after a Gemini
-- marker, even if a future caller mishandles a typed outcome. Existing unrelated
-- operations and definite premark fallback remain unchanged.
create function sc_gemini_main.guard_canonical_child() returns trigger
language plpgsql volatile security definer set search_path='' as $$
begin
 perform pg_advisory_xact_lock(11706031,1);
 if exists(select from smartcampus_private.auto_chat_turns t join sc_gemini_main.egress e on e.turn=t.id
  where t.owner_key=new.owner_key and t.child_key=new.operation_key)
 then raise exception using errcode='P0001',message='gemini_main_child_already_marked'; end if;
 return new;
end
$$;
create trigger main_gemini_canonical_child_guard before insert on smartcampus_private.assistant_operations
 for each row execute function sc_gemini_main.guard_canonical_child();
revoke all on all functions in schema sc_gemini_main from public,anon,authenticated,service_role,smartcampus_workspace_api;
do $grants$
declare f regprocedure;
begin
 for f in select oid::regprocedure from pg_proc where pronamespace='smartcampus_private'::regnamespace
 and proname in ('main_gemini_authority','main_gemini_bind_region','main_gemini_consent','main_gemini_consent_receipt','main_gemini_consent_state','main_gemini_scope','main_gemini_mark','main_gemini_claim','main_gemini_live',
 'main_gemini_settle','main_gemini_publishable','main_gemini_close_local') loop
  execute format('revoke all on function %s from public,anon,authenticated,service_role',f);
  execute format('grant execute on function %s to smartcampus_workspace_api',f);
 end loop;
end
$grants$;
commit;
