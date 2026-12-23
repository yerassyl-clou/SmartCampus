-- Held local/test contract only. Not a migration and no runtime caller.
-- Do not apply to Preview or Production without separate release/access review.
begin;
create schema sc_gemini_trial;
revoke all on schema sc_gemini_trial from public;

create table sc_gemini_trial.project_policy (
    project_pin text primary key check (project_pin ~ '^[0-9a-f]{64}$'),
    owner_id uuid not null check (owner_id <> '00000000-0000-0000-0000-000000000000'),
    policy_digest text not null check (policy_digest ~ '^[0-9a-f]{64}$'),
    notice_digest text not null check (notice_digest ~ '^[0-9a-f]{64}$'),
    verified_at timestamptz not null,
    valid_until timestamptz not null check (valid_until > verified_at and valid_until <= verified_at + interval '24 hours'),
    free_only boolean not null,
    rpm integer not null check (rpm between 1 and 21),
    input_tpm integer not null check (input_tpm between 1 and 675000),
    rpd integer not null check (rpd between 1 and 486),
    outside_mode text not null check (outside_mode in ('exclusive','bounded')),
    outside_rpm integer not null check (outside_rpm between 0 and rpm),
    outside_input_tpm integer not null check (outside_input_tpm between 0 and input_tpm),
    outside_rpd integer not null check (outside_rpd between 0 and rpd),
    outside_digest text not null check (outside_digest ~ '^[0-9a-f]{64}$'),
    outside_verified_at timestamptz not null,
    outside_valid_until timestamptz not null check (
        outside_valid_until > outside_verified_at
        and outside_valid_until <= outside_verified_at + interval '24 hours'
        and outside_valid_until <= valid_until
    ),
    check ((outside_rpm = 0 and outside_input_tpm = 0 and outside_rpd = 0) = (outside_mode = 'exclusive')),
    fence bigint not null default 0
);

create table sc_gemini_trial.model_policy (
    project_pin text not null references sc_gemini_trial.project_policy(project_pin),
    model text not null check (model in ('gemini-3.1-flash-lite', 'gemini-3.8-flash', 'gemini-helium')),
    surface text not null check (surface in ('generate_content', 'interactions')),
    policy_digest text not null check (policy_digest ~ '^[0-9a-f]{64}$'),
    verified_at timestamptz not null,
    valid_until timestamptz not null check (valid_until > verified_at and valid_until <= verified_at + interval '24 hours'),
    free_entitlement boolean not null,
    independent_quota_verified boolean not null,
    rpm integer not null check (rpm between 1 and (case model when 'gemini-3.1-flash-lite' then 13 else 4 end)),
    input_tpm integer not null check (input_tpm between 1 and 225000),
    rpd integer not null check (rpd between 1 and (case model when 'gemini-3.1-flash-lite' then 450 else 18 end)),
    context_bound integer not null check (context_bound between 2 and 1048576),
    completion_cap integer not null check (completion_cap between 1 and 2000),
    outside_mode text not null check (outside_mode in ('exclusive','bounded')),
    outside_rpm integer not null check (outside_rpm between 0 and rpm),
    outside_input_tpm integer not null check (outside_input_tpm between 0 and input_tpm),
    outside_rpd integer not null check (outside_rpd between 0 and rpd),
    outside_digest text not null check (outside_digest ~ '^[0-9a-f]{64}$'),
    outside_verified_at timestamptz not null,
    outside_valid_until timestamptz not null check (
        outside_valid_until > outside_verified_at
        and outside_valid_until <= outside_verified_at + interval '24 hours'
        and outside_valid_until <= valid_until
    ),
    check ((outside_rpm = 0 and outside_input_tpm = 0 and outside_rpd = 0) = (outside_mode = 'exclusive')),
    -- One approved surface per model and project. The quota ledger is shared
    -- over surfaces to prevent a later reviewed switch from resetting usage.
    primary key (project_pin, model)
);

create table sc_gemini_trial.fixture_consent (
    project_pin text not null,
    model text not null,
    fixture_digest text not null check (fixture_digest ~ '^[0-9a-f]{64}$'),
    policy_digest text not null check (policy_digest ~ '^[0-9a-f]{64}$'),
    notice_digest text not null check (notice_digest ~ '^[0-9a-f]{64}$'),
    valid_until timestamptz not null,
    primary key (project_pin, model, fixture_digest),
    foreign key (project_pin, model) references sc_gemini_trial.model_policy(project_pin, model)
);

create table sc_gemini_trial.egress_mark (
    operation_id uuid primary key check (operation_id <> '00000000-0000-0000-0000-000000000000'),
    project_pin text not null,
    model text not null,
    surface text not null check (surface in ('generate_content','interactions')),
    marked_at timestamptz not null,
    dispatch_before timestamptz not null check (
        dispatch_before > marked_at and dispatch_before <= marked_at + interval '5 seconds'
    ),
    reserved_input integer not null check (reserved_input between 1 and 225000),
    reserved_output integer not null check (reserved_output between 1 and 2000),
    policy_digest text not null check (policy_digest ~ '^[0-9a-f]{64}$'),
    notice_digest text not null check (notice_digest ~ '^[0-9a-f]{64}$'),
    fixture_digest text not null check (fixture_digest ~ '^[0-9a-f]{64}$'),
    foreign key (project_pin, model) references sc_gemini_trial.model_policy(project_pin, model)
);
create index egress_by_project_and_time on sc_gemini_trial.egress_mark (project_pin, marked_at)
    include (model, reserved_input);

alter table sc_gemini_trial.project_policy enable row level security;
alter table sc_gemini_trial.model_policy enable row level security;
alter table sc_gemini_trial.fixture_consent enable row level security;
alter table sc_gemini_trial.egress_mark enable row level security;

create function sc_gemini_trial.pacific_window(p_now timestamptz)
returns table (starts_at timestamptz, ends_at timestamptz)
language sql stable strict set search_path = pg_catalog as $$
    select d at time zone 'America/Los_Angeles',
           (d + interval '1 day') at time zone 'America/Los_Angeles'
    from (select date_trunc('day', p_now at time zone 'America/Los_Angeles') d) w
$$;

create function sc_gemini_trial.dispatch_deadline(p_now timestamptz)
returns timestamptz
language sql stable strict set search_path = pg_catalog as $$
    select least(p_now + interval '5 seconds', ends_at - interval '65 seconds')
    from sc_gemini_trial.pacific_window(p_now)
$$;

create function sc_gemini_trial.commit_mark(
    p_project text, p_model text, p_surface text, p_actor uuid, p_operation uuid,
    p_policy text, p_notice text, p_fixture text, p_input integer, p_output integer
) returns table (
    outcome text, receipt_operation uuid, receipt_project text, receipt_model text, receipt_surface text,
    receipt_policy text, receipt_notice text, receipt_fixture text, receipt_input integer, receipt_output integer,
    receipt_mark_at timestamptz, receipt_write_before timestamptz
)
language plpgsql volatile security invoker set search_path = pg_catalog as $$
declare
    pr sc_gemini_trial.project_policy%rowtype;
    mo sc_gemini_trial.model_policy%rowtype;
    ts timestamptz;
    day_begin timestamptz;
    fixture_expiry timestamptz;
    write_before timestamptz;
    last_minute timestamptz;
    pr_rpm bigint;
    pr_tpm bigint;
    pr_rpd bigint;
    mo_rpm bigint;
    mo_tpm bigint;
    mo_rpd bigint;
    inserted uuid;
begin
    if p_project is null or p_project !~ '^[0-9a-f]{64}$'
       or p_policy is null or p_policy !~ '^[0-9a-f]{64}$'
       or p_notice is null or p_notice !~ '^[0-9a-f]{64}$'
       or p_fixture is null or p_fixture !~ '^[0-9a-f]{64}$'
       or p_surface is null or p_surface not in ('generate_content','interactions')
       or p_model is null or p_model not in ('gemini-3.1-flash-lite','gemini-3.8-flash','gemini-helium')
       or p_operation is null or p_operation = '00000000-0000-0000-0000-000000000000'
       or p_actor is null or p_actor = '00000000-0000-0000-0000-000000000000'
       or p_input is null or p_input not between 1 and 225000
       or p_output is null or p_output not between 1 and 2000 then
        outcome := 'unverified'; return next; return;
    end if;

    -- One project-wide write lock shared even by different Gemini models.
    -- A write (not advisory only) also gives a concurrent stale snapshot at
    -- REPEATABLE READ/SERIALIZABLE a serialization failure, never a stale mark.
    -- A privilege-approved future adapter must treat SQL/commit errors as uncertain.
    update sc_gemini_trial.project_policy
       set fence = fence + 1
     where project_pin = p_project and owner_id = p_actor
       and policy_digest = p_policy and notice_digest = p_notice and free_only
     returning * into pr;
    if not found then outcome := 'unverified'; return next; return; end if;

    -- Recheck acceptance data while protecting it from concurrent revocation.
    select * into mo from sc_gemini_trial.model_policy
     where project_pin = p_project and model = p_model and surface = p_surface
       and policy_digest = p_policy and free_entitlement and independent_quota_verified
     for share;
    if not found then outcome := 'unverified'; return next; return; end if;
    select valid_until into fixture_expiry from sc_gemini_trial.fixture_consent
     where project_pin = p_project and model = p_model and fixture_digest = p_fixture
       and policy_digest = p_policy and notice_digest = p_notice
       and valid_until <= mo.valid_until and valid_until > clock_timestamp()
     for share;
    if not found then outcome := 'unverified'; return next; return; end if;

    ts := clock_timestamp();
    if ts < pr.verified_at or ts >= pr.valid_until or ts < mo.verified_at
       or ts >= mo.valid_until or mo.valid_until > pr.valid_until
       or not (pr.outside_verified_at <= ts and ts < pr.outside_valid_until)
       or not (mo.outside_verified_at <= ts and ts < mo.outside_valid_until)
       or ts >= fixture_expiry or p_input + p_output > mo.context_bound or p_output > mo.completion_cap then
        outcome := 'unverified'; return next; return;
    end if;
    if exists(select 1 from sc_gemini_trial.egress_mark where operation_id = p_operation) then
        outcome := 'already_marked'; return next; return;
    end if;

    select starts_at into day_begin from sc_gemini_trial.pacific_window(ts);
    -- Short write lease and a closed segment before midnight, not an assumption
    -- that application dispatch is the exact instant of Google quota accounting.
    write_before := least(sc_gemini_trial.dispatch_deadline(ts),
                         pr.valid_until, mo.valid_until, fixture_expiry,
                         pr.outside_valid_until, mo.outside_valid_until);
    if write_before <= ts then outcome := 'project_limit'; return next; return; end if;
    -- A mark as old as 65s could have written up to 5s late and still be in
    -- the candidate's actual 60s send window; keep it counted conservatively.
    last_minute := ts - interval '65 seconds';
    select count(*) filter (where e.marked_at > last_minute),
           coalesce(sum(e.reserved_input) filter (where e.marked_at > last_minute), 0),
           count(*) filter (where e.marked_at >= day_begin),
           count(*) filter (where e.model = p_model and e.marked_at > last_minute),
           coalesce(sum(e.reserved_input) filter (where e.model = p_model and e.marked_at > last_minute), 0),
           count(*) filter (where e.model = p_model and e.marked_at >= day_begin)
      into pr_rpm, pr_tpm, pr_rpd, mo_rpm, mo_tpm, mo_rpd
      from sc_gemini_trial.egress_mark e
     where e.project_pin = p_project and e.marked_at >= least(day_begin, last_minute);

    if pr_rpm + pr.outside_rpm >= pr.rpm
       or pr_tpm + p_input + pr.outside_input_tpm > pr.input_tpm
       or pr_rpd + pr.outside_rpd >= pr.rpd then
        outcome := 'project_limit'; return next; return;
    end if;
    if mo_rpm + mo.outside_rpm >= mo.rpm
       or mo_tpm + p_input + mo.outside_input_tpm > mo.input_tpm
       or mo_rpd + mo.outside_rpd >= mo.rpd then
        outcome := 'model_limit'; return next; return;
    end if;

    -- The sole charge is conservatively retained regardless of HTTP or lost
    -- receipt, so there is no refund/lease/action that can allow a second send.
    insert into sc_gemini_trial.egress_mark (
        operation_id, project_pin, model, surface, marked_at, dispatch_before, reserved_input, reserved_output,
        policy_digest, notice_digest, fixture_digest
    ) values (p_operation, p_project, p_model, p_surface, ts, write_before,
              p_input, p_output, p_policy, p_notice, p_fixture)
    on conflict (operation_id) do nothing returning operation_id into inserted;
    if inserted is null then outcome := 'already_marked'; return next; return; end if;
    -- Not a permission until the client verifies COMMIT. Rollback/lost ACK is no send.
    outcome := 'marked';
    receipt_operation := inserted;
    receipt_project := p_project;
    receipt_model := p_model;
    receipt_surface := p_surface;
    receipt_policy := p_policy;
    receipt_notice := p_notice;
    receipt_fixture := p_fixture;
    receipt_input := p_input;
    receipt_output := p_output;
    receipt_mark_at := ts;
    receipt_write_before := write_before;
    return next;
    return;
end
$$;

revoke all on all tables in schema sc_gemini_trial from public;
revoke all on all functions in schema sc_gemini_trial from public;
commit;
