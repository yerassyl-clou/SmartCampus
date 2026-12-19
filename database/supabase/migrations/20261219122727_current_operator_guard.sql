-- 008 also checks the actor at the report cutoff. A historical cutoff cannot
-- extend the lifetime of an operator grant at the time of the actual write.
begin;
create function smartcampus_private.current_report_operator() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  if not exists (
    select 1 from public.operator_acl a
    where a.owner_key = new.created_by and a.active and a.revoked_at is null
      and (a.expires_at is null or a.expires_at > statement_timestamp())
  ) then
    raise exception using errcode = '42501', message = 'operator_required';
  end if;
  return new;
end;
$$;
revoke all on function smartcampus_private.current_report_operator() from public, anon, authenticated;
create trigger current_report_operator before insert on public.metric_report_snapshots
for each row execute function smartcampus_private.current_report_operator();
commit;
