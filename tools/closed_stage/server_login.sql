-- Unix socket only. The separate service login cannot inherit the API group outside a transaction.
create role sc_preview_login login noinherit;
grant smartcampus_workspace_api to sc_preview_login;

-- Mirror the managed Auth schema. Existing RLS and security-definer checks
-- may call bound helpers, but the server cannot resolve auth objects directly.
revoke usage on schema auth from smartcampus_workspace_api;
do $$
begin
  assert not has_schema_privilege('smartcampus_workspace_api','auth','USAGE');
  assert has_schema_privilege('authenticated','auth','USAGE');
end;
$$;
