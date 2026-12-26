-- Mock-only database rows. Proof digests and Vercel IDs are disposable fixtures.
insert into auth.users(id,email,email_confirmed_at,raw_user_meta_data)
values('b4f00ec9-00c7-46e2-9101-e07bf540851d','groq-operator@example.test',now(),'{"name":"Fixture operator"}');
insert into auth.identities select id,'google',jsonb_build_object('email',email,'email_verified',true,'sub',id::text)
 from auth.users where id='b4f00ec9-00c7-46e2-9101-e07bf540851d';
update public.auth_profiles set is_admin=false,verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
 where owner_key='b4f00ec9-00c7-46e2-9101-e07bf540851d';
insert into smartcampus_private.launch_participants(owner_key,google_email,issuer,role,active,run_id)
values('b4f00ec9-00c7-46e2-9101-e07bf540851d','groq-operator@example.test',
       'https://tuzspnktaesibhpecrzo.supabase.co/auth/v1','student',true,'test-groq-preview');
insert into auth.sessions(id,user_id) values('99999999-9999-4999-8999-999999999999','b4f00ec9-00c7-46e2-9101-e07bf540851d');
insert into public.courses(id,owner_key,title) values
 ('69377b6d-eb5d-4e2d-807d-b57439bf15df','b4f00ec9-00c7-46e2-9101-e07bf540851d','Public QA');
insert into public.documents(id,owner_key,course_id,title,ingestion_status,is_syllabus,source_sha256,source_format,source_bytes)
values('c3bf9790-8619-41f6-a02a-7dae38effec3','b4f00ec9-00c7-46e2-9101-e07bf540851d','69377b6d-eb5d-4e2d-807d-b57439bf15df',
  'Published consent help','ready',false,'88bdd75322b6763c76aeb3f6bbadab0ce19075ea071f790e5a3490cbf8a1c187','docx',1000);
insert into public.document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
values('1b5994f1-c10a-4665-8dab-93fdc027de25','b4f00ec9-00c7-46e2-9101-e07bf540851d','c3bf9790-8619-41f6-a02a-7dae38effec3',
  0,'paragraph:1','To withdraw Groq consent, open Groq privacy in ordinary course chat and choose Withdraw Groq consent.');

with fixture as (
 select jsonb_build_object('schema','groq-preview-protected-one-shot-v1',
       'branch','integration/smartcampus-assistant-phase2','tenant','tuzspnktaesibhpecrzo',
       'actor','b4f00ec9-00c7-46e2-9101-e07bf540851d','git_sha',repeat('a',40),'team_id','team_testPreviewA',
       'project_id','prj_testPreviewA','repo_id','123','document_id','c3bf9790-8619-41f6-a02a-7dae38effec3',
       'course_id','69377b6d-eb5d-4e2d-807d-b57439bf15df',
       'source_sha256','88bdd75322b6763c76aeb3f6bbadab0ce19075ea071f790e5a3490cbf8a1c187',
       'chunk_id','1b5994f1-c10a-4665-8dab-93fdc027de25','operation_id','803eca2e-6b4a-4878-8a58-4ccaabb6a908',
       'account_tag','qa-exclusive-preview','key_sha256',repeat('b',64),
       'notice_sha256','593ba661c3909b7b779eca1e453f58c995c1922e7ad434712244198e51b49347',
       'question_sha256','908a5a83ac714001212f96151d2691f147f50f18b1f3de313001e49d401e7d69',
       'chunk_sha256','f1f5a300f765a3d62a9dde37dfd6e6c97139a305f1a01822267e51e926b97248') m
)
insert into smartcampus_private.groq_preview_one_shot(
 singleton,manifest_sha256,manifest,deployment_id,host,git_sha,branch,tenant,team_id,project_id,repo_id,actor,course_id,
 document_id,chunk_id,source_sha256,operation_id,account_tag,key_sha256,notice_sha256,question_sha256,chunk_sha256,
 evidence_sha256,exclusive_org_verified,production_writer_off_verified,free_no_paid_verified,synthetic_privacy_verified,
 verified_rpd,verified_rpm,verified_tpd,verified_tpm,outside_rpd_upper,outside_rpm_upper,outside_tpd_upper,
 outside_tpm_upper,reviewed_at,expires_at,paused)
select true,encode(sha256(convert_to(m::text,'UTF8')),'hex'),m::text,'dpl_PreviewGroqNative2026','protected-groq-fixture.vercel.app',
 m->>'git_sha',m->>'branch',m->>'tenant',m->>'team_id',m->>'project_id',m->>'repo_id',(m->>'actor')::uuid,(m->>'course_id')::uuid,
 (m->>'document_id')::uuid,(m->>'chunk_id')::uuid,m->>'source_sha256',(m->>'operation_id')::uuid,m->>'account_tag',m->>'key_sha256',
 m->>'notice_sha256',m->>'question_sha256',m->>'chunk_sha256',repeat('c',64),true,true,true,true,90,4,165000,6000,
 1,1,1500,1500,clock_timestamp(),clock_timestamp()+interval '8 minutes',false from fixture;
