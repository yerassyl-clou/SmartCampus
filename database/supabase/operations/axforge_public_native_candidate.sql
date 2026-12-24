-- Exact 4b production public AxForge candidate, owner-reviewed operation.
-- Empty and default-off. Does not change any existing provider SQL or rollout.
-- This operation permits only the explicitly selected public Ax-only route.
-- It never claims automatic fallback, and never changes either incumbent lane.
-- It funds the dedicated recipient only; publication is a separate operation.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';

do $guard$
begin
 if current_setting('smartcampus.axforge_public_install_ref',true)
       is distinct from 'xfixvobhhzdvxajjwjlj'
   or to_regclass('smartcampus_private.production_admission') is null
   or to_regclass('smartcampus_private.preview_route_receipts') is not null
   or to_regprocedure('smartcampus_personal.mark(uuid,text,uuid,integer,uuid,text,text,boolean)') is null
   or not exists(select from smartcampus_private.production_admission
      where singleton and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
 then raise exception using errcode='42501',message='axforge_public_exact_production_required'; end if;
end
$guard$;

create domain smartcampus_private.axp_digest as text
 check(value collate "C" ~ '^[a-f0-9]{64}$' and value<>repeat('0',64));

-- One nonrenewing key/account ceiling, never keyed by consent, actor, key
-- rotation, deployment, policy period or document. Nothing seeded by DDL.
create table smartcampus_private.axp_account (
 singleton boolean primary key check(singleton),
 account_tag smartcampus_private.axp_digest not null,
 key_sha smartcampus_private.axp_digest not null,
 cutoff timestamptz not null check(isfinite(cutoff)),
 outside_used int not null check(outside_used between 0 and 2699999),
 outside_holds int not null check(outside_holds between 0 and 2699999),
 paused boolean not null default true,
 check(outside_used+outside_holds<2700000)
);
create table smartcampus_private.axp_edition (
 edition_id uuid not null,
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 thread_id uuid not null,
 document_id uuid not null,
 original_sha smartcampus_private.axp_digest not null,
 extracted_sha smartcampus_private.axp_digest not null,
 source_fingerprint smartcampus_private.axp_digest not null,
 rights_evidence_sha smartcampus_private.axp_digest not null,
 authority_sha smartcampus_private.axp_digest not null,
 edition_sha smartcampus_private.axp_digest not null,
 authority_manifest text not null check(octet_length(authority_manifest) between 350 and 1800
   and authority_manifest collate "C" ~ '^[ -~]+$'
   and authority_sha=encode(sha256(convert_to(authority_manifest,'UTF8')),'hex')),
 canonical_sections text not null check(octet_length(canonical_sections) between 64 and 24000
   and canonical_sections collate "C" ~ '^[ -~]+$'
   and edition_sha=encode(sha256(convert_to(canonical_sections,'UTF8')),'hex')),
 valid_until timestamptz not null check(isfinite(valid_until)),
 primary key(actor,thread_id),
 foreign key(actor,thread_id) references public.threads(owner_key,id) on delete cascade,
 foreign key(actor,document_id) references public.documents(owner_key,id) on delete cascade,
 check(jsonb_typeof(canonical_sections::jsonb)='object'
    and canonical_sections::jsonb ?& array['objective','assessment','submission','deliverable']
    and canonical_sections::jsonb-array['objective','assessment','submission','deliverable']='{}'::jsonb),
 check(authority_manifest::jsonb=jsonb_build_object(
    'schema','axforge-public-edition-authority-v1','edition_id',edition_id::text,
    'original_sha256',original_sha::text,'extracted_sha256',extracted_sha::text,
    'source_fingerprint',source_fingerprint::text,'curated_sha256',edition_sha::text,
    'rights_evidence_sha256',rights_evidence_sha::text,'public_and_nonpersonal',true,'public_processing_right',true))
);

-- Append-only signed Ax public issue/revoke heads, NOT the shared release or
-- protected Preview issuers. App verifies independent purpose keys/OIDC.
create table smartcampus_private.axp_authorization (
 dpl text not null check(dpl ~ '^dpl_[A-Za-z0-9]{8,64}$'),
 purpose text not null check(purpose in ('issue','revoke')),
 sequence bigint not null check(sequence>0),
 disabled boolean not null default true,
 capsule text,
 manifest text,
 primary key(dpl,purpose,sequence),
 check((disabled and capsule is null and manifest is null)
    or (not disabled and capsule is not null and length(capsule) between 24 and 32768
         and capsule collate "C" ~ '^[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+$'
         and ((purpose='issue' and manifest is not null and length(manifest) between 300 and 4200
                 and manifest collate "C" ~ '^[ -~]+$') or (purpose='revoke' and manifest is null))))
);
create table smartcampus_private.axp_heads (
 dpl text not null,purpose text not null,sequence bigint not null,
 primary key(dpl,purpose),
 foreign key(dpl,purpose,sequence) references smartcampus_private.axp_authorization(dpl,purpose,sequence)
   deferrable initially deferred
);
create function smartcampus_private.axp_head_advance() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 insert into smartcampus_private.axp_heads values(new.dpl,new.purpose,new.sequence)
 on conflict(dpl,purpose) do update set sequence=excluded.sequence
 where axp_heads.sequence<excluded.sequence;
 if not found then raise exception using errcode='42501',message='axforge_public_old_authority'; end if;
 return new;
end
$$;
create trigger axp_advance before insert on smartcampus_private.axp_authorization
 for each row execute function smartcampus_private.axp_head_advance();
create trigger axp_approval_immutable before update or delete or truncate on smartcampus_private.axp_authorization
 for each statement execute function smartcampus_private.keep_assistant_release_approval_history();
create trigger axp_heads_immutable before delete or truncate on smartcampus_private.axp_heads
 for each statement execute function smartcampus_private.keep_assistant_release_approval_history();
create trigger axp_account_immutable before delete or truncate on smartcampus_private.axp_account
 for each statement execute function smartcampus_private.keep_assistant_release_approval_history();
create function smartcampus_private.axp_account_shape() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 if (to_jsonb(new)-array['paused','outside_used','outside_holds'])<>
    (to_jsonb(old)-array['paused','outside_used','outside_holds'])
    or new.outside_used<old.outside_used or new.outside_holds<old.outside_holds
 then raise exception using errcode='42501',message='axforge_public_lifetime_account_immutable'; end if;
 return new;
end
$$;
create trigger axp_account_shape_guard before update on smartcampus_private.axp_account
 for each row execute function smartcampus_private.axp_account_shape();

create sequence smartcampus_private.axp_notice_epoch as bigint;
create table smartcampus_private.axp_consent (
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 thread_id uuid not null,
 edition_id uuid not null,
 authority_sha smartcampus_private.axp_digest not null,
 notice_sha smartcampus_private.axp_digest not null,
 base_epoch timestamptz not null,
 epoch bigint not null check(epoch>0),
 revoked boolean not null default false,
 primary key(actor,thread_id),
 foreign key(actor,thread_id) references public.threads(owner_key,id) on delete cascade
);
create table smartcampus_private.axp_consent_event (
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 nonce uuid not null,
 thread_id uuid not null,
 accepted boolean not null,
 epoch bigint not null,
 primary key(actor,nonce)
);
create table smartcampus_private.axp_turn (
 operation_id uuid primary key references smartcampus_private.assistant_operations(id) on delete cascade,
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 thread_id uuid not null,
 document_id uuid not null,
 edition_id uuid not null,
 source_fingerprint smartcampus_private.axp_digest not null,
 edition_authority_sha smartcampus_private.axp_digest not null,
 notice_epoch bigint not null check(notice_epoch>0),
 approval_sha smartcampus_private.axp_digest not null,
 intent text not null check(intent in ('summary','objective','assessment','submission','deliverable')),
 language text not null check(language in ('en','ru','kk'))
);
-- Vendor accounting intentionally has NO cascade to persons/turns/docs. The
-- receipt is content-free and never refunds the gross 2.7M lifetime reserve.
create table smartcampus_private.axp_charge (
 operation_id uuid primary key,
 receipt uuid not null unique,
 account_tag smartcampus_private.axp_digest not null,
 approval_sha smartcampus_private.axp_digest not null,
 wire_sha smartcampus_private.axp_digest not null,
 input_hold int not null check(input_hold between 1 and 7012),
 output_hold int not null check(output_hold=384),
 marked_at timestamptz not null,
 launch_not_after timestamptz not null check(launch_not_after>marked_at
      and launch_not_after<=marked_at+interval '5 seconds'),
 state text not null check(state in ('marked','uncertain','accounted')),
 outcome text check(outcome in ('grounded','partial','invalid','discarded','uncertain')),
 actual_input int,actual_output int,latency int check(latency between 0 and 600000),
 check((state='marked' and actual_input is null and actual_output is null and outcome is null)
    or (state='uncertain' and actual_input is null and actual_output is null and outcome='uncertain')
    or (state='accounted' and actual_input between 1 and input_hold and actual_output between 1 and output_hold
        and outcome in ('grounded','partial','invalid','discarded')))
);
-- Date-only single_use_no_rollover really is one permanent dispatch per
-- stable account. Known settlement, new approvals or a new deployment
-- cannot recreate this slot. R4 was never hosted: do not retrofit on data.
create unique index axp_charge_account on smartcampus_private.axp_charge(account_tag);
create trigger axp_charge_preserve before delete or truncate on smartcampus_private.axp_charge
 for each statement execute function smartcampus_private.keep_assistant_release_approval_history();
create function smartcampus_private.axp_charge_monotone() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 if old.state<>'marked' or new.state not in ('accounted','uncertain')
    or (to_jsonb(new)-array['state','outcome','actual_input','actual_output','latency'])<>
       (to_jsonb(old)-array['state','outcome','actual_input','actual_output','latency'])
 then raise exception using errcode='42501',message='axforge_public_charge_immutable'; end if;
 return new;
end
$$;
create trigger axp_charge_update before update on smartcampus_private.axp_charge
 for each row execute function smartcampus_private.axp_charge_monotone();

do $acl$
declare t text;
begin
 foreach t in array array['axp_account','axp_edition','axp_authorization','axp_heads','axp_consent',
                         'axp_consent_event','axp_turn','axp_charge'] loop
  execute format('alter table smartcampus_private.%I enable row level security',t);
  execute format('revoke all on smartcampus_private.%I from public,anon,authenticated,service_role,smartcampus_workspace_api',t);
 end loop;
end
$acl$;
revoke all on sequence smartcampus_private.axp_notice_epoch from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.axp_actor(p_need_base_consent boolean)
returns uuid language sql volatile security invoker set search_path='' as $$
 select a.owner_key from public.auth_profiles a
 join smartcampus_private.production_admission f
   on f.singleton and f.issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1'
 where a.owner_key=auth.uid() and a.account_status='active' and a.account_class='registered'
  and current_setting('role',true)='smartcampus_workspace_api'
  and current_setting('transaction_isolation',true)='read committed'
  and current_setting('request.jwt.claim.sub',true)=a.owner_key::text
  and auth.jwt()->>'iss'=f.issuer and auth.jwt()->>'sub'=a.owner_key::text
  and smartcampus_private.workspace_access_status()='active'
  and (not p_need_base_consent or public.current_user_has_active_consent())
 for share of a,f
$$;

create function smartcampus_private.axp_owned_edition(p_actor uuid,p_thread uuid)
returns smartcampus_private.axp_edition language plpgsql volatile security invoker set search_path='' as $$
declare e smartcampus_private.axp_edition%rowtype;
begin
 select q.* into e from smartcampus_private.axp_edition q
 join public.threads t on (t.id,t.owner_key)=(q.thread_id,q.actor)
 join public.courses c on (c.id,c.owner_key)=(t.course_id,t.owner_key)
 join public.documents d on (d.id,d.owner_key,d.course_id)=(q.document_id,q.actor,c.id)
 join smartcampus_private.document_text_manifests m on (m.owner_key,m.document_id)=(q.actor,q.document_id)
 where q.actor=p_actor and q.thread_id=p_thread and q.valid_until>clock_timestamp()
    and t.deleted_at is null and c.deleted_at is null and d.deleted_at is null
    and d.is_syllabus and d.source_format='pdf' and d.ingestion_status='ready'
    and d.source_sha256=q.original_sha and m.text_sha256=q.extracted_sha
    and m.source_proof->>'source_sha256'=q.original_sha
    and m.source_proof @> '{"version":1,"format":"pdf"}'::jsonb
    and jsonb_typeof(m.source_proof->'pages')='array'
    and (case when jsonb_typeof(m.source_proof->'pages')='array'
          then jsonb_array_length(m.source_proof->'pages')=d.page_count else false end)
    and not jsonb_path_exists(m.source_proof,'$.pages[*] ? (@ != "native_text")')
 for share of q,t,c,d,m;
 return e;
end
$$;

create function smartcampus_private.axp_guard(p_guard jsonb,p_edition smartcampus_private.axp_edition)
returns jsonb language plpgsql volatile security invoker set search_path='' as $$
declare
 f smartcampus_personal.activation%rowtype;
 a smartcampus_private.axp_account%rowtype;
 g smartcampus_private.axp_authorization%rowtype;
 d jsonb; i bigint; r bigint; bi bigint; br bigint; t timestamptz;
 keys constant text[]:=array['dpl','sha','ref','base_issue','base_revoke','base_expires','ax_issue','ax_revoke','ax_expires','approval_sha','notice_sha'];
begin
 if p_edition.edition_id is null or jsonb_typeof(p_guard) is distinct from 'object'
    or not (p_guard ?& keys) or (p_guard-keys)<>'{}'::jsonb
    or p_guard->>'ref' is distinct from 'xfixvobhhzdvxajjwjlj'
    or p_guard->>'notice_sha' is distinct from '1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94'
    or exists(select from unnest(array['base_issue','base_revoke','base_expires','ax_issue','ax_revoke','ax_expires']) k
          where jsonb_typeof(p_guard->k) is distinct from 'number'
            or p_guard->>k !~ '^[1-9][0-9]{0,17}$')
 then return null; end if;
 bi:=(p_guard->>'base_issue')::bigint; br:=(p_guard->>'base_revoke')::bigint;
 select * into f from smartcampus_personal.activation where singleton for share;
 if f.phase is distinct from 'active'
   or (f.deployment,f.source_sha,f.db_ref,f.issue_seq,f.revoke_seq) is distinct from
      (p_guard->>'dpl',p_guard->>'sha',p_guard->>'ref',bi,br)
   or (p_guard->>'base_expires')::bigint not between 1 and 4102444800
   or (p_guard->>'ax_expires')::bigint not between 1 and 4102444800
   or not smartcampus_personal.lane_open('axforge')
   or smartcampus_private.assistant_lock_release_approvals(f.deployment,bi,br) is not true
 then return null; end if;
 select sequence into i from smartcampus_private.axp_heads where dpl=f.deployment and purpose='issue' for share;
 select sequence into r from smartcampus_private.axp_heads where dpl=f.deployment and purpose='revoke' for share;
 if (i,r) is distinct from ((p_guard->>'ax_issue')::bigint,(p_guard->>'ax_revoke')::bigint)
    or not exists(select from smartcampus_private.axp_authorization q
        where (q.dpl,q.purpose,q.sequence)=(f.deployment,'revoke',r) and not q.disabled)
 then return null; end if;
 select * into g from smartcampus_private.axp_authorization
   where (dpl,purpose,sequence)=(f.deployment,'issue',i) and not disabled;
 if not found or encode(sha256(convert_to(g.manifest,'UTF8')),'hex') is distinct from p_guard->>'approval_sha'
 then return null; end if;
 d:=g.manifest::jsonb;
 select * into a from smartcampus_private.axp_account where singleton for share;
 t:=clock_timestamp();
 if not found or a.paused
    or not d @> '{"schema":"signed-public-edition-v1","delivery_mode":"explicit_public_direct_v1","model":"qwen3.8-27b-nvfp4","wire_model":"qwen3.8-27b","operator":"AxForge","region":"eu-se-1+eu-es-1","terms_profile":"axforge-terms-2026-12-21-privacy-2026-12-22-dpa-regions-2026-12-18","recipient":"axforge.qwen38.public-course.v1","notice":"axforge-public-eea-pair-overnight-ram-v2","funding_mode":"single_use_no_rollover","no_rollover":true,"long_budget":false,"grant_tokens":3000000,"safe_cap":2700000,"public_and_nonpersonal":true,"public_processing_right":true,"controller_reviewed":true,"overnight_account_ram_accepted":true,"no_training_or_disk":true,"no_paid_or_bonus_balance":true,"no_auto_topup_or_paid_plan":true,"exclusive_or_fenced_account":true,"canonical_model_region_confirmed":true,"same_account_catalog_and_billing":true,"exclusive_current_writer":true,"no_outstanding_unknown_meter":true}'::jsonb
    or (d->>'account_tag',d->>'key_sha256',d->>'edition',d->>'edition_sha',d->>'edition_authority_sha',d->>'notice_sha')
     is distinct from (a.account_tag::text,a.key_sha::text,p_edition.edition_id::text,p_edition.edition_sha::text,
                       p_edition.authority_sha::text,p_guard->>'notice_sha')
    -- Signed reviewer proof must bind the exact same account/key and billed
    -- and wire model to the current permitted region pair and terms.
    or exists(select from unnest(array['region_evidence_sha','region_binding_sha','vendor_terms_snapshot_sha']) k
       where jsonb_typeof(d->k) is distinct from 'string' or d->>k !~ '^[a-f0-9]{64}$'
          or d->>k=repeat('0',64))
    or d->>'region_binding_sha' is distinct from encode(sha256(convert_to(concat_ws('|',
       'axforge-public-region-pair-v2',d->>'account_tag',d->>'key_sha256',d->>'model',d->>'wire_model',
       d->>'region',d->>'terms_profile',d->>'region_evidence_sha',d->>'vendor_terms_snapshot_sha',
       d->>'region_reviewed_at',d->>'terms_reviewed_at'),'UTF8')),'hex')
    or exists(select from unnest(array['max_input','reviewed_at','expires_at','outside_used_upper','outside_holds_upper','nonrenewing_cutoff',
                                  'region_reviewed_at','terms_reviewed_at']) k
       where jsonb_typeof(d->k) is distinct from 'number' or d->>k !~ '^[0-9]{1,10}$')
    or (d->>'outside_used_upper')::bigint<a.outside_used or (d->>'outside_holds_upper')::bigint<a.outside_holds
    or (d->>'outside_used_upper')::bigint+(d->>'outside_holds_upper')::bigint>=2700000
    or (d->>'max_input')::bigint not between 1 and 80000
    or (d->'period_start',d->'period_end') is distinct from ('null'::jsonb,'null'::jsonb)
    or d->>'cycle_reset_date_only' is null or d->>'cycle_reset_date_only' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
    or to_timestamp((d->>'nonrenewing_cutoff')::bigint) is distinct from a.cutoff
    or a.cutoff>(((d->>'cycle_reset_date_only')::date-1)::timestamp at time zone 'UTC')
    or to_timestamp((d->>'reviewed_at')::bigint)>t
    or (d->>'region_reviewed_at')::bigint not between 1 and (d->>'reviewed_at')::bigint
    or (d->>'terms_reviewed_at')::bigint not between 1 and (d->>'reviewed_at')::bigint
    or (d->>'expires_at')::bigint>least((d->>'region_reviewed_at')::bigint,(d->>'terms_reviewed_at')::bigint)+900
    or (d->>'expires_at')::bigint>(d->>'reviewed_at')::bigint+900
    or to_timestamp((d->>'expires_at')::bigint)>least(
         to_timestamp((p_guard->>'base_expires')::bigint),to_timestamp((p_guard->>'ax_expires')::bigint))
    or least(f.valid_until,p_edition.valid_until,a.cutoff,to_timestamp((d->>'expires_at')::bigint))<=t
    or to_timestamp((d->>'expires_at')::bigint)>=a.cutoff
 then return null; end if;
 return d||jsonb_build_object('hard_until',least(f.valid_until,p_edition.valid_until,a.cutoff,
                                                to_timestamp((d->>'expires_at')::bigint)));
exception when invalid_text_representation or numeric_value_out_of_range or datetime_field_overflow then return null;
end
$$;

-- Owner-side availability predicate, intentionally separate from signed
-- scope/history and recipient withdrawal. No persisted usage is ever reset.
create function smartcampus_private.axp_account_unused(p_tag text)
returns boolean language sql volatile security invoker set search_path='' as $$
 select exists(select from smartcampus_private.axp_account a
      where a.singleton and a.account_tag=p_tag and not a.paused and a.cutoff>clock_timestamp() for share)
   and not exists(select from smartcampus_private.axp_charge q where q.account_tag=p_tag)
   and not exists(select from smartcampus_private.axp_turn t join smartcampus_private.assistant_operations o
        on (o.id,o.owner_key)=(t.operation_id,t.actor) where o.state='uncertain')
$$;

create function smartcampus_private.axforge_public_admission_available(p_thread uuid,p_guard jsonb)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); e smartcampus_private.axp_edition%rowtype; f jsonb;
begin
 if who is null then return false; end if;
 e:=smartcampus_private.axp_owned_edition(who,p_thread);
 f:=smartcampus_private.axp_guard(p_guard,e);
 return f is not null and smartcampus_private.axp_account_unused(f->>'account_tag');
end
$$;

create function smartcampus_private.read_axforge_public_scope(p_thread uuid,p_dpl text,p_sha text,p_ref text)
returns table(document_id uuid,source_fingerprint text,edition_id uuid,canonical_sections text,
 manifest text,issue_capsule text,revoke_capsule text,ax_issue bigint,ax_revoke bigint,consent_epoch bigint,withdrawable boolean,
 consent_notice_sha text)
language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(false); e smartcampus_private.axp_edition%rowtype;
 c smartcampus_private.axp_consent%rowtype; i smartcampus_private.axp_authorization%rowtype;
 r smartcampus_private.axp_authorization%rowtype;
begin
 if who is null or p_thread is null or p_ref is distinct from 'xfixvobhhzdvxajjwjlj'
  or p_sha is null or p_sha !~ '^[a-f0-9]{40}$' or p_dpl is null or p_dpl !~ '^dpl_[A-Za-z0-9]{8,64}$'
 then return; end if;
 select n.* into c from smartcampus_private.axp_consent n where n.actor=who and n.thread_id=p_thread for share;
 if smartcampus_private.axp_actor(true) is not null then e:=smartcampus_private.axp_owned_edition(who,p_thread); end if;
 if e.edition_id is not null then
   select q.* into i from smartcampus_private.axp_heads h
    join smartcampus_private.axp_authorization q using(dpl,purpose,sequence)
    where (h.dpl,h.purpose)=(p_dpl,'issue') and not q.disabled for share of h;
   select q.* into r from smartcampus_private.axp_heads h
    join smartcampus_private.axp_authorization q using(dpl,purpose,sequence)
    where (h.dpl,h.purpose)=(p_dpl,'revoke') and not q.disabled for share of h;
 end if;
 if e.edition_id is null and (c.epoch is null or c.revoked) then return; end if;
 if i.capsule is null or r.capsule is null
    or not smartcampus_personal.lane_open('axforge')
    or not exists(select from smartcampus_private.axp_account a where a.singleton and not a.paused
                       and a.cutoff>clock_timestamp() for share)
    or not exists(select from smartcampus_personal.activation a where a.singleton and a.phase='active'
       and (a.deployment,a.source_sha,a.db_ref)=(p_dpl,p_sha,p_ref) and a.valid_until>clock_timestamp() for share)
 then
   if c.epoch is not null and not c.revoked then
     return query select null::uuid,null::text,null::uuid,null::text,null::text,null::text,null::text,
                         null::bigint,null::bigint,null::bigint,true,c.notice_sha::text;
   end if;
   return;
 end if;
 return query select e.document_id,e.source_fingerprint::text,e.edition_id,e.canonical_sections,
  i.manifest,i.capsule,r.capsule,i.sequence,r.sequence,
  case when c.revoked is false and c.edition_id=e.edition_id and c.authority_sha=e.authority_sha
            and c.notice_sha='1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94'
            and c.base_epoch=(select p.consent_accepted_at from public.auth_profiles p where p.owner_key=who)
       then c.epoch end,coalesce(not c.revoked,false),c.notice_sha::text;
end
$$;

create function smartcampus_private.write_axforge_public_consent(
 p_thread uuid,p_key uuid,p_accepted boolean,p_guard jsonb)
returns text language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(false); e smartcampus_private.axp_edition%rowtype;
 c smartcampus_private.axp_consent%rowtype; ev smartcampus_private.axp_consent_event%rowtype; epoch_value bigint;
 base_epoch_value timestamptz;
 base_seq bigint;
 notice constant text:='1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94';
begin
 if who is null or p_thread is null or p_key is null or p_key='00000000-0000-0000-0000-000000000000' or p_accepted is null
 then return 'route_unverified'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select * into c from smartcampus_private.axp_consent x where (x.actor,x.thread_id)=(who,p_thread) for update;
 select * into ev from smartcampus_private.axp_consent_event x where (x.actor,x.nonce)=(who,p_key) for share;
 if found then
   if (ev.thread_id,ev.accepted) is distinct from (p_thread,p_accepted) then return 'operation_conflict'; end if;
   if p_accepted then
     -- Replay of a once-accepted key can never recreate the current consent,
     -- and cannot report acceptance past any approval/authority withdrawal.
     e:=smartcampus_private.axp_owned_edition(who,p_thread);
     if smartcampus_private.axp_actor(true) is not null and c.epoch=ev.epoch and not c.revoked
       and (c.edition_id,c.authority_sha)=(e.edition_id,e.authority_sha) and c.notice_sha=notice
       and c.base_epoch=(select p.consent_accepted_at from public.auth_profiles p where p.owner_key=who)
       and smartcampus_private.axp_guard(p_guard,e) is not null
     then return 'accepted'; end if;
     return 'operation_conflict';
   end if;
   return case when c.epoch=ev.epoch and c.revoked then 'revoked' else 'operation_conflict' end;
 end if;
 if p_accepted then
   if smartcampus_private.axp_actor(true) is null then return 'route_unverified'; end if;
   e:=smartcampus_private.axp_owned_edition(who,p_thread);
   if not smartcampus_private.axforge_public_admission_available(p_thread,p_guard)
   then return 'route_unverified'; end if;
   select p.consent_accepted_at into strict base_epoch_value from public.auth_profiles p where p.owner_key=who for share;
   epoch_value:=nextval('smartcampus_private.axp_notice_epoch');
   insert into smartcampus_private.axp_consent
   values(who,p_thread,e.edition_id,e.authority_sha,notice,base_epoch_value,epoch_value,false)
   on conflict(actor,thread_id) do update set edition_id=excluded.edition_id,authority_sha=excluded.authority_sha,
      notice_sha=excluded.notice_sha,base_epoch=excluded.base_epoch,epoch=excluded.epoch,revoked=false;
 else
   -- Independent withdrawal survives issue/account/consent/funding shutdown.
   if c.epoch is null or jsonb_typeof(p_guard) is distinct from 'object'
     or not (p_guard ?& array['dpl','sha','ref','base_revoke'])
     or (p_guard-array['dpl','sha','ref','base_revoke'])<>'{}'::jsonb
     or p_guard->>'ref' is distinct from 'xfixvobhhzdvxajjwjlj'
     or p_guard->>'sha' !~ '^[a-f0-9]{40}$'
     or p_guard->>'base_revoke' !~ '^[1-9][0-9]{0,17}$'
   then return 'route_unverified'; end if;
   select latest_sequence into base_seq from smartcampus_private.assistant_release_approval_watermarks
    where deployment_id=p_guard->>'dpl' and purpose='revoke' for share;
   if base_seq is null or base_seq is distinct from (p_guard->>'base_revoke')::bigint
      or not exists(select from smartcampus_private.assistant_release_approvals q
         where (q.deployment_id,q.purpose,q.sequence)=(p_guard->>'dpl','revoke',base_seq) and not q.disabled
         and q.capsule is not null)
   then return 'route_unverified'; end if;
   epoch_value:=c.epoch;
   update smartcampus_private.axp_consent x set revoked=true where (x.actor,x.thread_id)=(who,p_thread);
 end if;
 insert into smartcampus_private.axp_consent_event values(who,p_key,p_thread,p_accepted,epoch_value);
 return case when p_accepted then 'accepted' else 'revoked' end;
end
$$;

create function smartcampus_private.axp_effective_consent(p_e smartcampus_private.axp_edition)
returns bigint language sql volatile security invoker set search_path='' as $$
 select q.epoch from smartcampus_private.axp_consent q join public.auth_profiles p on p.owner_key=q.actor
 where (q.actor,q.thread_id,q.edition_id,q.authority_sha)=(p_e.actor,p_e.thread_id,p_e.edition_id,p_e.authority_sha)
   and q.notice_sha='1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94'
   and q.base_epoch=p.consent_accepted_at and not q.revoked
 for share of q,p
$$;

create function smartcampus_private.claim_axforge_public_operation(
 p_thread uuid,p_key uuid,p_intent text,p_language text,p_guard jsonb)
returns table(result text,operation_id uuid,document_id uuid,source_fingerprint text,edition_id uuid,
 canonical_sections text,consent_epoch bigint)
language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); e smartcampus_private.axp_edition%rowtype;
 x smartcampus_private.axp_turn%rowtype; o smartcampus_private.assistant_operations%rowtype;
 fp text; id_value uuid; epoch_value bigint; route text; approval text;
begin
 if who is null or p_thread is null or p_key is null or p_key='00000000-0000-0000-0000-000000000000'
   or p_intent is null or p_intent not in ('summary','objective','assessment','submission','deliverable')
   or p_language is null or p_language not in ('en','ru','kk')
 then return query select 'route_unverified',null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
 perform pg_advisory_xact_lock(11706031,1);
 e:=smartcampus_private.axp_owned_edition(who,p_thread);
 epoch_value:=smartcampus_private.axp_effective_consent(e);
 if epoch_value is null or smartcampus_private.axp_guard(p_guard,e) is null
 then return query select 'route_unverified',null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
 approval:=p_guard->>'approval_sha';
 fp:=encode(sha256(convert_to(jsonb_build_array('axforge-public-course-v1',p_thread::text,
            e.source_fingerprint::text,e.edition_id::text,approval,epoch_value,p_intent,p_language)::text,'UTF8')),'hex');
 select t.* into o from smartcampus_private.assistant_operations t
  where (t.owner_key,t.operation_key)=(who,p_key) for update;
 if found then
   select q.* into x from smartcampus_private.axp_turn q where q.operation_id=o.id for share;
   if x.operation_id is null or o.request_fingerprint<>fp
   then return query select 'operation_conflict',null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
   -- Return existing identity for readback only, never a renewed dispatch lease.
   return query select case when o.state='succeeded' then 'saved'
       when o.state='cancelled' and o.error_class='axforge_public_pre_mark_cancelled' then 'cancelled'
       else 'send_pending' end,
      o.id,e.document_id,e.source_fingerprint::text,e.edition_id,e.canonical_sections,epoch_value; return;
 end if;
 if not smartcampus_private.axforge_public_admission_available(p_thread,p_guard)
 then return query select 'capacity_unverified',null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
 route:=smartcampus_private.assistant_claim_slot();
 if route is distinct from 'ok' then
   return query select coalesce(route,'route_unverified'),null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return;
 end if;
 insert into smartcampus_private.workspace_requests(owner_key,operation_id,fingerprint,result)
 values(who,p_key,fp,'{"assistant":true,"pending":true,"public_axforge":true}'::jsonb);
 insert into smartcampus_private.assistant_operations(owner_key,operation_key,thread_id,document_id,
      request_fingerprint,source_fingerprint,notice_version,consent_epoch)
 values(who,p_key,p_thread,e.document_id,fp,e.source_fingerprint,'axforge-public-eea-pair-overnight-ram-v2',
        (select q.consent_accepted_at from public.auth_profiles q where q.owner_key=who)) returning id into id_value;
 insert into smartcampus_private.axp_turn values(id_value,who,p_thread,e.document_id,e.edition_id,e.source_fingerprint,
                 e.authority_sha,epoch_value,approval,p_intent,p_language);
 return query select 'newly_claimed',id_value,e.document_id,e.source_fingerprint::text,e.edition_id,e.canonical_sections,epoch_value;
exception when unique_violation then
 return query select 'operation_conflict',null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint;
end
$$;

-- A generic provider can never attach a native attempt to the dedicated
-- operation. Kept separate from the existing Cloudflare/Groq guard.
create function smartcampus_private.axp_no_mixed_attempt() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if exists(select from smartcampus_private.axp_turn where operation_id=new.operation_id)
 then raise exception using errcode='42501',message='axforge_public_mixed_attempt_forbidden'; end if;
 return null;
end
$$;
create constraint trigger axp_no_mixed_attempt after insert or update of operation_id,dispatch_marked_at
 on smartcampus_private.assistant_attempts deferrable initially deferred for each row
 execute function smartcampus_private.axp_no_mixed_attempt();

create function smartcampus_private.axp_no_prior(p_operation uuid,p_actor uuid)
returns boolean language sql volatile security invoker set search_path='' as $$
 select p_actor is not null
   and exists(select from smartcampus_private.axp_turn d
      join smartcampus_private.assistant_operations o on (o.id,o.owner_key)=(d.operation_id,d.actor)
      join smartcampus_private.workspace_requests r on (r.owner_key,r.operation_id,r.fingerprint)=
        (o.owner_key,o.operation_key,o.request_fingerprint)
      where (d.operation_id,d.actor)=(p_operation,p_actor) and o.state='pending' and o.first_sent_at is null
        and o.message_id is null and o.notice_version='axforge-public-eea-pair-overnight-ram-v2'
        and r.result @> '{"assistant":true,"pending":true,"public_axforge":true}'::jsonb
        and not exists(select from public.ai_usage_ledger l where l.operation_id in (o.id,o.operation_key)))
   and not exists(select from smartcampus_private.assistant_attempts q where q.operation_id=p_operation)
   and not exists(select from smartcampus_personal.operation q where q.operation_id=p_operation)
   and not exists(select from smartcampus_private.axp_charge q where q.operation_id=p_operation)
$$;

create function smartcampus_private.prior_axforge_public_admission(p_operation uuid,p_guard jsonb)
returns text language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); x smartcampus_private.axp_turn%rowtype;
 o smartcampus_private.assistant_operations%rowtype; e smartcampus_private.axp_edition%rowtype;
begin
 if who is null then return 'unavailable'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select q.* into x from smartcampus_private.axp_turn q where (q.operation_id,q.actor)=(p_operation,who) for share;
 select q.* into o from smartcampus_private.assistant_operations q where (q.id,q.owner_key)=(p_operation,who) for share;
 if x.operation_id is null or o.state is distinct from 'pending' or o.lease_until<=clock_timestamp()
    or not smartcampus_private.axp_no_prior(p_operation,who) then return 'unavailable'; end if;
 e:=smartcampus_private.axp_owned_edition(who,x.thread_id);
 if smartcampus_private.axp_guard(p_guard,e) is null
    or (x.edition_id,x.source_fingerprint,x.edition_authority_sha,x.approval_sha,x.notice_epoch) is distinct from
       (e.edition_id,e.source_fingerprint,e.authority_sha,p_guard->>'approval_sha',smartcampus_private.axp_effective_consent(e))
 then return 'unavailable'; end if;
 return 'explicit_public_route_before_any_mark';
end
$$;

create function smartcampus_private.axp_dispatch_bound() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if not smartcampus_personal.lane_open('axforge')
    or not exists(select from smartcampus_private.axp_turn q
      join smartcampus_private.assistant_operations o on (o.id,o.owner_key)=(q.operation_id,q.actor)
      join smartcampus_personal.mark_binding b on
         (b.operation_id,b.actor,b.vendor_mark,b.native_no,b.origin)=(q.operation_id,q.actor,new.marked_at,1,'assistant')
      join smartcampus_personal.attempt z on (z.actor,z.origin,z.operation_id,z.ordinal)=(b.actor,b.origin,b.operation_id,b.ordinal)
      where q.operation_id=new.operation_id and q.approval_sha=new.approval_sha and z.receipt=new.receipt
        and (z.ordinal,z.provider,z.model,z.state)=(1,'axforge','qwen3.8-27b-nvfp4','marked')
        and exists(select from smartcampus_personal.operation p
          where (p.actor,p.origin,p.operation_id)=(q.actor,'assistant',q.operation_id) and not p.fallback_permitted)
        and o.state='sending' and o.first_sent_at=new.marked_at)
 then raise exception using errcode='42501',message='axforge_public_canonical_receipt_required'; end if;
 return null;
end
$$;
create constraint trigger axp_bound_deferred after insert on smartcampus_private.axp_charge
 deferrable initially deferred for each row execute function smartcampus_private.axp_dispatch_bound();

create function smartcampus_private.axp_other_native_writer_quiet()
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare clear boolean;
begin
 if to_regclass('smartcampus_private.axforge_prod_period_charge') is null then return true; end if;
 execute 'select not exists(select from smartcampus_private.axforge_prod_period_charge
           where status in (''held'',''marked'',''uncertain''))' into clear;
 return clear is true;
exception when undefined_column or insufficient_privilege then return false;
end
$$;

create function smartcampus_private.mark_axforge_public(
 p_operation uuid,p_guard jsonb,p_wire_sha text,p_input int,p_output int)
returns table(result text,receipt uuid,launch_not_after timestamptz)
language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); x smartcampus_private.axp_turn%rowtype;
 o smartcampus_private.assistant_operations%rowtype; e smartcampus_private.axp_edition%rowtype;
 f jsonb; a smartcampus_private.axp_account%rowtype; r uuid; m record; t timestamptz; deadline timestamptz;
 used bigint;
begin
 if who is null or p_wire_sha is null or p_wire_sha !~ '^[a-f0-9]{64}$' or p_wire_sha=repeat('0',64)
    or p_output is distinct from 384 or p_input is null or p_input not between 1 and 7012
 then return query select 'route_unverified',null::uuid,null::timestamptz; return; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select q.* into x from smartcampus_private.axp_turn q where (q.operation_id,q.actor)=(p_operation,who) for share;
 if x.operation_id is null then return query select 'route_unverified',null::uuid,null::timestamptz; return; end if;
 select q.* into o from smartcampus_private.assistant_operations q where (q.id,q.owner_key)=(p_operation,who) for update;
 if exists(select from smartcampus_private.axp_charge q where q.operation_id=p_operation)
 then return query select 'already_marked',null::uuid,null::timestamptz; return; end if;
 if o.state is distinct from 'pending' or not smartcampus_private.axp_no_prior(p_operation,who)
 then return query select 'route_unverified',null::uuid,null::timestamptz; return; end if;
 e:=smartcampus_private.axp_owned_edition(who,x.thread_id);
 f:=smartcampus_private.axp_guard(p_guard,e);
 if f is null or (x.document_id,x.edition_id,x.source_fingerprint,x.edition_authority_sha,x.approval_sha,x.notice_epoch)
    is distinct from (e.document_id,e.edition_id,e.source_fingerprint,e.authority_sha,p_guard->>'approval_sha',
                      smartcampus_private.axp_effective_consent(e))
    or p_input>(f->>'max_input')::bigint
 then return query select 'route_unverified',null::uuid,null::timestamptz; return; end if;
 -- One serializing native lock for the single account, including all checks.
 select * into a from smartcampus_private.axp_account where singleton for update;
 if not found or a.paused or a.account_tag<>f->>'account_tag'
 then return query select 'capacity_unverified',null::uuid,null::timestamptz; return; end if;
 select coalesce(sum(q.input_hold+q.output_hold),0) into used
   from smartcampus_private.axp_charge q where q.account_tag=a.account_tag;
 if not smartcampus_private.axp_other_native_writer_quiet()
    or not smartcampus_private.axp_account_unused(a.account_tag)
    or used+greatest(a.outside_used,(f->>'outside_used_upper')::bigint)
           +greatest(a.outside_holds,(f->>'outside_holds_upper')::bigint)+p_input+p_output>2700000
 then return query select 'capacity_unverified',null::uuid,null::timestamptz; return; end if;
 t:=clock_timestamp();
 deadline:=least(o.lease_until,(f->>'hard_until')::timestamptz,a.cutoff,t+interval '5 seconds');
 if deadline<=t then return query select 'route_unverified',null::uuid,null::timestamptz; return; end if;
 begin
   r:=gen_random_uuid();
   select * into m from smartcampus_personal.mark(who,'assistant',p_operation,1,r,'axforge','qwen3.8-27b-nvfp4',false);
   if m.result is distinct from 'newly_marked' then return query select m.result::text,null::uuid,null::timestamptz; return; end if;
   deadline:=least(deadline,m.launch_not_after);
   if deadline<=clock_timestamp() then
     raise exception using errcode='PZ003',message='personal_window_refresh';
   end if;
   insert into smartcampus_private.axp_charge(operation_id,receipt,account_tag,approval_sha,wire_sha,input_hold,
     output_hold,marked_at,launch_not_after,state)
   values(p_operation,r,a.account_tag,x.approval_sha,p_wire_sha,p_input,p_output,t,deadline,'marked');
   insert into smartcampus_personal.mark_binding values('assistant',p_operation,1,t,who,1);
   update smartcampus_private.assistant_operations q set state='sending',first_sent_at=t where q.id=p_operation;
 exception when sqlstate 'PZ003' then
   return query select 'personal_window_refresh',null::uuid,null::timestamptz; return;
 end;
 return query select 'newly_marked',r,deadline;
end
$$;

create function smartcampus_private.axp_current_mark(
 p_operation uuid,p_receipt uuid,p_guard jsonb,p_wire_sha text,p_stage text)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); x smartcampus_private.axp_turn%rowtype;
 o smartcampus_private.assistant_operations%rowtype; e smartcampus_private.axp_edition%rowtype;
 c smartcampus_private.axp_charge%rowtype; f jsonb;
begin
 if who is null or p_stage is null or p_stage not in ('wire','publication') then return false; end if;
 select q.* into x from smartcampus_private.axp_turn q where (q.operation_id,q.actor)=(p_operation,who) for share;
 select q.* into o from smartcampus_private.assistant_operations q where (q.id,q.owner_key)=(p_operation,who) for share;
 if x.operation_id is null or o.state is distinct from 'sending' or o.lease_until<=clock_timestamp()
    then return false; end if;
 e:=smartcampus_private.axp_owned_edition(who,x.thread_id);
 f:=smartcampus_private.axp_guard(p_guard,e);
 if f is null or (x.document_id,x.edition_id,x.source_fingerprint,x.edition_authority_sha,x.approval_sha,x.notice_epoch)
     is distinct from (e.document_id,e.edition_id,e.source_fingerprint,e.authority_sha,p_guard->>'approval_sha',
                       smartcampus_private.axp_effective_consent(e)) then return false; end if;
 select q.* into c from smartcampus_private.axp_charge q
  where (q.operation_id,q.receipt,q.wire_sha,q.approval_sha)=(p_operation,p_receipt,p_wire_sha,x.approval_sha)
    and q.state='marked' and q.account_tag=f->>'account_tag' for share;
 return found and (p_stage<>'wire' or c.launch_not_after>clock_timestamp())
    and (f->>'hard_until')::timestamptz>clock_timestamp()
    and exists(select from smartcampus_personal.mark_binding b join smartcampus_personal.attempt z
         on (z.actor,z.origin,z.operation_id,z.ordinal)=(b.actor,b.origin,b.operation_id,b.ordinal)
        where (b.operation_id,b.actor,b.vendor_mark,b.native_no,b.origin)=(p_operation,who,c.marked_at,1,'assistant')
          and (z.provider,z.model,z.receipt,z.state)=('axforge','qwen3.8-27b-nvfp4',p_receipt,'marked'));
end
$$;

create function smartcampus_private.live_axforge_public(p_operation uuid,p_receipt uuid,p_guard jsonb,p_wire_sha text)
returns boolean language sql volatile security definer set search_path='' as $$
 select smartcampus_private.axp_current_mark(p_operation,p_receipt,p_guard,p_wire_sha,'wire')
$$;

-- Private billing helper. Exact usage may be kept after consent/source/
-- authority revocation. No usage uncertainty or failure can reopen a route.
create function smartcampus_private.axp_finalize(
 p_operation uuid,p_receipt uuid,p_outcome text,p_input int,p_output int,p_latency int,p_published uuid)
returns text language plpgsql volatile security invoker set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(false); q smartcampus_private.axp_charge%rowtype;
 o smartcampus_private.assistant_operations%rowtype; x smartcampus_private.axp_turn%rowtype;
 terminal_state text; result_value text; seen text;
begin
 if who is null or p_latency is null or p_latency not between 0 and 600000
    or p_outcome is null or p_outcome not in ('uncertain','invalid','discarded','grounded','partial')
    or ((p_outcome in ('grounded','partial')) is distinct from (p_published is not null))
 then return 'route_unverified'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select w.* into x from smartcampus_private.axp_turn w where (w.operation_id,w.actor)=(p_operation,who) for share;
 select w.* into o from smartcampus_private.assistant_operations w where (w.id,w.owner_key)=(p_operation,who) for update;
 select w.* into q from smartcampus_private.axp_charge w where (w.operation_id,w.receipt)=(p_operation,p_receipt) for update;
 if x.operation_id is null or o.id is null or q.receipt is null or q.approval_sha<>x.approval_sha
 then return 'route_unverified'; end if;
 if q.state<>'marked' then
   if p_published is not null and o.message_id is distinct from p_published then return 'operation_conflict'; end if;
   return q.outcome;
 end if;
 if not exists(select from smartcampus_personal.mark_binding b join smartcampus_personal.attempt z
   on (z.actor,z.origin,z.operation_id,z.ordinal)=(b.actor,b.origin,b.operation_id,b.ordinal)
   where (b.operation_id,b.actor,b.vendor_mark,b.native_no,b.origin)=(p_operation,who,q.marked_at,1,'assistant')
    and (z.provider,z.model,z.receipt,z.state)=('axforge','qwen3.8-27b-nvfp4',p_receipt,'marked'))
 then return 'route_unverified'; end if;
 if p_outcome='uncertain' or p_input is null or p_output is null
    or p_input not between 1 and q.input_hold or p_output not between 1 and q.output_hold
 then result_value:='uncertain'; terminal_state:='uncertain';
 else result_value:=p_outcome; terminal_state:='accounted'; end if;
 if p_published is not null and result_value='uncertain'
 then raise exception using errcode='42501',message='axforge_public_usage_unverified'; end if;
 update smartcampus_private.axp_charge w set state=terminal_state,outcome=result_value,latency=p_latency,
   actual_input=case when terminal_state='accounted' then p_input end,
   actual_output=case when terminal_state='accounted' then p_output end where w.operation_id=p_operation;
 seen:=smartcampus_personal.settle(who,'assistant',p_operation,1,p_receipt,
          case when terminal_state='uncertain' then 'uncertain' else 'terminal' end);
 if seen is distinct from 'settled' then
   raise exception using errcode='42501',message='axforge_public_canonical_settlement_required'; end if;
 update smartcampus_private.assistant_operations w
 set state=case when terminal_state='uncertain' then 'uncertain'
                when p_published is not null then 'succeeded' else 'failed' end,
     message_id=p_published,error_class=case when p_published is null then 'axforge_public_'||result_value end
 where (w.id,w.owner_key)=(p_operation,who);
 update smartcampus_private.workspace_requests w set result=case when p_published is not null
    then jsonb_build_object('id',p_published::text,'assistant',true,'public_axforge',true,'outcome',result_value,
                            'provider','axforge','model','qwen3.8-27b-nvfp4')
    else jsonb_build_object('assistant',true,'public_axforge',true, 'state',result_value) end
 where (w.owner_key,w.operation_id,w.fingerprint)=(who,o.operation_key,o.request_fingerprint);
 if not found then raise exception using errcode='42501',message='axforge_public_missing_request'; end if;
 return result_value;
end
$$;

create function smartcampus_private.settle_axforge_public(
 p_operation uuid,p_receipt uuid,p_outcome text,p_input int,p_output int,p_latency int)
returns text language plpgsql volatile security definer set search_path='' as $$
begin
 if p_outcome is null or p_outcome not in ('uncertain','invalid','discarded') then return 'route_unverified'; end if;
 return smartcampus_private.axp_finalize(p_operation,p_receipt,p_outcome,p_input,p_output,p_latency,null);
end
$$;

-- Read only advisory owner headroom; SQL grants no new ordinary writer and
-- no paused flag is flipped as part of installation.
create function smartcampus_private.axp_pause() returns void
language sql volatile security invoker set search_path='' as $$
 update smartcampus_private.axp_account set paused=true where singleton
$$;

revoke all on function
 smartcampus_private.axp_head_advance(),smartcampus_private.axp_account_shape(),
 smartcampus_private.axp_charge_monotone(),smartcampus_private.axp_actor(boolean),
 smartcampus_private.axp_owned_edition(uuid,uuid),
 smartcampus_private.axp_guard(jsonb,smartcampus_private.axp_edition),
 smartcampus_private.axp_effective_consent(smartcampus_private.axp_edition),
 smartcampus_private.axp_no_mixed_attempt(),smartcampus_private.axp_no_prior(uuid,uuid),
 smartcampus_private.axp_dispatch_bound(),smartcampus_private.axp_current_mark(uuid,uuid,jsonb,text,text),
 smartcampus_private.axp_finalize(uuid,uuid,text,int,int,int,uuid),smartcampus_private.axp_pause(),
 smartcampus_private.axp_other_native_writer_quiet(),smartcampus_private.axp_account_unused(text)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
revoke all on function
 smartcampus_private.read_axforge_public_scope(uuid,text,text,text),
 smartcampus_private.axforge_public_admission_available(uuid,jsonb),
 smartcampus_private.write_axforge_public_consent(uuid,uuid,boolean,jsonb),
 smartcampus_private.claim_axforge_public_operation(uuid,uuid,text,text,jsonb),
 smartcampus_private.prior_axforge_public_admission(uuid,jsonb),
 smartcampus_private.mark_axforge_public(uuid,jsonb,text,int,int),
 smartcampus_private.live_axforge_public(uuid,uuid,jsonb,text),
 smartcampus_private.settle_axforge_public(uuid,uuid,text,int,int,int)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function
 smartcampus_private.read_axforge_public_scope(uuid,text,text,text),
 smartcampus_private.axforge_public_admission_available(uuid,jsonb),
 smartcampus_private.write_axforge_public_consent(uuid,uuid,boolean,jsonb),
 smartcampus_private.claim_axforge_public_operation(uuid,uuid,text,text,jsonb),
 smartcampus_private.prior_axforge_public_admission(uuid,jsonb),
 smartcampus_private.mark_axforge_public(uuid,jsonb,text,int,int),
 smartcampus_private.live_axforge_public(uuid,uuid,jsonb,text),
 smartcampus_private.settle_axforge_public(uuid,uuid,text,int,int,int)
 to smartcampus_workspace_api;
commit;
