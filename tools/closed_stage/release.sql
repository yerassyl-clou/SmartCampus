-- This registration belongs only to the local lab. No cloud or live events.
begin;
set local role service_role;
select public.register_workspace_release('33333333-3333-4333-8333-333333333333','closed-rc',
 'Loopback synthetic integration environment', 'workspace-service-v1');
select public.configure_producer_instance_release('closed-rc','Dedicated synthetic PostgreSQL cluster');
commit;
