-- Operator-reviewed installation on exact isolated protected Preview only.
-- No automatic migration, data rows, provider key, signer, approval, or send.
-- SQL cannot discover its Supabase project identity. Independently verify
-- the target before setting the one-time install marker; runtime still
-- binds the actual Preview issuer and exact deployed OIDC/manifest receipt.
begin;
set local lock_timeout='3s';
set local statement_timeout='15s';

do $install$
begin
  if current_setting('smartcampus.groq_preview_install_ref',true) is distinct from 'tuzspnktaesibhpecrzo'
     or to_regclass('smartcampus_private.preview_route_receipts') is null
     or to_regclass('smartcampus_private.production_admission') is not null
     or to_regprocedure('smartcampus_private.settle_ai(uuid,integer,text,boolean)') is null
     or not exists(select from smartcampus_personal.activation where singleton and phase='dormant')
     or not exists(select from smartcampus_private.ordinary_groq_policy where singleton and enforced and not free_no_paid_verified and valid_until is null)
  then raise exception 'isolated_groq_preview_required'; end if;
end
$install$;

create table smartcampus_private.groq_preview_one_shot (
 singleton boolean primary key check(singleton),
 manifest_sha256 text not null unique check(manifest_sha256 ~ '^[a-f0-9]{64}$'),
 manifest text not null check(manifest collate "C" ~ '^[ -~]+$' and octet_length(manifest) between 320 and 4096),
 deployment_id text not null check(deployment_id ~ '^dpl_[A-Za-z0-9]{8,64}$'),
 host text not null check(host ~ '^[a-z0-9][a-z0-9-]{2,140}[.]vercel[.]app$'),
 git_sha text not null check(git_sha ~ '^[a-f0-9]{40}$'),
 branch text not null check(branch='integration/smartcampus-assistant-phase2'),
 tenant text not null check(tenant='tuzspnktaesibhpecrzo'),
 team_id text not null check(team_id ~ '^team_[A-Za-z0-9]{8,64}$'),
 project_id text not null check(project_id ~ '^prj_[A-Za-z0-9]{8,64}$'),
 repo_id text not null check(repo_id ~ '^[1-9][0-9]{0,29}$'),
 actor uuid not null check(actor='b4f00ec9-00c7-46e2-9101-e07bf540851d'),
 course_id uuid not null check(course_id='69377b6d-eb5d-4e2d-807d-b57439bf15df'),
 document_id uuid not null check(document_id='c3bf9790-8619-41f6-a02a-7dae38effec3'),
 chunk_id uuid not null check(chunk_id='1b5994f1-c10a-4665-8dab-93fdc027de25'),
 source_sha256 text not null check(source_sha256='88bdd75322b6763c76aeb3f6bbadab0ce19075ea071f790e5a3490cbf8a1c187'),
 operation_id uuid not null unique,
 account_tag text not null check(account_tag ~ '^[a-z0-9][a-z0-9_-]{7,63}$'),
 key_sha256 text not null check(key_sha256 ~ '^[a-f0-9]{64}$' and key_sha256<>repeat('0',64)),
 notice_sha256 text not null check(notice_sha256='593ba661c3909b7b779eca1e453f58c995c1922e7ad434712244198e51b49347'),
 question_sha256 text not null check(question_sha256='908a5a83ac714001212f96151d2691f147f50f18b1f3de313001e49d401e7d69'),
 chunk_sha256 text not null check(chunk_sha256='f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248'),
 evidence_sha256 text not null check(evidence_sha256 ~ '^[a-f0-9]{64}$' and evidence_sha256<>repeat('0',64)),
 exclusive_org_verified boolean not null check(exclusive_org_verified),
 production_writer_off_verified boolean not null check(production_writer_off_verified),
 free_no_paid_verified boolean not null check(free_no_paid_verified),
 synthetic_privacy_verified boolean not null check(synthetic_privacy_verified),
 verified_rpd int not null check(verified_rpd between 1 and 90),
 verified_rpm int not null check(verified_rpm between 1 and 4),
 verified_tpd int not null check(verified_tpd between 1 and 165000),
 verified_tpm int not null check(verified_tpm between 1 and 6000),
 outside_rpd_upper int not null check(outside_rpd_upper between 0 and 90),
 outside_rpm_upper int not null check(outside_rpm_upper between 0 and 4),
 outside_tpd_upper int not null check(outside_tpd_upper between 0 and 165000),
 outside_tpm_upper int not null check(outside_tpm_upper between 0 and 6000),
 reviewed_at timestamptz not null check(isfinite(reviewed_at)),
 expires_at timestamptz not null check(isfinite(expires_at) and expires_at>reviewed_at
                                         and expires_at<=reviewed_at+interval '10 minutes'),
 paused boolean not null default true,
 check(encode(sha256(convert_to(manifest,'UTF8')),'hex')=manifest_sha256
   and manifest::jsonb=jsonb_build_object('schema','groq-preview-protected-one-shot-v1',
       'branch',branch,'tenant',tenant,'actor',actor::text,'git_sha',git_sha,'team_id',team_id,
       'project_id',project_id,'repo_id',repo_id,'document_id',document_id::text,'course_id',course_id::text,
       'source_sha256',source_sha256,'chunk_id',chunk_id::text,'operation_id',operation_id::text,
       'account_tag',account_tag,'key_sha256',key_sha256,'notice_sha256',notice_sha256,
       'question_sha256',question_sha256,'chunk_sha256',chunk_sha256))
);
alter table smartcampus_private.groq_preview_one_shot enable row level security;
revoke all on smartcampus_private.groq_preview_one_shot from public,anon,authenticated,service_role,smartcampus_workspace_api;

create table smartcampus_private.groq_preview_dispatch (
 operation_id uuid primary key,
 actor uuid not null,
 manifest_sha256 text not null references smartcampus_private.groq_preview_one_shot(manifest_sha256),
 vendor_mark timestamptz not null,
 workspace_consent_epoch timestamptz not null,
 accepted_notice_sha256 text not null,
 launch_not_after timestamptz not null,
 check(launch_not_after>vendor_mark and launch_not_after<=vendor_mark+interval '5 seconds')
);
alter table smartcampus_private.groq_preview_dispatch enable row level security;
revoke all on smartcampus_private.groq_preview_dispatch from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- The one-shot slot cannot be edited, unpaused, removed, or recreated.
-- If later operator maintenance retires this effect, preserve its archive
-- and never quietly permit a second writer for this proof/account window.
create function smartcampus_private.groq_preview_keep_once() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 if tg_op='UPDATE' and tg_table_name='groq_preview_one_shot' then
   if new.paused and (to_jsonb(new)-'paused')=(to_jsonb(old)-'paused') then return new; end if;
 end if;
 raise exception using errcode='42501',message='groq_preview_immutable';
end
$$;
create trigger groq_preview_keep_once before update or delete
 on smartcampus_private.groq_preview_one_shot for each row
 execute function smartcampus_private.groq_preview_keep_once();
create trigger groq_preview_no_truncate before truncate
 on smartcampus_private.groq_preview_one_shot for each statement
 execute function smartcampus_private.groq_preview_keep_once();
create trigger groq_preview_receipt_immutable before update or delete
 on smartcampus_private.groq_preview_dispatch for each row
 execute function smartcampus_private.groq_preview_keep_once();
create trigger groq_preview_dispatch_no_truncate before truncate
 on smartcampus_private.groq_preview_dispatch for each statement
 execute function smartcampus_private.groq_preview_keep_once();

-- One exact S8 canary subject and isolated Preview issuer. No general
-- operator/admin elevation: the separately reviewed immutable canary row
-- confers only its own action. The app verifies protected OIDC/deploy/host/SHA and
-- exact manifest and key digests. No SQL GUC is a provider credential.
create function smartcampus_private.groq_preview_operator(p_actor uuid)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
begin
 if current_setting('role',true) is distinct from 'smartcampus_workspace_api'
   or auth.uid() is distinct from p_actor or p_actor is distinct from 'b4f00ec9-00c7-46e2-9101-e07bf540851d'::uuid
   or current_setting('request.jwt.claim.sub',true) is distinct from p_actor::text
   or auth.jwt()->>'iss' is distinct from 'https://tuzspnktaesibhpecrzo.supabase.co/auth/v1'
   or smartcampus_private.workspace_access_status() is distinct from 'active'
   or to_regclass('smartcampus_private.production_admission') is not null
   or to_regclass('smartcampus_private.preview_route_receipts') is null
 then return false; end if;
 return exists(select from public.auth_profiles p
   where p.owner_key=p_actor and p.account_status='active' and p.account_class='registered' for share of p);
end
$$;

create function smartcampus_private.groq_preview_find(
 p_manifest text,p_deployment text,p_host text,p_lock boolean
)
returns smartcampus_private.groq_preview_one_shot
language plpgsql volatile security invoker set search_path='' as $$
declare g smartcampus_private.groq_preview_one_shot%rowtype;
begin
 if not smartcampus_private.groq_preview_operator(auth.uid()) then return null; end if;
 if p_lock then
   select q.* into g from smartcampus_private.groq_preview_one_shot q
    where q.singleton and (q.manifest_sha256,q.deployment_id,q.host,q.actor)=(p_manifest,p_deployment,p_host,auth.uid())
    for update;
 else
   select q.* into g from smartcampus_private.groq_preview_one_shot q
    where q.singleton and (q.manifest_sha256,q.deployment_id,q.host,q.actor)=(p_manifest,p_deployment,p_host,auth.uid())
    for share;
 end if;
 return g;
end
$$;

-- Lock the exact synthetic dataset, current source and the dormant production
-- writer epoch. The only eligible payload is the fixed signed fictional sentence.
create function smartcampus_private.groq_preview_current(
 g smartcampus_private.groq_preview_one_shot
)
returns timestamptz language plpgsql volatile security invoker set search_path='' as $$
declare epoch timestamptz;
begin
 if g.manifest_sha256 is null or g.paused or g.reviewed_at>clock_timestamp() or g.expires_at<=clock_timestamp()
   or public.current_user_has_active_consent() is not true
   or not exists(select from smartcampus_personal.activation a where a.singleton and a.phase='dormant' for share)
   or not exists(select from smartcampus_private.ordinary_groq_policy p where p.singleton and p.enforced and not p.free_no_paid_verified and p.valid_until is null for share)
 then return null; end if;
 select ap.consent_accepted_at into epoch from public.auth_profiles ap
 join public.documents d on (d.owner_key,d.id,d.course_id,d.source_sha256)=
     (ap.owner_key,g.document_id,g.course_id,g.source_sha256)
 join public.courses c on (c.owner_key,c.id)=(d.owner_key,d.course_id)
 join public.document_chunks x on (x.owner_key,x.document_id,x.id)=(d.owner_key,d.id,g.chunk_id)
 where ap.owner_key=g.actor and not d.is_syllabus and d.source_format='docx'
   and d.ingestion_status='ready' and d.deleted_at is null and c.deleted_at is null and x.deleted_at is null
   and x.locator='paragraph:1' and octet_length(x.excerpt)=101
   and encode(sha256(convert_to(x.excerpt,'UTF8')),'hex')=g.chunk_sha256
 for share of ap,d,c,x;
 return epoch;
end
$$;

-- A native marker can commit only with both the exact shared personal
-- receipt and this dedicated one-shot record. With an empty grant table,
-- historic rows remain readable and no old/new native writer can mark.
create function smartcampus_private.groq_preview_require_one_shot() returns trigger
language plpgsql security definer set search_path='' as $$
declare g smartcampus_private.groq_preview_one_shot%rowtype;
begin
 if tg_op='UPDATE' then
   if (new.operation_id,new.actor_class,new.subject_key,new.send_started_at) is not distinct from
        (old.operation_id,old.actor_class,old.subject_key,old.send_started_at) then return null; end if;
   if old.send_started_at is not null then
      raise exception using errcode='42501',message='groq_preview_marker_immutable'; end if;
 end if;
 if new.send_started_at is null then return null; end if;
 select * into g from smartcampus_private.groq_preview_one_shot where singleton for share;
 if not found or g.paused or g.expires_at<=clock_timestamp()
    or new.operation_id is distinct from g.operation_id or new.subject_key is distinct from g.actor
    or new.actor_class<>'registered'
    or not exists(
      select from smartcampus_private.groq_preview_dispatch d join smartcampus_personal.mark_binding b
        on (b.operation_id,b.actor,b.vendor_mark)=(d.operation_id,d.actor,d.vendor_mark)
       join smartcampus_personal.attempt m
        on (m.actor,m.origin,m.operation_id,m.ordinal)=(b.actor,b.origin,b.operation_id,b.ordinal)
       where (d.operation_id,d.actor,d.vendor_mark,d.manifest_sha256)=(new.operation_id,new.subject_key,new.send_started_at,g.manifest_sha256)
          and b.origin='ordinary' and b.native_no=1 and m.ordinal=1 and m.provider='groq'
          and m.model='openai/gpt-oss-20b' and m.receipt=g.operation_id
          and d.launch_not_after>clock_timestamp()
     )
 then raise exception using errcode='42501',message='groq_preview_canonical_receipt_required'; end if;
 return null;
end
$$;
create constraint trigger groq_preview_exclusive_mark
 after insert or update of operation_id,actor_class,subject_key,send_started_at on public.ai_usage_ledger
 deferrable initially deferred for each row execute function smartcampus_private.groq_preview_require_one_shot();

create function smartcampus_private.groq_preview_status(p_manifest text,p_deployment text,p_host text)
returns text language plpgsql volatile security definer set search_path='' as $$
declare g smartcampus_private.groq_preview_one_shot%rowtype; v_state text;
begin
 g:=smartcampus_private.groq_preview_find(p_manifest,p_deployment,p_host,false);
 if g.manifest_sha256 is null then return 'unavailable'; end if;
 if g.paused then return 'paused'; end if;
 select l.state into v_state from public.ai_usage_ledger l
 join smartcampus_private.groq_preview_dispatch d on (d.operation_id,d.actor,d.vendor_mark)=
        (l.operation_id,l.subject_key,l.send_started_at)
 where l.operation_id=g.operation_id and d.manifest_sha256=g.manifest_sha256;
 if found then return case v_state when 'sending' then 'marked' when 'settled' then 'settled' else 'uncertain' end; end if;
 return case when smartcampus_private.groq_preview_current(g) is not null then 'ready' else 'unavailable' end;
end
$$;

-- Exact preview-only budget gate called only by the private clones below;
-- the real ordinary production writer stays enforced/blocked, unchanged.
create function smartcampus_private.groq_preview_only_gate(p_operation uuid,p_tokens integer)
returns table(global_daily integer,registered_daily integer,personal_daily integer)
language plpgsql volatile security invoker set search_path='' as $$
declare
 g smartcampus_private.groq_preview_one_shot%rowtype;
 t timestamptz;
 rpd bigint;
 rpm bigint;
 tpd bigint;
 tpm bigint;
 unsettled boolean;
begin
 select * into g from smartcampus_private.groq_preview_one_shot where singleton and operation_id=p_operation for share;
 if not found or p_tokens is distinct from 1500 or not smartcampus_private.groq_preview_operator(g.actor)
     or smartcampus_private.groq_preview_current(g) is null
     or nullif(current_setting('smartcampus.groq_deployment_id',true),'') is not null
   then raise exception using errcode='P0001',message='groq_capacity_unverified'; end if;
 t:=clock_timestamp();
 if t+interval '5 seconds'>=g.expires_at then
   raise exception using errcode='P0001',message='groq_capacity_unverified'; end if;
 -- Include gross local/unknown holds plus independent signed external upper
 -- bounds from the same organization, covering documented provider lag.
 select count(*),count(*) filter(where q.since_at>=t-interval '80 seconds'),
   coalesce(sum(q.units),0),coalesce(sum(q.units) filter(where q.since_at>=t-interval '80 seconds'),0),
   coalesce(bool_or(q.state in ('reserved','sending','uncertain')),false)
 into rpd,rpm,tpd,tpm,unsettled
 from (select l.state,case when l.state='reserved' then t else l.send_started_at end as since_at,
       greatest(l.reserved_tokens,l.charged_tokens) as units
   from public.ai_usage_ledger l where l.operation_id<>p_operation and smartcampus_private.ai_counted(l)
     and ((l.state='reserved' and l.reservation_expires_at>t)
           or l.send_started_at>=t-interval '24 hours 20 seconds')) q;
 if unsettled or rpd+g.outside_rpd_upper+1>g.verified_rpd or rpm+g.outside_rpm_upper+1>g.verified_rpm
     or tpd+g.outside_tpd_upper+p_tokens>g.verified_tpd or tpm+g.outside_tpm_upper+p_tokens>g.verified_tpm
   then raise exception using errcode='P0001',message='ai_quota_reached'; end if;
 return query select g.verified_rpd,g.verified_rpd,15;
end
$$;

-- Freeze the exact existing native authorization, row accounting and lock
-- ordering; clone without adding grants and replace just the vendor gate.
-- Any unexpected body/ACL contract drift means no Preview installation.
do $clone$
declare
 item record;
 defining text;
 original text;
begin
 for item in select * from (values
  ('reserve_ai(uuid,text,uuid,integer)','reserve_ai','groq_preview_reserve_exact','p_reserved_tokens'),
  ('begin_ai_send(uuid)','begin_ai_send','groq_preview_begin_exact','v_row.reserved_tokens')
 ) as signatures(signature,existing_name,new_name,tokens)
 loop
  select pg_get_functiondef(('smartcampus_private.'||item.signature)::regprocedure) into defining;
  original:='smartcampus_private.ordinary_groq_gate(p_operation_id,'||item.tokens||')';
  if position('FUNCTION smartcampus_private.'||item.existing_name||'(' in defining)=0
    or cardinality(string_to_array(defining,original))<>2
    or position('SECURITY DEFINER' in defining)=0
    or position('smartcampus_workspace_api' in defining)=0
    or position('ai:admission:global' in defining)=0
    or position('public.current_user_has_active_consent()' in defining)=0
    or position('auth.uid()' in defining)=0
  then raise exception 'groq_preview_native_contract_drift: %', item.signature; end if;
  defining:=replace(defining,'FUNCTION smartcampus_private.'||item.existing_name||'(',
      'FUNCTION smartcampus_private.'||item.new_name||'(');
  execute replace(defining,original,'smartcampus_private.groq_preview_only_gate(p_operation_id,'||item.tokens||')');
 end loop;
end
$clone$;
revoke execute on function
 smartcampus_private.groq_preview_only_gate(uuid,integer),
 smartcampus_private.groq_preview_reserve_exact(uuid,text,uuid,integer),
 smartcampus_private.groq_preview_begin_exact(uuid)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.groq_preview_mark(p_manifest text,p_deployment text,p_host text,p_notice text)
returns table(result text,launch_not_after timestamptz)
language plpgsql volatile security definer set search_path='' as $$
declare
 g smartcampus_private.groq_preview_one_shot%rowtype;
 native public.ai_usage_ledger%rowtype;
 canonical record;
 actual_epoch timestamptz;
 t timestamptz;
 ttl timestamptz;
 created boolean;
 gross constant integer:=1500;
begin
 if not smartcampus_private.groq_preview_operator(auth.uid()) then
   return query select 'route_unverified'::text,null::timestamptz; return; end if;
 begin
   -- Same order as reserve_ai/begin_ai_send and any legacy native writer.
   perform public.acquire_quota_lock('ai:admission:global');
   perform public.acquire_quota_lock('ai:dispatch:global');
   g:=smartcampus_private.groq_preview_find(p_manifest,p_deployment,p_host,true);
   actual_epoch:=smartcampus_private.groq_preview_current(g);
   if actual_epoch is null or p_notice is distinct from g.notice_sha256 then
     raise exception using errcode='PZ001',message='route_unverified'; end if;
   if exists(select from smartcampus_private.groq_preview_dispatch where operation_id=g.operation_id)
        or exists(select from public.ai_usage_ledger l where l.operation_id=g.operation_id)
     then raise exception using errcode='PZ001',message='already_marked'; end if;
   t:=clock_timestamp();
   if t+interval '5 seconds'>=g.expires_at
      or nullif(current_setting('smartcampus.groq_deployment_id',true),'') is not null
     then raise exception using errcode='PZ001',message='route_unverified'; end if;
   select v.created into created from smartcampus_private.groq_preview_reserve_exact(g.operation_id,'registered',g.actor,gross) v;
   if created is not true then raise exception using errcode='PZ001',message='operation_conflict'; end if;
   if smartcampus_private.groq_preview_begin_exact(g.operation_id) is not true then
     raise exception using errcode='PZ001',message='operation_conflict'; end if;
   select * into strict native from public.ai_usage_ledger l
      where l.operation_id=g.operation_id and l.subject_key=g.actor and l.state='sending' and l.send_started_at is not null;
   select * into canonical from smartcampus_personal.mark(g.actor,'ordinary',g.operation_id,1,g.operation_id,
      'groq','openai/gpt-oss-20b',false);
   if canonical.result is distinct from 'newly_marked' then
     raise exception using errcode='PZ001',message=coalesce(canonical.result,'operation_conflict'); end if;
   -- Never refresh the lease when a preceding DB phase, commit ACK, TLS
   -- handshake, or lock wait took time.
   ttl:=least(native.send_started_at+interval '5 seconds',g.expires_at,canonical.launch_not_after);
   if ttl<=clock_timestamp() then raise exception using errcode='PZ001',message='personal_window_refresh'; end if;
   insert into smartcampus_personal.mark_binding values('ordinary',g.operation_id,1,native.send_started_at,g.actor,1);
   insert into smartcampus_private.groq_preview_dispatch
     values(g.operation_id,g.actor,g.manifest_sha256,native.send_started_at,actual_epoch,g.notice_sha256,ttl);
   return query select 'newly_marked'::text,ttl;
 exception when sqlstate 'PZ001' then
   return query select case when sqlerrm in (
     'route_unverified','already_marked','capacity_unverified','operation_conflict','assistant_daily_limit',
     'assistant_rate_limit','personal_window_refresh') then sqlerrm else 'route_unverified'::text end,null::timestamptz;
 when raise_exception then
   if sqlerrm not in ('ai_quota_reached','ai_in_flight_limit_reached','groq_capacity_unverified') then raise; end if;
   return query select 'capacity_unverified'::text,null::timestamptz;
 end;
end
$$;

create function smartcampus_private.groq_preview_live(p_manifest text,p_deployment text,p_host text,p_stage text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare g smartcampus_private.groq_preview_one_shot%rowtype; e timestamptz;
begin
 if p_stage is null or p_stage not in ('wire','readback') then return false; end if;
 g:=smartcampus_private.groq_preview_find(p_manifest,p_deployment,p_host,false);
 e:=smartcampus_private.groq_preview_current(g);
 if e is null then return false; end if;
 -- Distinct predicates. A known settled readback never licenses a wire,
 -- and a fresh marked wire never licenses public output.
 return exists(select from smartcampus_private.groq_preview_dispatch d
   join public.ai_usage_ledger l on (l.operation_id,l.subject_key,l.send_started_at)=(d.operation_id,d.actor,d.vendor_mark)
   join smartcampus_personal.mark_binding b on (b.operation_id,b.actor,b.vendor_mark)=(d.operation_id,d.actor,d.vendor_mark)
   where d.operation_id=g.operation_id and d.actor=g.actor and d.manifest_sha256=g.manifest_sha256
       and d.workspace_consent_epoch=e and d.accepted_notice_sha256=g.notice_sha256 and b.origin='ordinary'
       and ((p_stage='wire' and l.state='sending' and d.launch_not_after>clock_timestamp())
          or (p_stage='readback' and l.state='settled' and l.charged_tokens>0 and l.outcome_code='groq')));
end
$$;

-- Privately clone *only* the already reviewed native vendor accounting
-- routine. Old base consent gating is replaced by current active workspace
-- in this non-granted clone; the public wrapper below further requires the
-- exact owned one-shot receipt. No production recipient schema is installed.
do $account$
declare body text; old_guard text:='    and public.current_user_has_active_consent() and ';
begin
 body:=pg_get_functiondef('smartcampus_private.settle_ai(uuid,integer,text,boolean)'::regprocedure);
 if position('FUNCTION smartcampus_private.settle_ai(' in body)=0
    or cardinality(string_to_array(body,old_guard))<>2
    or position('SECURITY DEFINER' in body)=0
    or position('p_uncertain' in body)=0
    or position('auth.uid()' in body)=0
 then raise exception 'groq_preview_vendor_settlement_contract_drift'; end if;
 body:=replace(body,'FUNCTION smartcampus_private.settle_ai(','FUNCTION smartcampus_private.groq_preview_vendor_settle_exact(');
 execute replace(body,old_guard,'    and smartcampus_private.workspace_access_status()=''active'' and ');
end
$account$;
revoke execute on function smartcampus_private.groq_preview_vendor_settle_exact(uuid,integer,text,boolean)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.groq_preview_settle(
 p_manifest text,p_deployment text,p_host text,p_tokens integer,p_outcome text
)
returns text language plpgsql volatile security definer set search_path='' as $$
declare g smartcampus_private.groq_preview_one_shot%rowtype; v_state text; state2 text;
begin
 -- Check the exact old owned receipt but not current notice/source/arm expiry:
 -- paid debit survives revocation. Lost/unknown remains gross/uncertain.
 -- Keep the same short profile -> provider lock order as the mark path.
 if not smartcampus_private.groq_preview_operator(auth.uid()) then return 'operation_conflict'; end if;
 perform public.acquire_quota_lock('ai:admission:global');
 g:=smartcampus_private.groq_preview_find(p_manifest,p_deployment,p_host,false);
 if g.manifest_sha256 is null or (p_tokens is not null and p_tokens not between 1 and 1500)
   or p_outcome is null or p_outcome not in ('groq','provider_rate_limit','provider_protocol_rejected',
     'provider_dispatch_expired','provider_error','provider_privacy_revoked','provider_qa_not_grounded')
   or not exists(select from smartcampus_private.groq_preview_dispatch d
       join public.ai_usage_ledger l on (l.operation_id,l.subject_key,l.send_started_at)=(d.operation_id,d.actor,d.vendor_mark)
       join smartcampus_personal.mark_binding b on (b.operation_id,b.actor,b.vendor_mark)=(d.operation_id,d.actor,d.vendor_mark)
       where d.operation_id=g.operation_id and d.actor=g.actor and d.manifest_sha256=g.manifest_sha256
          and b.origin='ordinary' and l.state in ('sending','settled','uncertain'))
 then return 'operation_conflict'; end if;
 select v.state into v_state from smartcampus_private.groq_preview_vendor_settle_exact(
   g.operation_id,coalesce(p_tokens,0),p_outcome,p_tokens is null) v;
 if v_state is null or v_state not in ('settled','uncertain') then
   raise exception using errcode='42501',message='groq_preview_vendor_settlement_required'; end if;
 state2:=smartcampus_private.ordinary_settle_with_personal(g.operation_id,
    case when v_state='uncertain' then 'uncertain' else 'terminal' end);
 if state2 is null or state2 not in ('settled','already_settled') then
   raise exception using errcode='42501',message='groq_preview_personal_settlement_required'; end if;
 return v_state;
end
$$;

create function smartcampus_private.groq_preview_revoke(p_manifest text,p_deployment text,p_host text)
returns text language plpgsql volatile security definer set search_path='' as $$
declare g smartcampus_private.groq_preview_one_shot%rowtype;
begin
 g:=smartcampus_private.groq_preview_find(p_manifest,p_deployment,p_host,true);
 if g.manifest_sha256 is null then return 'unavailable'; end if;
 update smartcampus_private.groq_preview_one_shot set paused=true where singleton;
 return 'paused';
end
$$;

revoke all on function smartcampus_private.groq_preview_keep_once(),
 smartcampus_private.groq_preview_require_one_shot(),smartcampus_private.groq_preview_operator(uuid),
 smartcampus_private.groq_preview_find(text,text,text,boolean),
 smartcampus_private.groq_preview_current(smartcampus_private.groq_preview_one_shot),
 smartcampus_private.groq_preview_status(text,text,text),smartcampus_private.groq_preview_mark(text,text,text,text),
 smartcampus_private.groq_preview_live(text,text,text,text),smartcampus_private.groq_preview_settle(text,text,text,integer,text),
 smartcampus_private.groq_preview_revoke(text,text,text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function
 smartcampus_private.groq_preview_status(text,text,text),smartcampus_private.groq_preview_mark(text,text,text,text),
 smartcampus_private.groq_preview_live(text,text,text,text),smartcampus_private.groq_preview_settle(text,text,text,integer,text),
 smartcampus_private.groq_preview_revoke(text,text,text)
 to smartcampus_workspace_api;
commit;
