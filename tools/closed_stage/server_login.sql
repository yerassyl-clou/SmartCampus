-- Unix socket only. The separate service login cannot inherit the API group outside a transaction.
create role sc_preview_login login noinherit;
grant smartcampus_workspace_api to sc_preview_login;
