"""Study Buddy: the student tells Runway, in their own words, that an item it read from Canvas was
cancelled, is only a placeholder, moved or is done, or asks for study blocks to be removed or added.

- `POST /api/buddy/corrections`: body `{"text": "..."}`. The model reads which of the student's own
  items is meant (`app.ai.corrections`); code checks it. Answers `{"reply", "proposals"}` and
  changes nothing. `503 ai_unavailable` when the model cannot be reached.
- `POST /api/buddy/corrections/apply`: body `{"assessmentId", "kind", "newDue", "said"}`. Plain
  code, no model: checks the item again and applies it as an ordinary change card (Undo, Redo and
  Revert work as for an announcement). Answers `{"card", "planVersion"}` like the decision routes.

- `POST /api/buddy/blocks/apply`: body `{"kind": "remove_blocks", "blockIds": [...]}` or
  `{"kind": "add_block", "assessmentId", "start", "minutes"}`. Plain code: checks the planner's
  rules again and saves a new plan version. Answers `{"note", "planVersion", "undo"}`; `undo` is
  the list of bodies that put it back (post them to this same route, in order).

Student role only, scoped to the signed-in student; another student's item is a 404. Messages are
not stored or logged; an applied change keeps the student's sentence as the card's quote.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.ai import corrections
from app.ai.llm import LLMError, get_gateway
from app.auth import ratelimit
from app.engines.plantypes import Plan
from app.errors import ApiError
from app.models import repo
from app.pipeline import blockedits, decisions
from app.pipeline.context import CANCELLED
from app.pipeline.timeutil import to_local, zone_for
from app.routers.decisions import Db, Now, Student, _act

logger = logging.getLogger(__name__)
router = APIRouter(tags=["buddy"])

UNAVAILABLE = "Study Buddy needs a moment. Try again shortly."
LOOK_BACK = timedelta(days=14)  # items due longer ago than this are not offered


class MessageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=corrections.MAX_MESSAGE_CHARS)


class ApplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessmentId: str = Field(pattern=r"^[1-9][0-9]{0,17}$")  # noqa: N815 - contract names
    kind: Literal["cancellation", "date_change", "completion"]
    newDue: datetime | None = None  # noqa: N815
    said: str = Field(default="", max_length=corrections.MAX_MESSAGE_CHARS)


class BlocksBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["remove_blocks", "add_block"]
    blockIds: list[str] = Field(default_factory=list, max_length=blockedits.MAX_BLOCKS)  # noqa: N815
    assessmentId: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,17}$")  # noqa: N815
    start: datetime | None = None
    minutes: int | None = Field(default=None, ge=15, le=corrections.MAX_ADD_MINUTES)


def _items(user_id: int, db, zone, now: datetime) -> list[corrections.Item]:
    """The student's own items Runway could change: not cancelled, not long past."""
    out = []
    for course in repo.list_courses(user_id, db):
        for a in repo.list_assessments(user_id, db, course.id):
            if a.status == CANCELLED or (a.due_at is not None and a.due_at < now - LOOK_BACK):
                continue
            due = None if a.due_at is None else to_local(a.due_at, zone)
            out.append(corrections.Item(a.id, course.key, course.code, a.name, a.type, due))
    return out


def _plan_access(user_id: int, db, zone, now: datetime, place) -> corrections.PlanAccess:
    """The student's open study blocks and planned items, read-only, and the dry-run `place`."""
    current = repo.current_plan_version(user_id, db)
    if current is None:
        return corrections.PlanAccess((), frozenset(), place)
    courses = {c.id: c for c in repo.list_courses(user_id, db)}
    blocks = []
    for row in repo.list_plan_blocks(user_id, db, current.id):
        course = courses.get(row.course_id) if row.course_id is not None else None
        if row.done or row.assessment_id is None or course is None or row.starts_at < now:
            continue
        blocks.append(
            corrections.BlockInfo(
                row.block_key,
                row.assessment_id,
                course.key,
                course.code,
                row.title,
                to_local(row.starts_at, zone),
                to_local(row.ends_at, zone),
            )
        )
    planned: set[int] = set()
    try:
        plan = Plan.from_dict(current.snapshot) if current.snapshot else None
    except (ValueError, KeyError, TypeError, AttributeError):
        plan = None
    for item in () if plan is None else plan.items:
        if item.assessment_id.isdigit():
            planned.add(int(item.assessment_id))
    return corrections.PlanAccess(tuple(blocks), frozenset(planned), place)


def _proposal_view(p: corrections.Proposal) -> dict:
    item = p.item
    first = p.blocks[0] if p.blocks else None
    return {
        "assessmentId": str(item.id if item is not None else first.assessment_id),
        "classKey": item.class_key if item is not None else first.class_key,
        "item": item.label if item is not None else f"{first.course_code} study blocks",
        "kind": p.kind,
        "placeholder": p.placeholder,
        "dueAt": None if item is None or item.due is None else item.due.isoformat(),
        "newDue": None if p.new_due is None else p.new_due.isoformat(),
        "blocks": [
            {"id": b.id, "start": b.start.isoformat(), "end": b.end.isoformat()} for b in p.blocks
        ],
        "start": None if p.start is None else p.start.isoformat(),
        "minutes": p.minutes,
    }


@router.post("/buddy/corrections")
def post_message(body: MessageBody, request: Request, user: Student, db: Db, now: Now) -> dict:
    request.app.state.rate_limiter.hit(ratelimit.BUDDY_PER_USER, str(user.id))
    if not body.text.strip():
        raise ApiError(400, "validation_failed", "Write a message first.", fields=["text"])
    zone = zone_for(user.timezone)
    items = _items(user.id, db, zone, now)

    def place(assessment_id: int, day: date, minutes: int, at: time | None):
        return blockedits.try_place(db, user, assessment_id, day, minutes, at, now=now)

    plan = _plan_access(user.id, db, zone, now, place)
    db.rollback()  # no transaction held while the model works
    try:
        reading = corrections.read_correction(
            get_gateway(),
            body.text,
            items,
            today=to_local(now, zone).date(),
            zone=zone,
            plan=plan,
        )
    except LLMError as exc:
        logger.warning("study buddy unavailable (%s)", exc.kind.value)
        raise ApiError(503, "ai_unavailable", UNAVAILABLE) from None
    except Exception as exc:  # noqa: BLE001 - never a 500 for a chat message; nothing was written
        logger.error("study buddy failed (%s)", type(exc).__name__)
        raise ApiError(503, "ai_unavailable", UNAVAILABLE) from None
    return {"reply": reading.reply, "proposals": [_proposal_view(p) for p in reading.proposals]}


@router.post("/buddy/corrections/apply")
def post_apply(body: ApplyBody, request: Request, user: Student, db: Db, now: Now) -> dict:
    if body.kind == "date_change" and (body.newDue is None or body.newDue.tzinfo is None):
        raise ApiError(400, "validation_failed", "Give the new date.", fields=["newDue"])
    return _act(
        request,
        user,
        db,
        lambda: decisions.apply_correction(
            db,
            user.id,
            int(body.assessmentId),
            body.kind,
            body.newDue if body.kind == "date_change" else None,
            body.said,
            now=now,
        ),
    )


@router.post("/buddy/blocks/apply")
def post_blocks_apply(body: BlocksBody, request: Request, user: Student, db: Db, now: Now) -> dict:
    try:
        if body.kind == "remove_blocks":
            applied = blockedits.remove(db, user, body.blockIds, now=now)
        else:
            if body.assessmentId is None or body.start is None or body.minutes is None:
                raise ApiError(
                    400, "validation_failed", "Give the item, start and length.",
                    fields=["assessmentId", "start", "minutes"],
                )  # fmt: skip
            applied = blockedits.add(
                db, user, int(body.assessmentId), body.start, body.minutes, now=now
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise decisions.conflict() from None
    except Exception:
        db.rollback()
        raise
    return {
        "note": applied.note,
        "planVersion": decisions.current_label(db, user.id),
        "undo": applied.undo,
    }


__all__ = ["router"]
