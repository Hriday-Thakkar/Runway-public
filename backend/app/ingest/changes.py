"""Change detection (C4): what changed between the previous sync and this one.

Three steps, so the comparison itself is a pure function:

1. Build a `SyncState` for each side: `state_from_payload` for the new sync, `load_state` for what
   the database already holds (C3 calls it before it upserts the new payload).
2. `detect_changes(previous, new)` returns a sorted list of `DetectedChange`, keyed by Canvas ids.
3. `save_changes(user_id, db, sync_id, changes)` writes `changes` rows, with the database row ids
   that S1 (`app/pipeline/process.py`) reads. C3 calls it after the upsert.

The rules (also in `docs/spec.md`, "Change detection"):

- `grade_posted` (entity `submission`): a score that was absent or null is now a number, or a
  number changed (a regrade; `before` keeps the old score). `0` is a grade; `12.50` equals `12.5`.
- `due_moved` (entity `assessment`): an assignment in both states whose Canvas due **instant**
  differs, including a date that appears or disappears. `-06:00` and `Z` for the same instant are
  the same. The previous side is what Canvas last reported (`assessments.canvas_due_at`), never a
  date Runway applied from an announcement, so the next sync does not undo it.
- `announcement` (entity `announcement`): a Canvas id not seen before (`reason: "new"`), or a known
  id whose title or body changed (`reason: "edited"`), compared by the content hash of
  `docs/canvas-ingest-spec.md` section 5.5. A re-post of the same text is not a change.
- `new_file` (entity `course_file`): a Canvas file id not seen before.
- Something missing from the new state is never a change (there is no deletion kind), so a partial
  payload, or a course the extension skipped, creates nothing.
- **First sync:** the previous state is empty, so every announcement is `new`, every graded
  submission a `grade_posted` and every file a `new_file`; there is no `due_moved`. S1 reads every
  announcement once (the baseline ones are harmless) and builds the first confidence snapshots.
- The output is sorted by kind, then course id, then Canvas id, whatever the input order.

Nothing here reads announcement text for meaning or calls a model; text is only hashed.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.schemas import SyncPayload
from app.models import (
    Announcement,
    Assessment,
    Change,
    Course,
    CourseFile,
    Submission,
    Sync,
)

Kind = Literal["announcement", "due_moved", "grade_posted", "new_file"]
EntityType = Literal["announcement", "assessment", "course_file", "submission"]


# ----- states --------------------------------------------------------------------------------
@dataclass(frozen=True)
class AssessmentState:
    course_id: int  # Canvas course id
    name: str
    due_at: datetime | None  # what Canvas reports, an aware instant


@dataclass(frozen=True)
class SubmissionState:
    course_id: int
    score: float | None


@dataclass(frozen=True)
class AnnouncementState:
    course_id: int
    title: str
    content_hash: str


@dataclass(frozen=True)
class FileState:
    course_id: int
    display_name: str


@dataclass(frozen=True)
class SyncState:
    """One side of the comparison, keyed by Canvas ids (submissions by their assignment id)."""

    assessments: Mapping[int, AssessmentState] = field(default_factory=dict)
    submissions: Mapping[int, SubmissionState] = field(default_factory=dict)
    announcements: Mapping[int, AnnouncementState] = field(default_factory=dict)
    files: Mapping[int, FileState] = field(default_factory=dict)


EMPTY = SyncState()

_WHITESPACE = re.compile(r"\s+")


def content_hash(title: str, body: str) -> str:
    """sha256(NFC(title).strip() + "\\n" + collapse_whitespace(NFC(body))), spec section 5.5."""
    title_part = unicodedata.normalize("NFC", title).strip()
    body_part = _WHITESPACE.sub(" ", unicodedata.normalize("NFC", body)).strip()
    text = f"{title_part}\n{body_part}"
    # `surrogatepass`: the hash must never fail on stored text, whatever it holds.
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def state_from_payload(payload: SyncPayload) -> SyncState:
    """The new side, from a validated payload."""
    course_of_assignment = {a.id: a.course_id for a in payload.assignments}
    return SyncState(
        assessments={
            a.id: AssessmentState(a.course_id, a.name, a.due_at) for a in payload.assignments
        },
        submissions={
            s.assignment_id: SubmissionState(course_of_assignment[s.assignment_id], s.score)
            for s in payload.submissions
        },
        announcements={
            a.id: AnnouncementState(a.course_id, a.title, content_hash(a.title, a.body))
            for a in payload.announcements
        },
        files={f.id: FileState(f.course_id, f.display_name) for f in payload.files},
    )


def load_state(user_id: int, db: Session) -> SyncState:
    """The previous side: what the database holds for this user, in four queries."""
    course_rows = select(Course.id, Course.canvas_course_id).where(Course.user_id == user_id)
    canvas_course = {row.id: row.canvas_course_id for row in db.execute(course_rows)}

    assessment_rows = db.execute(
        select(
            Assessment.canvas_id,
            Assessment.course_id,
            Assessment.name,
            Assessment.canvas_due_at,
            Submission.score,
            Submission.id.label("submission_id"),
        )
        .outerjoin(Submission, Submission.assessment_id == Assessment.id)
        .where(Assessment.user_id == user_id)
    ).all()
    assessments: dict[int, AssessmentState] = {}
    submissions: dict[int, SubmissionState] = {}
    for row in assessment_rows:
        course_id = canvas_course[row.course_id]
        assessments[row.canvas_id] = AssessmentState(course_id, row.name, row.canvas_due_at)
        if row.submission_id is not None:
            submissions[row.canvas_id] = SubmissionState(course_id, row.score)

    announcements = {
        row.canvas_id: AnnouncementState(
            canvas_course[row.course_id], row.title, content_hash(row.title, row.body)
        )
        for row in db.execute(
            select(
                Announcement.canvas_id,
                Announcement.course_id,
                Announcement.title,
                Announcement.body,
            ).where(Announcement.user_id == user_id)
        )
    }
    files = {
        row.canvas_id: FileState(canvas_course[row.course_id], row.display_name)
        for row in db.execute(
            select(CourseFile.canvas_id, CourseFile.course_id, CourseFile.display_name).where(
                CourseFile.user_id == user_id
            )
        )
    }
    return SyncState(assessments, submissions, announcements, files)


# ----- detection -----------------------------------------------------------------------------
@dataclass(frozen=True)
class DetectedChange:
    kind: Kind
    entity_type: EntityType
    course_id: int  # Canvas course id
    canvas_id: int  # Canvas id of the entity (for a submission: its assignment id)
    before: dict[str, Any] | None
    after: dict[str, Any] | None

    @property
    def sort_key(self) -> tuple[str, int, int]:
        return (self.kind, self.course_id, self.canvas_id)


def _instant(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


def detect_changes(previous: SyncState, new: SyncState) -> list[DetectedChange]:
    """Every change from `previous` to `new`, sorted by kind, course id and Canvas id. Pure."""
    found: list[DetectedChange] = []

    for canvas_id, sub in new.submissions.items():
        old = previous.submissions.get(canvas_id)
        old_score = None if old is None else old.score
        if sub.score is not None and (old_score is None or old_score != sub.score):
            found.append(
                DetectedChange(
                    "grade_posted",
                    "submission",
                    sub.course_id,
                    canvas_id,
                    {"score": old_score},
                    {"score": sub.score},
                )
            )

    for canvas_id, assessment in new.assessments.items():
        old = previous.assessments.get(canvas_id)
        if old is None or old.due_at == assessment.due_at:
            continue  # aware datetimes compare as instants; None == None is no change
        found.append(
            DetectedChange(
                "due_moved",
                "assessment",
                assessment.course_id,
                canvas_id,
                {"dueAt": _instant(old.due_at)},
                {"dueAt": _instant(assessment.due_at)},
            )
        )

    for canvas_id, ann in new.announcements.items():
        old = previous.announcements.get(canvas_id)
        if old is not None and old.content_hash == ann.content_hash:
            continue
        reason = "new" if old is None else "edited"
        found.append(
            DetectedChange(
                "announcement",
                "announcement",
                ann.course_id,
                canvas_id,
                None if old is None else {"contentHash": old.content_hash},
                {"reason": reason, "contentHash": ann.content_hash},
            )
        )

    for canvas_id, file in new.files.items():
        if canvas_id not in previous.files:
            found.append(
                DetectedChange(
                    "new_file",
                    "course_file",
                    file.course_id,
                    canvas_id,
                    None,
                    {"displayName": file.display_name},
                )
            )

    return sorted(found, key=lambda c: c.sort_key)


# ----- persistence ---------------------------------------------------------------------------
def _row_ids(user_id: int, db: Session, changes: Iterable[DetectedChange]) -> dict:
    """(entity_type, Canvas course id, Canvas id) -> database row id, for this user only."""
    wanted = {(c.entity_type, c.course_id, c.canvas_id) for c in changes}
    if not wanted:
        return {}
    course_ids = {c for _, c, _ in wanted}
    courses = {
        row.canvas_course_id: row.id
        for row in db.execute(
            select(Course.id, Course.canvas_course_id).where(
                Course.user_id == user_id, Course.canvas_course_id.in_(course_ids)
            )
        )
    }
    by_type: dict[str, set[int]] = {}
    for entity_type, _, canvas_id in wanted:
        by_type.setdefault(entity_type, set()).add(canvas_id)
    out: dict[tuple[str, int, int], int] = {}
    canvas_course = {row_id: canvas for canvas, row_id in courses.items()}

    def collect(entity_type: str, query) -> None:
        for row in db.execute(query):
            key = (entity_type, canvas_course.get(row.course_id), row.canvas_id)
            if key in wanted:
                out[key] = row.id

    row_course_ids = set(courses.values())
    if ids := by_type.get("assessment"):
        collect(
            "assessment",
            select(Assessment.id, Assessment.course_id, Assessment.canvas_id).where(
                Assessment.user_id == user_id,
                Assessment.course_id.in_(row_course_ids),
                Assessment.canvas_id.in_(ids),
            ),
        )
    if ids := by_type.get("submission"):
        collect(
            "submission",
            select(Submission.id, Assessment.course_id, Assessment.canvas_id)
            .join(Assessment, Submission.assessment_id == Assessment.id)
            .where(
                Submission.user_id == user_id,
                Assessment.course_id.in_(row_course_ids),
                Assessment.canvas_id.in_(ids),
            ),
        )
    if ids := by_type.get("announcement"):
        collect(
            "announcement",
            select(Announcement.id, Announcement.course_id, Announcement.canvas_id).where(
                Announcement.user_id == user_id,
                Announcement.course_id.in_(row_course_ids),
                Announcement.canvas_id.in_(ids),
            ),
        )
    if ids := by_type.get("course_file"):
        collect(
            "course_file",
            select(CourseFile.id, CourseFile.course_id, CourseFile.canvas_id).where(
                CourseFile.user_id == user_id,
                CourseFile.course_id.in_(row_course_ids),
                CourseFile.canvas_id.in_(ids),
            ),
        )
    return out


def save_changes(
    user_id: int, db: Session, sync_id: int, changes: Iterable[DetectedChange]
) -> list[Change]:
    """Write the `changes` rows of one sync, after the payload has been upserted. Does not commit.

    Idempotent: if the sync already has rows (a retry), they are returned and nothing is written.
    An empty list writes nothing. Raises `LookupError` if the sync is not this user's or an
    entity has no row (the upsert must come first)."""
    changes = list(changes)
    sync = db.scalar(select(Sync).where(Sync.id == sync_id, Sync.user_id == user_id))
    if sync is None:
        raise LookupError(f"sync {sync_id} not found for this user")
    existing = list(
        db.scalars(
            select(Change)
            .where(Change.user_id == user_id, Change.sync_id == sync_id)
            .order_by(Change.id)
        )
    )
    if existing or not changes:
        return existing

    row_ids = _row_ids(user_id, db, changes)
    rows = []
    for change in sorted(changes, key=lambda c: c.sort_key):
        key = (change.entity_type, change.course_id, change.canvas_id)
        if key not in row_ids:
            raise LookupError(f"no stored {change.entity_type} for Canvas id {change.canvas_id}")
        rows.append(
            Change(
                user_id=user_id,
                sync_id=sync_id,
                kind=change.kind,
                entity_type=change.entity_type,
                entity_id=row_ids[key],
                before=change.before,
                after={**(change.after or {}), "canvasId": change.canvas_id},
            )
        )
    db.add_all(rows)
    db.flush()
    return rows
