"""Exercise the FINAL-11 candidate over HTTP using its documented QA seam."""

import argparse
import asyncio
import hmac
import json
import multiprocessing
import os
import secrets
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

import httpx


NOTICE_VERSION = "v2.0.0"
ORIGINAL_QUOTE = "La remise du dossier est prévue le 2026-11-30."


def serve(candidate, database, accounts, listener, ready, stop, with_provider, browser_assets):
    import uvicorn
    from fastapi import HTTPException, Request
    from fastapi.staticfiles import StaticFiles

    sys.path.insert(0, str(candidate))
    from backend.app.auth_v2 import require_actor
    from backend.app.main import app
    from backend.app.routes.v2.application import api
    from backend.app.routes.v2.chat import selector
    from backend.app.routes.v2.workspace import FixtureStore, store

    def actor(request: Request):
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() == "bearer":
            for expected_token, user_id in accounts.items():
                if hmac.compare_digest(token, expected_token):
                    return user_id
        raise HTTPException(401, "session_required")

    def select_fixture_chunk(question, locale, sources):
        # Matches the first permitted chunk selector in upstream test_history_and_retry.
        return sources[0]["chunk_id"]

    source = FixtureStore(database)
    api.dependency_overrides.update({require_actor: actor, store: lambda: source})
    if with_provider:
        api.dependency_overrides[selector] = lambda: select_fixture_chunk
    if browser_assets:
        app.mount("/qa", StaticFiles(directory=browser_assets, html=True))

    class ReadyServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                ready.set()

    server = ReadyServer(uvicorn.Config(app, access_log=False, log_level="warning"))

    async def wait_for_shutdown():
        await asyncio.to_thread(stop.wait)
        server.should_exit = True

    async def run():
        await asyncio.gather(server.serve(sockets=[listener]), wait_for_shutdown())

    asyncio.run(run())


@contextmanager
def running(candidate, database, accounts, *, with_provider, browser_assets=None):
    context = multiprocessing.get_context("spawn")
    ready, stop = context.Event(), context.Event()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        process = context.Process(
            target=serve, args=(candidate, database, accounts, listener, ready, stop, with_provider, browser_assets)
        )
        process.start()
        try:
            if not ready.wait(10):
                raise RuntimeError("Fixture server did not become ready within 10 seconds")
            print(f"Uvicorn PID {process.pid} on {origin}; fixture provider {with_provider}", flush=True)
            yield origin + "/api/v2/"
        finally:
            stop.set()
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join()
                raise RuntimeError("Fixture server did not stop cleanly")
            if process.exitcode != 0:
                raise RuntimeError(f"Fixture server exited with status {process.exitcode}")


def client(origin, token):
    return httpx.Client(
        base_url=origin,
        headers={"Authorization": f"Bearer {token}", "Cache-Control": "no-store"},
        follow_redirects=False,
        trust_env=False,
        timeout=5,
    )


def call(session, method, path, status=200, *, body=None, key=None, error=None):
    headers = {"Idempotency-Key": key or str(uuid4())} if method != "GET" else {}
    response = session.request(method, path, headers=headers, json=body)
    assert response.status_code == status, (method, path, response.status_code, response.text)
    assert response.headers["cache-control"] == "no-store"
    payload = response.json()
    assert UUID(payload["request_id"])
    if error:
        assert payload["error"] == {"code": error, "message_key": f"errors.{error}"}
        assert "data" not in payload
        return
    assert set(payload) == {"data", "request_id"}
    return payload["data"]


def verify_session(session, consented):
    assert call(session, "GET", "session") == {
        "allowed_mode": "workspace", "verified": True, "role": "student",
        "notice_version": NOTICE_VERSION if consented else None,
    }


def run_node(modules, origin, token, phase, state_file, course_id, citation):
    frontend_client, workspace_transport = modules
    subprocess.run(
        ["node", str(Path(__file__).with_name("chat_client_probe.mjs")), str(frontend_client),
         str(workspace_transport),
         origin.removesuffix("/api/v2/"), phase, str(state_file), course_id, json.dumps(citation)],
        env={"PATH": os.environ["PATH"], "CHAT_SMOKE_TOKEN": token},
        timeout=20,
        check=True,
    )


def run_browser(playwright, origin, token, state_file, citation):
    subprocess.run(
        ["node", str(Path(__file__).with_name("chat_browser_probe.mjs")), str(playwright),
         origin.removesuffix("/api/v2/"), str(state_file), json.dumps(citation)],
        env={"PATH": os.environ["PATH"], "CHAT_SMOKE_TOKEN": token},
        timeout=25,
        check=True,
    )


def run_workspace_browser(origin, phase, tokens, state_file, course_id, other_course_id, citation, captures):
    subprocess.run(
        ["node", str(Path(__file__).with_name("chat_workspace_browser.mjs"))],
        env={
            "PATH": os.environ["PATH"], "HOME": os.environ["HOME"],
            "CHAT_BROWSER_INPUT": json.dumps({
                "backend": origin.removesuffix("/api/v2/"),
                "phase": phase, "tokens": tokens, "stateFile": str(state_file),
                "courseId": course_id, "otherCourseId": other_course_id, "citation": citation,
                "captures": str(captures) if captures else None,
            }),
        },
        timeout=90,
        check=True,
    )


def prepare_browser_assets(browser_assets, modules):
    frontend_client, transport = modules
    browser_assets.mkdir()
    shutil.copyfile(Path(__file__).with_name("qa_transcript.html"), browser_assets / "index.html")
    shutil.copyfile(frontend_client, browser_assets / "chatClient.js")
    shutil.copyfile(transport, browser_assets / "verifiedWorkspace.js")
    for dependency in ("config.js", "workspaceApi.js"):
        shutil.copyfile(transport.with_name(dependency), browser_assets / dependency)


def exercise(candidate, database, modules, browser_playwright, workspace_browser=False, captures=None):
    owner = str(uuid4())
    original_token, reopened_token, foreign_token = (secrets.token_hex(32) for _ in range(3))
    accounts = {original_token: owner, reopened_token: owner, foreign_token: str(uuid4())}
    sys.path.insert(0, str(candidate))
    from backend.app.routes.v2.workspace import FixtureStore

    with running(candidate, database, accounts, with_provider=True) as origin:
        with client(origin, original_token) as session:
            verify_session(session, consented=False)
            if workspace_browser:
                for token in (original_token, foreign_token):
                    run_workspace_browser(origin, "notice", {"owner": token},
                                          database.with_suffix(".browser.json"), None, None, None, None)
                verify_session(session, consented=True)
            else:
                # API-only protocol probe, never used to authorize the workspace browser.
                assert call(session, "POST", "session/consent", body={
                    "accepted": True, "notice_version": NOTICE_VERSION,
                }) == {"accepted": True}
            course = call(session, "POST", "courses", 201, body={"name": "Methods"})
            other_course = call(session, "POST", "courses", 201, body={"name": "Methods"})
            course_id = course["id"]
            document_id, chunk_id = str(uuid4()), str(uuid4())
            citation = {"document_id": document_id, "chunk_id": chunk_id,
                        "page_or_section": "section 3", "quote": ORIGINAL_QUOTE}
            with FixtureStore(database).connection() as connection:
                connection.execute(
                    "INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
                    (chunk_id, document_id, course_id, citation["page_or_section"], ORIGINAL_QUOTE),
                )
                if workspace_browser:
                    connection.executemany(
                        "INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
                        [(str(uuid4()), str(uuid4()), other_course["id"], "section 4",
                          f"Submit portfolio {width} on 2099-12-30.\nReview portfolio {width} in week 8.")
                         for width in (375, 1440)],
                    )
            threads_path = f"courses/{course_id}/threads"
            assert call(session, "GET", threads_path) == {"items": [], "next_cursor": None}
            first = call(session, "POST", threads_path, 201)
            second = call(session, "POST", threads_path, 201)
            assert first["course_id"] == second["course_id"] == course_id
            assert len({course_id, first["id"], second["id"]}) == 3
            assert call(session, "GET", f"courses/{other_course['id']}/threads") == {
                "items": [], "next_cursor": None,
            }
            assert {item["id"] for item in call(session, "GET", threads_path)["items"]} == {
                first["id"], second["id"],
            }
            messages_path = f"threads/{first['id']}/messages"
            source_path = f"documents/{document_id}/source"
            question = {"question": "Когда сдавать работу?", "locale": "ru"}
            send_key = str(uuid4())
            answer = call(session, "POST", messages_path, body=question, key=send_key)
            assert answer["kind"] == "grounded" and answer["locale"] == "ru"
            assert answer["citations"] == [citation]
            assert call(session, "POST", messages_path, body=question, key=send_key) == answer
            assert call(session, "GET", source_path) == citation
            assert call(session, "GET", f"threads/{second['id']}/messages") == {
                "items": [], "next_cursor": None,
            }
            if modules:
                run_node(modules, origin, original_token, "seed", database.with_suffix(".json"), course_id, citation)
            if workspace_browser:
                run_workspace_browser(origin, "send", {"owner": original_token},
                                      database.with_suffix(".browser.json"), course_id, other_course["id"],
                                      citation, captures)
    print("PASS: local grounded send, exact non-English excerpt, idempotent replay and distinct course/thread IDs", flush=True)

    if workspace_browser:
        import time
        ids = json.loads(database.with_suffix(".browser.json").read_text())
        with FixtureStore(database).connection() as db:
            for width, thread in ids.items():
                records = db.execute("SELECT payload FROM messages WHERE thread_id=? ORDER BY rowid", (thread,))
                assert [json.loads(row[0])["role"] for row in records] == ["user", "assistant"]
                assert db.execute("SELECT count(*) FROM sends WHERE thread_id=?", (thread,)).fetchone()[0] == 1
                print(f"{width}px SQLite PASS: one send, one user and one assistant", flush=True)
        # Respect the producer's four sends/minute fixture limit before provider-error checks.
        time.sleep(61)
    browser_assets = database.with_name("browser") if browser_playwright else None
    if browser_assets:
        prepare_browser_assets(browser_assets, modules)
    with running(candidate, database, accounts, with_provider=False, browser_assets=browser_assets) as origin:
        with client(origin, reopened_token) as session:
            verify_session(session, consented=True)
            messages = call(session, "GET", messages_path)["items"]
            assert len(messages) == 2
            assert messages[0]["role"] == "user" and messages[0]["text"] == question["question"]
            assert messages[1] == {**answer, "role": "assistant"}
            assert call(session, "GET", source_path) == citation
            call(session, "POST", messages_path, 503, body=question, error="provider_unavailable")
            assert call(session, "GET", messages_path)["items"] == messages
            if modules:
                run_node(modules, origin, reopened_token, "restart", database.with_suffix(".json"), course_id, citation)
            if browser_playwright:
                run_browser(browser_playwright, origin, reopened_token, database.with_suffix(".json"), citation)
            if workspace_browser:
                with client(origin, foreign_token) as foreign:
                    verify_session(foreign, consented=True)
                    call(foreign, "GET", messages_path, 404, error="resource_missing")
                    call(foreign, "GET", source_path, 404, error="resource_missing")
                    call(foreign, "GET", "admin/metrics", 403, error="admin_required")
                    call(foreign, "GET", "admin/metrics/export", 403, error="admin_required")
                run_workspace_browser(origin, "reopen", {"owner": reopened_token, "foreign": foreign_token},
                                      database.with_suffix(".browser.json"), course_id, other_course["id"],
                                      citation, captures)
                # Reproduce F11-SOURCE-01 without replacing the producer's source handler.
                with FixtureStore(database).connection() as db:
                    db.execute("INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
                               (str(UUID(int=1)), document_id, course_id, "section 1", "Introductory text."))
                assert call(session, "GET", source_path)["page_or_section"] == "section 1"
                candidates = call(session, "GET", f"courses/{course_id}/candidates")["items"]
                assert len(candidates) == 1 and candidates[0]["source"] == citation
                run_workspace_browser(origin, "sections", {"owner": reopened_token},
                                      database.with_suffix(".browser.json"), course_id, other_course["id"],
                                      citation, captures)
            assert call(session, "DELETE", f"courses/{course_id}") == {"status": "deleted"}
            call(session, "GET", source_path, 404, error="resource_missing")
            call(session, "GET", messages_path, 404, error="resource_missing")
            assert call(session, "GET", f"courses/{other_course['id']}") == other_course
            if modules:
                run_node(modules, origin, reopened_token, "removed", database.with_suffix(".json"), course_id, citation)
    print("PASS: fresh session after server restart, default provider unavailable, and cascade removed the excerpt and thread", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--frontend-client", type=Path)
    parser.add_argument("--workspace-transport", type=Path)
    parser.add_argument("--browser-playwright", type=Path,
                        help="Optional local Playwright index.mjs, with Chromium already installed")
    parser.add_argument("--workspace-browser", action="store_true",
                        help="Drive the combined FINAL-10/FINAL-12 /app routes over loopback on port 5218")
    parser.add_argument("--captures", type=Path, help="Optional output directory for workspace browser captures")
    args = parser.parse_args()
    candidate = args.candidate_root.resolve(strict=True)
    if (candidate / "backend" / ".env").exists():
        parser.error("Use a clean candidate checkout without backend/.env")
    if bool(args.frontend_client) != bool(args.workspace_transport):
        parser.error("--frontend-client and --workspace-transport must be supplied together")
    if args.browser_playwright and not args.frontend_client:
        parser.error("--browser-playwright requires both frontend module paths")
    if args.workspace_browser and args.frontend_client:
        parser.error("--workspace-browser runs separately from the earlier adapter probe to respect fixture limits")
    if args.workspace_browser:
        os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    modules = None
    if args.frontend_client:
        modules = (args.frontend_client.resolve(strict=True), args.workspace_transport.resolve(strict=True))
    with TemporaryDirectory(prefix="chat-fixture-", dir=Path(__file__).resolve().parent) as private:
        playwright = args.browser_playwright.resolve(strict=True) if args.browser_playwright else None
        exercise(candidate, Path(private) / "workspace.sqlite", modules, playwright, args.workspace_browser,
                 args.captures.resolve() if args.captures else None)


if __name__ == "__main__":
    main()
