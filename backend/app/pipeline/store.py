"""`AgentStore` over the real tables (S2's Protocol, rules 1 to 4 in `app/agents/types.py`).

Every method opens its own session and transaction, so none stays open across a model call.
`commit_plan` writes the new `plan_versions` row and all its `plan_blocks` in one transaction, and
is a compare-and-set: it only succeeds while `based_on` is still the current version, and the
database's unique `(user_id, version_no)` decides a race between two writers (the loser gets
`StaleVersionError` and nothing is written).

Plans are planned in the student's zone: due dates and `now` are aware datetimes in that zone, so
a study block lands at 8:00 local, not 8:00 UTC.
"""

from __future__ import annotations

import copy
from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.types import CourseInfo, PlannerInputs, StaleVersionError
from app.agents.types import PlanVersion as PlanVersionView
from app.engines import busyness
from app.engines.confidence import ConfidenceResult
from app.engines.planner import build_plan, replan
from app.engines.plantypes import KINDS, Plan
from app.engines.plantypes import Assessment as PlanAssessment
from app.models import (
    Course,
    PlanBlock,
    PlanVersion,
    User,
    repo,
)
from app.pipeline.confidence_step import compute_course_confidence
from app.pipeline.context import CANCELLED, DONE
from app.pipeline.timeutil import to_local, zone_for

REASON_MAX = 500


def version_id(version_no: int) -> str:
    return f"v{version_no}"


def _version_no(text: str) -> int | None:
    if text.startswith("v") and text[1:].isdigit():
        return int(text[1:])
    return None


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def planner_inputs_for(user_id: int, db: Session, zone: ZoneInfo) -> PlannerInputs:
    """The student's open assessments as the planner wants them (code values only).

    Left out: undated, cancelled, already submitted or graded, and kinds the planner has no
    prep rule for (`other`: homework, labs). Their confidence labels come from the latest
    stored snapshot per course; a course with none is planned as On track."""
    courses = {c.id: c for c in repo.list_courses(user_id, db)}
    assessments = repo.list_assessments(user_id, db)
    submitted = {
        s.assessment_id
        for s in repo.list_submissions(user_id, db, [a.id for a in assessments])
        if s.score is not None or s.submitted_at is not None
    }
    planned: list[PlanAssessment] = []
    for a in assessments:
        course = courses.get(a.course_id)
        if (
            course is None
            or a.due_at is None
            or a.status in (CANCELLED, DONE)
            or a.plan_minutes == 0  # the student removed every study block for it
            or a.id in submitted
            or a.type not in KINDS
        ):
            continue
        planned.append(
            PlanAssessment(
                id=str(a.id),
                class_key=course.key,
                title=a.name,
                kind=a.type,
                due=to_local(a.due_at, zone),
                minutes=a.plan_minutes,  # None = the planner's own figure
            )
        )
    labels = {}
    confidence = {}
    for course in courses.values():
        snap = repo.latest_confidence(user_id, db, course.id)
        if snap is not None:
            labels[course.key] = snap.label
            confidence[course.key] = snap.planning_confidence  # the blend, never the raw AI value
    weeks = {monday_of(p.due.date()) for p in planned}
    week_busyness = {
        week: busyness.week_score(
            week, [busyness.Assessment(p.due, p.kind) for p in planned], (), 0.0
        )
        for week in sorted(weeks)
    }
    return PlannerInputs(
        assessments=tuple(planned),
        labels=labels,
        events=(),
        week_busyness=week_busyness,
        confidence=confidence,
    )


def _insert_version(
    db: Session, user_id: int, plan: Plan, *, version_no: int, reason: str, now: datetime
) -> PlanVersion:
    """Add a current `plan_versions` row and its blocks (caller commits; the caller has already
    cleared `is_current` on the previous version)."""
    courses = {c.key: c.id for c in repo.list_courses(user_id, db)}
    owned = {a.id for a in repo.list_assessments(user_id, db)}
    row = PlanVersion(
        user_id=user_id,
        version_no=version_no,
        reason=reason[:REASON_MAX],
        is_current=True,
        snapshot=plan.to_dict(),
        created_at=now,
    )
    db.add(row)
    db.flush()
    for block in plan.blocks:
        assessment_id = int(block.assessment_id) if block.assessment_id.isdigit() else None
        db.add(
            PlanBlock(
                user_id=user_id,
                plan_version_id=row.id,
                block_key=block.id,
                course_id=courses.get(block.class_key),
                assessment_id=assessment_id if assessment_id in owned else None,
                title=block.title,
                starts_at=block.start,
                ends_at=block.end,
                why_text=block.why,
                done=block.done,
            )
        )
    db.flush()
    return row


def replan_for_confidence_change(
    db: Session, user_id: int, *, now: datetime, reason: str
) -> PlanVersion | None:
    """Re-plan the current plan with the planning confidences now stored (no model call).

    Used when the student moves the confidence slider (spec R27): lead time and study minutes
    follow the new value. Saves a new version only when the plan actually changes, and returns it;
    returns None when nothing changed or there is no saved plan to start from. The caller commits.
    """
    user = db.get(User, user_id)
    zone = zone_for(None if user is None else user.timezone)
    current = lock_current_version(db, user_id)
    if current is None or not current.snapshot:
        return None
    try:
        base = Plan.from_dict(current.snapshot)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    inputs = planner_inputs_for(user_id, db, zone)
    new = replan(
        base,
        assessments=inputs.assessments,
        labels=inputs.labels,
        confidence=inputs.confidence,
        events=inputs.events,
        now=to_local(now, zone),
        week_busyness=inputs.week_busyness,
    )
    if new.blocks == base.blocks:
        return None
    current.is_current = False
    db.flush()
    return _insert_version(
        db, user_id, new, version_no=current.version_no + 1, reason=reason, now=now
    )


def replan_for_new_items(
    db: Session, user_id: int, *, now: datetime, reason: str
) -> PlanVersion | None:
    """Plan what the current plan has never seen: an exam, quiz or project a later sync brought in
    (or whose due date Canvas filled in). Nothing else triggers a re-plan in a sync with no grade
    or date change, so without this the new item has no study blocks.

    Does nothing (returns None) unless an open, dated, future item is missing from the saved
    plan's items; then it re-plans like `replan_for_confidence_change`, which keeps every block
    that did not change. The caller commits."""
    user = db.get(User, user_id)
    zone = zone_for(None if user is None else user.timezone)
    current = lock_current_version(db, user_id)
    if current is None or not current.snapshot:
        return None
    try:
        known = {i.assessment_id for i in Plan.from_dict(current.snapshot).items}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    local_now = to_local(now, zone)
    inputs = planner_inputs_for(user_id, db, zone)
    if not any(a.id not in known and a.due > local_now for a in inputs.assessments):
        return None
    return replan_for_confidence_change(db, user_id, now=now, reason=reason)


class NoSnapshotError(Exception):
    """The version to copy has no stored plan (`snapshot` is empty), so a copy would leave the
    next sync without a plan to compare with."""


def lock_current_version(db: Session, user_id: int) -> PlanVersion | None:
    """The current plan version, locked for the rest of the transaction (`FOR UPDATE` on MySQL;
    SQLite ignores it, so a race there is decided by the unique `(user_id, version_no)`)."""
    return db.scalar(
        select(PlanVersion)
        .where(PlanVersion.user_id == user_id, PlanVersion.is_current)
        .order_by(PlanVersion.version_no.desc())
        .with_for_update()
    )


def copy_version(
    db: Session,
    user_id: int,
    source: PlanVersion,
    *,
    reason: str,
    now: datetime,
    marks: Mapping[str, tuple[bool, bool]] | None = None,
    snapshot: dict[str, Any] | None = None,
    changes: Mapping[str, Mapping[str, Any]] | None = None,
    drop: Collection[str] = (),
) -> PlanVersion:
    """Save a copy of `source` as the new current version (Undo, Redo and Revert use this).

    Blocks are copied column by column and `snapshot` as stored, so the copy equals `source`
    exactly. Never edits `source`. `marks` maps `block_key` to `(done, skipped)` for every block of
    the plan being replaced: the student's own marks, which win over `source`'s for a block that
    exists in both (rows and snapshot), so an un-mark survives too. A mark on a block `source`
    does not have is dropped (the caller says so in `reason`). A new version is never dated
    before the one it follows.

    An edit (skip, move) passes the whole new `snapshot`, `changes` (`block_key` -> columns to set
    on that block's copy) and `drop` (block keys left out); every other block is copied as is.
    Caller commits. A second writer that took the next number first makes the flush
    raise `IntegrityError`."""
    if source.snapshot is None:
        raise NoSnapshotError
    latest = repo.list_plan_versions(user_id, db)
    current = next((v for v in latest if v.is_current), None)
    if current is not None:
        current.is_current = False
        db.flush()
    edited = snapshot is not None
    snapshot = copy.deepcopy(source.snapshot if snapshot is None else snapshot)
    marks = marks or {}
    changes = changes or {}
    rows = repo.list_plan_blocks(user_id, db, source.id)
    for block in snapshot.get("blocks", []):
        if block.get("id") in marks:
            block["done"] = marks[block["id"]][0]
    if edited:
        # An edit builds its snapshot from what it read earlier; a done mark saved since is in
        # the rows we copy now. The rows are what the student sees, so the snapshot follows them.
        by_key = {r.block_key: marks.get(r.block_key, (r.done, r.skipped))[0] for r in rows}
        for block in snapshot.get("blocks", []):
            if block.get("id") in by_key:
                block["done"] = by_key[block["id"]]
    row = PlanVersion(
        user_id=user_id,
        version_no=(latest[0].version_no if latest else 0) + 1,
        reason=reason[:REASON_MAX],
        is_current=True,
        snapshot=snapshot,
        created_at=max(now, latest[0].created_at) if latest else now,
    )
    db.add(row)
    db.flush()
    for r in rows:
        if r.block_key in drop:
            continue
        done, skipped = marks.get(r.block_key, (r.done, r.skipped))
        columns = {
            "course_id": r.course_id,
            "assessment_id": r.assessment_id,
            "title": r.title,
            "starts_at": r.starts_at,
            "ends_at": r.ends_at,
            "why_text": r.why_text,
            "done": done,
            "skipped": skipped,
            **changes.get(r.block_key, {}),
        }
        db.add(PlanBlock(user_id=user_id, plan_version_id=row.id, block_key=r.block_key, **columns))
    db.flush()
    return row


def current_view(user_id: int, db: Session) -> PlanVersionView | None:
    row = repo.current_plan_version(user_id, db)
    if row is None or row.snapshot is None:
        return None
    return PlanVersionView(version_id(row.version_no), Plan.from_dict(row.snapshot))


def ensure_baseline(engine: Engine, user_id: int, *, now: datetime) -> PlanVersionView:
    """The plan the next change is compared with. With none stored, build one from the student's
    assessments and save it as the first version, so Undo has something to go back to. Two syncs
    racing to make the first one: the database lets one win, the other reads its plan."""
    try:
        return _ensure_baseline(engine, user_id, now)
    except IntegrityError:
        with Session(engine) as db:
            view = current_view(user_id, db)
        if view is None:
            raise
        return view


def _ensure_baseline(engine: Engine, user_id: int, now: datetime) -> PlanVersionView:
    with Session(engine) as db, db.begin():
        user = db.get(User, user_id)
        zone = zone_for(None if user is None else user.timezone)
        view = current_view(user_id, db)
        if view is not None:
            return view
        local_now = to_local(now, zone)
        inputs = planner_inputs_for(user_id, db, zone)
        plan = build_plan(
            assessments=inputs.assessments,
            labels=inputs.labels,
            confidence=inputs.confidence,
            events=inputs.events,
            now=local_now,
            week_busyness=inputs.week_busyness,
        )
        latest = repo.list_plan_versions(user_id, db)
        previous = latest[0] if latest else None
        if previous is not None:
            previous.is_current = False
            db.flush()
        _insert_version(
            db,
            user_id,
            plan,
            version_no=1 if previous is None else previous.version_no + 1,
            reason="Baseline plan",
            now=now,
        )
    with Session(engine) as db:
        view = current_view(user_id, db)
    if view is None:  # pragma: no cover - the row was just written
        raise RuntimeError("baseline plan was not saved")
    return view


class DbAgentStore:
    """`AgentStore` for one engine. `now_factory` lets a test fix the clock of stored rows."""

    def __init__(self, engine: Engine, *, now_factory=None) -> None:
        self._engine = engine
        self._now = now_factory or (lambda: datetime.now().astimezone())

    def _zone(self, db: Session, user_id: int) -> ZoneInfo:
        user = db.get(User, user_id)
        return zone_for(None if user is None else user.timezone)

    # -- reads -------------------------------------------------------------------------

    def courses(self, user_id: int) -> Sequence[CourseInfo]:
        with Session(self._engine) as db:
            return tuple(
                CourseInfo(course_id=str(c.id), class_key=c.key, name=c.name)
                for c in repo.list_courses(user_id, db)
            )

    def planner_inputs(self, user_id: int) -> PlannerInputs:
        with Session(self._engine) as db:
            return planner_inputs_for(user_id, db, self._zone(db, user_id))

    def confidence(self, user_id: int, course_id: str) -> ConfidenceResult | None:
        if not course_id.isdigit():
            return None
        with Session(self._engine) as db:
            course = repo.get_owned(user_id, db, Course, int(course_id))
            if course is None:
                return None
            computed = compute_course_confidence(user_id, db, course)
            return None if computed is None else computed[0]

    def current_plan(self, user_id: int) -> PlanVersionView:
        with Session(self._engine) as db:
            view = current_view(user_id, db)
        if view is None:
            raise LookupError("no current plan")
        return view

    # -- the one write -----------------------------------------------------------------

    def commit_plan(
        self, user_id: int, *, plan: Plan, based_on: str, run_id: str, reason: str
    ) -> str:
        """Save `plan` as the next version. All or nothing; `StaleVersionError` when `based_on`
        is not the current version, or another writer took the next number first."""
        based = _version_no(based_on)
        try:
            with Session(self._engine) as db, db.begin():
                current = db.scalar(
                    select(PlanVersion)
                    .where(PlanVersion.user_id == user_id, PlanVersion.is_current)
                    .order_by(PlanVersion.version_no.desc())
                    .with_for_update()
                )
                if current is None or based is None or current.version_no != based:
                    raise StaleVersionError(f"current version is not {based_on}")
                current.is_current = False
                db.flush()
                row = _insert_version(
                    db,
                    user_id,
                    plan,
                    version_no=current.version_no + 1,
                    reason=reason,
                    now=self._now(),
                )
                number = row.version_no
        except IntegrityError as exc:
            raise StaleVersionError("another plan version was saved first") from exc
        return version_id(number)
