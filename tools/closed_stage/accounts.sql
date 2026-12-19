BEGIN;
-- Synthetic fixtures only. Retain the owner singleton and the real participant gate.
INSERT INTO auth.users(id,email,email_confirmed_at,raw_user_meta_data) VALUES
 ('11111111-1111-4111-8111-111111111111','operator@example.test',now(),'{"name":"Operator"}'),
 ('22222222-2222-4222-8222-222222222222','student@example.test',now(),'{"name":"Student A"}'),
 ('44444444-4444-4444-8444-444444444444','studentb@example.test',now(),'{"name":"Student B"}');
INSERT INTO auth.identities
 SELECT id,'google',jsonb_build_object('email',email,'email_verified',true,'sub',id::text)
 FROM auth.users;
UPDATE public.auth_profiles SET is_admin=true
 WHERE owner_key='11111111-1111-4111-8111-111111111111';
INSERT INTO public.operator_acl(owner_key) VALUES ('11111111-1111-4111-8111-111111111111');
WITH run AS (SELECT 'sc-' || gen_random_uuid() AS id)
INSERT INTO smartcampus_private.launch_participants(owner_key,google_email,issuer,role,active,run_id)
 SELECT u.id,u.email,'https://staging.supabase.co/auth/v1',
    CASE WHEN u.email='operator@example.test' THEN 'operator' ELSE 'student' END,true,run.id
 FROM auth.users u CROSS JOIN run;
INSERT INTO smartcampus_private.launch_settings(text_only) VALUES (true);
COMMIT;
