"""The supporter's side (docs/api-contract.md 3.8).

- `GET /api/supporter/students`: students with an active share, each with only the scopes they
  shared. Does not write to the view log (the supporter has not opened anyone's summary yet).
- `GET /api/supporter/students/{id}/summary`: class labels, the next three weeks, the brief, and
  grades only when `grades` is shared. **Every call adds a "viewed" row** to the student's log.
- `POST /api/supporter/students/{id}/notes`: `{ text }`, 1 to 500 characters. The note shows up in
  the student's Notifications under Updates ("Kelly Brooks left you a note").

A student who has not shared with this supporter, or who stopped sharing, is a 404, the same as a
student who does not exist. Students and admins get 403 `wrong_role`. Supporters can change
nothing but their own notes.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy.orm import Session

from app.auth import ratelimit
from app.auth.dependencies import require_role
from app.builders.sharing import NOTE_MAX, parse_id, roster_view, summary_view
from app.db import get_db
from app.errors import ApiError
from app.models import DecisionCard, Share, SupporterNote, User, ViewLogEntry, repo

router = APIRouter(prefix="/supporter", tags=["supporter"])

Supporter = Annotated[User, Depends(require_role("supporter"))]
Db = Annotated[Session, Depends(get_db)]


class NoteBody(BaseModel):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NOTE_MAX)
    ]


def _shared(supporter: User, db: Session, student_ref: str) -> tuple[User, Share]:
    number = parse_id(student_ref, "st")
    share = None if number is None else repo.get_active_share(supporter.id, db, number)
    student = None if share is None else db.get(User, share.student_id)
    if share is None or student is None:
        raise ApiError(404, "not_found", "We couldn't find that.")
    return student, share


@router.get("/students")
def get_roster(request: Request, user: Supporter, db: Db) -> dict:
    return roster_view(user, db, request.app.state.settings.today)


@router.get("/students/{student_id}/summary")
def get_summary(student_id: str, request: Request, user: Supporter, db: Db) -> dict:
    student, share = _shared(user, db, student_id)
    view = summary_view(student, share, db, request.app.state.settings.today)
    db.add(ViewLogEntry(share_id=share.id, event="viewed"))
    db.commit()
    return view


@router.post("/students/{student_id}/notes", status_code=201)
def leave_note(student_id: str, body: NoteBody, request: Request, user: Supporter, db: Db) -> dict:
    student, share = _shared(user, db, student_id)
    request.app.state.rate_limiter.hit(ratelimit.NOTES_PER_USER, str(user.id))
    db.add(SupporterNote(share_id=share.id, text=body.text))
    # The student reads it as an update card. The text is the supporter's own words: it is shown
    # as the card's explanation and is not model text.
    db.add(
        DecisionCard(
            user_id=student.id,
            kind="update",
            state="applied",
            title=f"{user.name} left you a note",
            explanation_text=body.text,
            explanation_state="ai",
            numbers_checked=False,
        )
    )
    db.commit()
    return {"ok": True}
