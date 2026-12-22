"""Reads scoped to one user. `user_id` comes first and is the signed-in student's, never a value
from a request body, a URL or a model.

Another user's row looks exactly like a missing one (`None` or an empty list), so a router turns
both into 404. For writes, load the row through a function here and change it, or create rows with
the same `user_id`; the database rejects a child whose required parent belongs to someone else.
The optional links (`group_id`, `device_id`, `change_id`, `assessment_id` on facts and blocks,
`course_id` on blocks and cards, `fact_id`) are not checked by the database: only set them from
rows loaded for the same user.

Nothing here commits.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import Session

from app.models.accounts import Device
from app.models.courses import (
    Announcement,
    Assessment,
    AssignmentGroup,
    Course,
    CourseDocument,
    CourseFile,
    CourseStaff,
    FeedbackComment,
    Submission,
)
from app.models.pipeline import Change, ConfidenceSnapshot, Sync
from app.models.plans import AgentRun, AgentStep, DecisionCard, PlanBlock, PlanVersion
from app.models.sharing import Share, ViewLogEntry
from app.models.types import OwnedMixin


def _owned(user_id: int, model: type[OwnedMixin]) -> Select:
    return select(model).where(model.user_id == user_id)


def _all(db: Session, query: Select) -> list:
    return list(db.scalars(query))


def get_owned[T: OwnedMixin](user_id: int, db: Session, model: type[T], row_id: int) -> T | None:
    """One row by id, only if it is this user's. Works for every model with an `id`."""
    return db.scalar(_owned(user_id, model).where(model.id == row_id))


def list_courses(user_id: int, db: Session) -> list[Course]:
    return _all(db, _owned(user_id, Course).order_by(Course.id))


def get_course_by_key(user_id: int, db: Session, key: str) -> Course | None:
    return db.scalar(_owned(user_id, Course).where(Course.key == key))


def list_assignment_groups(user_id: int, db: Session, course_id: int) -> list[AssignmentGroup]:
    query = _owned(user_id, AssignmentGroup).where(AssignmentGroup.course_id == course_id)
    return _all(db, query.order_by(AssignmentGroup.id))


def list_assessments(user_id: int, db: Session, course_id: int | None = None) -> list[Assessment]:
    """All assessments, or one course's, soonest first; undated ones last."""
    query = _owned(user_id, Assessment)
    if course_id is not None:
        query = query.where(Assessment.course_id == course_id)
    order = (Assessment.due_at.is_(None), Assessment.due_at, Assessment.id)
    return _all(db, query.order_by(*order))


def list_submissions(user_id: int, db: Session, assessment_ids: Sequence[int]) -> list[Submission]:
    query = _owned(user_id, Submission).where(Submission.assessment_id.in_(assessment_ids))
    return _all(db, query.order_by(Submission.id))


def list_feedback(
    user_id: int, db: Session, submission_ids: Sequence[int]
) -> list[FeedbackComment]:
    query = _owned(user_id, FeedbackComment).where(
        FeedbackComment.submission_id.in_(submission_ids)
    )
    return _all(db, query.order_by(FeedbackComment.id))


def list_announcements(
    user_id: int, db: Session, *, course_id: int | None = None, state: str | None = None
) -> list[Announcement]:
    """Oldest first."""
    query = _owned(user_id, Announcement)
    if course_id is not None:
        query = query.where(Announcement.course_id == course_id)
    if state is not None:
        query = query.where(Announcement.state == state)
    return _all(db, query.order_by(Announcement.posted_at, Announcement.id))


def list_course_files(user_id: int, db: Session, course_id: int) -> list[CourseFile]:
    query = _owned(user_id, CourseFile).where(CourseFile.course_id == course_id)
    return _all(db, query.order_by(CourseFile.id))


def list_devices(user_id: int, db: Session) -> list[Device]:
    """Paired devices, revoked ones excluded."""
    query = _owned(user_id, Device).where(Device.revoked_at.is_(None))
    return _all(db, query.order_by(Device.id))


def latest_sync(user_id: int, db: Session) -> Sync | None:
    return db.scalar(_owned(user_id, Sync).order_by(Sync.received_at.desc(), Sync.id.desc()))


def list_changes(user_id: int, db: Session, sync_id: int) -> list[Change]:
    query = _owned(user_id, Change).where(Change.sync_id == sync_id)
    return _all(db, query.order_by(Change.id))


def list_course_documents(user_id: int, db: Session, course_id: int) -> list[CourseDocument]:
    query = _owned(user_id, CourseDocument).where(CourseDocument.course_id == course_id)
    return _all(db, query.order_by(CourseDocument.id))


def list_course_staff(user_id: int, db: Session, course_id: int) -> list[CourseStaff]:
    query = _owned(user_id, CourseStaff).where(CourseStaff.course_id == course_id)
    return _all(db, query.order_by(CourseStaff.id))


def latest_confidence(user_id: int, db: Session, course_id: int) -> ConfidenceSnapshot | None:
    query = _owned(user_id, ConfidenceSnapshot).where(ConfidenceSnapshot.course_id == course_id)
    order = (ConfidenceSnapshot.created_at.desc(), ConfidenceSnapshot.id.desc())
    return db.scalar(query.order_by(*order))


def current_plan_version(user_id: int, db: Session) -> PlanVersion | None:
    query = _owned(user_id, PlanVersion).where(PlanVersion.is_current)
    return db.scalar(query.order_by(PlanVersion.version_no.desc()))


def get_plan_version(user_id: int, db: Session, version_no: int) -> PlanVersion | None:
    return db.scalar(_owned(user_id, PlanVersion).where(PlanVersion.version_no == version_no))


def list_plan_versions(user_id: int, db: Session) -> list[PlanVersion]:
    """Newest first."""
    return _all(db, _owned(user_id, PlanVersion).order_by(PlanVersion.version_no.desc()))


def list_plan_blocks(user_id: int, db: Session, plan_version_id: int) -> list[PlanBlock]:
    query = _owned(user_id, PlanBlock).where(PlanBlock.plan_version_id == plan_version_id)
    return _all(db, query.order_by(PlanBlock.starts_at, PlanBlock.id))


def list_cards(user_id: int, db: Session) -> list[DecisionCard]:
    """Newest first."""
    order = (DecisionCard.created_at.desc(), DecisionCard.id.desc())
    return _all(db, _owned(user_id, DecisionCard).order_by(*order))


def list_agent_steps(user_id: int, db: Session, run_id: int) -> list[AgentStep]:
    query = _owned(user_id, AgentStep).where(AgentStep.run_id == run_id)
    return _all(db, query.order_by(AgentStep.n))


def list_agent_runs(user_id: int, db: Session) -> list[AgentRun]:
    """Newest first. The admin console reads across users and needs its own query (B3)."""
    order = (AgentRun.started_at.desc(), AgentRun.id.desc())
    return _all(db, _owned(user_id, AgentRun).order_by(*order))


def sync_owner(db: Session, sync_id: int) -> int | None:
    """The one lookup without a `user_id`: `process_sync(sync_id)` starts from a queued id and
    needs to know whose sync it is. Never call it with an id taken from a request."""
    return db.scalar(select(Sync.user_id).where(Sync.id == sync_id))


def list_needs_you(user_id: int, db: Session) -> list[DecisionCard]:
    """What the bell counts (contract 3.5): open questions, and changes not undone or reverted."""
    unresolved = or_(
        and_(DecisionCard.kind == "question", DecisionCard.state == "open"),
        and_(DecisionCard.kind == "change", DecisionCard.state == "applied"),
    )
    return _all(db, _owned(user_id, DecisionCard).where(unresolved).order_by(DecisionCard.id))


def list_confidence(
    user_id: int, db: Session, course_id: int, *, limit: int = 2
) -> list[ConfidenceSnapshot]:
    """The course's newest snapshots, newest first (the second is the "previous" value)."""
    query = _owned(user_id, ConfidenceSnapshot).where(ConfidenceSnapshot.course_id == course_id)
    order = (ConfidenceSnapshot.created_at.desc(), ConfidenceSnapshot.id.desc())
    return _all(db, query.order_by(*order).limit(limit))


# --- Sharing: a share has two people, so `user_id` is the signed-in student or supporter ------


def list_shares(user_id: int, db: Session) -> list[Share]:
    """Every share the student has made (pending, active and revoked), newest first."""
    query = select(Share).where(Share.student_id == user_id)
    return _all(db, query.order_by(Share.created_at.desc(), Share.id.desc()))


def get_share(user_id: int, db: Session, share_id: int) -> Share | None:
    """The student's own share, in any status. Someone else's share looks missing."""
    return db.scalar(select(Share).where(Share.id == share_id, Share.student_id == user_id))


def list_supporter_shares(user_id: int, db: Session) -> list[Share]:
    """The shares this supporter can read now: accepted and not revoked."""
    query = select(Share).where(Share.supporter_id == user_id, Share.status == "active")
    return _all(db, query.order_by(Share.id))


def get_active_share(user_id: int, db: Session, student_id: int) -> Share | None:
    """This supporter's live share with this student; `None` if there is none or it was revoked."""
    return db.scalar(
        select(Share).where(
            Share.supporter_id == user_id,
            Share.student_id == student_id,
            Share.status == "active",
        )
    )


def list_view_log(user_id: int, db: Session) -> list[ViewLogEntry]:
    """The student's view log, newest first."""
    query = select(ViewLogEntry).join(Share).where(Share.student_id == user_id)
    return _all(db, query.order_by(ViewLogEntry.at.desc(), ViewLogEntry.id.desc()))
