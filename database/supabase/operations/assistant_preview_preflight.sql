-- Run read-only against the independently verified Preview tenant, never as
-- evidence that an arbitrary connection is Preview. Outputs no credentials,
-- actor identities, or document metadata. The expected role is purpose-bound.
begin read only;
set local statement_timeout = '3s';
with api as (
  select oid, rolcanlogin, rolsuper, rolbypassrls
  from pg_catalog.pg_roles where rolname = 'smartcampus_workspace_api'
), login as (
  select oid, rolcanlogin, rolsuper, rolbypassrls, rolinherit, rolcreaterole,
         rolcreatedb, rolreplication, rolvaliduntil
  from pg_catalog.pg_roles where rolname = 'sc_assistant_preview_login'
), memberships as (
  select m.roleid, m.admin_option, m.inherit_option, m.set_option from pg_catalog.pg_auth_members m
  join login l on m.member = l.oid
)
select
  coalesce((select not rolcanlogin and not rolsuper and not rolbypassrls from api), false) as safe_api_role,
  coalesce((select rolcanlogin and not rolsuper and not rolbypassrls and not rolinherit
     and not rolcreaterole and not rolcreatedb and not rolreplication
     and rolvaliduntil > statement_timestamp() and rolvaliduntil <= statement_timestamp() + interval '24 hours'
     from login), false) as expiring_restricted_preview_login,
  (select count(*) = 1 and coalesce(bool_and(m.roleid = a.oid and not m.admin_option
     and not m.inherit_option and m.set_option), false) from memberships m cross join api a) as only_workspace_set_role,
  to_regclass('smartcampus_private.assistant_config') is not null as assistant_schema_present,
  to_regclass('smartcampus_private.document_text_manifests') is not null as document_manifest_schema_present,
  (select count(*) from smartcampus_private.launch_participants
     where active and role = 'student' and run_id is not null) as tagged_test_students,
  (select count(*) from smartcampus_private.launch_participants
     where active and role = 'student' and run_id is null) as ordinary_launch_students;
rollback;
