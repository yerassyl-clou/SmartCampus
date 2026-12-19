import sqlite3
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.app.data import workspace_pg
from backend.app.routes.v2.workspace import FixtureStore, format_deadline


def test_reopen_legacy_deadlines(tmp_path):
    path = tmp_path / "legacy.sqlite"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE deadlines(id TEXT PRIMARY KEY,course_id TEXT,title TEXT,date TEXT,
                               completed INTEGER NOT NULL DEFAULT 0);
        INSERT INTO deadlines VALUES ('a','course','Read','2026-12-01',1);
    """)
    db.close()
    FixtureStore(path)
    with FixtureStore(path).connection() as db:
        row = db.execute("SELECT * FROM deadlines").fetchone()
        assert row["origin"] == "manual"
        assert format_deadline(row)["state"] == "completed"
        db.execute("UPDATE deadlines SET origin='document'")
    with FixtureStore(path).connection() as db:
        assert format_deadline(db.execute("SELECT * FROM deadlines").fetchone())["origin"] == "document"


def test_receipt_scope_and_conflict():
    class Receipts:
        rows = {}

        def execute(self, sql, params):
            actor, key, *data = params
            if data:
                import json
                self.rows[actor, key] = dict(fingerprint=data[0], result=json.loads(data[1]))
            return SimpleNamespace(fetchone=lambda: self.rows.get((actor, key)))

    db = Receipts()
    request = SimpleNamespace(method="POST", url=SimpleNamespace(path="/courses"))
    key = uuid4()

    def create(actor, name):
        return workspace_pg.mutate(db, request, actor, key, {"name": name}, lambda: {"id": str(uuid4())})

    first = create("owner", "Math")
    assert create("owner", "Math") == first
    assert create("second", "Math") != first
    with pytest.raises(HTTPException) as exc:
        create("owner", "History")
    assert exc.value.status_code == 409
