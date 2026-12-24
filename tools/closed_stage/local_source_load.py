"""Synthetic native ASGI load proof for the bounded ordinary local source lane."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import cohort


def workload(client, tokens, db):
    from backend.app.routes.v2 import pg_chat

    users = list(tokens)[1:12]
    assert len(set(users)) == 11
    role = "smartcampus_workspace_api"
    for function in ("start_chat", "start_syllabus_chat"):
        signature = f"smartcampus_private.{function}()"
        assert db.execute("SELECT has_function_privilege(%s,%s,'EXECUTE'),"
                          "has_function_privilege('authenticated',%s,'EXECUTE'),"
                          "has_function_privilege('anon',%s,'EXECUTE'),"
                          "has_function_privilege('service_role',%s,'EXECUTE')",
                          (role,signature,signature,signature,signature)).fetchone() == (True,False,False,False)
    question = "What is the Orchid station marker?"
    assert not pg_chat.plan(question, "en").fields

    def post(user, endpoint, payload, key=None):
        return client.post("/api/v2" + endpoint, json=payload, headers={
            "Authorization": "Bearer " + tokens[user], "Idempotency-Key": key or str(uuid4())})

    def fixture(user, index):
        course, doc, thread = uuid4(), uuid4(), uuid4()
        quote = f"The Orchid station marker is Fixture{index}."
        db.execute("INSERT INTO courses(id,owner_key,title) VALUES (%s,%s,'Local Lab')", (course,user))
        db.execute("INSERT INTO threads(id,owner_key,course_id,title) VALUES (%s,%s,%s,'Local test')",
                   (thread,user,course))
        db.execute("""INSERT INTO documents(id,owner_key,course_id,title,ingestion_status,is_syllabus)
                      VALUES (%s,%s,%s,'QA12.docx','ready',true)""",(doc,user,course))
        db.execute("""INSERT INTO document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
            SELECT gen_random_uuid(),%s,%s,n,'paragraph:'||n,
              CASE WHEN n<=5 THEN (ARRAY['Assessment Breakdown','Labs | 20%%',
                'Project | 35%%','Final exam | 45%%','Total | 100%%'])[n]
                   WHEN n=500 THEN %s ELSE 'Course background '||n END
            FROM generate_series(1,500) n""",(user,doc,quote))
        return f"/threads/{thread}/messages", str(doc), quote

    for user in users:
        assert post(user,"/session/consent",dict(accepted=True, notice_version="privacy-v2")).is_success
    fixtures = {user:fixture(user,index) for index,user in enumerate(users)}
    first = users[0]
    second_course = fixture(first,999)

    def ordinary(user, chosen=None, key=None, explicit=False):
        endpoint, doc, quote = chosen or fixtures[user]
        body = (dict(question="What is the Orchid station marker in QA12.docx?",locale="en")
                if explicit else dict(question=question,locale="en",local_only=True,local_document_id=doc))
        reply = post(user,endpoint,body,key)
        if reply.is_success:
            data = reply.json()["data"]
            assert quote in data["text"],data
            assert len(data["citations"]) == 1 and data["citations"][0]["document_id"] == doc
            assert data["citations"][0]["quote"] == quote
        return reply

    # Fail on *even resolving* an external writer for these arbitrary
    # private-source questions, including the unscoped legacy control.
    # The professional public-help-only route has separate native tests.
    original_writer, original_select = pg_chat._ordinary_groq_writer, pg_chat.select_answer
    resolutions = 0

    def forbidden_writer():
        nonlocal resolutions
        resolutions += 1
        raise AssertionError("local/private-source question attempted external writer resolution")

    def forbidden_select(*args, **kwargs):
        raise AssertionError("external selection attempted")

    pg_chat._ordinary_groq_writer, pg_chat.select_answer = forbidden_writer, forbidden_select
    try:
        keys = {user:str(uuid4()) for user in users[:10]}
        barrier = Barrier(10,timeout=20)
        def simultaneous(user):
            barrier.wait()
            start = perf_counter()
            reply = ordinary(user,key=keys[user])
            return reply.status_code, 1000*(perf_counter()-start)
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(simultaneous, users[:10]))
        counts = Counter(code for code,_ in results)
        durations = [elapsed for _,elapsed in results]
        print(f"10 distinct simultaneous source-bound 500-chunk requests: {dict(counts)}, "
              f"p50 {median(durations):.1f}ms max {max(durations):.1f}ms",flush=True)
        assert counts == {200:10}
        assert ordinary(first,key=keys[first]).status_code == 200
        assert db.execute("SELECT count(*) FROM smartcampus_private.syllabus_window").fetchone()[0] == 10
        assert db.execute("SELECT count(*) FROM messages").fetchone()[0] == 20

        # Cross-actor thread access and invalid request shape must not enter
        # either lane. A foreign selected document returns honest clarification.
        assert post(first,fixtures[users[1]][0],
                    dict(question=question,locale="en",local_only=True)).status_code==404
        assert post(first,fixtures[first][0],
                    dict(question=question,locale="en",local_document_id=fixtures[first][1])).status_code==422
        assert db.execute("SELECT count(*) FROM smartcampus_private.syllabus_window").fetchone()[0] == 10
        denied = post(first,fixtures[first][0],dict(question=question,locale="en",local_only=True,
                                                  local_document_id=fixtures[users[1]][1]))
        assert denied.status_code == 200
        assert not denied.json()["data"]["citations"]
        assert fixtures[users[1]][2] not in denied.json()["data"]["text"]
        assert "Choose one ready course document" in denied.json()["data"]["text"]
        # Mixed structured + source-bound operations share the same six slots,
        # across courses for the same actor. Missing source is still bounded.
        assert ordinary(first,second_course,explicit=True).status_code == 200
        assert ordinary(first).status_code == 200
        assert ordinary(first,second_course).status_code == 200
        assert post(first,fixtures[first][0],dict(question="Какая разбалловка по дисциплине?",locale="ru")).status_code==200
        assert ordinary(first,second_course).status_code==429
        assert ordinary(users[1],explicit=True).status_code==200
        for user in users[1:10]:
            already = 2 if user==users[1] else 1
            for _ in range(6-already):
                assert ordinary(user).status_code==200
        assert db.execute("SELECT count(*) FROM smartcampus_private.syllabus_window").fetchone()[0] == 60
        # New owner denied by the *shared* total before any provider resolution.
        assert ordinary(users[10]).status_code==429
        assert resolutions == 0

        # Unscoped general lane retains independent four global starts,
        # but arbitrary questions cannot enter professional Groq writer
        # resolution even when the local reader has no exact help intent.
        for index,user in enumerate(users[:5]):
            response = post(user,fixtures[user][0],dict(question=question,locale="en"))
            assert response.status_code==(200 if index<4 else 429)
        assert resolutions == 0
        assert db.execute("SELECT count(*) FROM smartcampus_private.chat_window").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM smartcampus_private.syllabus_window").fetchone()[0] == 60
        db.execute("UPDATE smartcampus_private.syllabus_window SET started_at=now()-interval '61 seconds'")
        assert ordinary(users[10]).status_code==200
        assert resolutions == 0
        assert db.execute("SELECT count(*) FROM smartcampus_private.syllabus_window").fetchone()[0] == 1

        # Exercise both incident shapes through the real production-capable
        # local route, in one course. The two distinct grade sets must never
        # be drawn from a sibling or appear as a blended source.
        owner = users[10]
        endpoint, selected_docx, _ = fixtures[owner]
        course_id, = db.execute("SELECT course_id FROM documents WHERE owner_key=%s AND id=%s",
                                (owner,selected_docx)).fetchone()
        selected_pdf = str(uuid4())
        inline = "Map exercise 25%; field notebook 35%; final review 40%"
        db.execute("""INSERT INTO documents(id,owner_key,course_id,title,ingestion_status,is_syllabus)
                      VALUES (%s,%s,%s,'River.pdf','ready',true)""", (selected_pdf,owner,course_id))
        db.execute("""INSERT INTO document_chunks(id,owner_key,document_id,chunk_index,locator,excerpt)
                      VALUES (gen_random_uuid(),%s,%s,1,'page:1',%s)""",
                   (owner,selected_pdf,f"Course objective: Read fictional maps.\nAssessment: {inline}."))
        for selected,expected,locators in (
                (selected_docx, ["Labs | 20%", "Project | 35%", "Final exam | 45%"],
                 ["paragraph:2", "paragraph:3", "paragraph:4"]),
                (selected_pdf, [inline], ["page:1"])):
            result = post(owner,endpoint,dict(question="Какая разбалловка по дисциплине?", locale="ru",
                                              local_only=True, local_document_id=selected))
            assert result.status_code == 200
            answer = result.json()["data"]
            assert answer["kind"] == "grounded", answer
            assert [cite["quote"] for cite in answer["citations"]] == expected, answer
            assert [cite["page_or_section"] for cite in answer["citations"]] == locators, answer
            assert {cite["document_id"] for cite in answer["citations"]} == {selected}, answer
        assert resolutions == 0
        assert db.execute("SELECT count(*) FROM smartcampus_private.syllabus_window").fetchone()[0] == 3
        assert db.execute("SELECT count(*) FROM public.ai_usage_ledger").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM smartcampus_private.assistant_attempts").fetchone()[0] == 0
        if db.execute("SELECT to_regclass('smartcampus_personal.mark_binding')").fetchone()[0]:
            assert db.execute("SELECT count(*) FROM smartcampus_personal.mark_binding").fetchone()[0] == 0
        print("PASS: source-bound 6/owner across courses, shared 60/min with structured, "
              "legacy 4/min unchanged, replay and source isolation, expiry, zero external marks",flush=True)
    finally:
        pg_chat._ordinary_groq_writer, pg_chat.select_answer = original_writer, original_select


if __name__ == "__main__":
    cohort.main(workload)
