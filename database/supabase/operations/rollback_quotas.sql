-- Drain new callers and restore the previous API/frontend first.
-- Receipts, dispatches, tokens and uploaded material must survive rollback.
begin;
set local lock_timeout = '3s';
do $rollback$
declare
  f regprocedure;
  body text;
  predicate constant text := 'smartcampus_private.ai_counted(ledger)';
begin
  foreach f in array array[
    'public.reserve_ai(uuid,text,uuid,integer)'::regprocedure,
    'public.begin_ai_send(uuid)'::regprocedure,
    to_regprocedure('smartcampus_private.reserve_ai(uuid,text,uuid,integer)'),
    to_regprocedure('smartcampus_private.begin_ai_send(uuid)')
  ] loop
    continue when f is null;
    body := pg_get_functiondef(f);
    if cardinality(string_to_array(body,predicate)) <> 7 then
      raise exception 'Unexpected quota checks in %',f;
    end if;
    execute replace(body,predicate,'ledger.state <> ''rejected''');
  end loop;
  body := pg_get_functiondef('public.reserve_upload_capacity()'::regprocedure);
  if cardinality(string_to_array(body,'if v_user_starts >= 15 then')) <> 2 then
    raise exception 'Unexpected upload limit';
  end if;
  execute replace(body,'if v_user_starts >= 15 then','if v_user_starts >= 5 then');
end $rollback$;
drop function smartcampus_private.chat_usage(), smartcampus_private.start_chat();
drop function smartcampus_private.ai_counted(public.ai_usage_ledger);
drop table smartcampus_private.chat_window;
commit;
