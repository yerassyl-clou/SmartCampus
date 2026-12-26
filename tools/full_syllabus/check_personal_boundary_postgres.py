"""Replay exact #121 (2989410)'s migration chain and test the two sandbox-only wrappers."""
from pathlib import Path
import stat
import sys

import psycopg


ROOT = Path(__file__).resolve().parents[2]
SQL = Path(__file__).resolve().parent
DB = ROOT / "database/supabase"
ORIG = "20261222111002_full_syllabus_assistant.sql"
SOCKET = Path(sys.argv[1]).resolve()
if (not SOCKET.is_relative_to("/private/tmp") or SOCKET.name != "socket"
        or not stat.S_ISSOCK((SOCKET / ".s.PGSQL.5432").stat().st_mode)):
    raise RuntimeError("disposable private Unix-only cluster required")
DDL = DB / "migrations"

with psycopg.connect(host=str(SOCKET), port=5432, dbname="postgres", autocommit=True, connect_timeout=5) as con:
    assert con.execute("show listen_addresses").fetchone()[0] == ""
    assert con.execute("show smartcampus.personal_meter_trial").fetchone()[0] == "disposable_local_only"
    assert Path(con.execute("show data_directory").fetchone()[0]).resolve() == SOCKET.parent / "data"

    def run(sql, label):
        try:
            con.execute(sql, prepare=False)
        except psycopg.Error as e:
            raise RuntimeError(label) from e

    old = sorted(p for p in DDL.glob("*.sql") if p.name < ORIG)
    current = sorted(p for p in DDL.glob("*.sql") if p.name >= ORIG)
    for path in (ROOT / "tools/closed_stage/bootstrap.sql", *old,
                 ROOT / "tools/closed_stage/release.sql", DB / "operations/preview_api.sql",
                 DB / "operations/profile_api.sql", *current,
                 ROOT / "tools/closed_stage/accounts.sql",
                 SQL / "personal_external_meter_trial.sql",
                 SQL / "personal_external_meter_boundary_trial.sql"):
        run(path.read_text(), path.name)

    # Original first checked fixture creates a legacy two-attempt operation
    # and completed source/role protection tests before any wrapper is used.
    with con.transaction():
        run((SQL / "barrier_fixture.sql").read_text(), "legacy dispatch behavior")
        run("""
            do $test$ begin
              begin
                perform smartcampus_personal_trial.rehearse_legacy_cutover();
                raise exception 'allowed switch with pending writers';
              exception when raise_exception then
                if sqlerrm <> 'personal meter backfill requires drained dispatch writers' then raise; end if;
              end;
            end $test$;
            -- Synthetic fixture cleanup, not runtime or backfill mutation.
            update smartcampus_private.assistant_operations set state='failed'
            where state in ('pending','sending');
            update smartcampus_private.assistant_attempts
            set dispatch_marked_at=clock_timestamp()-interval '2 minutes'
            where dispatch_marked_at is not null;
            insert into public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
                       reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
            values('88888888-8888-4888-8888-888888888888','registered','22222222-2222-4222-8222-222222222222',
                (now() at time zone 'Asia/Almaty')::date,100,'settled',now()-interval '2 minutes',
                (now() at time zone 'Asia/Almaty')::date,100,'groq');
            -- Historical local/skipped answers could have zero settled
            -- legacy markers; the canonical old predicate excludes them.
            insert into public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
                       reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
            select gen_random_uuid(),'registered','22222222-2222-4222-8222-222222222222',
                (now() at time zone 'Asia/Almaty')::date,100,variant.state,
                case when variant.state<>'rejected' then now()-interval '2 minutes' end,
                (now() at time zone 'Asia/Almaty')::date,0,variant.code
            from (values ('settled','local_extractive'),('settled','groq'),
                         ('rejected','reservation_expired')) as variant(state,code);
            insert into public.ai_usage_ledger(operation_id,actor_class,subject_key,almaty_day,
                       reserved_tokens,state,send_started_at,dispatch_almaty_day,charged_tokens,outcome_code)
            values('88888888-8888-4888-8888-888888888889','registered','22222222-2222-4222-8222-222222222222',
                (now() at time zone 'Asia/Almaty')::date,100,'uncertain',now()-interval '2 minutes',
                (now() at time zone 'Asia/Almaty')::date,100,'dispatch_interrupted');
            do $test$ begin
              if smartcampus_personal_trial.rehearse_legacy_cutover()<>3 then raise exception 'not exact mixed legacy import'; end if;
              if (select daily_used from smartcampus_personal_trial.status('22222222-2222-4222-8222-222222222222'))<>3
                then raise exception 'mixed legacy readback'; end if;
              if smartcampus_personal_trial.rehearse_legacy_cutover()<>0 then raise exception 'legacy replay recharged'; end if;
            end $test$;
            """, "quiescent union and replay")

    # Retain native v2 setup + exact provider/usage/recipient policy; route
    # mark statements through the new wrapper, and compare native outcomes.
    fixture = (SQL / "routing_v2_fixture.sql").read_text().split("update public.documents", 1)
    full = "update public.documents".join(fixture).split("update smartcampus_private.assistant_synthetic_documents set", 1)[0]
    full = full.replace("smartcampus_private.assistant_mark_external_dispatch(",
                        "(select result from smartcampus_private.assistant_mark_with_personal_trial(")
    for provider in ("'cloudflare'", "'openrouter'"):
        full = full.replace(f"{provider},'test-notice',pref)", f"{provider},'test-notice',pref))")
    # Only exact existing successful marks change vocabulary.
    full = full.replace("pref)) is distinct from 'ok'", "pref)) is distinct from 'newly_marked'")
    full = full.replace("pref))\n     is distinct from 'ok'", "pref))\n     is distinct from 'newly_marked'")
    with con.transaction():
        run(full, "native v2 fallback and blocked classes")
        run((SQL / "personal_external_meter_boundary_fixture.sql").read_text(), "mixed real mark boundary")

print("PASS 2989410 native dispatched-boundary wrappers: role separation, v2 exact fallback and replay, "
      "mixed historical import, provider boundaries, ordinary/assistant rejection rollback, no HTTP")
