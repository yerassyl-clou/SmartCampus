"""Live names only. Do not put resolved values in mutation receipts or exports."""
from unicodedata import category

from fastapi import HTTPException


def clean_name(value):
    if any(category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in value):
        return None
    return value.strip() or None


def names(db, ids, snapshot=None):
    rows = db.execute("""
        SELECT account_id::text, manual_name, google_name
        FROM smartcampus_private.profile_names(%s::uuid[], %s)
    """, (ids, snapshot)).fetchall()
    result = {}
    for row in rows:
        manual = row["manual_name"]
        google = clean_name(row["google_name"] or "")
        result[row["account_id"]] = {
            "display_name": manual or google or "Студент",
            "name_source": "manual" if manual else "google" if google else "default",
        }
    return result


def owner_name(db, actor):
    result = names(db, [actor]).get(str(actor))
    if not result:
        raise HTTPException(403, "workspace_denied")
    return result
