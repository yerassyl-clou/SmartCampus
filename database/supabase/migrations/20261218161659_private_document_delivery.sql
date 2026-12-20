begin;

-- An authenticated Storage GET may be served from CDN without another RLS
-- check. Only the download function may fetch bytes for this private bucket.
-- Keep the 003 RPC for caller-scoped authorization and INSERT for new uploads.
do $$
begin
  if to_regprocedure('public.can_read_document_upload(text,text)') is null
     or not exists (select from storage.buckets where id = 'smartcampus-documents' and not public)
  then
    raise exception 'private_uploads_required';
  end if;
end;
$$;

-- A distinct restrictive policy survives a replay of 003 and takes precedence
-- over any permissive application SELECT policies.
drop policy if exists smartcampus_document_delivery_only on storage.objects;
create policy smartcampus_document_delivery_only on storage.objects
  as restrictive for select to public
  using (bucket_id <> 'smartcampus-documents');

commit;
