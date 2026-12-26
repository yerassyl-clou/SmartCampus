-- Optional second forward operation, exact 4b native public AxForge writer.
-- No provider, readback or enrollment activated by this DDL.
begin;
set local lock_timeout='3s';
set local statement_timeout='20s';
do $guard$
declare old_name text; old_check text;
begin
 if current_setting('smartcampus.axforge_public_install_ref',true)
       is distinct from 'xfixvobhhzdvxajjwjlj'
    or to_regclass('smartcampus_private.production_admission') is null
    or to_regclass('smartcampus_private.preview_route_receipts') is not null
    or to_regprocedure('smartcampus_private.axp_current_mark(uuid,uuid,jsonb,text,text)') is null
 then raise exception using errcode='42501',message='axforge_public_exact_production_required'; end if;
 -- Preserve byte-exact previous provider/model predicate (default 4b or the
 -- optional synthetic schema) and append only the public canonical model.
 select conname,pg_get_constraintdef(oid) into strict old_name,old_check from pg_constraint
 where conrelid='smartcampus_private.assistant_message_metadata'::regclass and contype='c'
   and conname in ('assistant_message_metadata_check','assistant_message_metadata_prod_axforge_model');
 if left(old_check,7)<>'CHECK (' or right(old_check,1)<>')'
    or position('@cf/zai-org/glm-4.7-flash' in old_check)=0
    or position('qwen3.8-27b-nvfp4' in old_check)>0
 then raise exception using errcode='42501',message='axforge_public_unexpected_history_contract'; end if;
 execute format('alter table smartcampus_private.assistant_message_metadata drop constraint %I',old_name);
 execute format('alter table smartcampus_private.assistant_message_metadata add constraint axp_history_model check ((%s) or (provider=%L and model=%L))',
   substr(old_check,8,char_length(old_check)-8),'axforge','qwen3.8-27b-nvfp4');
end
$guard$;

-- A legacy app invoker cannot forge the new label. Only the exact witness
-- (owner-definer + authenticated actor + same finalized transaction) can.
create policy axp_direct_metadata_forbidden on smartcampus_private.assistant_message_metadata
 as restrictive for insert to smartcampus_workspace_api
 with check (provider<>'axforge' or model<>'qwen3.8-27b-nvfp4');

create function smartcampus_private.public_axforge_publication_scope(
 p_operation uuid,p_receipt uuid,p_guard jsonb,p_wire_sha text)
returns boolean language plpgsql volatile security definer set search_path='' as $$
begin
 if smartcampus_private.axp_actor(true) is null then return false; end if;
 -- Match writer lock order. Keep the same transaction open for materialized
 -- result, canonical citation writes and final publication witness.
 perform pg_advisory_xact_lock(11706031,1);
 return smartcampus_private.axp_current_mark(p_operation,p_receipt,p_guard,p_wire_sha,'publication');
end
$$;

create function smartcampus_private.complete_axforge_public(
 p_operation uuid,p_receipt uuid,p_message uuid,p_guard jsonb,p_wire_sha text,p_outcome text,
 p_input int,p_output int,p_latency int)
returns text language plpgsql volatile security definer set search_path='' as $$
declare
 who uuid:=smartcampus_private.axp_actor(true);
 x smartcampus_private.axp_turn%rowtype; e smartcampus_private.axp_edition%rowtype; m public.messages%rowtype;
 expected_count int; verified_count int; slot_count int; actual_body text;
 title text; suffix text; state_value text;
begin
 if who is null or p_message is null or p_outcome is null or p_outcome not in ('grounded','partial')
    or smartcampus_private.public_axforge_publication_scope(p_operation,p_receipt,p_guard,p_wire_sha) is not true
 then raise exception using errcode='42501',message='axforge_public_publication_held'; end if;
 select * into strict x from smartcampus_private.axp_turn where (operation_id,actor)=(p_operation,who) for share;
 e:=smartcampus_private.axp_owned_edition(who,x.thread_id);
 -- The materialized message MUST be newly written by this transaction, not
 -- an old assistant turn or a client-supplied label. Any later failure raises
 -- and rolls the inserts back; billing-only settlement is its own transaction.
 select q.* into m from public.messages q where (q.id,q.owner_key,q.thread_id)=(p_message,who,x.thread_id)
   and q.role='assistant' and q.locale=x.language and q.answer_kind='grounded'
   and q.deleted_at is null and q.xmin=pg_current_xact_id()::xid and q.citation_count between 1 and 4
 for update;
 if not found then raise exception using errcode='42501',message='axforge_public_new_own_message_required'; end if;
 -- Lock all eligible source chunk material while validating text, offsets
 -- and provenance. Distinct ordered message citation slots are required.
 perform 1 from public.document_chunks q where (q.owner_key,q.document_id)=(who,e.document_id)
     and q.deleted_at is null for share;
 expected_count:=case when x.intent='summary' then 4 else 1 end;
 with pieces as (
   select k.ordinal,k.quote_hash,h.locator,
          substr(h.excerpt,k.quote_start+1,k.quote_end-k.quote_start) segment
   from public.message_citations k join public.document_chunks h
     on (h.owner_key,h.document_id,h.id)=(k.owner_key,k.document_id,k.chunk_id)
   where (k.owner_key,k.message_id,k.document_id)=(who,p_message,e.document_id)
     and h.deleted_at is null and k.ordinal between 1 and m.citation_count
     and k.quote_start>=0 and k.quote_end<=char_length(h.excerpt)
     and k.quote_end-k.quote_start between 12 and 350
 ), proven as (
   select y.ordinal,y.segment,slot.k from pieces y
   cross join lateral (
     select min(k) k,count(*) n from jsonb_each_text(e.canonical_sections::jsonb) as section(k,value)
       where (x.intent='summary' or k=x.intent)
         and char_length(value)-char_length(replace(value,y.segment,''))=char_length(y.segment)
   ) slot
   where slot.n=1 and y.segment=btrim(y.segment)
      and y.quote_hash=encode(sha256(convert_to(y.locator,'UTF8')||decode('00','hex')||convert_to(y.segment,'UTF8')),'hex')
      and (select sum((char_length(z.excerpt)-char_length(replace(z.excerpt,y.segment,'')))/char_length(y.segment))
           from public.document_chunks z where (z.owner_key,z.document_id)=(who,e.document_id)
            and z.deleted_at is null)=1
 )
 select count(*),count(distinct k),string_agg(segment,chr(10)||chr(10) order by ordinal)
 into verified_count,slot_count,actual_body from proven;
 title:=case x.language when 'en' then 'Verified excerpts from the public syllabus:'
         when 'ru' then 'Подтверждённые выдержки из открытого силлабуса:'
         when 'kk' then 'Ашық силлабустан расталған үзінділер:' end;
 suffix:=case x.language when 'en' then 'Only part of the requested information is confirmed.'
         when 'ru' then 'Подтверждена лишь часть запрошенной информации.'
         when 'kk' then 'Сұралған ақпараттың бір бөлігі ғана расталды.' end;
 if verified_count<>m.citation_count or slot_count<>verified_count
    or (p_outcome='grounded' and slot_count<>expected_count)
    or (p_outcome='partial' and slot_count>=expected_count)
    or (select count(*) from public.message_citations k where k.owner_key=who and k.message_id=p_message)<>verified_count
    or m.content is distinct from (title||chr(10)||chr(10)||actual_body||
        case when p_outcome='partial' then chr(10)||chr(10)||suffix else '' end)
 then raise exception using errcode='42501',message='axforge_public_citation_witness_failed'; end if;
 insert into smartcampus_private.assistant_message_metadata(message_id,owner_key,thread_id,document_id,provider,model,outcome)
 values(p_message,who,x.thread_id,e.document_id,'axforge','qwen3.8-27b-nvfp4',p_outcome);
 state_value:=smartcampus_private.axp_finalize(p_operation,p_receipt,p_outcome,p_input,p_output,p_latency,p_message);
 if state_value is distinct from p_outcome
 then raise exception using errcode='42501',message='axforge_public_finalization_required'; end if;
 return state_value;
end
$$;

create function smartcampus_private.read_axforge_public_result(p_thread uuid,p_key uuid,p_operation uuid,p_guard jsonb)
returns uuid language plpgsql volatile security definer set search_path='' as $$
declare who uuid:=smartcampus_private.axp_actor(true); e smartcampus_private.axp_edition%rowtype;
 x smartcampus_private.axp_turn%rowtype;
begin
 if who is null then return null; end if;
 select q.* into x from smartcampus_private.axp_turn q where (q.operation_id,q.actor,q.thread_id)=(p_operation,who,p_thread) for share;
 e:=smartcampus_private.axp_owned_edition(who,p_thread);
 if x.operation_id is null or smartcampus_private.axp_guard(p_guard,e) is null
    or x.notice_epoch is distinct from smartcampus_private.axp_effective_consent(e)
    or (x.edition_id,x.source_fingerprint,x.edition_authority_sha,x.approval_sha) is distinct from
       (e.edition_id,e.source_fingerprint,e.authority_sha,p_guard->>'approval_sha')
 then return null; end if;
 return (select m.id from smartcampus_private.assistant_operations o
   join smartcampus_private.workspace_requests r
     on (r.owner_key,r.operation_id,r.fingerprint)=(o.owner_key,o.operation_key,o.request_fingerprint)
   join public.messages m on (m.id,m.owner_key,m.thread_id)=(o.message_id,who,p_thread)
   join smartcampus_private.assistant_message_metadata h on h.message_id=m.id
   join smartcampus_private.axp_charge c on c.operation_id=o.id
   where (o.id,o.owner_key,o.operation_key,o.thread_id,o.state)=(p_operation,who,p_key,p_thread,'succeeded')
      and (h.owner_key,h.document_id,h.provider,h.model,h.outcome)=(who,e.document_id,'axforge','qwen3.8-27b-nvfp4',c.outcome)
      and c.state='accounted' and m.deleted_at is null and (r.result->>'id')=m.id::text
   for share of o,r,m,h,c);
end
$$;

revoke all on function
 smartcampus_private.public_axforge_publication_scope(uuid,uuid,jsonb,text),
 smartcampus_private.complete_axforge_public(uuid,uuid,uuid,jsonb,text,text,int,int,int),
 smartcampus_private.read_axforge_public_result(uuid,uuid,uuid,jsonb)
 from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function
 smartcampus_private.public_axforge_publication_scope(uuid,uuid,jsonb,text),
 smartcampus_private.complete_axforge_public(uuid,uuid,uuid,jsonb,text,text,int,int,int),
 smartcampus_private.read_axforge_public_result(uuid,uuid,uuid,jsonb)
 to smartcampus_workspace_api;
commit;
