-- Optional Phase2 Groq recipient gate. Requires canonical meter + payload
-- registry; apply as an explicit owner operation, not a generic migration.
-- Empty authorization/consent gate: no provider permission is installed.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';

create table smartcampus_private.ordinary_groq_notice (
  singleton boolean primary key check(singleton),
  version text not null check(version ~ '^[a-zA-Z0-9_.-]{1,64}$'),
  notice_sha256 text not null check(notice_sha256 ~ '^[a-f0-9]{64}$'),
  unique(version,notice_sha256)
);
insert into smartcampus_private.ordinary_groq_notice values
 (true,'ordinary-groq-nonpersonal-v1','6809cb70a3e6988b9dd470e9a4f93c4ec0da2176ee9da3a5fc9970db27ab8006');
create table smartcampus_private.ordinary_groq_consent (
  actor uuid primary key references public.auth_profiles(owner_key) on delete cascade,
  version text not null,
  notice_sha256 text not null,
  epoch uuid not null default gen_random_uuid(),
  workspace_epoch timestamptz not null,
  accepted_at timestamptz not null default clock_timestamp()
);

create table smartcampus_private.ordinary_groq_recipient_approvals (
  deployment text not null check(deployment ~ '^dpl_[A-Za-z0-9]{8,64}$'),
  sequence bigint not null check(sequence>0),
  disabled boolean not null,
  capsule text,
  manifest text,
  primary key(deployment,sequence),
  check ((disabled and capsule is null and manifest is null) or
    (not disabled and capsule is not null and manifest is not null
      and octet_length(capsule) between 5 and 32768 and octet_length(manifest) between 2 and 4096
      and capsule collate "C" ~ '^[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+$'))
);
create table smartcampus_private.ordinary_groq_recipient_heads (
  deployment text primary key,
  sequence bigint not null,
  foreign key(deployment,sequence)
    references smartcampus_private.ordinary_groq_recipient_approvals(deployment,sequence)
    deferrable initially deferred
);
create table smartcampus_private.ordinary_groq_dispatch_scope (
  operation_id uuid primary key references public.ai_usage_ledger(operation_id) on delete cascade,
  actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
  vendor_mark timestamptz not null,
  recipient_sequence bigint not null,
  capsule_sha256 text not null check(capsule_sha256 ~ '^[a-f0-9]{64}$'),
  manifest_sha256 text not null check(manifest_sha256 ~ '^[a-f0-9]{64}$'),
  recipient_expires timestamptz not null,
  consent_epoch uuid not null,
  notice_version text not null,
  notice_sha256 text not null check(notice_sha256 ~ '^[a-f0-9]{64}$'),
  proof_class text not null check(proof_class in ('synthetic_nonpersonal','approved_public_nonpersonal')),
  permit_evidence_sha256 text not null check(permit_evidence_sha256 ~ '^[a-f0-9]{64}$'),
  document_id uuid not null,
  chunk_id uuid not null,
  locale text not null check(locale in ('en','ru','kk')),
  question_sha256 text not null check(question_sha256 ~ '^[a-f0-9]{64}$'),
  quote_sha256 text not null check(quote_sha256 ~ '^[a-f0-9]{64}$')
);
create index ordinary_groq_scope_actor on smartcampus_private.ordinary_groq_dispatch_scope(actor);
alter table smartcampus_private.ordinary_groq_payload_permits
  add column permit_epoch uuid not null default gen_random_uuid(),
  add constraint ordinary_groq_permit_actor foreign key(actor) references public.auth_profiles(owner_key) on delete cascade,
  add constraint ordinary_groq_permit_document foreign key(document_id) references public.documents(id) on delete cascade,
  add constraint ordinary_groq_permit_chunk foreign key(chunk_id) references public.document_chunks(id) on delete cascade;
create index ordinary_groq_permit_document_ix on smartcampus_private.ordinary_groq_payload_permits(document_id);
create index ordinary_groq_permit_chunk_ix on smartcampus_private.ordinary_groq_payload_permits(chunk_id);
alter table smartcampus_private.ordinary_groq_notice enable row level security;
alter table smartcampus_private.ordinary_groq_consent enable row level security;
alter table smartcampus_private.ordinary_groq_recipient_approvals enable row level security;
alter table smartcampus_private.ordinary_groq_recipient_heads enable row level security;
alter table smartcampus_private.ordinary_groq_dispatch_scope enable row level security;
revoke all on smartcampus_private.ordinary_groq_notice,smartcampus_private.ordinary_groq_consent,
  smartcampus_private.ordinary_groq_recipient_approvals,smartcampus_private.ordinary_groq_recipient_heads,
  smartcampus_private.ordinary_groq_dispatch_scope from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.advance_ordinary_groq_approval() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
  insert into smartcampus_private.ordinary_groq_recipient_heads values(new.deployment,new.sequence)
  on conflict(deployment) do update set sequence=excluded.sequence
  where ordinary_groq_recipient_heads.sequence<excluded.sequence;
  if not found then raise exception 'groq_recipient_sequence_not_increasing'; end if;
  return new;
end $$;
create trigger advance_ordinary_groq_approval before insert on smartcampus_private.ordinary_groq_recipient_approvals
  for each row execute function smartcampus_private.advance_ordinary_groq_approval();
create trigger immutable_ordinary_groq_approval before update or delete or truncate
  on smartcampus_private.ordinary_groq_recipient_approvals for each statement
  execute function smartcampus_private.keep_assistant_release_approval_history();
create trigger immutable_ordinary_groq_head before delete or truncate
  on smartcampus_private.ordinary_groq_recipient_heads for each statement
  execute function smartcampus_private.keep_assistant_release_approval_history();

create function smartcampus_private.rotate_ordinary_groq_permit() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 -- Every privileged edit/refill produces a fresh approval epoch. Lifting
 -- a revocation cannot resurrect a pending response from the old permit.
 new.permit_epoch:=gen_random_uuid();
 return new;
end $$;
create trigger rotate_ordinary_groq_permit before insert or update
 on smartcampus_private.ordinary_groq_payload_permits for each row
 execute function smartcampus_private.rotate_ordinary_groq_permit();

create function smartcampus_private.ordinary_groq_read_authorization(p_deployment text)
returns table(sequence bigint,disabled boolean,capsule text,manifest text)
language sql stable security definer set search_path='' as $$
  select a.sequence,a.disabled,a.capsule,a.manifest
  from smartcampus_private.ordinary_groq_recipient_heads h
  join smartcampus_private.ordinary_groq_recipient_approvals a using(deployment,sequence)
  where h.deployment=p_deployment and current_setting('role',true)='smartcampus_workspace_api'
    and smartcampus_private.workspace_access_status()='active'
    and public.current_user_has_active_consent() and auth.uid() is not null
$$;

create function smartcampus_private.ordinary_groq_notice_status()
returns table(version text,notice_sha256 text,accepted boolean,withdrawable boolean)
language sql stable security definer set search_path='' as $$
 select n.version,n.notice_sha256,
  (public.current_user_has_active_consent() and exists(
    select from smartcampus_private.ordinary_groq_consent q join public.auth_profiles p on p.owner_key=q.actor
    where q.actor=auth.uid() and (q.version,q.notice_sha256,q.workspace_epoch)=
          (n.version,n.notice_sha256,p.consent_accepted_at))),
  exists(select from smartcampus_private.ordinary_groq_consent q where q.actor=auth.uid())
 from smartcampus_private.ordinary_groq_notice n
 where n.singleton and current_setting('role',true)='smartcampus_workspace_api'
   and auth.uid() is not null and smartcampus_private.workspace_access_status()='active'
$$;

-- A new offer/acceptance needs the live, separately signed recipient,
-- pinned exact no-paid writer, canonical lane, and at least one current
-- individually approved actor-owned source. Never require an existing Groq
-- opt-in to display that exact offer; workspace permission still applies.
create function smartcampus_private.ordinary_groq_consent_available()
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare candidate record;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
    or current_setting('transaction_isolation',true) is distinct from 'read committed'
    or auth.uid() is null or smartcampus_private.workspace_access_status() is distinct from 'active'
    or public.current_user_has_active_consent() is not true then return false; end if;
 if smartcampus_personal.require_release('groq',
     current_setting('smartcampus.groq_deployment_id',true),
     current_setting('smartcampus.groq_git_sha',true),
     current_setting('smartcampus.groq_production_ref',true),
     case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
          then current_setting('smartcampus.personal_expires_epoch',true)::bigint end) is not true
 then return false; end if;
 perform 1 from smartcampus_private.ordinary_groq_recipient_heads h
 join smartcampus_private.ordinary_groq_recipient_approvals a using(deployment,sequence)
 join smartcampus_private.ordinary_groq_notice n on n.singleton
 join smartcampus_private.ordinary_groq_policy q on q.singleton
 where h.deployment=current_setting('smartcampus.groq_deployment_id',true)
   and h.sequence::text=current_setting('smartcampus.groq_recipient_seq',true) and not a.disabled
   and encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=current_setting('smartcampus.groq_capsule_sha256',true)
   and encode(sha256(convert_to(a.manifest,'UTF8')),'hex')=current_setting('smartcampus.groq_manifest_sha256',true)
   and n.version=current_setting('smartcampus.groq_notice_version',true)
   and n.notice_sha256=current_setting('smartcampus.groq_notice_sha256',true)
   and q.evidence_sha256=current_setting('smartcampus.groq_evidence_sha256',true)
   and smartcampus_private.ordinary_groq_writer_ready(q) and q.valid_until>clock_timestamp()
   and case when current_setting('smartcampus.groq_recipient_expires',true) ~ '^[0-9]{1,10}$'
     then to_timestamp(current_setting('smartcampus.groq_recipient_expires',true)::bigint)>clock_timestamp()
     else false end
 for share of h,a,n,q;
 if not found then return false; end if;
 for candidate in select e.document_id,e.chunk_id,e.locale,e.question_sha256,e.quote_sha256
   from smartcampus_private.ordinary_groq_payload_permits e
   join public.documents d on (d.id,d.owner_key)=(e.document_id,e.actor)
   join public.courses c on (c.id,c.owner_key)=(d.course_id,d.owner_key)
   join public.document_chunks x on (x.id,x.owner_key,x.document_id)=(e.chunk_id,e.actor,e.document_id)
   where e.actor=auth.uid() and e.deployment_id=current_setting('smartcampus.groq_deployment_id',true)
     and e.git_sha=current_setting('smartcampus.groq_git_sha',true)
     and e.production_ref=current_setting('smartcampus.groq_production_ref',true)
     and e.proof_class=current_setting('smartcampus.groq_proof_class',true)
     and e.revoked_at is null and e.approved_at<=clock_timestamp() and e.expires_at>clock_timestamp()
     and d.deleted_at is null and d.ingestion_status='ready' and c.deleted_at is null and x.deleted_at is null
     and e.chunk_sha256=encode(sha256(convert_to(x.excerpt,'UTF8')),'hex')
   limit 1 for share of e,c,d,x
 loop
   return smartcampus_private.ordinary_groq_payload_eligible(candidate.document_id,candidate.chunk_id,
       candidate.locale,candidate.question_sha256,candidate.quote_sha256) is true;
 end loop;
 return false;
end $$;

create function smartcampus_private.ordinary_groq_write_consent(p_accept boolean,p_version text,p_digest text)
returns text language plpgsql security definer set search_path='' as $$
declare n smartcampus_private.ordinary_groq_notice%rowtype; base timestamptz; who uuid:=auth.uid();
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api' or who is null
    or smartcampus_private.workspace_access_status() is distinct from 'active' or p_accept is null
 then return 'forbidden'; end if;
 select p.consent_accepted_at into base from public.auth_profiles p where p.owner_key=who for update;
 if not p_accept then
   delete from smartcampus_private.ordinary_groq_consent c where c.actor=who;
   return 'revoked';
 end if;
 if public.current_user_has_active_consent() is not true or base is null then return 'stale'; end if;
 if not smartcampus_private.ordinary_groq_consent_available() then return 'unavailable'; end if;
 select * into n from smartcampus_private.ordinary_groq_notice where singleton for share;
 if not found or (n.version,n.notice_sha256) is distinct from (p_version,p_digest)
 then return 'stale'; end if;
 insert into smartcampus_private.ordinary_groq_consent(actor,version,notice_sha256,workspace_epoch)
 values(who,n.version,n.notice_sha256,base)
 on conflict(actor) do update set version=excluded.version,notice_sha256=excluded.notice_sha256,
     workspace_epoch=excluded.workspace_epoch,epoch=gen_random_uuid(),accepted_at=clock_timestamp()
 where (ordinary_groq_consent.version,ordinary_groq_consent.notice_sha256,ordinary_groq_consent.workspace_epoch)
       is distinct from (excluded.version,excluded.notice_sha256,excluded.workspace_epoch);
 return 'accepted';
end $$;

create function smartcampus_private.ordinary_groq_privacy_cleanup() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if tg_table_name='auth_profiles' then
   if (new.verified_consent,new.consent_accepted_at,new.consent_version,new.account_status)
      is distinct from (old.verified_consent,old.consent_accepted_at,old.consent_version,old.account_status) then
     delete from smartcampus_private.ordinary_groq_consent where actor=new.owner_key;
   end if;
 elsif tg_table_name='documents' then
   if new.deleted_at is not null then delete from smartcampus_private.ordinary_groq_payload_permits where document_id=new.id; end if;
 elsif tg_table_name='document_chunks' then
   if new.deleted_at is not null then delete from smartcampus_private.ordinary_groq_payload_permits where chunk_id=new.id; end if;
 end if;
 return null;
end $$;
create trigger ordinary_groq_base_consent_epoch after update of verified_consent,consent_accepted_at,consent_version,account_status
 on public.auth_profiles for each row execute function smartcampus_private.ordinary_groq_privacy_cleanup();
create trigger ordinary_groq_document_erasure after update of deleted_at on public.documents
 for each row execute function smartcampus_private.ordinary_groq_privacy_cleanup();
create trigger ordinary_groq_chunk_erasure after update of deleted_at on public.document_chunks
 for each row execute function smartcampus_private.ordinary_groq_privacy_cleanup();

-- All GUCs come from an in-memory cryptographically verified dedicated seal;
-- matching current locked native approval bytes and policy is also mandatory.
create function smartcampus_private.ordinary_groq_recipient_epoch()
returns uuid language plpgsql volatile security invoker set search_path='' as $$
declare result uuid;
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
   or current_setting('transaction_isolation',true) is distinct from 'read committed'
   or auth.uid() is null or smartcampus_private.workspace_access_status() is distinct from 'active'
   or public.current_user_has_active_consent() is not true then return null; end if;
 select c.epoch into result
 from smartcampus_private.ordinary_groq_recipient_heads h
 join smartcampus_private.ordinary_groq_recipient_approvals a using(deployment,sequence)
 join smartcampus_private.ordinary_groq_notice n on n.singleton
 join smartcampus_private.ordinary_groq_consent c on (c.version,c.notice_sha256)=(n.version,n.notice_sha256)
 join public.auth_profiles p on (p.owner_key,p.consent_accepted_at)=(c.actor,c.workspace_epoch)
 join smartcampus_private.ordinary_groq_policy q on q.singleton
 where h.deployment=current_setting('smartcampus.groq_deployment_id',true)
   and h.sequence::text=current_setting('smartcampus.groq_recipient_seq',true) and not a.disabled
   and encode(sha256(convert_to(a.capsule,'UTF8')),'hex')=current_setting('smartcampus.groq_capsule_sha256',true)
   and encode(sha256(convert_to(a.manifest,'UTF8')),'hex')=current_setting('smartcampus.groq_manifest_sha256',true)
   and n.version=current_setting('smartcampus.groq_notice_version',true)
   and n.notice_sha256=current_setting('smartcampus.groq_notice_sha256',true)
   and q.evidence_sha256=current_setting('smartcampus.groq_evidence_sha256',true)
   and smartcampus_private.ordinary_groq_writer_ready(q) and q.valid_until>clock_timestamp()
   and case when current_setting('smartcampus.groq_recipient_expires',true) ~ '^[0-9]{1,10}$'
     then to_timestamp(current_setting('smartcampus.groq_recipient_expires',true)::bigint)>clock_timestamp()
     else false end and c.actor=auth.uid()
 for share of h,a,n,c,p,q;
 return result;
end $$;

create function smartcampus_private.ordinary_groq_permit_evidence(
 p_doc uuid,p_chunk uuid,p_locale text,p_question text,p_quote text
)
returns text language plpgsql volatile security invoker set search_path='' as $$
declare evidence text;
begin
 if not smartcampus_private.ordinary_groq_payload_eligible(p_doc,p_chunk,p_locale,p_question,p_quote)
   then return null; end if;
 select encode(sha256(convert_to(e.permit_epoch::text||':'||e.evidence_sha256,'UTF8')),'hex')
   into evidence from smartcampus_private.ordinary_groq_payload_permits e
 where (e.actor,e.document_id,e.chunk_id,e.locale,e.question_sha256,e.quote_sha256,e.deployment_id)=
   (auth.uid(),p_doc,p_chunk,p_locale,p_question,p_quote,current_setting('smartcampus.groq_deployment_id',true))
 and e.proof_class=current_setting('smartcampus.groq_proof_class',true)
 and e.revoked_at is null and e.expires_at>clock_timestamp()
 for share;
 return evidence;
end $$;

create function smartcampus_private.ordinary_groq_find_consent(
 p_doc uuid,p_chunk uuid,p_locale text,p_question text,p_quote text
)
returns uuid language plpgsql volatile security definer set search_path='' as $$
declare epoch uuid;
begin
 epoch:=smartcampus_private.ordinary_groq_recipient_epoch();
 if epoch is null or smartcampus_private.ordinary_groq_permit_evidence(p_doc,p_chunk,p_locale,p_question,p_quote) is null
 then return null; end if;
 return epoch;
end $$;

create function smartcampus_private.ordinary_groq_bind_recipient(
 p_operation uuid,p_epoch uuid,p_doc uuid,p_chunk uuid,p_locale text,p_question text,p_quote text
)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare stamp timestamptz; evidence text; who uuid:=auth.uid();
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api' or who is null
    or p_epoch is null or smartcampus_private.ordinary_groq_recipient_epoch() is distinct from p_epoch
 then return false; end if;
 evidence:=smartcampus_private.ordinary_groq_permit_evidence(p_doc,p_chunk,p_locale,p_question,p_quote);
 if evidence is null then return false; end if;
 select l.send_started_at into stamp from public.ai_usage_ledger l
 join smartcampus_personal.mark_binding b on (b.operation_id,b.actor,b.vendor_mark)=(l.operation_id,l.subject_key,l.send_started_at)
 join smartcampus_personal.attempt a on (a.actor,a.origin,a.operation_id,a.ordinal)=(b.actor,b.origin,b.operation_id,b.ordinal)
 where l.operation_id=p_operation and l.subject_key=who and l.actor_class='registered' and l.state='sending'
  and b.origin='ordinary' and b.native_no=1 and b.ordinal=1 and a.receipt=p_operation
  and a.provider='groq' and a.model='openai/gpt-oss-20b' and a.state='marked';
 if stamp is null then return false; end if;
 insert into smartcampus_private.ordinary_groq_dispatch_scope values(
   p_operation,who,stamp,current_setting('smartcampus.groq_recipient_seq',true)::bigint,
   current_setting('smartcampus.groq_capsule_sha256',true),current_setting('smartcampus.groq_manifest_sha256',true),
   to_timestamp(current_setting('smartcampus.groq_recipient_expires',true)::bigint),p_epoch,
   current_setting('smartcampus.groq_notice_version',true),current_setting('smartcampus.groq_notice_sha256',true),
   current_setting('smartcampus.groq_proof_class',true),evidence,p_doc,p_chunk,p_locale,p_question,p_quote)
 on conflict do nothing;
 return found;
end $$;

create function smartcampus_private.ordinary_groq_recipient_live(p_operation uuid)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare s smartcampus_private.ordinary_groq_dispatch_scope%rowtype; ep uuid;
begin
 ep:=smartcampus_private.ordinary_groq_recipient_epoch();
 if ep is null or not smartcampus_personal.require_release('groq',
     current_setting('smartcampus.groq_deployment_id',true),
     current_setting('smartcampus.groq_git_sha',true),current_setting('smartcampus.groq_production_ref',true),
     case when current_setting('smartcampus.personal_issue_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_issue_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_revoke_seq',true) ~ '^[0-9]{1,18}$'
          then current_setting('smartcampus.personal_revoke_seq',true)::bigint end,
     case when current_setting('smartcampus.personal_expires_epoch',true) ~ '^[0-9]{1,10}$'
          then current_setting('smartcampus.personal_expires_epoch',true)::bigint end)
 then return false; end if;
 select x.* into s from smartcampus_private.ordinary_groq_dispatch_scope x
 join public.ai_usage_ledger l on (l.operation_id,l.subject_key,l.send_started_at)=(x.operation_id,x.actor,x.vendor_mark)
 where x.operation_id=p_operation and x.actor=auth.uid() and l.state in ('sending','settled')
 for share of x;
 if not found or s.consent_epoch is distinct from ep or s.recipient_expires<=clock_timestamp()
   or s.recipient_sequence::text is distinct from current_setting('smartcampus.groq_recipient_seq',true)
   or s.capsule_sha256 is distinct from current_setting('smartcampus.groq_capsule_sha256',true)
   or s.manifest_sha256 is distinct from current_setting('smartcampus.groq_manifest_sha256',true)
   or s.notice_version is distinct from current_setting('smartcampus.groq_notice_version',true)
   or s.notice_sha256 is distinct from current_setting('smartcampus.groq_notice_sha256',true)
   or s.proof_class is distinct from current_setting('smartcampus.groq_proof_class',true) then return false; end if;
 return s.permit_evidence_sha256 is not distinct from smartcampus_private.ordinary_groq_permit_evidence(
   s.document_id,s.chunk_id,s.locale,s.question_sha256,s.quote_sha256)
   and s.recipient_expires>clock_timestamp();
end $$;

create function smartcampus_private.require_ordinary_groq_recipient_scope() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if new.send_started_at is null or (tg_op='UPDATE' and new.send_started_at is not distinct from old.send_started_at)
    or not exists(select from smartcampus_personal.activation where singleton and phase='active' and allow_groq)
 then return null; end if;
 if not exists(select from smartcampus_private.ordinary_groq_dispatch_scope s
   join smartcampus_personal.mark_binding b on (b.operation_id,b.actor,b.vendor_mark)=(s.operation_id,s.actor,s.vendor_mark)
   where (s.operation_id,s.actor,s.vendor_mark)=(new.operation_id,new.subject_key,new.send_started_at)
     and b.origin='ordinary' and b.ordinal=1 and b.native_no=1
     and s.recipient_expires>clock_timestamp())
 then raise exception using errcode='42501',message='groq_recipient_scope_required'; end if;
 return null;
end $$;
create constraint trigger ordinary_groq_recipient_boundary after insert or update of send_started_at
 on public.ai_usage_ledger deferrable initially deferred for each row
 execute function smartcampus_private.require_ordinary_groq_recipient_scope();

-- Copy the exact audited vendor ledger implementation and change only its
-- initial authorization condition for this private, bound receipt path.
-- Keep the existing public and workspace functions/roles untouched.
do $exact$
declare def text; old text:='    and public.current_user_has_active_consent() and ';
begin
 def:=pg_get_functiondef('smartcampus_private.settle_ai(uuid,integer,text,boolean)'::regprocedure);
 if position('FUNCTION smartcampus_private.settle_ai(' in def)=0
    or cardinality(string_to_array(def,old))<>2
    or position('p_uncertain' in def)=0 then raise exception 'ordinary Groq settlement contract drift'; end if;
 def:=replace(def,'FUNCTION smartcampus_private.settle_ai(','FUNCTION smartcampus_private.ordinary_groq_vendor_settle_exact(');
 def:=replace(def,old,'    and smartcampus_private.workspace_access_status()=''active'' and ');
 execute def;
end $exact$;

create function smartcampus_private.ordinary_groq_settle_owned(p_operation uuid,p_tokens integer,p_outcome text)
returns text language plpgsql security definer set search_path='' as $$
declare settled text; vendor_state text; who uuid:=auth.uid();
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api' or who is null
   or smartcampus_private.workspace_access_status() is distinct from 'active'
   or (p_tokens is not null and p_tokens not between 1 and 1500)
   or p_outcome is null or p_outcome not in ('groq','provider_protocol_rejected',
          'provider_rate_limit','provider_dispatch_expired','provider_error','provider_privacy_revoked')
   or not exists(select from smartcampus_private.ordinary_groq_dispatch_scope s
        join public.ai_usage_ledger l on (l.operation_id,l.subject_key,l.send_started_at)=(s.operation_id,s.actor,s.vendor_mark)
        join smartcampus_personal.attempt a on a.actor=s.actor and a.origin='ordinary' and a.operation_id=s.operation_id
        and a.receipt=s.operation_id and a.ordinal=1 and a.provider='groq' and a.model='openai/gpt-oss-20b'
        where s.operation_id=p_operation and s.actor=who and l.actor_class='registered'
          and l.state in ('sending','settled','uncertain'))
 then return 'operation_conflict'; end if;
 select r.state into vendor_state from smartcampus_private.ordinary_groq_vendor_settle_exact(
      p_operation,coalesce(p_tokens,0),p_outcome,p_tokens is null) r;
 if vendor_state not in ('settled','uncertain') or vendor_state is null
 then raise exception using errcode='42501',message='groq_vendor_settlement_required'; end if;
 settled:=smartcampus_private.ordinary_settle_with_personal(p_operation,
          case when vendor_state='uncertain' then 'uncertain' else 'terminal' end);
 if settled not in ('settled','already_settled') or settled is null
 then raise exception using errcode='42501',message='groq_canonical_settlement_required'; end if;
 return settled;
end $$;

-- Manual owner housekeeping (no cron or activation). Keep pending/uncertain
-- audit linkage until normal reconciliation/retention; bound orphan metadata
-- after terminal settlement. Actor deletion cascades through both records.
create function smartcampus_private.prune_ordinary_groq_privacy() returns void
language sql volatile security invoker set search_path='' as $$
 delete from smartcampus_private.ordinary_groq_payload_permits
 where revoked_at is not null or expires_at<=clock_timestamp();
 delete from smartcampus_private.ordinary_groq_dispatch_scope s using public.ai_usage_ledger l
 where l.operation_id=s.operation_id and l.state in ('settled','uncertain') and
       l.settled_at<clock_timestamp()-interval '30 days'
$$;

revoke all on function
 smartcampus_private.advance_ordinary_groq_approval(),smartcampus_private.ordinary_groq_privacy_cleanup(),
 smartcampus_private.rotate_ordinary_groq_permit(),
 smartcampus_private.ordinary_groq_recipient_epoch(),smartcampus_private.ordinary_groq_permit_evidence(uuid,uuid,text,text,text),
 smartcampus_private.require_ordinary_groq_recipient_scope(),
 smartcampus_private.ordinary_groq_vendor_settle_exact(uuid,integer,text,boolean),
 smartcampus_private.prune_ordinary_groq_privacy()
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
revoke all on function smartcampus_private.ordinary_groq_read_authorization(text),
 smartcampus_private.ordinary_groq_notice_status(),smartcampus_private.ordinary_groq_consent_available(),
 smartcampus_private.ordinary_groq_write_consent(boolean,text,text),
 smartcampus_private.ordinary_groq_find_consent(uuid,uuid,text,text,text),
 smartcampus_private.ordinary_groq_bind_recipient(uuid,uuid,uuid,uuid,text,text,text),
 smartcampus_private.ordinary_groq_recipient_live(uuid),smartcampus_private.ordinary_groq_settle_owned(uuid,integer,text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.ordinary_groq_read_authorization(text),
 smartcampus_private.ordinary_groq_notice_status(),smartcampus_private.ordinary_groq_consent_available(),
 smartcampus_private.ordinary_groq_write_consent(boolean,text,text),
 smartcampus_private.ordinary_groq_find_consent(uuid,uuid,text,text,text),
 smartcampus_private.ordinary_groq_bind_recipient(uuid,uuid,uuid,uuid,text,text,text),
 smartcampus_private.ordinary_groq_recipient_live(uuid),smartcampus_private.ordinary_groq_settle_owned(uuid,integer,text)
 to smartcampus_workspace_api;
commit;
