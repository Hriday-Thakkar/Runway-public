"""Plan edits that need the planner (docs/api-contract.md 3.4): skip, move, free slots, preview.

- `POST /api/plan/blocks/{id}/skip` (student, CSRF): "Skip and re-plan". The session moves quietly
  to the next free slot before it is due, or is dropped (and listed as cut) when there is none.
  Saves a new plan version and answers `{ "plan": <this week>, "planVersion": "v16" }`. A done
  block is `409 block_done`.
- `POST /api/plan/blocks/{id}/move` (student, CSRF): `{ "startsAt": "2026-12-03T14:00:00-06:00" }`.
  Same length, saved as a new version. `409 slot_unavailable` (with a plain-words message) when the
  time passed, is off the quarter hour, is outside the day, ends after the due time, overlaps
  another block or event, or is over the day's study cap.
- `GET /api/plan/free-slots?week=` (student): open gaps of an hour or more, for "Add time back".
- `POST /api/plan/glance/preview` (student, CSRF): `{ "week", "confidenceOverrides": {"ENGL":
  "Strong"} }` answers the glance as if those labels were true. Writes nothing.

Everything is the signed-in student's: another student's block id is a 404, like a missing one.
Calling skip again for a block that was already dropped answers 200 with the current plan; a block
that is only moved can be skipped again (it moves again). No model is called: the planner is code.
The rules are in `app.engines.planedit`; the saved copy is `app.pipeline.store.copy_version`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.strategies import violations
from app.auth.dependencies import require_role
from app.builders.glance import glance_view
from app.builders.plan import plan_view
from app.builders.student import load_student, monday_of
from app.db import get_db
from app.engines import planedit
from app.engines.confidence import LABELS
from app.engines.plantypes import EMPTY_PLAN, Plan
from app.errors import ApiError
from app.models import PlanBlock, User
from app.pipeline import store
from app.pipeline.timeutil import to_local, zone_for
from app.routers.decisions import clock
from app.routers.read import _week

router = APIRouter(tags=["plan"])

Student = Annotated[User, Depends(require_role("student"))]
Db = Annotated[Session, Depends(get_db)]
Now = Annotated[datetime, Depends(clock)]
BLOCK_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# The contract's form: `2026-12-03T14:00:00-06:00` (seconds optional, `Z` allowed), nothing looser.
STARTS_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:\d{2})$")
MIN_YEAR, MAX_YEAR = 2000, 2100


class MoveBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    startsAt: Annotated[str, Field(max_length=40)]  # noqa: N815 (the contract's name)


class PreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    week: Annotated[str, Field(max_length=10)]
    confidenceOverrides: Annotated[dict[str, str], Field(max_length=50)]  # noqa: N815


def _starts_at(text: str) -> datetime:
    """The chosen start, with its zone (`2026-12-03T14:00:00-06:00`); anything else is a 400."""
    try:
        if not STARTS_AT.match(text):
            raise ValueError(text)
        moment = datetime.fromisoformat(text)
        if moment.utcoffset() is None or not MIN_YEAR <= moment.astimezone(UTC).year <= MAX_YEAR:
            raise ValueError(text)
        return moment
    except (ValueError, OverflowError):
        raise ApiError(
            400, "validation_failed", "That request wasn't valid.", fields=["startsAt"]
        ) from None


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "We couldn't find that.")


def _conflict() -> ApiError:
    return ApiError(
        409, "plan_conflict", "Your plan changed while you were looking. Reload to see the latest."
    )


def _answer(request: Request, user: User, db: Session) -> dict[str, Any]:
    data = load_student(user, db, request.app.state.settings.today)
    plan = data.plan
    return {
        "plan": plan_view(data, monday_of(data.today)),
        "planVersion": f"v{plan.version_no}" if plan else "v0",
    }


def _save_edit(
    db: Session,
    user: User,
    block_id: str,
    now: datetime,
    edit_with: Callable[[Plan, datetime, Mapping[str, datetime]], planedit.Edit],
    *,
    repeat_ok: bool,
) -> None:
    """Apply one edit to the current plan and save it as the next version (caller commits)."""
    if not BLOCK_ID.match(block_id):
        raise _not_found()
    current = store.lock_current_version(db, user.id)
    if current is None:
        raise _not_found()
    row = db.scalar(
        select(PlanBlock).where(
            PlanBlock.user_id == user.id,
            PlanBlock.plan_version_id == current.id,
            PlanBlock.block_key == block_id,
        )
    )
    if row is None:
        # Not in the plan now. If an earlier version had it, a skip already dropped it: the same
        # answer again. Anything else (also another student's block) is not found.
        known = db.scalar(
            select(PlanBlock.id).where(
                PlanBlock.user_id == user.id, PlanBlock.block_key == block_id
            )
        )
        if known is None or not repeat_ok:
            raise _not_found()
        return
    if not current.snapshot:
        raise ApiError(409, "not_restorable", "That plan can't be edited: no plan was saved.")
    try:
        base = Plan.from_dict(current.snapshot)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ApiError(
            409, "not_restorable", "That plan can't be edited: it was not saved whole."
        ) from None
    zone = zone_for(user.timezone)
    local_now = to_local(now, zone)
    inputs = store.planner_inputs_for(user.id, db, zone)
    dues = {a.id: a.due for a in inputs.assessments}  # the real dates, not the plan's copies
    try:
        edit = edit_with(base, local_now, dues)
    except planedit.BlockNotFound:
        raise _conflict() from None
    except planedit.BlockDone:
        raise ApiError(409, "block_done", "That block is already done.") from None
    except planedit.MoveRejected as exc:
        raise ApiError(409, "slot_unavailable", str(exc)) from None
    if not edit.changed:
        return
    # The planner's hard rules, on top of the engine's own care: refuse any edit that adds a
    # problem the plan did not already have.
    before = set(violations(base, inputs, local_now))
    added = [v for v in violations(edit.plan, inputs, local_now) if v not in before]
    if added:
        raise ApiError(409, "slot_unavailable", "That change doesn't fit the plan's rules.")
    placed = edit.plan.block(block_id)
    try:
        store.copy_version(
            db,
            user.id,
            current,
            reason=edit.note,
            now=now,
            snapshot=edit.plan.to_dict(),
            changes={}
            if placed is None
            else {
                block_id: {
                    "starts_at": placed.start,
                    "ends_at": placed.end,
                    "why_text": placed.why,
                }
            },
            drop=() if placed is not None else (block_id,),
        )
    except store.NoSnapshotError:  # pragma: no cover - checked above
        raise _conflict() from None


def _write(
    request: Request,
    user: User,
    db: Session,
    block_id: str,
    now: datetime,
    edit_with: Callable[[Plan, datetime, Mapping[str, datetime]], planedit.Edit],
    *,
    repeat_ok: bool,
) -> dict[str, Any]:
    """One edit, committed. If another request took the next version number first (the unique
    `(user_id, version_no)`), nothing of ours was written: try once more on the new plan."""
    for attempt in (1, 2):
        try:
            _save_edit(db, user, block_id, now, edit_with, repeat_ok=repeat_ok)
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            if attempt == 2:
                raise _conflict() from None
        except Exception:
            db.rollback()
            raise
    return _answer(request, user, db)


@router.post("/plan/blocks/{block_id}/skip")
def skip_block(block_id: str, request: Request, user: Student, db: Db, now: Now) -> dict:
    return _write(
        request,
        user,
        db,
        block_id,
        now,
        lambda plan, local_now, dues: planedit.skip_block(plan, block_id, now=local_now, dues=dues),
        repeat_ok=True,  # a block an earlier skip dropped: the same answer again
    )


@router.post("/plan/blocks/{block_id}/move")
def move_block(
    block_id: str, body: MoveBody, request: Request, user: Student, db: Db, now: Now
) -> dict:
    start = _starts_at(body.startsAt)
    return _write(
        request,
        user,
        db,
        block_id,
        now,
        lambda plan, local_now, dues: planedit.move_block(
            plan, block_id, start, now=local_now, dues=dues
        ),
        repeat_ok=False,
    )


@router.get("/plan/free-slots")
def get_free_slots(
    request: Request,
    user: Student,
    db: Db,
    now: Now,
    week: Annotated[str | None, Query(max_length=10)] = None,
) -> dict:
    data = load_student(user, db, request.app.state.settings.today)
    start: date = _week(week, monday_of(data.today))
    plan = EMPTY_PLAN
    if data.plan is not None:  # a plan that cannot be read is not an empty one
        try:
            plan = Plan.from_dict(data.plan.snapshot or {})
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ApiError(
                409, "not_restorable", "That plan can't be read: it was not saved whole."
            ) from None
    local_now = to_local(now, data.zone)
    slots = planedit.free_slots(plan, start, now=local_now)
    return {
        "weekStart": start.isoformat(),
        "slots": [
            {
                "startsAt": a.isoformat(timespec="seconds"),
                "endsAt": b.isoformat(timespec="seconds"),
                "hours": round((b - a).total_seconds() / 3600, 2),
            }
            for a, b in slots
        ],
    }


@router.post("/plan/glance/preview")
def preview_glance(body: PreviewBody, request: Request, user: Student, db: Db) -> dict:
    """The glance with the student's what-if labels. It reads and never writes."""
    data = load_student(user, db, request.app.state.settings.today)
    keys = {cd.course.key for cd in data.courses}
    if any(k not in keys or v not in LABELS for k, v in body.confidenceOverrides.items()):
        raise ApiError(
            400,
            "validation_failed",
            "That request wasn't valid.",
            fields=["confidenceOverrides"],
        )
    start = _week(body.week, monday_of(data.today))
    return glance_view(data, start, body.confidenceOverrides)


__all__ = ["router"]
