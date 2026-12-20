begin;
set local lock_timeout = '3s';
-- Change just the admission count. Preserve the capacity locks, byte
-- reservations, cleanup rules and the separate processing-attempt trigger.
do $patch$
declare
  body text := pg_get_functiondef('public.reserve_upload_capacity()'::regprocedure);
begin
  if cardinality(string_to_array(body,'if v_user_starts >= 5 then')) <> 2 then
    raise exception 'Unexpected upload quota definition';
  end if;
  execute replace(body,'if v_user_starts >= 5 then','if v_user_starts >= 15 then');
end $patch$;
commit;
