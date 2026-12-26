do $proof$
declare
  op uuid:=gen_random_uuid();
  person uuid:=gen_random_uuid();
  o record;
  ts timestamptz:=clock_timestamp();
begin
  if has_table_privilege('authenticated','smartcampus_private.ordinary_groq_policy','UPDATE')
    or has_table_privilege('smartcampus_workspace_api','smartcampus_private.ordinary_groq_policy','SELECT')
    or has_function_privilege('service_role','smartcampus_private.ordinary_groq_gate(uuid,integer)','EXECUTE')
  then raise exception 'ordinary policy ACL'; end if;
  if position('ordinary_groq_gate' in pg_get_functiondef(
        'smartcampus_private.reserve_ai(uuid,text,uuid,integer)'::regprocedure))=0
    or position('ordinary_groq_gate' in pg_get_functiondef(
        'smartcampus_private.begin_ai_send(uuid)'::regprocedure))=0
  then raise exception 'both actor copies must enforce same gate'; end if;

  select * into o from smartcampus_private.ordinary_groq_gate(op,1500);
  if (o.global_daily,o.registered_daily,o.personal_daily) is distinct from (110,90,6)
    then raise exception 'dormant limits differ from old app'; end if;

  update smartcampus_private.ordinary_groq_policy set enforced=true;
  begin
    perform smartcampus_private.ordinary_groq_gate(op,1500);
    raise exception 'expected unknown quota guard';
  exception when SQLSTATE 'P0001' then
    if SQLERRM<>'groq_capacity_unverified' then raise; end if;
  end;

  update smartcampus_private.ordinary_groq_policy set
    account_tag='synthetic-free-v1',free_no_paid_verified=true,
    verified_at=ts-interval '10 seconds',valid_until=ts+interval '3 hours',
    verified_rpd=100,verified_rpm=10,verified_tpd=200000,verified_tpm=8000,
    external_rpd_bound=0,external_rpm_bound=0,external_tpd_bound=0,external_tpm_bound=0,
    evidence_sha256=repeat('a',64);
  perform set_config('smartcampus.groq_account_tag','synthetic-wrong-tag',true);
  begin
    perform smartcampus_private.ordinary_groq_gate(op,1500);
    raise exception 'expected matching runtime account proof';
  exception when SQLSTATE 'P0001' then
    if SQLERRM<>'groq_capacity_unverified' then raise; end if;
  end;
  perform set_config('smartcampus.groq_account_tag','synthetic-free-v1',true);
  select * into o from smartcampus_private.ordinary_groq_gate(op,1500);
  if (o.global_daily,o.registered_daily,o.personal_daily) is distinct from (90,75,15)
    then raise exception 'strict app ceilings'; end if;
  update smartcampus_private.ordinary_groq_policy set external_rpd_bound=9;
  select * into o from smartcampus_private.ordinary_groq_gate(op,1500);
  if (o.global_daily,o.registered_daily) is distinct from (81,66)
    then raise exception 'hard external bounds were not subtracted'; end if;
  update smartcampus_private.ordinary_groq_policy set external_rpd_bound=0;

  -- Prior Almaty day is independent of our rolling provider-day lookback.
  -- 90 x 100 tokens leaves plenty of TPD/TPM headroom; RPD alone must reject.
  insert into public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
       reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
  select gen_random_uuid(),'registered',person,
       (now() at time zone 'Asia/Almaty')::date-1,
       100,'settled',ts-interval '23 hours',(now() at time zone 'Asia/Almaty')::date-1,
       100,'groq'
  from generate_series(1,90);
  begin
    perform smartcampus_private.ordinary_groq_gate(op,1500);
    raise exception 'expected rolling RPD across local day change';
  exception when SQLSTATE 'P0001' then
    if SQLERRM<>'ai_quota_reached' then raise; end if;
  end;
  delete from public.ai_usage_ledger where subject_key=person;

  -- Isolate the other three strict provider limits.
  update smartcampus_private.ordinary_groq_policy set external_tpd_bound=164000;
  begin
    perform smartcampus_private.ordinary_groq_gate(op,1001);
    raise exception 'expected TPD cap';
  exception when SQLSTATE 'P0001' then
    if SQLERRM<>'ai_quota_reached' then raise; end if;
  end;
  update smartcampus_private.ordinary_groq_policy set external_tpd_bound=0,external_rpm_bound=4;
  begin
    perform smartcampus_private.ordinary_groq_gate(op,1000);
    raise exception 'expected RPM cap';
  exception when SQLSTATE 'P0001' then
    if SQLERRM<>'ai_quota_reached' then raise; end if;
  end;
  update smartcampus_private.ordinary_groq_policy set external_rpm_bound=0,external_tpm_bound=5000;
  begin
    perform smartcampus_private.ordinary_groq_gate(op,1001);
    raise exception 'expected TPM cap';
  exception when SQLSTATE 'P0001' then
    if SQLERRM<>'ai_quota_reached' then raise; end if;
  end;
  update smartcampus_private.ordinary_groq_policy set external_tpm_bound=0;

  insert into public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
       reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
  select gen_random_uuid(),'registered',person,(now() at time zone 'Asia/Almaty')::date,
       100,'settled',ts-interval '5 minutes',(now() at time zone 'Asia/Almaty')::date,100,'groq'
  from generate_series(1,14);
  insert into public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
       reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
  select gen_random_uuid(),'registered',person,(now() at time zone 'Asia/Almaty')::date,
       1500,'settled',ts,(now() at time zone 'Asia/Almaty')::date,0,'local_extractive'
  from generate_series(1,5);
  perform set_config('role','service_role',true);
  if not (select created from public.reserve_ai(op,'registered',person,1500))
    or not public.begin_ai_send(op) or public.begin_ai_send(op)
  then raise exception '15th reservation, single dispatch and local zero exclusion'; end if;
  begin
    perform public.reserve_ai(gen_random_uuid(),'registered',person,1500);
    raise exception 'expected personal 16th blocked';
  exception when SQLSTATE 'P0001' then
    if SQLERRM<>'ai_quota_reached' then raise; end if;
  end;
  perform set_config('role','none',true);
  delete from public.ai_usage_ledger where subject_key=person;

  update smartcampus_private.ordinary_groq_policy
     set verified_at=ts-interval '2 hours',valid_until=ts-interval '1 hour';
  begin
    perform smartcampus_private.ordinary_groq_gate(op,1000);
    raise exception 'expected expiry fail closed';
  exception when SQLSTATE 'P0001' then
    if SQLERRM<>'groq_capacity_unverified' then raise; end if;
  end;
end
$proof$;
