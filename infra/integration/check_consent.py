"""Run FINAL-13 consent checks against a disposable combined candidate export."""

import argparse
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from uuid import UUID, uuid4


def seed_source_history(store, owner):
    """Create a stored chat citing the later section of each of two synthetic documents."""
    course, thread = str(uuid4()), str(uuid4())
    fixtures = []
    with store.connection() as db:
        db.execute("INSERT INTO courses (id, owner, name) VALUES (?, ?, ?)",
                   (course, owner, "Synthetic section navigation"))
        db.execute("INSERT INTO threads (id, course_id) VALUES (?, ?)", (thread, course))
        for first, later, title in ((1, 3, "Methods"), (2, 7, "Design")):
            document = str(uuid4())
            decoy, cited = sorted(str(uuid4()) for _ in range(2))
            wrong_quote = f"{title} draft. This is not the cited section."
            citation = {"document_id": document, "chunk_id": cited, "page_or_section": f"section {later}",
                        "quote": f"{title} guidance. Use this exact passage."}
            db.executemany(
                "INSERT INTO chunks (chunk_id, document_id, course_id, page_or_section, quote) VALUES (?, ?, ?, ?, ?)",
                ((decoy, document, course, f"section {first}", wrong_quote),
                 (cited, document, course, citation["page_or_section"], citation["quote"])),
            )
            fixtures.append({"citation": citation, "decoyQuote": wrong_quote})
        messages = (
            {"id": str(uuid4()), "role": "user", "text": "Where are the passages?"},
            {"id": str(uuid4()), "role": "assistant", "kind": "grounded", "locale": "en",
             "text": "Open both referenced sections.", "citations": [item["citation"] for item in fixtures]},
        )
        db.executemany("INSERT INTO messages (thread_id, payload) VALUES (?, ?)",
                       ((thread, json.dumps(message)) for message in messages))
    return {"course": course, "thread": thread, "fixtures": fixtures}


def diagnose_reviewed_source(database):
    """Call the reviewed route function directly to isolate its source selection."""
    from fastapi import Request

    from backend.app.routes.v2.documents import source_excerpt
    from backend.app.routes.v2.workspace import FixtureStore

    owner = str(uuid4())
    source = FixtureStore(database)
    history = seed_source_history(source, owner)
    failures = 0
    for item in history["fixtures"]:
        cited = item["citation"]
        request = Request({"type": "http", "state": {"request_id": str(uuid4())},
                           "query_string": urlencode({"chunk_id": cited["chunk_id"]}).encode()})
        actual = source_excerpt(UUID(cited["document_id"]), request, actor=owner, source=source)["data"]
        matches = actual == cited
        failures += not matches
        print(f"{'PASS' if matches else 'FAIL'} expected {cited['page_or_section']}: {cited['quote']} | "
              f"resolved {actual['page_or_section']}: {actual['quote']}")
    return int(failures > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate_root", type=Path)
    parser.add_argument("--current-version", default="v2.0.0")
    parser.add_argument("--next-version", default="v2.0.1")
    parser.add_argument("--reviewed-source-diagnostic", action="store_true",
                        help="Run the reviewed backend route function directly, with no HTTP or consent state")
    args = parser.parse_args()
    if not args.current_version or not args.next_version or args.current_version == args.next_version:
        parser.error("Supply two distinct nonempty notice versions")

    candidate = args.candidate_root.resolve(strict=True)
    fixtures = candidate / "frontend/tests/fixtures"
    if (candidate / "backend/.env").exists() or not (fixtures / "chat_candidate_http.py").is_file():
        parser.error("Use a combined candidate export with its loopback fixture and without backend/.env")

    sys.path[:0] = [str(candidate), str(fixtures)]
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    if args.reviewed_source_diagnostic:
        with TemporaryDirectory(prefix="smartcampus-reviewed-source-") as private:
            return diagnose_reviewed_source(Path(private) / "source.sqlite")

    from chat_candidate_http import running

    owners = {identity: str(uuid4()) for identity in ("accept", "decline")}
    probe = Path(__file__).with_name("consent_browser.mjs").resolve()
    phases = (
        ("fresh", args.current_version),
        ("restart", args.current_version),
        ("renew", args.next_version),
    )
    failures = []
    with TemporaryDirectory(prefix="smartcampus-consent-") as temporary:
        private = Path(temporary)
        database = private / "consent.sqlite"
        evidence = private / "accepted-in-browser"
        source_history = None
        for phase, version in phases:
            # Keep the same database and account IDs, and issue new bearer tokens for every server process.
            sessions = {identity: {"user": owner, "token": secrets.token_hex(32)}
                        for identity, owner in owners.items()}
            accounts = {identity["token"]: identity["user"] for identity in sessions.values()}
            os.environ["SMARTCAMPUS_NOTICE_VERSION"] = version
            print(f"\n{phase}: active notice set to {version}", flush=True)
            with running(candidate, database, accounts, with_provider=False) as api:
                result = subprocess.run(
                    ["node", str(probe)],
                    cwd=candidate / "frontend",
                    input=json.dumps({
                        "backend": api.removesuffix("/api/v2/"),
                        "phase": phase,
                        "sessions": sessions,
                        "version": version,
                        "previousVersion": args.current_version,
                        "acceptanceEvidence": str(evidence),
                        "sourceHistory": source_history,
                    }),
                    text=True,
                    timeout=90,
                )
            if result.returncode:
                failures.append(phase)
            if phase == "fresh" and evidence.is_file():
                from backend.app.routes.v2.workspace import FixtureStore

                source_history = seed_source_history(FixtureStore(database), owners["accept"])

    if failures:
        print("Consent checks failed or were blocked in: " + ", ".join(failures), file=sys.stderr)
        return 1
    print("All browser consent checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
