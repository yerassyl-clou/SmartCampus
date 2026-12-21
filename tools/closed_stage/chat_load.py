"""50 synthetic students, socket-only PostgreSQL, real FastAPI routes, no external calls."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import cohort


def workload(client, tokens, db):
    users = list(tokens)[1:51]
    assert len(users) == len(set(users)) == 50
    endpoints = {}
    keys = {user: str(uuid4()) for user in users}

    def post(user, path, body, key=None):
        return client.post("/api/v2" + path, json=body, headers={
            "Authorization": "Bearer " + tokens[user], "Idempotency-Key": key or str(uuid4())})

    for index, user in enumerate(users):
        assert post(user, "/session/consent", dict(accepted=True, notice_version="privacy-v2")).is_success
        course, doc, thread = uuid4(), uuid4(), uuid4()
        db.execute("INSERT INTO courses(id,owner_key,title) VALUES (%s,%s,'Lab')", (course, user))
        db.execute("INSERT INTO threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Test')",
                   (thread, user, course))
        db.execute("""INSERT INTO documents(id,owner_key,course_id,title,ingestion_status)
            VALUES (%s,%s,%s,'Syllabus','ready')""", (doc, user, course))
        # Same course name, distinct grading table for each student.
        lines = [f"Quizzes | {index+1}%", f"Final exam | {99-index}%", "Total | 100%"]
        db.execute("""INSERT INTO document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
            SELECT gen_random_uuid(),%s,%s,n,'page:2,row:'||n,
            CASE WHEN n<=3 THEN (%s::text[])[n] ELSE 'Course background '||n END
            FROM generate_series(1,60) n""", (user, doc, lines))
        endpoints[user] = f"/threads/{thread}/messages"

    ask = {"question": "Какая разбалловка по дисциплине?"}
    barrier = Barrier(50, timeout=30)

    def send(user):
        barrier.wait()
        start = perf_counter()
        reply = post(user, endpoints[user], ask, keys[user])
        elapsed = 1000 * (perf_counter() - start)
        if reply.is_success:
            data = reply.json()["data"]
            index = users.index(user)
            assert data["kind"] == "grounded" and len(data["citations"]) == 2
            assert [x["quote"] for x in data["citations"]] == [
                f"Quizzes | {index+1}%", f"Final exam | {99-index}%"]
        return reply.status_code, elapsed

    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(pool.map(send, users))
    durations = sorted(t for _, t in results)
    counts = Counter(code for code, _ in results)
    print(f"50 simultaneous submissions: {dict(counts)}, p50 {median(durations):.1f}ms, "
          f"p95 {durations[47]:.1f}ms, max {durations[-1]:.1f}ms", flush=True)
    assert counts == {200: 50}
    first = users[0]
    assert post(first, endpoints[first], ask, keys[first]).status_code == 200
    for user in users[:2]:
        for _ in range(5):
            assert post(user, endpoints[user], ask).status_code == 200
        assert post(user, endpoints[user], ask).status_code == 429
    assert post(users[2], endpoints[users[2]], ask).status_code == 429
    assert db.execute("SELECT count(*) FROM messages").fetchone()[0] == 120
    assert db.execute("SELECT count(*) FROM ai_usage_ledger").fetchone()[0] == 0
    # No source matches. Check the independent guard without contacting a provider.
    for expected in (200, 200, 200, 200, 429):
        reply = post(first, endpoints[first], {"question": "What is the Orchid station marker?"})
        assert reply.status_code == expected, (expected, reply.status_code, reply.text[:200])
    db.execute("UPDATE smartcampus_private.syllabus_window SET started_at=now()-interval '61 seconds'")
    assert post(first, endpoints[first], ask).status_code == 200
    assert db.execute("SELECT count(*) FROM smartcampus_private.syllabus_window").fetchone()[0] == 1
    print("PASS: 6/user, 60/global, independent 4, expiry, replay, 100 owner-scoped citations, zero Groq")


if __name__ == "__main__":
    cohort.main(workload)
