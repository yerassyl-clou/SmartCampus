-- Explicit owner-only operation, not a generic migration or activation.
-- The empty registry admits nothing. Never store text, user data or API keys.
begin;
set local lock_timeout='3s';
create table smartcampus_private.ordinary_groq_payload_permits (
  actor uuid not null,
  document_id uuid not null,
  chunk_id uuid not null,
  locale text not null check(locale in ('en','ru','kk')),
  question_sha256 text not null check(question_sha256 ~ '^[a-f0-9]{64}$'),
  quote_sha256 text not null check(quote_sha256 ~ '^[a-f0-9]{64}$'),
  chunk_sha256 text not null check(chunk_sha256 ~ '^[a-f0-9]{64}$'),
  deployment_id text not null check(deployment_id ~ '^dpl_[A-Za-z0-9]{8,64}$'),
  git_sha text not null check(git_sha ~ '^[a-f0-9]{40}$'),
  production_ref text not null check(production_ref ~ '^[a-z0-9]{20}$'),
  proof_class text not null check(proof_class in ('synthetic_nonpersonal','approved_public_nonpersonal')),
  evidence_sha256 text not null check(evidence_sha256 ~ '^[a-f0-9]{64}$'),
  approved_at timestamptz not null,
  expires_at timestamptz not null,
  revoked_at timestamptz,
  primary key(actor,document_id,chunk_id,locale,question_sha256,quote_sha256,deployment_id),
  check(expires_at>approved_at and expires_at<=approved_at+interval '30 days')
);
alter table smartcampus_private.ordinary_groq_payload_permits enable row level security;
revoke all on smartcampus_private.ordinary_groq_payload_permits
  from public,anon,authenticated,service_role,smartcampus_workspace_api;

create function smartcampus_private.ordinary_groq_payload_eligible(
  p_document uuid,p_chunk uuid,p_locale text,p_question_sha256 text,p_quote_sha256 text
)
returns boolean language plpgsql volatile security definer set search_path='' as $$
declare
  v_actor uuid:=auth.uid();
begin
  if not coalesce(current_setting('role',true)='smartcampus_workspace_api'
    and current_setting('transaction_isolation',true)='read committed'
    and v_actor is not null and public.current_user_has_active_consent()
    and p_document is not null and p_chunk is not null and p_locale in ('en','ru','kk')
    and p_question_sha256 ~ '^[a-f0-9]{64}$' and p_quote_sha256 ~ '^[a-f0-9]{64}$',false)
    then return false; end if;
  -- Same actor-owned active source. Bind both provider snippets and the
  -- complete saved chunk hash. The independent evidence review must have
  -- classified the exact prompt as public/nonpersonal or synthetic, not
  -- merely checked it for email-shaped tokens. Lock immediately until mark.
  perform 1
    from smartcampus_private.ordinary_groq_payload_permits e
    join public.documents d on (d.id,d.owner_key)=(e.document_id,e.actor)
    join public.courses c on (c.id,c.owner_key)=(d.course_id,d.owner_key)
    join public.document_chunks x on (x.id,x.owner_key,x.document_id)=(e.chunk_id,e.actor,e.document_id)
    where (e.actor,e.document_id,e.chunk_id,e.locale,e.question_sha256,e.quote_sha256)=
          (v_actor,p_document,p_chunk,p_locale,p_question_sha256,p_quote_sha256)
      and e.deployment_id=current_setting('smartcampus.groq_deployment_id',true)
      and e.git_sha=current_setting('smartcampus.groq_git_sha',true)
      and e.production_ref=current_setting('smartcampus.groq_production_ref',true)
      and e.revoked_at is null and e.approved_at<=clock_timestamp()
      and e.expires_at>clock_timestamp()
      and d.deleted_at is null and d.ingestion_status='ready' and c.deleted_at is null
      and x.deleted_at is null
      and e.chunk_sha256=encode(sha256(convert_to(x.excerpt,'UTF8')),'hex')
    for share of e,c,d,x;
  return found;
end
$$;
revoke all on function smartcampus_private.ordinary_groq_payload_eligible(uuid,uuid,text,text,text)
  from public,anon,authenticated,service_role,smartcampus_workspace_api;
grant execute on function smartcampus_private.ordinary_groq_payload_eligible(uuid,uuid,text,text,text)
  to smartcampus_workspace_api;
commit;
