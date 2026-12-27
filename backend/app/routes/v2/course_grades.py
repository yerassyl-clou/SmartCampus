"""Course-local grade draft and deterministic suggestions (opt-in only)."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ...auth_v2 import require_actor
from ...data import course_grades_pg as grades, workspace_pg as pg
from ...services.course_grade_draft import SaveGradeDraft
from .workspace import Key, response

router = APIRouter()


@router.get("/courses/{course}/grades")
def grade_draft(course: UUID, request: Request, actor=Depends(require_actor)):
    with pg.transaction(actor) as db:
        return response(request, grades.get(db, actor, course))


@router.put("/courses/{course}/grades")
def save_grade_draft(course: UUID, body: SaveGradeDraft, request: Request,
                     key: Key, actor=Depends(require_actor)):
    # Key follows the existing workspace transport. Revision + same-body retry
    # provides an idempotent PUT without putting grade hashes or data in the
    # shared activity/operation receipts.
    with pg.transaction(actor) as db:
        return response(request, grades.put(db, actor, course, body))


@router.get("/courses/{course}/grades/suggestions")
def suggestions(course: UUID, document_id: UUID, request: Request,
                locale: Literal["en", "ru", "kk"] = "en", actor=Depends(require_actor)):
    # Source labels are retained in their original language. Locale is used by
    # the UI for local controls/status; no translation or external inference.
    with pg.transaction(actor) as db:
        return response(request, grades.suggestions(db, actor, course, document_id))
