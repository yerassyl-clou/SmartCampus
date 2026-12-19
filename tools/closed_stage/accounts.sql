BEGIN;
-- Only this isolated cluster permits two allowlisted owners.
ALTER TABLE smartcampus_private.workspace_owner DROP CONSTRAINT workspace_owner_pkey,
  ADD PRIMARY KEY (owner_key);
INSERT INTO auth.users(id,email,email_confirmed_at,raw_user_meta_data) VALUES
 ('11111111-1111-4111-8111-111111111111','operator@example.test',now(),'{"name":"Operator"}'),
 ('22222222-2222-4222-8222-222222222222','student@example.test',now(),'{"name":"Student"}');
INSERT INTO auth.identities
 SELECT id,'google',jsonb_build_object('email',email,'email_verified',true,'sub',id::text)
 FROM auth.users;
INSERT INTO smartcampus_private.workspace_owner(owner_key,google_email,issuer)
 SELECT id,email,'https://staging.supabase.co/auth/v1' FROM auth.users;
UPDATE public.auth_profiles SET is_admin=true
 WHERE owner_key='11111111-1111-4111-8111-111111111111';
INSERT INTO public.operator_acl(owner_key) VALUES ('11111111-1111-4111-8111-111111111111');
COMMIT;
