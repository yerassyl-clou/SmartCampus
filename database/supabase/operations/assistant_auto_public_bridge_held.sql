-- Dormant, additive same-Auto-parent AxForge fallback. No provider/secret,
-- quota or consent changes. Install only after existing Gemini/Ax native lanes.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';
do $preimage$
declare v record;
begin
 if current_user<>'postgres' or current_setting('smartcampus.auto_public_bridge_install_ref',true)
      is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or not exists(select from smartcampus_private.production_admission
      where singleton and issuer='https://xfixvobhhzdvxajjwjlj.supabase.co/auth/v1')
    or to_regclass('sc_gemini_main.egress') is null
    or to_regclass('smartcampus_private.axp_standing_registration_v3') is null
    or to_regprocedure('smartcampus_private.claim_axforge_public_operation(uuid,uuid,text,text,jsonb)') is null
    or to_regprocedure('smartcampus_private.axp_no_prior(uuid,uuid)') is null
    or not exists(select from pg_proc p
       where p.oid=to_regprocedure('smartcampus_private.live_axforge_public(uuid,uuid,jsonb,text)')
         and p.proowner='postgres'::regrole and p.proconfig=array['search_path=""']
         and p.prosecdef and p.provolatile='v'
         and encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')='a446080fc1b892216b2a609480a14b5bb3b0cd1a073ab4936bc7a5011e135b75')
    or to_regprocedure('smartcampus_private.complete_axforge_public(uuid,uuid,uuid,jsonb,text,text,integer,integer,integer)') is null
 then raise exception using errcode='42501',message='auto_public_bridge_exact_production_required'; end if;
 perform pg_advisory_xact_lock(11706031,1);
 if exists(select from smartcampus_private.assistant_operations where state in ('pending','sending'))
    or exists(select from smartcampus_private.assistant_attempts where status in ('reserved','sending'))
    or exists(select from sc_gemini_main.egress where phase in ('marked','claimed'))
    or exists(select from smartcampus_private.axp_charge where state='marked')
    or exists(select from public.ai_usage_ledger where state in ('reserved','sending'))
 then raise exception using errcode='42501',message='auto_public_bridge_drain_required'; end if;
 for v in select * from (values
  ('smartcampus_private.claim_axforge_public_operation(uuid,uuid,text,text,jsonb)','02e3ccbb8cd9b813d813f082a10948a745de201913c02c90fdbcaddcd202755f',true,true),
  ('smartcampus_private.axp_no_prior(uuid,uuid)','df5ce32a6f080f3d7006c039c02b0a7e36a1ec66bc9a88090731e42857b1e52d',false,false),
  ('smartcampus_private.live_axforge_public(uuid,uuid,jsonb,text)','a446080fc1b892216b2a609480a14b5bb3b0cd1a073ab4936bc7a5011e135b75',true,true),
  ('smartcampus_private.complete_axforge_public(uuid,uuid,uuid,jsonb,text,text,integer,integer,integer)','e924f43e018b60496e13c5616371d85e4aa453211d476b4591a8879dda2c3045',true,true),
  ('smartcampus_private.axp_never_marked(uuid,uuid,uuid)','ac203573bfa62d532defff0d971f4f6a34647c1f23ce12f5598821e9e9121fa4',false,false),
  ('smartcampus_private.axp_current_mark(uuid,uuid,jsonb,text,text)','598d19ce9af0b67169a50af6576a800d44a390e713d193e34ad5438d9f827245',false,false),
  ('smartcampus_private.prior_axforge_public_admission(uuid,jsonb)','0be1ffe94eba2f2431114a1db21865056f44b3a75ff66642551fce788ed0f00e',true,true),
  ('smartcampus_private.mark_axforge_public(uuid,jsonb,text,integer,integer)','b1867db88c3fb7359ed596f387776a6b50a2be2770f9fb9e5c996e221506c7dc',true,true),
  ('smartcampus_private.axp_owned_edition(uuid,uuid)','bc013ea4311a8f43eee5e9d4c7e21e3f9c8d4e96a4084a89936b32d0478e6568',false,false),
  ('smartcampus_private.axp_guard(jsonb,smartcampus_private.axp_edition)','41096936a898cbef6d8ca88aba96a1b824b2471920f1caf85366849a50f23223',false,false),
  ('smartcampus_private.axp_actor(boolean)','0ef3964ecb7154be19cc6a3865b53985c8979ddf8e805eecd8274ee5b5320b67',false,false),
  ('sc_gemini_main.parent(uuid,uuid,uuid,uuid,text,text)','d7e69de9356d2e9a4290aca17b2a70b5049c74526c5c34cb360a3b0ef9547602',false,false),
  ('smartcampus_private.assistant_reserve_external(uuid,text,text,text,text,integer,integer)','bb623e671292957e44c0c0f8bd928340b32ceb3f5bcdfe730b7246a4efe0fc0a',true,true),
  ('smartcampus_personal.require_release(text,text,text,text,bigint,bigint,bigint)','ecfbb2f4af5c04952a889c768607b9492b7a30c837ae500c7ecbd4656a6cfcde',false,false)
 ) x(signature,body_sha,definer,api) loop
 if not exists(select from pg_proc p where p.oid=to_regprocedure(v.signature)
      and p.proowner='postgres'::regrole and p.proconfig=array['search_path=""'] and p.provolatile='v'
      and p.prosecdef=v.definer and encode(sha256(convert_to(p.prosrc,'UTF8')),'hex')=v.body_sha
      and has_function_privilege('smartcampus_workspace_api',p.oid,'EXECUTE')=v.api
      and not has_function_privilege('anon',p.oid,'EXECUTE')
      and not has_function_privilege('authenticated',p.oid,'EXECUTE')
      and not has_function_privilege('service_role',p.oid,'EXECUTE'))
 then raise exception using errcode='42501',message='auto_public_bridge_native_preimage'; end if;
 end loop;
end $preimage$;

create schema sc_auto_public_bridge;
revoke all on schema sc_auto_public_bridge from public,anon,authenticated,service_role,smartcampus_workspace_api;
-- No raw prompt, output, source text or secrets. Same existing owner's parent
-- controls lifecycle; provider and canonical usage ledgers keep their own
-- immutable retention rules. A digest verifies the exact visible user bubble.
create table sc_auto_public_bridge.turn(
 turn uuid primary key references smartcampus_private.auto_chat_turns(id) on delete cascade,
 actor uuid not null references public.auth_profiles(owner_key) on delete cascade,
 child uuid not null,
 cf_operation uuid,
 ax_operation uuid not null unique,
 ax_key uuid not null,
 question_sha text not null check(question_sha ~ '^[0-9a-f]{64}$'),
 intent text not null check(intent in ('summary','objective','assessment','submission','deliverable')),
 language text not null check(language in ('en','ru','kk')),
 local_closed boolean not null default false,
 local_budget text check(local_budget in ('local_zero','external_metered')),
 check(local_closed=(local_budget is not null)),
 unique(actor,ax_key),
 check(cf_operation is null or cf_operation<>ax_operation),
 check((cf_operation is null)=(child=ax_key))
);
alter table sc_auto_public_bridge.turn enable row level security;
revoke all on sc_auto_public_bridge.turn from public,anon,authenticated,service_role,smartcampus_workspace_api;

-- A CF failure string alone is never proof. Native immutable terminal
-- receipt, exact source/request and every possible charge/mark/hold are checked.
create function sc_auto_public_bridge.retired_cf(
 p_actor uuid,p_child uuid,p_operation uuid,p_thread uuid,p_doc uuid,p_source text,p_request text)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare o smartcampus_private.assistant_operations%rowtype; r jsonb;
begin
 select * into o from smartcampus_private.assistant_operations
 where (owner_key,operation_key)=(p_actor,p_child) for share;
 if not found or o.id is distinct from p_operation
   or (o.thread_id,o.document_id,o.source_fingerprint,o.request_fingerprint)
       is distinct from (p_thread,p_doc,p_source,p_request)
   or o.state<>'failed' or o.message_id is not null or o.first_sent_at is not null
   or o.error_class is null or o.error_class not in ('provider_limit','provider_minute_limit','provider_daily_limit',
                            'provider_unavailable','assistant_disabled','assistant_personal_budget_limit')
 then return false; end if;
 select result into r from smartcampus_private.workspace_requests
 where (owner_key,operation_id,fingerprint)=(p_actor,p_child,p_request) for share;
 if r is distinct from jsonb_build_object('assistant',true,'pending',false,'state','failed','error',o.error_class)
 then return false; end if;
 return not exists(select from smartcampus_private.assistant_attempts a where a.operation_id=o.id
   and not (a.provider='cloudflare' and a.dispatch_marked_at is null and a.status='rejected'
       and a.error_class is not distinct from 'not_dispatched' and a.settled_at is not null
       and a.actual_units is null and a.input_tokens is null and a.output_tokens is null))
   and not exists(select from smartcampus_personal.operation p where p.actor=p_actor and p.operation_id in(o.id,p_child))
   and not exists(select from smartcampus_personal.mark_binding p where p.actor=p_actor and p.operation_id in(o.id,p_child))
   and not exists(select from public.ai_usage_ledger l where l.operation_id in(o.id,p_child))
   and not exists(select from smartcampus_private.axp_charge a where a.operation_id in(o.id,p_child));
end $$;

-- Native finite selected-course question catalogue, exact original-language
-- mappings only. No raw text, titles, identifiers or history are sent to Ax.
-- Explicit alphabet fold is deterministic on C and non-C collations; exotic
-- Unicode casefold characters fail closed rather than widen the catalogue.
create function sc_auto_public_bridge.intent_for(q text,lang text)
returns text language sql immutable security invoker set search_path='' as $$
 select intent from (values
 ('en','give me a brief overview of this course','summary'),
 ('en','give me a short summary of this course','summary'),
 ('en','how are points distributed','assessment'),
 ('en','how is the course graded','assessment'),
 ('en','please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable','summary'),
 ('en','please summarize this syllabus','summary'),
 ('en','summarize the course content','summary'),
 ('en','summarize the syllabus','summary'),
 ('en','summarize the syllabus: course objective, grading breakdown, submission cutoff, closing deliverable','summary'),
 ('en','summarize this course','summary'),
 ('en','what are the main deadlines','submission'),
 ('en','what are the main topics of this course','summary'),
 ('en','what are the submission deadlines','submission'),
 ('en','what is the course assessment breakdown','assessment'),
 ('en','what is the course objective','objective'),
 ('en','what is the grade breakdown','assessment'),
 ('en','what is the grading breakdown','assessment'),
 ('en','what is this course about','summary'),
 ('en','what is useful about this course','summary'),
 ('en','what topics are covered in this course','summary'),
 ('en','what will i learn in this course','summary'),
 ('kk','бұл пән не туралы','summary'),
 ('kk','бұл пәннің қандай пайдасы бар','summary'),
 ('kk','курстың құрылымын түсіндіріңіз','summary'),
 ('kk','осы пәнде не үйренемін','summary'),
 ('kk','осы пәннің бағалау жүйесін түсіндір','assessment'),
 ('kk','осы пәннің негізгі тақырыптары қандай','summary'),
 ('kk','осы силлабусты қысқаша сипатта: пәннің мақсаты, ұпайлардың бөлінуі, тапсыру мерзімі және қорытынды тапсырма','summary'),
 ('kk','пән қалай бағаланады','assessment'),
 ('kk','пәннің бағалау жүйесі','assessment'),
 ('kk','пәннің мазмұнын сипаттаңыз','summary'),
 ('kk','пәннің мазмұнын түсіндір','summary'),
 ('kk','пәннің мазмұнын қысқаша айт','summary'),
 ('kk','пәннің мақсаты қандай','objective'),
 ('kk','тапсыру мерзімдері қандай','submission'),
 ('kk','таңдалған силлабусты қысқаша түсіндіріңіз: пәннің мақсаты, ұпайлардың бөлінуі, тапсыру мерзімі және қорытынды тапсырма','summary'),
 ('ru','дай краткое саммари курса','summary'),
 ('ru','дай краткое содержание курса','summary'),
 ('ru','дай мне короткое описание курса','summary'),
 ('ru','как распределяются баллы по курсу','assessment'),
 ('ru','какая разбалловка','assessment'),
 ('ru','какая разбалловка по дисциплине','assessment'),
 ('ru','какие дедлайны указаны в силлабусе','submission'),
 ('ru','какие основные дедлайны','submission'),
 ('ru','какие темы изучаются на этом курсе','summary'),
 ('ru','какова цель курса','objective'),
 ('ru','кратко изложи силлабус: цель курса, распределение баллов, срок сдачи и итоговое задание','summary'),
 ('ru','о чем этот курс','summary'),
 ('ru','о чём этот курс','summary'),
 ('ru','привет, о чем этот курс','summary'),
 ('ru','привет, о чём этот курс','summary'),
 ('ru','расскажи о содержании курса','summary'),
 ('ru','сделай краткое содержание выбранного силлабуса: цель курса, разбалловка, срок сдачи и итоговое задание','summary'),
 ('ru','сделай краткое содержание силлабуса','summary'),
 ('ru','чем полезен этот курс','summary'),
 ('ru','чему я научусь на этом курсе','summary'),
 ('ru','что я узнаю на этом курсе','summary')
 ) v(language,alias,intent) where v.language=lang and v.alias=
 rtrim(translate(btrim(q,' '),'ABCDEFGHIJKLMNOPQRSTUVWXYZАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯӘҒҚҢӨҰҮҺІ','abcdefghijklmnopqrstuvwxyzабвгдеёжзийклмнопрстуфхцчшщъыьэюяәғқңөұүһі'),'.?!')
$$;

-- Native claim and insertion of the bridge are committed in one transaction.
-- Fresh CF absent: reuse the existing Auto child key. Retired CF: preserve the
-- exact terminal receipt forever; one deterministic private provider attempt
-- key points at that *same* Auto parent, never a second logical question.
create function smartcampus_private.claim_auto_axforge_public(
 p_turn uuid,p_thread uuid,p_child uuid,p_doc uuid,p_source text,p_request text,
 p_parent_key uuid,p_parent_fp text,p_question_sha text,p_intent text,p_language text,p_cf_error text,p_guard jsonb)
returns table(result text,operation_id uuid,operation_key uuid,document_id uuid,source_fingerprint text,
 edition_id uuid,canonical_sections text,consent_epoch bigint)
language plpgsql volatile security definer set search_path='' as $$
declare a uuid:=smartcampus_private.axp_actor(true); t smartcampus_private.auto_chat_turns%rowtype;
 o smartcampus_private.assistant_operations%rowtype; e smartcampus_private.axp_edition%rowtype;
 k uuid; q record;
begin
 if a is null or p_cf_error is null or p_cf_error not in (
    'assistant_disabled','assistant_unavailable','assistant_provider_limit',
    'assistant_provider_minute_limit','assistant_provider_daily_limit','assistant_personal_budget_limit')
    or p_intent is null or p_intent not in ('summary','objective','assessment','submission','deliverable')
    or p_language is null or p_language not in ('en','ru','kk')
 then return query select 'bridge_unavailable',null::uuid,null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select * into t from smartcampus_private.auto_chat_turns z
 where (z.owner_key,z.id,z.thread_id,z.child_key,z.document_id,z.source_fingerprint,z.child_fingerprint,z.request_key,z.fingerprint)
   =(a,p_turn,p_thread,p_child,p_doc,p_source,p_request,p_parent_key,p_parent_fp)
   and z.state='generating' and z.route='external' and z.question is not null
   and z.check_until>clock_timestamp() for update;
 if not found or exists(select from sc_auto_public_bridge.turn b where b.turn=p_turn)
   or exists(select from sc_gemini_main.egress g where g.turn=p_turn)
   or exists(select from smartcampus_personal.operation g where g.actor=a and g.operation_id=p_turn)
   or exists(select from smartcampus_personal.mark_binding g where g.actor=a and g.operation_id=p_turn)
 then return query select 'bridge_held',null::uuid,null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
 if sc_auto_public_bridge.intent_for(t.question,p_language) is distinct from p_intent
    or encode(sha256(convert_to(t.question,'UTF8')),'hex') is distinct from p_question_sha
 then return query select 'bridge_held',null::uuid,null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
 select * into o from smartcampus_private.assistant_operations z
 where (z.owner_key,z.operation_key)=(a,p_child) for share;
 if found then
   if not sc_auto_public_bridge.retired_cf(a,p_child,o.id,p_thread,p_doc,p_source,p_request)
   then return query select 'bridge_held',null::uuid,null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
   k:=substr(encode(sha256(convert_to('smartcampus:auto-axforge-public-v1/'||a::text||'/'||p_turn::text||'/'||p_child::text,'UTF8')),'hex'),1,32)::uuid;
 else
   if exists(select from smartcampus_private.workspace_requests w where (w.owner_key,w.operation_id)=(a,p_child))
     or exists(select from smartcampus_personal.operation x where x.actor=a and x.operation_id=p_child)
     or exists(select from smartcampus_personal.mark_binding x where x.actor=a and x.operation_id=p_child)
     or exists(select from public.ai_usage_ledger l where l.operation_id=p_child)
   then return query select 'bridge_held',null::uuid,null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
   k:=p_child;
 end if;
 -- Exact selected approved edition, not some other public course visible to
 -- the actor. Native claim repeats rights, current grant, consent and caps.
 e:=smartcampus_private.axp_owned_edition(a,p_thread);
 if e.document_id is distinct from p_doc or e.source_fingerprint::text is distinct from p_source
    or smartcampus_private.axp_guard(p_guard,e) is null
 then return query select 'bridge_unavailable',null::uuid,null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return; end if;
 select * into q from smartcampus_private.claim_axforge_public_operation(p_thread,k,p_intent,p_language,p_guard);
 if q.result is distinct from 'newly_claimed' then
   -- Verified explicit native denials before a claim. Existing/ambiguous
   -- receipts are never converted into permission for another writer.
   return query select case when q.result in ('capacity_unverified','route_unverified','assistant_daily_limit','assistant_rate_limit',
       'personal_window_refresh','both_unavailable_before_any_mark','primary_available','primary_unverified')
       and q.operation_id is null and not exists(select from smartcampus_private.assistant_operations z
          where (z.owner_key,z.operation_key)=(a,k))
       and not exists(select from smartcampus_private.workspace_requests w where (w.owner_key,w.operation_id)=(a,k))
     then 'bridge_unavailable' else 'bridge_held' end,
     null::uuid,null::uuid,null::uuid,null::text,null::uuid,null::text,null::bigint; return;
 end if;
 if q.operation_id is null or q.document_id is distinct from p_doc or q.source_fingerprint is distinct from p_source
    or q.edition_id is distinct from e.edition_id
 then raise exception using errcode='22023',message='auto_public_bridge_claim_scope_changed'; end if;
 insert into sc_auto_public_bridge.turn(turn,actor,child,cf_operation,ax_operation,ax_key,question_sha,intent,language)
 values(p_turn,a,p_child,o.id,q.operation_id,k,encode(sha256(convert_to(t.question,'UTF8')),'hex'),p_intent,p_language);
 return query select 'newly_claimed',q.operation_id,k,q.document_id,q.source_fingerprint,q.edition_id,q.canonical_sections,q.consent_epoch;
end $$;

-- Entry point for the newly claimed private writer immediately before
-- native mark, wire and publication. Native Ax consent/rights/quota checks
-- remain independent and must also pass. No active Gemini/canonical CF
-- operation can reappear without failing this exact parent fence.
create function sc_auto_public_bridge.current_parent(p_operation uuid)
returns boolean language plpgsql volatile security invoker set search_path='' as $$
declare a uuid:=smartcampus_private.axp_actor(true); b sc_auto_public_bridge.turn%rowtype;
 t smartcampus_private.auto_chat_turns%rowtype; x smartcampus_private.axp_turn%rowtype;
begin
 if a is null then return false; end if;
 perform pg_advisory_xact_lock(11706031,1);
 select * into b from sc_auto_public_bridge.turn z where (z.ax_operation,z.actor)=(p_operation,a) for share;
 if not found or b.local_closed then return false; end if;
 select * into t from smartcampus_private.auto_chat_turns z where (z.id,z.owner_key,z.child_key)=(b.turn,a,b.child)
   and z.state='generating' and z.route='external' and z.question is not null
   and z.check_until>clock_timestamp() for update;
 if not found or encode(sha256(convert_to(t.question,'UTF8')),'hex')<>b.question_sha
 or sc_auto_public_bridge.intent_for(t.question,b.language) is distinct from b.intent
 or exists(select from sc_gemini_main.egress g where g.turn=b.turn)
 or exists(select from smartcampus_personal.operation g where g.actor=a and g.operation_id=b.turn)
 or exists(select from smartcampus_personal.mark_binding g where g.actor=a and g.operation_id=b.turn)
 then return false; end if;
 select * into x from smartcampus_private.axp_turn z where (z.operation_id,z.actor)=(b.ax_operation,a) for share;
 if not found or (x.thread_id,x.document_id,x.source_fingerprint::text,x.intent,x.language)
   is distinct from (t.thread_id,t.document_id,t.source_fingerprint,b.intent,b.language) then return false; end if;
 if not exists(select from smartcampus_private.assistant_operations o where (o.id,o.owner_key,o.operation_key,
    o.thread_id,o.document_id,o.source_fingerprint)=(b.ax_operation,a,b.ax_key,t.thread_id,t.document_id,t.source_fingerprint))
 then return false; end if;
 if b.cf_operation is not null and not sc_auto_public_bridge.retired_cf(a,b.child,b.cf_operation,
    t.thread_id,t.document_id,t.source_fingerprint,t.child_fingerprint) then return false; end if;
 return true;
end $$;

create function smartcampus_private.auto_axforge_parent_current(p_operation uuid)
returns boolean language sql volatile security definer set search_path='' as $$
 select sc_auto_public_bridge.current_parent(p_operation)
$$;

-- Private exact same-transaction premark wrappers. A sequential app-side
-- parent precheck is not a durable authorization. The existing direct lane
-- remains unchanged for nonbridged native operations.
create function smartcampus_private.auto_axforge_prior_admission(p_operation uuid,p_guard jsonb)
returns text language plpgsql volatile security definer set search_path='' as $$
begin
 if sc_auto_public_bridge.current_parent(p_operation) is not true then return 'unavailable'; end if;
 return smartcampus_private.prior_axforge_public_admission(p_operation,p_guard);
end $$;

create function smartcampus_private.auto_axforge_mark_public(
 p_operation uuid,p_guard jsonb,p_wire_sha text,p_input int,p_output int)
returns table(result text,receipt uuid,launch_not_after timestamptz)
language plpgsql volatile security definer set search_path='' as $$
begin
 if sc_auto_public_bridge.current_parent(p_operation) is not true then
   return query select 'route_unverified',null::uuid,null::timestamptz; return;
 end if;
 return query select * from smartcampus_private.mark_axforge_public(p_operation,p_guard,p_wire_sha,p_input,p_output);
end $$;

-- Exact preimage-guarded live helper. All callers, including an accidental
-- direct-lane invocation on a bridge op, now take the parent fence and
-- existing native wire authorization *in the same transaction*. No changes
-- to nonbridged operations, shared meters or publication witnesses.
create or replace function smartcampus_private.live_axforge_public(
 p_operation uuid,p_receipt uuid,p_guard jsonb,p_wire_sha text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
begin
 if exists(select from sc_auto_public_bridge.turn b where b.ax_operation=p_operation)
   and sc_auto_public_bridge.current_parent(p_operation) is not true then return false; end if;
 return smartcampus_private.axp_current_mark(p_operation,p_receipt,p_guard,p_wire_sha,'wire');
end $$;

-- Native (not HTTP) terminal local closure. No future external candidate
-- may use this parent. Cancellation has zero debit; invalid/discarded is
-- retained as accounted, never refunded. Unknown/in-flight remains held.
create function smartcampus_private.close_auto_axforge_local(p_operation uuid)
returns text language plpgsql volatile security definer set search_path='' as $$
declare b sc_auto_public_bridge.turn%rowtype; o smartcampus_private.assistant_operations%rowtype; budget text;
begin
 if not sc_auto_public_bridge.current_parent(p_operation) then return null; end if;
 select * into b from sc_auto_public_bridge.turn z where z.ax_operation=p_operation for update;
 select * into o from smartcampus_private.assistant_operations z where (z.id,z.owner_key)=(p_operation,b.actor) for share;
 if not found or o.message_id is not null then return null; end if;
 if o.state='cancelled' and o.first_sent_at is null and o.error_class='axforge_public_pre_mark_cancelled'
   and smartcampus_private.axp_never_marked(p_operation,b.actor,b.ax_key) is true
 then budget:='local_zero';
 elsif o.state='failed' and o.first_sent_at is not null and o.error_class in ('axforge_public_invalid','axforge_public_discarded')
   and exists(select from smartcampus_private.axp_charge z
     join smartcampus_personal.mark_binding k on (k.actor,k.origin,k.operation_id,k.vendor_mark)=(b.actor,'assistant',z.operation_id,z.marked_at)
     join smartcampus_personal.attempt a on (a.actor,a.origin,a.operation_id,a.ordinal)=(k.actor,k.origin,k.operation_id,k.ordinal)
     where z.operation_id=p_operation and z.state='accounted' and a.receipt=z.receipt
       and (a.provider,a.model,a.state)=('axforge','qwen3.8-27b-nvfp4','terminal')
       and z.outcome in ('invalid','discarded') and z.actual_input is not null and z.actual_output is not null)
 then budget:='external_metered';
 else return null; end if;
 update sc_auto_public_bridge.turn set local_closed=true,local_budget=budget where ax_operation=p_operation and not local_closed;
 if not found then return null; end if;
 return budget;
end $$;

-- Commit-time witness: all successful Ax publication must bind exactly the
-- original user's bubble and the newly witnessed cited assistant to one Auto
-- parent. No explicit public endpoint can accidentally complete a second pair.
create function sc_auto_public_bridge.check_success() returns trigger
language plpgsql security definer set search_path='' as $$
declare b sc_auto_public_bridge.turn%rowtype; t smartcampus_private.auto_chat_turns%rowtype; o smartcampus_private.assistant_operations%rowtype;
begin
 if old.state='succeeded' or new.state<>'succeeded' then return null; end if;
 select * into b from sc_auto_public_bridge.turn z where z.ax_operation=new.id;
 if not found then return null; end if;
 select * into o from smartcampus_private.assistant_operations z where z.id=b.ax_operation;
 if not found or o.state<>'succeeded' then return null; end if;
 select * into t from smartcampus_private.auto_chat_turns z where (z.id,z.owner_key,z.child_key)=(b.turn,b.actor,b.child);
 if not found or b.local_closed or t.state<>'completed' or t.route<>'external' or t.budget<>'external_metered'
   or t.assistant_message_id is distinct from o.message_id or t.question is not null
   or not exists(select from public.messages m where (m.id,m.owner_key,m.thread_id)=(t.user_message_id,b.actor,t.thread_id)
      and m.role='user' and m.deleted_at is null and m.locale=b.language and m.xmin=pg_current_xact_id()::xid
      and encode(sha256(convert_to(m.content,'UTF8')),'hex')=b.question_sha)
 then raise exception using errcode='42501',message='auto_public_bridge_exact_pair_required'; end if;
 return null;
end $$;
create constraint trigger auto_public_bridge_success after update of state,message_id
 on smartcampus_private.assistant_operations deferrable initially deferred
 for each row execute function sc_auto_public_bridge.check_success();

-- No generic CF writer may resurrect an explicitly bridged retired receipt.
create function sc_auto_public_bridge.no_cf_reopen() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if exists(select from sc_auto_public_bridge.turn b where b.cf_operation=new.id)
    and (new.state, new.first_sent_at, new.message_id) is distinct from (old.state,old.first_sent_at,old.message_id)
 then raise exception using errcode='42501',message='auto_public_bridge_cf_retired'; end if;
 return new;
end $$;
create trigger auto_public_bridge_cf_retired before update of state,first_sent_at,message_id
 on smartcampus_private.assistant_operations for each row execute function sc_auto_public_bridge.no_cf_reopen();

create function sc_auto_public_bridge.no_cf_attempt() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if exists(select from sc_auto_public_bridge.turn b where b.cf_operation=new.operation_id)
 then raise exception using errcode='42501',message='auto_public_bridge_cf_retired'; end if;
 return new;
end $$;
create trigger auto_public_bridge_no_cf_attempt before insert or update on smartcampus_private.assistant_attempts
 for each row execute function sc_auto_public_bridge.no_cf_attempt();

-- The marker can only commit with the current exact parent and no prior
-- provider. Existing native Ax deferred canonical meter/charge witness stays.
create function sc_auto_public_bridge.check_mark() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if exists(select from sc_auto_public_bridge.turn b where b.ax_operation=new.operation_id)
    and not sc_auto_public_bridge.current_parent(new.operation_id)
 then raise exception using errcode='42501',message='auto_public_bridge_mark_held'; end if;
 return new;
end $$;
create trigger auto_public_bridge_mark before insert on smartcampus_private.axp_charge
 for each row execute function sc_auto_public_bridge.check_mark();

-- Local completion after a bridge requires the native close proof. External
-- completion is separately checked at commit against the actual Ax message.
create function sc_auto_public_bridge.parent_update() returns trigger
language plpgsql security definer set search_path='' as $$
declare b sc_auto_public_bridge.turn%rowtype; raw_ok boolean; assistant_ok boolean;
begin
 select * into b from sc_auto_public_bridge.turn z where z.turn=new.id;
 if not found or old.state<>'generating' then return new; end if;
 if new.state='completed' then
   raw_ok:=exists(select from public.messages m where (m.id,m.owner_key,m.thread_id)=(new.user_message_id,b.actor,new.thread_id)
          and m.role='user' and m.locale=b.language and m.xmin=pg_current_xact_id()::xid
          and encode(sha256(convert_to(m.content,'UTF8')),'hex')=b.question_sha);
   assistant_ok:=new.question is null and exists(select from public.messages m
      where (m.id,m.owner_key,m.thread_id)=(new.assistant_message_id,b.actor,new.thread_id)
        and m.role='assistant' and m.locale=b.language and m.deleted_at is null and m.answer_kind='grounded'
        and m.xmin=pg_current_xact_id()::xid and m.citation_count between 1 and 32
        and (select count(*) from public.message_citations k
         join public.document_chunks h on (h.owner_key,h.document_id,h.id)=(k.owner_key,k.document_id,k.chunk_id)
         where (k.owner_key,k.message_id,k.document_id)=(b.actor,m.id,new.document_id) and h.deleted_at is null
           and k.quote_start>=0 and k.quote_end>k.quote_start and k.quote_end<=char_length(h.excerpt)
           and k.quote_hash=encode(sha256(convert_to(h.locator,'UTF8')||decode('00','hex')||
               convert_to(substr(h.excerpt,k.quote_start+1,k.quote_end-k.quote_start),'UTF8')),'hex'))=m.citation_count
        and (select count(*) from public.message_citations k where k.owner_key=b.actor and k.message_id=m.id)=m.citation_count);
   if new.route='local' then
     if not b.local_closed or new.budget is distinct from b.local_budget or not raw_ok or not assistant_ok
     then raise exception using errcode='42501',message='auto_public_bridge_local_held'; end if;
   elsif new.route='external' then
     if b.local_closed or new.budget<>'external_metered' or not raw_ok or not assistant_ok
       or not exists(select from smartcampus_private.assistant_operations o where o.id=b.ax_operation and o.state='sending')
     then raise exception using errcode='42501',message='auto_public_bridge_external_held'; end if;
   else raise exception using errcode='42501',message='auto_public_bridge_terminal_held'; end if;
 elsif new.state in ('rejected','needs_input') then
   if not b.local_closed or new.budget is distinct from
      (case b.local_budget when 'local_zero' then 'none' else b.local_budget end)
   then raise exception using errcode='42501',message='auto_public_bridge_terminal_held'; end if;
 elsif new.state='uncertain' then
   if new.budget<>'unknown' or not exists(select from smartcampus_private.assistant_operations o
         where o.id=b.ax_operation and o.state='uncertain')
   then raise exception using errcode='42501',message='auto_public_bridge_terminal_held'; end if;
 elsif new.state='generating' and new.route<>'external' then
   raise exception using errcode='42501',message='auto_public_bridge_terminal_held';
 end if;
 return new;
end $$;
create trigger auto_public_bridge_local_guard before update of state,route
 on smartcampus_private.auto_chat_turns for each row execute function sc_auto_public_bridge.parent_update();

-- Reverse commit witness: a generic writer must not put the Auto parent
-- into external-completed without the *same* settled bridged Ax operation.
create function sc_auto_public_bridge.check_parent_external() returns trigger
language plpgsql security definer set search_path='' as $$
declare b sc_auto_public_bridge.turn%rowtype; t smartcampus_private.auto_chat_turns%rowtype;
begin
 if old.state<>'generating' or new.state<>'completed' or new.route<>'external' then return null; end if;
 select * into b from sc_auto_public_bridge.turn z where z.turn=new.id;
 if not found then return null; end if;
 select * into t from smartcampus_private.auto_chat_turns z where z.id=b.turn;
 if not found or t.state<>'completed' or t.route<>'external'
   or not exists(select from smartcampus_private.assistant_operations o
         join smartcampus_private.assistant_message_metadata m on m.message_id=o.message_id
         where o.id=b.ax_operation and o.state='succeeded' and o.message_id=t.assistant_message_id
           and m.provider='axforge' and m.owner_key=b.actor)
 then raise exception using errcode='42501',message='auto_public_bridge_exact_pair_required'; end if;
 return null;
end $$;
create constraint trigger auto_public_bridge_external_parent after update of state,route
 on smartcampus_private.auto_chat_turns deferrable initially deferred
 for each row execute function sc_auto_public_bridge.check_parent_external();

-- The positive local-close mutation and terminal parent must commit
-- together, never leave a stranded bridge with a closed candidate and a
-- fresh generating parent. Deletion of the parent may remove the link.
create function sc_auto_public_bridge.check_local_close() returns trigger
language plpgsql security definer set search_path='' as $$
declare t smartcampus_private.auto_chat_turns%rowtype;
begin
 if old.local_closed or not new.local_closed then return null; end if;
 select * into t from smartcampus_private.auto_chat_turns z where z.id=new.turn;
 if not found then return null; end if;
 if not ((t.state='completed' and t.route='local' and t.budget=new.local_budget)
   or (t.state in ('rejected','needs_input') and t.budget=
      (case new.local_budget when 'local_zero' then 'none' else new.local_budget end)))
 then raise exception using errcode='42501',message='auto_public_bridge_local_close_requires_parent'; end if;
 return null;
end $$;
create constraint trigger auto_public_bridge_local_close after update of local_closed
 on sc_auto_public_bridge.turn deferrable initially deferred
 for each row execute function sc_auto_public_bridge.check_local_close();

-- External-parent raw message is immutable until a completed pair clears
-- it. The API can still create a different user question as a NEW parent.
create function sc_auto_public_bridge.keep_question() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if old.state='generating' and old.child_fingerprint is not null
   and old.question is distinct from new.question
   and not(new.question is null and new.state='completed')
 then raise exception using errcode='42501',message='auto_public_bridge_question_immutable'; end if;
 return new;
end $$;
create trigger auto_public_bridge_question_pin before update of question on smartcampus_private.auto_chat_turns
 for each row execute function sc_auto_public_bridge.keep_question();

revoke all on all functions in schema sc_auto_public_bridge from public,anon,authenticated,service_role,smartcampus_workspace_api;
revoke all on function
 smartcampus_private.claim_auto_axforge_public(uuid,uuid,uuid,uuid,text,text,uuid,text,text,text,text,text,jsonb),
 smartcampus_private.auto_axforge_parent_current(uuid),
 smartcampus_private.auto_axforge_prior_admission(uuid,jsonb),
 smartcampus_private.auto_axforge_mark_public(uuid,jsonb,text,integer,integer),
 smartcampus_private.close_auto_axforge_local(uuid)
 from public,anon,authenticated,service_role;
grant execute on function
 smartcampus_private.claim_auto_axforge_public(uuid,uuid,uuid,uuid,text,text,uuid,text,text,text,text,text,jsonb),
 smartcampus_private.auto_axforge_parent_current(uuid),
 smartcampus_private.auto_axforge_prior_admission(uuid,jsonb),
 smartcampus_private.auto_axforge_mark_public(uuid,jsonb,text,integer,integer),
 smartcampus_private.close_auto_axforge_local(uuid)
 to smartcampus_workspace_api;
commit;
