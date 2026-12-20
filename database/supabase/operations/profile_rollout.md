# Profile rollout

Apply the same steps to protected Preview and, after acceptance, production.
Keep the previous frontend and its pinned API deployment available.

1. Check that the workspace API role, owner update policy and private operator check are installed. Apply `20261220125528_profile_names.sql`, then `operations/profile_api.sql` as the database operator. For fresh installations provision the existing workspace role before the second script. The previous API works between these steps.
2. Verify the new column is nullable with no default, the private function is executable only by its owner and the workspace API role, and the API role still cannot read Auth tables. Check the old session and report endpoints before directing traffic to a new API.
3. Deploy the reviewed API, pin its immutable URL in the matching frontend environment and deploy the frontend from the same revision. Verify the HTML revision and `/api/v2/health`. Use only designated QA sessions for a save, sign-in, same-snapshot refresh, CSV check and reset.
4. If verification fails, return the frontend and API to the previous deployments and restore the old API pin. Keep the additive column and overrides intact. The previous code ignores them. After draining new clients, the database operator can disable just the new access with the following transaction. Regrant these two privileges to resume. Never drop profiles or rewrite snapshots.

~~~sql
begin;
revoke execute on function smartcampus_private.profile_names(uuid[],uuid) from smartcampus_workspace_api;
revoke update(name_override) on public.auth_profiles from smartcampus_workspace_api;
commit;
~~~
