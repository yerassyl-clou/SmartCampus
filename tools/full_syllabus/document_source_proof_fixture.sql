-- Two-sided lookup in a wholly synthetic workspace. The runner executes the
-- first section before migration on upgrade, after migration on fresh install.
insert into auth.sessions(id,user_id) values
 ('66666666-6666-4666-8666-666666666601','22222222-2222-4222-8222-222222222222'),
 ('66666666-6666-4666-8666-666666666602','44444444-4444-4444-8444-444444444444');
update public.auth_profiles set verified_consent=true,consent_version='privacy-v2',consent_accepted_at=now()
 where owner_key in ('22222222-2222-4222-8222-222222222222','44444444-4444-4444-8444-444444444444');
insert into public.courses(id,owner_key,title)
 values ('66666666-6666-4666-8666-666666666610','22222222-2222-4222-8222-222222222222','Synthetic course');
insert into public.documents(id,owner_key,course_id,title,ingestion_status)
 select ('66666666-6666-4666-8666-66666666661'||n)::uuid,'22222222-2222-4222-8222-222222222222',
  '66666666-6666-4666-8666-666666666610','Synthetic source','pending'
 from generate_series(1,4) n;
insert into public.upload_intents
 (id,operation_id,owner_key,course_id,document_id,object_key,original_filename,media_type,
  reserved_bytes,status)
 select ('66666666-6666-4666-8666-66666666662'||n)::uuid,('66666666-6666-4666-8666-66666666662'||n)::uuid,
   '22222222-2222-4222-8222-222222222222','66666666-6666-4666-8666-666666666610',('66666666-6666-4666-8666-66666666661'||n)::uuid,
   'proof-synthetic-file-'||n,'source.pdf','application/pdf',700,'reserved'
 from generate_series(1,4) n;
insert into smartcampus_private.text_uploads(intent_id,expected_sha256)
 select ('66666666-6666-4666-8666-66666666662'||n)::uuid,repeat('a',64) from generate_series(1,4) n;
select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object('sub','22222222-2222-4222-8222-222222222222',
  'session_id','66666666-6666-4666-8666-666666666601','role','authenticated','aud','authenticated',
  'iss','https://staging.supabase.co/auth/v1','is_anonymous',false,
  'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb)::text,true);
set local role smartcampus_workspace_api;
select smartcampus_private.claim_document_upload('66666666-6666-4666-8666-666666666621',
 '22222222-2222-4222-8222-222222222222','66666666-6666-4666-8666-666666666631',120);
select smartcampus_private.settle_processing_cpu('66666666-6666-4666-8666-666666666621',
 '66666666-6666-4666-8666-666666666631',50);
select (smartcampus_private.complete_document_upload(
  '66666666-6666-4666-8666-666666666621','66666666-6666-4666-8666-666666666631',700,repeat('a',64),'pdf',2,
  '[{"locator":"page:1","excerpt":"Legacy first page"}]'::jsonb)).status;
reset role;

-- SOURCE_PROOF_MIGRATION_BOUNDARY
do $fixture$
begin
  if has_function_privilege('authenticated','smartcampus_private.complete_document_upload_with_source_proof(uuid,uuid,bigint,text,text,integer,jsonb,jsonb)','EXECUTE')
      or has_table_privilege('smartcampus_workspace_api','smartcampus_private.document_text_manifests','UPDATE')
      or not has_function_privilege('smartcampus_workspace_api','smartcampus_private.complete_document_upload_with_source_proof(uuid,uuid,bigint,text,text,integer,jsonb,jsonb)','EXECUTE') then
    raise exception 'restricted proof ACL changed';
  end if;
  if (select source_proof from smartcampus_private.document_text_manifests
      where document_id='66666666-6666-4666-8666-666666666611') is not null
    or (select status from public.upload_intents where id='66666666-6666-4666-8666-666666666621') is distinct from 'ready'
  then raise exception 'old Ready silently backfilled or changed'; end if;
end
$fixture$;
select set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',true);
select set_config('request.jwt.claims',jsonb_build_object('sub','22222222-2222-4222-8222-222222222222',
  'session_id','66666666-6666-4666-8666-666666666601','role','authenticated','aud','authenticated',
  'iss','https://staging.supabase.co/auth/v1','is_anonymous',false,
  'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb)::text,true);
set local role smartcampus_workspace_api;
do $fixture$
declare
  full_text constant jsonb:='[{"locator":"page:1","excerpt":"First page reference"},{"locator":"page:2,row:3","excerpt":"Last page 40%"}]'::jsonb;
  proof constant jsonb:=jsonb_build_object('version',1,'format','pdf','source_sha256',repeat('a',64),
                                          'pages',jsonb_build_array('native_text','native_text'));
  id1 constant uuid:='66666666-6666-4666-8666-666666666621';
  id2 constant uuid:='66666666-6666-4666-8666-666666666622';
  id3 constant uuid:='66666666-6666-4666-8666-666666666623';
  id4 constant uuid:='66666666-6666-4666-8666-666666666624';
  lease3 constant uuid:='66666666-6666-4666-8666-666666666633';
  lease4 constant uuid:='66666666-6666-4666-8666-666666666634';
begin
  perform smartcampus_private.claim_document_upload(id2,auth.uid(),'66666666-6666-4666-8666-666666666632',120);
  perform smartcampus_private.settle_processing_cpu(id2,'66666666-6666-4666-8666-666666666632',50);
  if (smartcampus_private.complete_document_upload_with_source_proof(id2,
        '66666666-6666-4666-8666-666666666632',700,repeat('a',64),'pdf',2,full_text,proof)).status
      is distinct from 'ready' then raise exception 'native upload not Ready'; end if;
  if (smartcampus_private.complete_document_upload_with_source_proof(id1,
        '66666666-6666-4666-8666-666666666631',700,repeat('a',64),'pdf',2,full_text,proof)).status
      is distinct from 'ready' then raise exception 'existing Ready lost'; end if;
  perform smartcampus_private.claim_document_upload(id3,auth.uid(),lease3,120);
  perform smartcampus_private.settle_processing_cpu(id3,lease3,50);
  begin
    perform smartcampus_private.complete_document_upload_with_source_proof(
      id3,lease3,700,repeat('a',64),'pdf',2,'[{"locator":"page:1","excerpt":"A single page"}]'::jsonb,proof);
    raise exception 'missing page became proven';
  exception when invalid_parameter_value then null; end;
  begin
    perform smartcampus_private.complete_document_upload_with_source_proof(
      id3,lease3,700,repeat('a',64),'pdf',2,'[{"locator":"page:2","excerpt":"Late"},{"locator":"page:1","excerpt":"Early"}]'::jsonb,proof);
    raise exception 'wrong ordering became proven';
  exception when invalid_parameter_value then null; end;
  begin
    perform smartcampus_private.complete_document_upload_with_source_proof(id3,lease3,700,repeat('a',64),'pdf',2,
      '[{"locator":"page:1","excerpt":"First"},{"locator":"page:2,row:5","excerpt":"Later row"},{"locator":"page:2","excerpt":"Body"},{"locator":"page:2,row:2","excerpt":"Earlier row"}]'::jsonb,
      proof);
    raise exception 'wrong row chronology became proven';
  exception when invalid_parameter_value then null; end;
  perform smartcampus_private.fail_document_upload(id3,lease3,'invalid_source_proof');
  perform smartcampus_private.claim_document_upload(id4,auth.uid(),lease4,120);
  perform smartcampus_private.settle_processing_cpu(id4,lease4,50);
  begin
    perform smartcampus_private.complete_document_upload_with_source_proof(
      id4,lease4,700,repeat('a',64),'pdf',2,full_text,jsonb_set(proof,'{pages,1}','"ocr_verified"'::jsonb));
    raise exception 'opaque OCR became proven';
  exception when invalid_parameter_value then null; end;
  begin
    perform smartcampus_private.complete_document_upload_with_source_proof(
      id4,lease4,700,repeat('b',64),'pdf',2,full_text,jsonb_set(proof,'{source_sha256}',to_jsonb(repeat('b',64))));
    raise exception 'wrong source digest became proven';
  exception when invalid_parameter_value then null; end;
end
$fixture$;
reset role;
update public.upload_intents set lease_expires_at=clock_timestamp()-interval '1 minute'
where id='66666666-6666-4666-8666-666666666624';
set local role smartcampus_workspace_api;
do $fixture$
begin
  begin
    perform smartcampus_private.complete_document_upload_with_source_proof(
      '66666666-6666-4666-8666-666666666624','66666666-6666-4666-8666-666666666634',700,repeat('a',64),'pdf',2,
      '[{"locator":"page:1","excerpt":"One"},{"locator":"page:2","excerpt":"Two"}]'::jsonb,
      jsonb_build_object('version',1,'format','pdf','source_sha256',repeat('a',64),
                         'pages',jsonb_build_array('native_text','native_text')));
    raise exception 'expired lease accepted';
  exception when lock_not_available then null; end;
end
$fixture$;
reset role;
do $fixture$
begin
 if not exists (
    select from smartcampus_private.document_text_manifests
     where document_id='66666666-6666-4666-8666-666666666612' and chunk_count=2
       and source_proof=jsonb_build_object('version',1,'format','pdf','source_sha256',repeat('a',64),
                                           'pages',jsonb_build_array('native_text','native_text'))
 ) then raise exception 'proof did not bind exact stored text'; end if;
 if exists (
    select from smartcampus_private.document_text_manifests
       where document_id in ('66666666-6666-4666-8666-666666666611','66666666-6666-4666-8666-666666666613',
                             '66666666-6666-4666-8666-666666666614')
         and source_proof is not null
 ) then raise exception 'failed/Ready replays created proof'; end if;
end
$fixture$;
update smartcampus_private.assistant_config set rollout='allowlist';
insert into smartcampus_private.assistant_allowlist(owner_key,expires_at,synthetic)
values ('22222222-2222-4222-8222-222222222222',clock_timestamp()+interval '1 hour',true);
insert into smartcampus_private.assistant_synthetic_documents(owner_key,document_id,expires_at,source_sha256)
values ('22222222-2222-4222-8222-222222222222','66666666-6666-4666-8666-666666666612',
        clock_timestamp()+interval '1 hour',repeat('a',64));
set local role smartcampus_workspace_api;
do $fixture$
begin
  if not exists(select from smartcampus_private.assistant_lock_document_source_proof(
       '66666666-6666-4666-8666-666666666612') where chunk_count=2 and source_proof->>'source_sha256'=repeat('a',64))
    or exists(select from smartcampus_private.assistant_lock_document_source_proof('66666666-6666-4666-8666-666666666611'))
    then raise exception 'locked reader did not enforce exact owned synthetic Ready proof'; end if;
end
$fixture$;
update public.document_chunks set locator='page:1,row:3'
where document_id='66666666-6666-4666-8666-666666666612' and chunk_index=1;
do $fixture$
begin
  if exists(select from smartcampus_private.assistant_lock_document_source_proof('66666666-6666-4666-8666-666666666612'))
    then raise exception 'stale locator proof still readable'; end if;
end
$fixture$;
reset role;
do $fixture$
begin
  if not exists(select from smartcampus_private.document_text_manifests
      where document_id='66666666-6666-4666-8666-666666666612' and source_proof is null)
     or (select status from public.upload_intents where id='66666666-6666-4666-8666-666666666622') is distinct from 'ready'
    then raise exception 'normal locator maintenance did not invalidate just the proof'; end if;
end
$fixture$;
select set_config('request.jwt.claim.sub','44444444-4444-4444-8444-444444444444',true);
select set_config('request.jwt.claims',jsonb_build_object('sub','44444444-4444-4444-8444-444444444444',
  'session_id','66666666-6666-4666-8666-666666666602','role','authenticated','aud','authenticated',
  'iss','https://staging.supabase.co/auth/v1','is_anonymous',false,
  'exp',extract(epoch from now())::bigint+300,'amr','[{"method":"oauth"}]'::jsonb)::text,true);
set local role smartcampus_workspace_api;
do $fixture$
begin
  begin
    perform smartcampus_private.complete_document_upload_with_source_proof(
      '66666666-6666-4666-8666-666666666623','66666666-6666-4666-8666-666666666633',700,repeat('a',64),'pdf',2,
      '[{"locator":"page:1","excerpt":"One"},{"locator":"page:2","excerpt":"Two"}]'::jsonb,
      jsonb_build_object('version',1,'format','pdf','source_sha256',repeat('a',64),
                         'pages',jsonb_build_array('native_text','native_text')));
    raise exception 'another owner could write proof';
  exception when insufficient_privilege then null; end;
end
$fixture$;
reset role;
