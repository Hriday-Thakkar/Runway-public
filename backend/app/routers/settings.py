"""Settings and your data (docs/api-contract.md 3.7).

- `GET /api/settings` (student): autonomy, backdrop, the Canvas connection and what is stored.
- `PATCH /api/settings` (student): any subset of `{ autonomy, plainBackdrop, canvasFiles,
  maxFileMb }`; returns the whole object. `canvasFiles` is `"syllabus"` or `"course_files"`;
  switching back to `"syllabus"` deletes the text Runway kept from course files. `maxFileMb` is 2, 5
  or 10. An unknown field or a wrong type is 400 `validation_failed` naming the field.
- `POST /api/notifications/{id}/read` (student): a card leaves Needs you for Updates.

- `GET /api/data/export` (student): everything Runway stores for this student, as one JSON file.
  Credentials (password and token hashes) are left out; see `app/builders/data.py`.
- `POST /api/data/delete` (student): body exactly `{ "confirm": "DELETE" }`. Removes the student
  and every row that belongs to them (the database cascades from the user row: Canvas data, plans,
  cards, runs, devices, sessions, and their shares with the view log and notes), then ends the
  session. Supporter accounts stay; only what they shared about this student goes. It cannot be
  undone.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.auth.sessions import clear_session_cookie
from app.builders.data import export_student
from app.builders.settings import settings_view
from app.db import get_db
from app.errors import ApiError
from app.models import CourseFile, User
from app.models.types import utcnow
from app.pipeline import decisions

router = APIRouter(tags=["settings"])

Student = Annotated[User, Depends(require_role("student"))]
Db = Annotated[Session, Depends(get_db)]


class SettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    # `null` is not a choice: it is rejected below, so a client cannot clear a setting.
    autonomy: Literal["ask_first", "do_and_tell"] | None = None
    plainBackdrop: StrictBool | None = None  # noqa: N815 (the contract's name)
    canvasFiles: Literal["syllabus", "course_files"] | None = None  # noqa: N815
    maxFileMb: Literal[2, 5, 10] | None = None  # noqa: N815


class DeleteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: str


@router.get("/settings")
def get_settings(user: Student, db: Db) -> dict:
    return settings_view(user, db)


@router.patch("/settings")
def patch_settings(body: SettingsBody, user: Student, db: Db) -> dict:
    for name in ("autonomy", "plainBackdrop", "canvasFiles", "maxFileMb"):
        if name in body.model_fields_set and getattr(body, name) is None:
            raise ApiError(400, "validation_failed", "That request wasn't valid.", fields=[name])
    if body.autonomy is not None:
        user.autonomy = body.autonomy
    if body.plainBackdrop is not None:
        user.plain_backdrop = body.plainBackdrop
    if body.canvasFiles is not None:
        if body.canvasFiles == "syllabus" and user.canvas_files != "syllabus":
            # Back to syllabus only: keep no text from the other course files.
            db.execute(update(CourseFile).where(CourseFile.user_id == user.id).values(text=None))
        user.canvas_files = body.canvasFiles
    if body.maxFileMb is not None:
        user.max_file_mb = body.maxFileMb
    db.commit()
    return settings_view(user, db)


@router.post("/notifications/{card_id}/read")
def read_notification(card_id: str, user: Student, db: Db) -> dict:
    card = decisions.get_card(db, user.id, card_id)
    if card.read_at is None:
        card.read_at = utcnow()
        db.commit()
    return {"ok": True}


@router.get("/data/export")
def export_data(user: Student, db: Db) -> JSONResponse:
    return JSONResponse(
        export_student(user.id, db),
        headers={
            "Content-Disposition": 'attachment; filename="runway-export.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/data/delete")
def delete_data(
    body: DeleteBody, request: Request, response: Response, user: Student, db: Db
) -> dict:
    if body.confirm != "DELETE":
        raise ApiError(400, "validation_failed", "That request wasn't valid.", fields=["confirm"])
    # A core statement, so the database does the cascade (the ORM would load every row first).
    db.execute(delete(User).where(User.id == user.id))
    db.commit()
    clear_session_cookie(response, secure=request.app.state.settings.cookie_secure)
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}
