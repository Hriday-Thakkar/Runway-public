"""Study blocks the student adds or removes in Study Buddy, saved as a new plan version.

Plain code, no model. The rules are in `app.engines.planedit` (`remove_blocks`, `add_block`); this
module reads the current plan, applies one edit, refuses anything that adds a planner-rule
violation, saves the next version like Skip and Move do (`store.copy_version`), and writes the
item's study minutes to `assessments.plan_minutes` so a later re-plan keeps the change.

`Applied.undo` is the request that puts the change back (Remove's undo adds the sessions again,
Add's undo removes them), so Undo goes through the same checks as the change itself.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from sqlalchemy.orm import Session

from app.agents.strategies import violations
from app.engines import planedit
from app.engines.plantypes import Plan
from app.errors import ApiError
from app.models import Assessment, PlanBlock, PlanVersion, User, repo
from app.pipeline import store
from app.pipeline.timeutil import to_local, zone_for

NOT_FOUND = ("not_found", "That study block isn't in your plan any more.")
MAX_BLOCKS = 10


@dataclass(frozen=True)
class Applied:
    note: str
    version_no: int
    undo: list[dict[str, Any]]  # request bodies for the same apply route, in order


def _current(db: Session, user: User) -> tuple[PlanVersion, Plan]:
    current = store.lock_current_version(db, user.id)
    if current is None or not current.snapshot:
        raise ApiError(409, "not_restorable", "That plan can't be edited: no plan was saved.")
    try:
        return current, Plan.from_dict(current.snapshot)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ApiError(
            409, "not_restorable", "That plan can't be edited: it was not saved whole."
        ) from None


def _context(db: Session, user: User, now: datetime):
    zone = zone_for(user.timezone)
    local_now = to_local(now, zone)
    inputs = store.planner_inputs_for(user.id, db, zone)
    dues = {a.id: a.due for a in inputs.assessments}
    return zone, local_now, inputs, dues


def _save(
    db: Session,
    user: User,
    current: PlanVersion,
    inputs,
    local_now: datetime,
    edit: planedit.Edit,
    *,
    now: datetime,
) -> PlanVersion:
    """Refuse an edit that adds a planner-rule violation, then save it as the next version and
    remember the item's study minutes."""
    base = Plan.from_dict(current.snapshot)
    before = set(violations(base, inputs, local_now))
    added = [v for v in violations(edit.plan, inputs, local_now) if v not in before]
    if added:
        raise ApiError(409, "slot_unavailable", "That change doesn't fit the plan's rules.")
    gone = {b.id for b in edit.removed}
    row = store.copy_version(
        db, user.id, current, reason=edit.note, now=now, snapshot=edit.plan.to_dict(), drop=gone
    )
    courses = {c.key: c.id for c in repo.list_courses(user.id, db)}
    for block in edit.added:
        db.add(
            PlanBlock(
                user_id=user.id,
                plan_version_id=row.id,
                block_key=block.id,
                course_id=courses.get(block.class_key),
                assessment_id=int(block.assessment_id),
                title=block.title,
                starts_at=block.start,
                ends_at=block.end,
                why_text=block.why,
                done=False,
            )
        )
    for assessment_id, minutes in edit.plan_minutes.items():
        assessment = repo.get_owned(user.id, db, Assessment, int(assessment_id))
        if assessment is not None:
            assessment.plan_minutes = minutes
    db.flush()
    return row


def remove(db: Session, user: User, block_ids: list[str], *, now: datetime) -> Applied:
    if not block_ids or len(block_ids) > MAX_BLOCKS:
        raise ApiError(
            400, "validation_failed", "Pick up to ten study blocks.", fields=["blockIds"]
        )
    current, plan = _current(db, user)
    _, local_now, inputs, _ = _context(db, user, now)
    try:
        edit = planedit.remove_blocks(plan, block_ids)
    except planedit.BlockNotFound:
        raise ApiError(404, *NOT_FOUND) from None
    except planedit.BlockDone:
        raise ApiError(409, "block_done", "That block is already done.") from None
    row = _save(db, user, current, inputs, local_now, edit, now=now)
    undo = [
        {
            "kind": "add_block",
            "assessmentId": b.assessment_id,
            "start": b.start.isoformat(),
            "minutes": b.minutes,
        }
        for b in edit.removed
    ]
    return Applied(edit.note, row.version_no, undo)


def add(
    db: Session, user: User, assessment_id: int, start: datetime, minutes: int, *, now: datetime
) -> Applied:
    if start.tzinfo is None:
        raise ApiError(400, "validation_failed", "Give the start time.", fields=["start"])
    current, plan = _current(db, user)
    zone, local_now, inputs, dues = _context(db, user, now)
    if repo.get_owned(user.id, db, Assessment, assessment_id) is None:
        raise ApiError(404, "not_found", "That item isn't in your plan.")
    local = start.astimezone(zone)
    try:
        edit = planedit.add_block(
            plan,
            str(assessment_id),
            local.date(),
            minutes,
            start_time=local.timetz().replace(tzinfo=None),
            now=local_now,
            events=inputs.events,
            dues=dues,
        )
    except planedit.MoveRejected as exc:
        raise ApiError(409, "slot_unavailable", str(exc)) from None
    row = _save(db, user, current, inputs, local_now, edit, now=now)
    return Applied(
        edit.note,
        row.version_no,
        [{"kind": "remove_blocks", "blockIds": [b.id for b in edit.added]}],
    )


def try_place(
    db: Session,
    user: User,
    assessment_id: int,
    day: date,
    minutes: int,
    at: time | None,
    *,
    now: datetime,
) -> tuple[datetime | None, str]:
    """Dry run for the proposal: where would this session go? `(start, "")` or `(None, reason)`.
    Writes nothing."""
    zone = zone_for(user.timezone)
    local_now = to_local(now, zone)
    current = repo.current_plan_version(user.id, db)
    if current is None or not current.snapshot:
        return None, "Runway has no plan for you yet."
    plan = Plan.from_dict(current.snapshot)
    inputs = store.planner_inputs_for(user.id, db, zone)
    dues: Mapping[str, datetime] = {a.id: a.due for a in inputs.assessments}
    try:
        edit = planedit.add_block(
            plan, str(assessment_id), day, minutes, start_time=at, now=local_now,
            events=inputs.events, dues=dues,
        )  # fmt: skip
    except planedit.MoveRejected as exc:
        return None, str(exc)
    return edit.added[0].start, ""


__all__ = ["Applied", "add", "remove", "try_place"]
