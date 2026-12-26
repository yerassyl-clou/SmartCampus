"""Disposable native PG concurrency/failure test (never run on hosted DB)."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import stat
import sys
from threading import Barrier
from uuid import uuid4

import psycopg
from psycopg.errors import InsufficientPrivilege, SerializationFailure

SOCKET = Path(sys.argv[1]).resolve()
if (not SOCKET.is_dir() or not SOCKET.is_relative_to("/private/tmp") or SOCKET.name != "socket"
        or not stat.S_ISSOCK((SOCKET / ".s.PGSQL.5432").stat().st_mode)):
    raise RuntimeError("disposable Unix-only PostgreSQL socket required")
DDL = Path(__file__).with_name("personal_external_meter_trial.sql").read_text()
SCHEMA = "smartcampus_personal_trial"


def conn(*, autocommit=True):
    return psycopg.connect(host=str(SOCKET), port=5432, dbname="postgres",
                           autocommit=autocommit, connect_timeout=5)


def mark(db, args):
    return db.execute(f"select * from {SCHEMA}.mark(%s,%s,%s,%s,%s,%s,%s,%s)", args).fetchone()


def args(actor, origin="assistant", provider="cloudflare", model="@cf/zai-org/glm-4.7-flash", permitted=False):
    return actor, origin, uuid4(), 1, uuid4(), provider, model, permitted


def later(first, provider="gemini", model="gemini-3.1-flash-lite"):
    return (*first[:3], 2, uuid4(), provider, model, first[-1])


def settle(db, got, state):
    return db.execute(f"select {SCHEMA}.settle(%s,%s,%s,%s,%s,%s)", (*got[:5], state)).fetchone()[0]


def status(db, actor):
    return db.execute(f"select * from {SCHEMA}.status(%s)", (actor,)).fetchone()[:4]


def race(items):
    barrier = Barrier(len(items))

    def go(got):
        with conn() as db:
            barrier.wait(10)
            return mark(db, got)

    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        return list(pool.map(go, items))


with conn() as db:
    assert db.execute("show listen_addresses").fetchone()[0] == ""
    assert db.execute("show smartcampus.personal_meter_trial").fetchone()[0] == "disposable_local_only"
    assert Path(db.execute("show data_directory").fetchone()[0]).resolve() == SOCKET.parent / "data"
    roles = ("anon", "authenticated", "service_role", "smartcampus_workspace_api")
    for role in roles:
        db.execute(f"create role {role}")
    db.execute(DDL, prepare=False)
    for role in roles:
        db.execute(f"set role {role}")
        try:
            mark(db, args(uuid4()))
        except InsufficientPrivilege:
            pass
        else:
            raise AssertionError(f"direct access by {role}")
        finally:
            db.execute("reset role")

    # A freshly granted exact marker is the only response carrying a lease.
    # Race two entrypoints and many providers for the same authenticated UUID.
    actor = uuid4()
    cross_surface = [args(actor) if i % 2 else args(actor, "ordinary", "groq", "openai/gpt-oss-20b")
                     for i in range(12)]
    outcomes = race(cross_surface)
    assert sum(code == "newly_marked" and expiry is not None for code, expiry in outcomes) == 5
    assert outcomes.count(("assistant_rate_limit", None)) == 7
    assert status(db, actor) == (5, 15, 5, 5)
    assert status(db, uuid4()) == (0, 15, 0, 5)

    first = args(uuid4(), permitted=True)
    outcomes = race([first] * 6)
    assert sum(code == "newly_marked" for code, _ in outcomes) == 1
    assert outcomes.count(("already_marked", None)) == 5
    assert mark(db, (*first[:-1], False)) == ("operation_conflict", None)
    other = (*first[:4], uuid4(), *first[5:])
    assert mark(db, other) == ("operation_conflict", None)
    second = later(first)
    assert mark(db, second) == ("operation_conflict", None)  # lost ACK/in flight
    assert settle(db, first, "known_pre_generation_rejection") == "settled"
    assert settle(db, first, "known_pre_generation_rejection") == "already_settled"
    assert mark(db, later(first, first[5], first[6])) == ("operation_conflict", None)
    third = (*second[:3], 3, uuid4(), "groq", "openai/gpt-oss-20b", True)
    assert mark(db, third) == ("invalid_marker", None)
    fallback_outcomes = race([second] * 4)
    assert sum(code == "newly_marked" for code, _ in fallback_outcomes) == 1
    assert fallback_outcomes.count(("already_marked", None)) == 3
    assert status(db, first[0]) == (1, 15, 1, 5)
    assert db.execute(f"select ordinal,provider from {SCHEMA}.attempt where actor=%s order by ordinal",
                      (first[0],)).fetchall() == [(1, "cloudflare"), (2, "gemini")]

    f = args(uuid4(), permitted=True)
    assert mark(db, f)[0] == "newly_marked"
    assert settle(db, f, "known_pre_generation_rejection") == "settled"
    competing = race([later(f), later(f, "axforge", "qwen3.8-27b")])
    assert sum(code == "newly_marked" for code, _ in competing) == 1
    assert competing.count(("operation_conflict", None)) == 1
    assert status(db, f[0]) == (1, 15, 1, 5)

    # Undelivered first operation denied before mark, or local search, costs zero.
    unseen = args(uuid4(), permitted=True)
    assert mark(db, later(unseen)) == ("operation_conflict", None)
    assert status(db, unseen[0]) == (0, 15, 0, 5)
    assert db.execute(f"select count(*) from {SCHEMA}.attempt where actor=%s", (unseen[0],)).fetchone()[0] == 0

    for final_state in ("terminal", "uncertain"):
        f = args(uuid4(), permitted=True)
        assert mark(db, f)[0] == "newly_marked"
        assert settle(db, f, final_state) == "settled"
        assert settle(db, f, "known_pre_generation_rejection") == "operation_conflict"
        assert mark(db, later(f)) == ("operation_conflict", None)
        assert status(db, f[0]) == (1, 15, 1, 5)

    unauthorized = args(uuid4())
    assert mark(db, unauthorized)[0] == "newly_marked"
    assert settle(db, unauthorized, "known_pre_generation_rejection") == "settled"
    assert mark(db, later(unauthorized)) == ("operation_conflict", None)

    stale = args(uuid4(), permitted=True)
    assert mark(db, stale)[0] == "newly_marked"
    assert settle(db, stale, "known_pre_generation_rejection") == "settled"
    db.execute(f"update {SCHEMA}.operation set marked_at=now()-interval '4 minutes' where actor=%s", (stale[0],))
    assert mark(db, later(stale)) == ("operation_conflict", None)

    # Test-only aging: 63s is still inside the conservative 65s launch guard.
    minute_aged = uuid4()
    assert sum(mark(db, args(minute_aged))[0] == "newly_marked" for _ in range(5)) == 5
    db.execute(f"update {SCHEMA}.operation set marked_at=now()-interval '63 seconds' where actor=%s", (minute_aged,))
    assert mark(db, args(minute_aged)) == ("assistant_rate_limit", None)
    db.execute(f"update {SCHEMA}.operation set marked_at=now()-interval '66 seconds' where actor=%s", (minute_aged,))
    assert mark(db, args(minute_aged))[0] == "newly_marked"

    # Test-only seed of earlier committed first-mark times in this local day.
    daily_actor = uuid4()
    assert db.execute("select (now() at time zone 'Asia/Almaty')::time > '00:04'::time").fetchone()[0]
    db.execute(f"insert into {SCHEMA}.actor_lock(actor) values (%s)", (daily_actor,))
    for _ in range(14):
        db.execute(f"""insert into {SCHEMA}.operation(actor,origin,operation_id,marked_at,fallback_permitted)
                       values(%s,'assistant',%s,now()-interval '2 minutes',false)""", (daily_actor, uuid4()))
    daily_race = race([args(daily_actor) if i % 2 else args(daily_actor, "ordinary", "groq", "openai/gpt-oss-20b")
                  for i in range(8)])
    assert sum(code == "newly_marked" for code, _ in daily_race) == 1
    assert daily_race.count(("assistant_daily_limit", None)) == 7
    assert status(db, daily_actor) == (15, 15, 1, 5)

    # Calendar arithmetic uses Almaty, not DB session or provider timezone.
    for tz in ("America/Los_Angeles", "UTC"):
        db.execute("select set_config('timezone',%s,false)", (tz,))
        assert db.execute(f"""select {SCHEMA}.next_reset('2026-12-23 18:59:59+00')::timestamptz
                                    ='2026-12-23 19:00:00+00'::timestamptz,
                                    {SCHEMA}.next_reset('2026-12-23 19:00:00+00')
                                    ='2026-12-24 19:00:00+00'::timestamptz""").fetchone() == (True, True)

    # READ COMMITTED winner protects mixed callers. A stale higher-isolation
    # snapshot is rejected by the per-actor write conflict, not allowed to oversend.
    isolation_actor = uuid4()
    db.execute(f"insert into {SCHEMA}.actor_lock(actor) values (%s)", (isolation_actor,))
    with conn(autocommit=False) as rr:
        rr.execute("set transaction isolation level repeatable read")
        assert status(rr, isolation_actor) == (0, 15, 0, 5)
        assert mark(db, args(isolation_actor))[0] == "newly_marked"
        try:
            mark(rr, args(isolation_actor))
        except SerializationFailure:
            rr.rollback()
        else:
            raise AssertionError("stale REPEATABLE READ writer was not blocked")
    assert status(db, isolation_actor) == (1, 15, 1, 5)

    # Both the personal and existing provider marker must be in the *same*
    # transaction. A rollback removes both; a committed/lost ACK cannot rerelease.
    rolled = args(uuid4())
    db.execute("create temporary table provider_marker(receipt uuid primary key)")
    try:
        with db.transaction():
            db.execute("insert into provider_marker values (%s)", (rolled[4],))
            assert mark(db, rolled)[0] == "newly_marked"
            raise LookupError("forced rollback, no I/O")
    except LookupError:
        pass
    assert not db.execute("select exists(select from provider_marker)").fetchone()[0]
    assert status(db, rolled[0]) == (0, 15, 0, 5)
    with db.transaction():
        db.execute("insert into provider_marker values (%s)", (rolled[4],))
        assert mark(db, rolled)[0] == "newly_marked"
    assert mark(db, rolled) == ("already_marked", None)

print("PASS native PG: roles denied, 12-way mixed 5/min, 8-way mixed 15/day, duplicate and fallback races, "
      "local/never marked zero, terminal/unknown hold, Almaty reset, stale snapshot denied, "
      "commit and rollback symmetry; no credentials, HTTP or hosted DB")
