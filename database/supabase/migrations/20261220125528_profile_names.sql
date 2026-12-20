begin;
set local lock_timeout = '3s';
-- display_name was seeded once from signup metadata or the literal 'Student'.
-- No backfill: NULL means to keep following the verified Google identity.
alter table public.auth_profiles add column name_override text
  constraint profile_name_valid check (
    char_length(name_override) between 1 and 80
    and name_override = btrim(name_override)
    and name_override collate "C" !~ U&'[\0001-\001F\007F-\009F\2028\2029]'
  );
commit;
