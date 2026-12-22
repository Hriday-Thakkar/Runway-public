"""Read APIs for the student's screens (docs/api-contract.md sections 3.3 to 3.5).

- `GET /api/home`: everything on Home in one call.
- `GET /api/classes` and `GET /api/classes/{key}`: the class cards and one class page.
- `PUT /api/classes/{key}/confidence`: the student's own confidence; returns the blend.
- `PUT /api/classes/{key}/goal`: the grade letter the student is aiming for; returns the goal and
  the new confidence.
- `PUT /api/classes/{key}/syllabus`: a syllabus the student pastes in, read like any other.
- `GET /api/notifications?tab=needs-you|updates`: decision cards for each tab.
- `GET /api/plan?week=`, `/api/plan/term`, `/api/plan/glance?week=`, `/api/plan/versions` and
  `GET /api/sources/{id}`: the plan screens and the side drawer.

Every route is for a signed-in student and reads only that student's rows (`app.models.repo`).
Another student's class key looks exactly like a missing one: 404. Numbers come from the stored
rows and `app.engines`; nothing here calls a model, so a read never fails because the model is
down. The response shapes are built in `app.builders`.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.builders.cards import notifications_view
from app.builders.classes import (
    class_detail,
    class_summary,
    confidence_of,
    course_scale,
    goal_of,
)
from app.builders.glance import default_week, glance_view
from app.builders.home import home_view
from app.builders.plan import plan_view, term_view, versions_view
from app.builders.sources import source_view
from app.builders.student import StudentData, load_student, monday_of
from app.db import get_db
from app.errors import ApiError
from app.models import User, repo
from app.models.types import utcnow
from app.pipeline import store, syllabus_step
from app.pipeline.confidence_step import (
    compute_course_confidence,
    record_student_value,
    save_snapshot,
)
from app.workers.queue import enqueue

logger = logging.getLogger(__name__)
router = APIRouter(tags=["read"])

Student = Annotated[User, Depends(require_role("student"))]
Db = Annotated[Session, Depends(get_db)]


def _load(request: Request, user: User, db: Session) -> StudentData:
    return load_student(user, db, request.app.state.settings.today)


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "We couldn't find that.")


@router.get("/home")
def get_home(request: Request, user: Student, db: Db) -> dict:
    return home_view(_load(request, user, db))


@router.get("/classes")
def get_classes(request: Request, user: Student, db: Db) -> dict:
    data = _load(request, user, db)
    return {"classes": [class_summary(data, cd) for cd in data.courses]}


@router.get("/classes/{key}")
def get_class(key: str, request: Request, user: Student, db: Db) -> dict:
    data = _load(request, user, db)
    cd = data.course(key)
    if cd is None:
        raise _not_found()
    return class_detail(data, cd)


class ConfidenceBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    student: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


@router.put("/classes/{key}/confidence")
def put_confidence(key: str, body: ConfidenceBody, user: Student, db: Db) -> dict:
    """Add a snapshot with the student's own confidence and the blend (the mean of the two).

    Snapshots are append-only (docs/confidence-spec.md R16): an earlier row is never edited, so
    "previous" stays Runway's earlier value and the history keeps every setting. The plan is
    re-planned with the new planning confidence, so prep timing follows it (R27).
    """
    course = repo.get_course_by_key(user.id, db, key)
    if course is None:
        raise _not_found()
    now = utcnow()
    if repo.latest_confidence(user.id, db, course.id) is None:
        # No sync has scored this class yet: score it now so the slider has a value to blend.
        result, _ = compute_course_confidence(user.id, db, course, now=now)
        save_snapshot(user.id, db, course, result, now)
    row = record_student_value(user.id, db, course, body.student, now)
    if row is None:  # pragma: no cover - a snapshot was just made above
        raise _not_found()
    store.replan_for_confidence_change(
        db, user.id, now=now, reason=f"You changed how sure you feel about {course.code}"
    )
    db.commit()
    return {"student": body.student, "runway": row.runway_value, "blend": row.value}


class GoalBody(BaseModel):
    """Only the letter: the server derives the percent, so a client cannot send its own."""

    model_config = ConfigDict(extra="forbid", strict=True)

    letter: Literal["A", "AB", "B", "BC", "C"]


@router.put("/classes/{key}/goal")
def put_goal(key: str, body: GoalBody, request: Request, user: Student, db: Db) -> dict:
    """Set the grade the student is aiming for in one class (UW letters A, AB, B, BC, C).

    Stores the letter and its floor on this class's own scale (its syllabus's boundaries when the
    syllabus gave a consistent scale, else UW's A 93 ... C 70, `app.engines.grades`), then scores
    the class again against that goal and re-plans, the same path the confidence slider uses. A
    letter the class's scale does not have is 400. Snapshots are append-only
    (docs/confidence-spec.md R16): a new row is added only if the score changed, and an earlier
    row is never edited. Clearing a goal is not supported.
    """
    course = repo.get_course_by_key(user.id, db, key)
    if course is None:
        raise _not_found()
    floors = dict(course_scale(course)[1])
    if body.letter not in floors:
        raise ApiError(
            400,
            "validation_failed",
            "That letter isn't on this class's grading scale.",
            fields=["letter"],
        )
    now = utcnow()
    course.goal_letter = body.letter
    course.goal_pct = floors[body.letter]
    db.flush()
    result, _ = compute_course_confidence(user.id, db, course, now=now)
    save_snapshot(user.id, db, course, result, now)
    store.replan_for_confidence_change(
        db, user.id, now=now, reason=f"You set your {course.code} goal to {body.letter}"
    )
    db.commit()
    cd = _load(request, user, db).course(course.key)
    if cd is None:  # pragma: no cover - the course was just read for this student
        raise _not_found()
    return {"goal": goal_of(cd), "confidence": confidence_of(cd)}


class SyllabusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=syllabus_step.MAX_PASTE_CHARS)


@router.put("/classes/{key}/syllabus", status_code=202)
def put_syllabus(key: str, body: SyllabusBody, user: Student, db: Db) -> dict:
    """Keep a syllabus the student pasted in, then read it (the same way as one Canvas gave us).

    For a class whose syllabus is a file Runway cannot read or sits somewhere it cannot reach.
    The text is only data: it is read behind the same checks, and what fails them is dropped."""
    course = repo.get_course_by_key(user.id, db, key)
    if course is None:
        raise _not_found()
    if not body.text.strip():
        raise ApiError(400, "validation_failed", "Paste the text of your syllabus.")
    syllabus_step.save_pasted(user.id, db, course, body.text, utcnow())
    course_id = course.id
    db.commit()
    try:
        enqueue("read_syllabus", user.id, course_id)
    except Exception as exc:  # noqa: BLE001 - the paste is kept; the next sync reads it
        logger.error("could not queue the syllabus read (%s)", type(exc).__name__)
        return {"status": "saved"}
    return {"status": "queued"}


MIN_YEAR, MAX_YEAR = 2000, 2100  # keeps the date arithmetic far from the limits
WEEK_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _week(text: str | None, default: date) -> date:
    """The Monday of the week asked for (`2026-11-30`, any day of it), or `default`."""
    if text is None:
        return default
    try:
        if not WEEK_FORMAT.match(text):
            raise ValueError(text)
        day = date.fromisoformat(text)
        if not MIN_YEAR <= day.year <= MAX_YEAR:
            raise ValueError(text)
        return monday_of(day)
    except (ValueError, OverflowError):
        raise ApiError(
            400, "validation_failed", "That request wasn't valid.", fields=["week"]
        ) from None


Week = Annotated[str | None, Query(max_length=10)]


@router.get("/plan")
def get_plan(request: Request, user: Student, db: Db, week: Week = None) -> dict:
    data = _load(request, user, db)
    return plan_view(data, _week(week, monday_of(data.today)))


@router.get("/plan/term")
def get_plan_term(request: Request, user: Student, db: Db) -> dict:
    return term_view(_load(request, user, db))


@router.get("/plan/glance")
def get_plan_glance(request: Request, user: Student, db: Db, week: Week = None) -> dict:
    data = _load(request, user, db)
    return glance_view(data, _week(week, default_week(data)))


@router.get("/plan/versions")
def get_plan_versions(request: Request, user: Student, db: Db) -> dict:
    data = _load(request, user, db)
    return versions_view(data, repo.list_plan_versions(user.id, db))


@router.get("/sources/{source_id}")
def get_source(source_id: str, request: Request, user: Student, db: Db) -> dict:
    document = source_view(_load(request, user, db), db, source_id)
    if document is None:
        raise _not_found()
    return document


@router.get("/notifications")
def get_notifications(
    request: Request,
    user: Student,
    db: Db,
    tab: Annotated[str, Query(max_length=20)] = "needs-you",
) -> dict:
    if tab not in ("needs-you", "updates"):
        raise ApiError(400, "validation_failed", "That request wasn't valid.", fields=["tab"])
    return notifications_view(_load(request, user, db), tab)


__all__ = ["router"]
