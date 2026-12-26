-- Held runtime integration for the native/mock synthetic Gemini trial only.
-- Requires gemini_synthetic_quota.sql; not a migration or role grant.
begin;
create table sc_gemini_trial.trial_delivery (
    operation_id uuid primary key references sc_gemini_trial.egress_mark(operation_id),
    attempt_id uuid unique not null check (attempt_id <> '00000000-0000-0000-0000-000000000000'),
    owner_id uuid not null,
    project_pin text not null references sc_gemini_trial.project_policy(project_pin),
    key_binding text not null check (key_binding ~ '^[0-9a-f]{64}$'),
    wire_digest text not null check (wire_digest ~ '^[0-9a-f]{64}$'),
    launch_before timestamptz not null,
    phase text not null check (phase in ('armed','known','not_sent','unknown')),
    actual_input integer check (actual_input between 0 and 4000000),
    actual_output integer check (actual_output between 0 and 4000000),
    check ((actual_input is null) = (actual_output is null)),
    check (phase not in ('armed','not_sent') or actual_input is null),
    check (phase <> 'known' or actual_input is not null)
);
create index trial_unresolved_project on sc_gemini_trial.trial_delivery(project_pin)
    where phase in ('armed','unknown');
alter table sc_gemini_trial.trial_delivery enable row level security;

create function sc_gemini_trial.runtime_open(p_project text,p_actor uuid,p_policy text)
returns boolean language plpgsql volatile security invoker set search_path=pg_catalog as $$
begin
    -- Hold the same project lock across main/meter/vendor admission. A lost
    -- settlement remains armed and blocks every later model for this project.
    perform 1 from sc_gemini_trial.project_policy
      where project_pin=p_project and owner_id=p_actor and policy_digest=p_policy
        and free_only and verified_at<=clock_timestamp() and valid_until>clock_timestamp()
      for update;
    return found and not exists(select 1 from sc_gemini_trial.trial_delivery
        where project_pin=p_project and phase in ('armed','unknown'));
end
$$;

create function sc_gemini_trial.runtime_arm(p_operation uuid,p_attempt uuid,p_actor uuid,p_project text,
    p_key text,p_wire text,p_launch_before timestamptz)
returns boolean language plpgsql volatile security invoker set search_path=pg_catalog as $$
declare created uuid;
begin
    insert into sc_gemini_trial.trial_delivery(operation_id,attempt_id,owner_id,project_pin,
        key_binding,wire_digest,launch_before,phase)
    select m.operation_id,p_attempt,p_actor,p_project,p_key,p_wire,p_launch_before,'armed'
    from sc_gemini_trial.egress_mark m join sc_gemini_trial.project_policy p using(project_pin)
    where m.operation_id=p_operation and m.project_pin=p_project and p.owner_id=p_actor
      and m.policy_digest=p.policy_digest and m.notice_digest=p.notice_digest and p.free_only
      and m.surface='interactions' and m.model='gemini-3.1-flash-lite'
      and clock_timestamp()<p_launch_before and p_launch_before<=m.dispatch_before
      and sc_gemini_trial.runtime_open(p_project,p_actor,p.policy_digest)
    on conflict do nothing returning operation_id into created;
    return created is not null;
end
$$;

create function sc_gemini_trial.runtime_settle(p_operation uuid,p_attempt uuid,p_actor uuid,p_project text,
    p_wire text,p_phase text,p_input integer,p_output integer)
returns boolean language plpgsql volatile security invoker set search_path=pg_catalog as $$
declare updated uuid;
begin
    if p_phase not in ('known','not_sent','unknown') then return false; end if;
    perform 1 from sc_gemini_trial.project_policy
        where project_pin=p_project and owner_id=p_actor for update;
    if not found then return false; end if;
    update sc_gemini_trial.trial_delivery
       set phase=p_phase,actual_input=p_input,actual_output=p_output
     where operation_id=p_operation and attempt_id=p_attempt and owner_id=p_actor
       and project_pin=p_project and wire_digest=p_wire and phase='armed'
     returning operation_id into updated;
    return updated is not null;
end
$$;
revoke all on all tables in schema sc_gemini_trial from public;
revoke all on all functions in schema sc_gemini_trial from public;
commit;
