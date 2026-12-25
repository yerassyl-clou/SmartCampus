"""Disposable native Auto/AxForge terminal closure + actual local renderer.

No HTTP, provider traffic, hosted DSN, or provider credentials. Reparameterize
only the existing synthetic fixture seed *before* its signed authority is
created, using a computed stored-text fingerprint and manifest. The parent
is deliberately seeded generating (as if its first local assessment missed).
Only explicit renderer fault cases substitute an assessment; the real source
read, native closure, transaction, save_turn and pair witness are exercised.
"""
import os
import re
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

# Never inherit a hosted DSN or key into the disposable fixture imports.
if not __debug__:
    raise SystemExit("Native assertions must be enabled")
for name in tuple(os.environ):
    if name.startswith("PG"):
        del os.environ[name]
for name in ("SMARTCAMPUS_DATABASE_URL", "DATABASE_URL", "SUPABASE_DB_URL"):
    os.environ.pop(name, None)
os.environ.update(PYTHON_DOTENV_DISABLED="1", SMARTCAMPUS_RELEASE_MODE="fixture",
                  OPENAI_API_KEY="", GROQ_API_KEY="", CLOUDFLARE_API_TOKEN="",
                  AXFORGE_API_KEY="", GEMINI_API_KEY="")

from psycopg.rows import dict_row

from tools.full_syllabus import check_auto_public_bridge_postgres as h
from backend.tests.test_auto_compose import ROWS, QUESTIONS
from backend.app.services.assistant.context import assemble_context
from backend.app.services.assistant.axforge_public_policy import encode_curated_edition
from backend.app.services.assistant import auto_public_axforge as lane
from backend.app.routes.v2.auto_turns import AutoQuestion
from backend.app.data.auto_chat_turns_pg import _child_payload, _child_fp, _fp
from backend.app.data.assistant_auto_pin import AutoSourcePin
from backend.app.data import auto_chat_assessment_pg as assessment
from backend.app.data.assistant_publish_pg import _fresh_source
from backend.app.routes.v2.pg_chat import thread


def configure_fixture():
    original = "88bdd75322b6763c76aeb3f6bbadab0ce19075ea071f790e5a3490cbf8a1c187"
    text = "\n".join(ROWS)
    text_sha = sha256(text.encode()).hexdigest()
    source = assemble_context(h.D, [dict(chunk_id=h.CHUNK, chunk_index=0, locator="page:1", excerpt=text)],
                              source_sha256=original, expected_chunk_count=1, expected_text_sha256=text_sha)
    curated = encode_curated_edition(dict(objective=ROWS[1], assessment="\n".join(ROWS[2:7]),
                                          submission=ROWS[7], deliverable=ROWS[8]))
    assert curated

    def sql_text(v):
        return "'" + v.replace("'", "''") + "'"

    seed_idx = next(i for i, p in enumerate(h.parts) if "insert into public.document_chunks" in p.lower())
    ed_idx = next(i for i, p in enumerate(h.parts) if "with edition(raw)" in p)
    seed = h.parts[seed_idx]
    assert seed.count("'paragraph:1','Understand academic design.'") == 1
    h.parts[seed_idx] = (seed.replace("'Public QA'", "'Fictional Rainfall Mapping'")
                        .replace("'Published consent help'", "'Fictional Rainfall Mapping'")
                        .replace("'paragraph:1','Understand academic design.'", "'page:1'," + sql_text(text)))
    ed, count = re.subn(r"with edition\(raw\) as\(values\('.*?'\)\)",
                        lambda _: "with edition(raw) as(values(" + sql_text(curated) + "))",
                        h.parts[ed_idx], count=1)
    assert count == 1 and ed.count("repeat('a',64)") == 3 and ed.count("repeat('f',64)") == 2
    h.parts[ed_idx] = ed.replace("repeat('a',64)", sql_text(text_sha)).replace("repeat('f',64)", sql_text(source.fingerprint))
    h.SRC = source.fingerprint
    body = AutoQuestion(question=QUESTIONS["en"], locale="en", document_id=str(h.D))
    payload = _child_payload(body, h.D)
    # The parent and child must hash the actual normalized question.
    h.Q = body.question
    assert payload.question == h.Q
    h.PF, h.CH = _fp(h.T, body), _child_fp(h.T, payload)
    return body, payload


@contextmanager
def tx(conn, actor, *, consent=True):
    assert actor == str(h.A)
    with conn() as c, c.transaction():
        h.actor(c)
        c.execute("SET LOCAL search_path=pg_catalog,public")
        c.row_factory = dict_row
        # Intentionally leave base-consent enforcement to the native
        # current_parent() in this fixture, even when consent=True.
        yield c


def pin_for(p):
    return AutoSourcePin(h.A, p[0], h.T, p[1], h.D, h.SRC, h.CH, broad_cf_only=True)


def writer_for(conn, p, op, body, payload):
    # Only the service transaction adapter is synthetic. The production
    # writer, exact parent pin and native SQL call path remain unmodified.
    w = object.__new__(lane.AutoPublicWriter)
    w.s = SimpleNamespace(tx=lambda a, consent=True: tx(conn, a, consent=consent))
    w.actor, w.pin = str(h.A), pin_for(p)
    w.payload, w.body, w.parent_key = payload, body, p[2]
    w.source = SimpleNamespace(operation=op)
    return w


def revoke(db):
    with db.transaction():
        h.actor(db)
        r = h.val(db, "select smartcampus_private.axforge_public_consent_revision(%s)", (h.T,))
        rg = h.val(db, "select " + h.rg + "::text")
        assert h.val(db, "select smartcampus_private.write_axforge_public_consent_revision(%s,%s,false,%s::jsonb,%s)",
                     (h.T, uuid4(), rg, r)) == "revoked"


def parent_state(db, p):
    return db.execute("select state,budget,route from smartcampus_private.auto_chat_turns where id=%s", (p[0],)).fetchone()


def closed(db, op):
    return h.val(db, "select local_closed from sc_auto_public_bridge.turn where ax_operation=%s", (op,))


def message_count(db):
    return h.val(db, "select count(*) from public.messages")


def assert_ledger(db, expected, settlement=None):
    charges = db.execute("""select input_hold+output_hold,state,outcome,actual_input,actual_output
                            from smartcampus_private.axp_charge""").fetchall()
    assert charges == ([] if not expected else [settlement]), charges
    assert h.val(db, "select count(*) from smartcampus_personal.mark_binding") == expected
    # Each mark binds precisely one attempt; cancelled before mark has none.
    attempts = db.execute("""select provider,model,state from smartcampus_personal.attempt
                             where provider='axforge'""").fetchall()
    state = "uncertain" if settlement and settlement[1] == "uncertain" else "terminal"
    assert attempts == ([] if not expected else [("axforge", "qwen3.8-27b-nvfp4", state)]), attempts
    assert h.val(db, "select count(*) from smartcampus_private.assistant_message_metadata") == 0


def assert_no_history(db, p, op):
    assert parent_state(db, p) == ("generating", "unknown", "external")
    assert not closed(db, op) and message_count(db) == 0
    assert h.val(db, "select count(*) from public.message_citations") == 0


def assert_exact_history(db, p, op, assessed, budget):
    assert parent_state(db, p) == ("completed", budget, "local")
    assert closed(db, op) and message_count(db) == 2
    question, user_id, assistant_id = db.execute("""select question,user_message_id,assistant_message_id
        from smartcampus_private.auto_chat_turns where id=%s""", (p[0],)).fetchone()
    assert question is None and user_id and assistant_id
    assert db.execute("select content,locale,role from public.messages where id=%s", (user_id,)).fetchone() == (h.Q, "en", "user")
    result = assessed.result
    from backend.app.data.assistant_local_fallback import _LABEL
    assert db.execute("select content,locale,role,answer_kind,citation_count from public.messages where id=%s",
                      (assistant_id,)).fetchone() == (_LABEL["en"]+"\n"+result["text"], "en", "assistant", "grounded", len(result["citations"]))
    actual = db.execute("""select owner_key,document_id,chunk_id,ordinal,quote_start,quote_end,quote_hash
                          from public.message_citations where message_id=%s order by ordinal""", (assistant_id,)).fetchall()
    by_id = {row["chunk_id"]: row for row in assessed.rows}
    expected = []
    for ordinal, citation in enumerate(result["citations"], 1):
        row = by_id[citation["chunk_id"]]
        quote = citation["quote"]
        start = row["quote"].index(quote)
        expected.append((h.A, h.D, h.CHUNK, ordinal, start, start + len(quote),
                         sha256((row["page_or_section"]+"\0"+quote).encode()).hexdigest()))
    assert actual == expected, actual


def assert_bad_assessments_rollback(db, p, op, w, assessed):
    r = assessed.result
    c = r["citations"][0]
    invalid = (
        replace(assessed, document_id=uuid4()),
        replace(assessed, source_fingerprint="0"*64),
        replace(assessed, rows=()),
        replace(assessed, rows=(dict(assessed.rows[0], quote="another row"),)),
        replace(assessed, result=dict(r, kind="unverified")),
        replace(assessed, result=dict(r, locale="ru")),
        replace(assessed, result=dict(r, text=" ")),
        replace(assessed, result=dict(r, citations=[dict(c, document_id=str(uuid4()))])),
        replace(assessed, result=dict(r, citations=[dict(c, chunk_id=str(uuid4()))])),
        replace(assessed, result=dict(r, citations=[dict(c, page_or_section="page:99")])),
        replace(assessed, result=dict(r, citations=[dict(c, quote="fabricated quote")])),
        replace(assessed, result=dict(r, citations=[c, c])),
        replace(assessed, outcome="conflict"),
        replace(assessed, outcome="not_found"),  # nonempty result must not be treated as no evidence
    )
    for bad in invalid:
        with patch.object(assessment, "evaluate_local", return_value=bad):
            try:
                w.close_local()
            except ValueError as exc:
                assert str(exc) in {"auto_public_local_assessment_changed", "auto_public_local_citation_changed"}
            else:
                raise AssertionError("malformed local assessment was accepted")
        assert_no_history(db, p, op)
    print("PASS 14 malformed/wrong-source/row/citation assessments roll back native close and history")


def run():
    body, payload = configure_fixture()
    phases = ("unmarked_cap_drift", "marked_consent_and_cap_drift", "unmarked_no_evidence",
              "metered_no_evidence", "unknown", "base_consent")
    executed = []
    for phase in phases:
        with h.postgres() as (db, conn):
            guard = h.setup(db)
            with tx(conn, str(h.A)) as c:
                live = _fresh_source(c, str(h.A), h.T, h.D)
                assert live.fingerprint == h.SRC and live.coverage == "manifest_verified"
                assessed = assessment.evaluate_local(c, str(h.A), thread(c, str(h.A), h.T), body)
                assert assessed.document_id == h.D and assessed.outcome == "complete"
                assert assessed.external_eligible is False and assessed.source_fingerprint is None
                assert assessment._verified_local(assessed.result, assessed.rows)
            p = h.parent(db, question=h.Q)
            if phase == "unmarked_cap_drift":
                # The common selector alone is not an Ax opt-in. No service
                # or credential lookup must run even with the bridge present.
                with patch.dict(os.environ, {"VERCEL":"1", "VERCEL_ENV":"production",
                     "VERCEL_TARGET_ENV":"production", lane.GATE:lane.MODE, lane.AUTO_GATE:""}), \
                     patch.object(lane, "ProductionPublicService") as service:
                    assert lane.try_main_axforge(actor=str(h.A), pin=pin_for(p), payload=payload, body=body,
                            parent_key=p[2], error="assistant_provider_daily_limit") == lane.Decision.LOCAL_ALLOWED
                    service.assert_not_called()
                assert h.val(db, "select count(*) from sc_auto_public_bridge.turn") == 0
                assert_ledger(db, 0)
                print("PASS independent Auto Ax gate off: no resolver, bridge claim or charge")
            with db.transaction():
                h.actor(db)
                row = h.claim(db, p, guard, question=h.Q)
                assert row[0] == "newly_claimed", row
            op = row[1]
            marked = not phase.startswith("unmarked")
            if marked:
                with db.transaction():
                    h.actor(db)
                    mark = h.mark(db, op, guard)
                    assert mark[0] == "newly_marked"
                if phase == "base_consent":
                    db.execute("""update public.auth_profiles set verified_consent=false,
                        consent_version=null,consent_accepted_at=null where owner_key=%s""", (h.A,))
                else:
                    revoke(db)
            # A genuine monotone change to the actual synthetic native
            # account invalidates the formerly signed outside-use bound.
            db.execute("update smartcampus_private.axp_account set outside_used=outside_used+20000 where singleton")
            w = writer_for(conn, p, op, body, payload)
            if marked:
                # Native closure is not available before acknowledged settlement.
                with patch.object(assessment, "evaluate_local") as forbidden:
                    assert w.close_local() is False
                    forbidden.assert_not_called()
            with db.transaction():
                h.actor(db)
                assert h.mark(db, op, guard)[0] != "newly_marked"
                if marked:
                    assert not h.val(db, "select smartcampus_private.live_axforge_public(%s,%s,%s::jsonb,%s)",
                                     (op, mark[1], guard, h.WIRE))
                    if phase == "unknown":
                        assert h.val(db, "select smartcampus_private.settle_axforge_public(%s,%s,'uncertain',null,null,650)",
                                     (op, mark[1])) == "uncertain"
                        settlement = (1396, "uncertain", "uncertain", None, None)
                    else:
                        assert h.val(db, "select smartcampus_private.settle_axforge_public(%s,%s,'discarded',80,12,650)",
                                     (op, mark[1])) == "discarded"
                        settlement = (1396, "accounted", "discarded", 80, 12)
                    assert h.mark(db, op, guard)[0] != "newly_marked"
                else:
                    assert h.val(db, "select smartcampus_private.cancel_axforge_public_unmarked(%s,%s::jsonb)",
                                 (op, guard)) == "cancelled"
                    settlement = None
            assert_ledger(db, int(marked), settlement)

            # Positive switches may be turned off after an admitted claim.
            # They must not block safe accounting/local/status resolution.
            with patch.dict(os.environ, {lane.GATE:"", lane.AUTO_GATE:"", "SMARTCAMPUS_AUTO_BROAD_CF":"0"}):
                if phase == "unknown":
                    with patch.object(assessment, "evaluate_local") as forbidden:
                        assert w.close_local() is False
                        forbidden.assert_not_called()
                    assert w.record_uncertain_parent() is True
                    assert parent_state(db, p) == ("uncertain", "unknown", "external")
                    assert w.close_local() is False and w.record_uncertain_parent() is False
                    assert not closed(db, op) and message_count(db) == 0
                elif phase == "base_consent":
                    with patch.object(assessment, "evaluate_local") as forbidden:
                        assert w.close_local() is False
                        forbidden.assert_not_called()
                    assert_no_history(db, p, op)
                elif phase.endswith("no_evidence"):
                    # Deliberate renderer miss at the read boundary; no
                    # local source, native close or persistence is mocked.
                    miss = assessment.LocalAssessment("not_found", h.D)
                    with patch.object(assessment, "evaluate_local", return_value=miss):
                        assert w.close_local() is True
                    assert parent_state(db, p) == ("rejected", "external_metered" if marked else "none", "external")
                    assert h.val(db, "select error_code from smartcampus_private.auto_chat_turns where id=%s", (p[0],)) == "auto_no_evidence"
                    assert closed(db, op) and message_count(db) == 0
                    assert w.close_local() is False
                else:
                    if phase == "unmarked_cap_drift":
                        assert_bad_assessments_rollback(db, p, op, w, assessed)
                        # A genuinely cited partial is also admissible
                        # without external eligibility; validate the same
                        # exact row and literal quote irrespective of coverage.
                        citation = assessed.result["citations"][0]
                        partial = replace(assessed, outcome="partial",
                            result=dict(assessed.result, text=citation["quote"]+" [1]", citations=[citation]))
                        assert lane._checked_terminal_local_assessment(partial, live, "en") == (partial.result, partial.rows)
                    # Real evaluator, _fresh_source, save_turn, native close,
                    # and same-parent commit; no renderer or SQL stubs.
                    assert w.close_local() is True
                    assert_exact_history(db, p, op, assessed, "external_metered" if marked else "local_zero")
                    assert w.close_local() is False
                    assert_exact_history(db, p, op, assessed, "external_metered" if marked else "local_zero")
            assert_ledger(db, int(marked), settlement)
            with db.transaction():
                h.actor(db)
                assert h.mark(db, op, guard)[0] != "newly_marked"
            print("PASS terminal local recovery", phase, parent_state(db, p))
            executed.append(phase)
    assert tuple(executed) == phases
    print("PASS 6/6 real native terminal scenarios; no provider calls")


if __name__ == "__main__":
    run()
