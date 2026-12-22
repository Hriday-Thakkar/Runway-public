"""Decision cards the student can act on (docs/api-contract.md section 3.5).

- `GET /api/decisions/{id}`: one card.
- `POST /api/decisions/{id}/undo`: undo the plan change, keep the new date.
- `POST /api/decisions/{id}/redo`: redo whatever was undone or reverted.
- `POST /api/decisions/{id}/revert-date`: body `{"confirm": true}`; undo the date too.
- `POST /api/decisions/{id}/answer`: body `{"answer": "yes" | "no"}`; again to change the answer.

Student role only. Every query is scoped to the signed-in student; another student's card is a 404
exactly like a missing one. Nothing here calls a model, so the buttons work when the AI is down.
The rules (state machine, stale plans, what is copied) are in `app.pipeline.decisions`; the card
JSON is built by `app.builders.cards.card_view`, the same builder `GET /api/notifications` uses.
The POST routes answer `{"card": {...}, "planVersion": "v16"}` (`planVersion` is the current one).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.builders.cards import card_view
from app.builders.student import load_student
from app.db import get_db
from app.errors import ApiError
from app.models import DecisionCard, User
from app.pipeline import decisions

router = APIRouter(tags=["decisions"])

Student = Annotated[User, Depends(require_role("student"))]
Db = Annotated[Session, Depends(get_db)]


def clock(request: Request) -> datetime:
    """The moment actions happen. With the date pinned for the demo (`RUNWAY_TODAY`) it is noon UTC
    that day, so a re-plan does not treat the pinned week as already past; tests override this."""
    today = request.app.state.settings.today
    if today is None:
        return datetime.now(UTC)
    return datetime.combine(today, time(12, 0), tzinfo=UTC)


Now = Annotated[datetime, Depends(clock)]


class RevertBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: StrictBool


class AnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    answer: Literal["yes", "no"]


def _view(request: Request, user: User, db: Session, card_id: int) -> dict:
    """The card as the contract shows it, read fresh after a commit."""
    data = load_student(user, db, request.app.state.settings.today)
    card = next(c for c in data.cards if c.id == card_id)
    return card_view(data, card)


def _act(
    request: Request,
    user: User,
    db: Session,
    action: Callable[[], DecisionCard],
) -> dict:
    """Run `action` and commit. If another request took the next plan version number first (the
    unique `(user_id, version_no)`), nothing of ours was written: run it once more against the
    new state, which makes it a no-op or a clean `plan_conflict`."""
    for attempt in (1, 2):
        try:
            card = action()
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            if attempt == 2:
                raise decisions.conflict() from None
        except ApiError as exc:
            db.rollback()
            # A first-try conflict may only mean a request that ran just before us did the same
            # thing: run once more against the new state (then it is a 200 or a real 409).
            if attempt == 2 or exc.code != "plan_conflict":
                raise
        except Exception:
            db.rollback()
            raise
    return {
        "card": _view(request, user, db, card.id),
        "planVersion": decisions.current_label(db, user.id),
    }


@router.get("/decisions/{card_id}")
def get_decision(card_id: str, request: Request, user: Student, db: Db) -> dict:
    card = decisions.get_card(db, user.id, card_id)
    return _view(request, user, db, card.id)


@router.post("/decisions/{card_id}/undo")
def post_undo(card_id: str, request: Request, user: Student, db: Db, now: Now) -> dict:
    return _act(request, user, db, lambda: decisions.undo(db, user.id, card_id, now=now))


@router.post("/decisions/{card_id}/redo")
def post_redo(card_id: str, request: Request, user: Student, db: Db, now: Now) -> dict:
    return _act(request, user, db, lambda: decisions.redo(db, user.id, card_id, now=now))


@router.post("/decisions/{card_id}/revert-date")
def post_revert_date(
    card_id: str, body: RevertBody, request: Request, user: Student, db: Db, now: Now
) -> dict:
    if body.confirm is not True:
        raise ApiError(
            400, "validation_failed", "Please confirm to revert the date.", fields=["confirm"]
        )
    return _act(request, user, db, lambda: decisions.revert_date(db, user.id, card_id, now=now))


@router.post("/decisions/{card_id}/answer")
def post_answer(
    card_id: str, body: AnswerBody, request: Request, user: Student, db: Db, now: Now
) -> dict:
    return _act(
        request,
        user,
        db,
        lambda: decisions.answer(db, user.id, card_id, body.answer, now=now),
    )


__all__ = ["router"]
