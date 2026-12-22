"""Store one validated sync (C3): upsert by Canvas id, write the `syncs` row and its `changes`.

`ingest(user_id, device_id, db, payload)` does it all in the caller's transaction and does not
commit, so a failure leaves no partial rows. Rules:

- Rows are matched by Canvas id within the student's own rows (courses by
  `(user_id, canvas_course_id)`, the rest by `(course_id, canvas_id)`, submissions by assessment),
  so two students in one Canvas course never share a row.
- Insert what is new, update what changed, **never delete**: a course or item missing from a
  payload stays as it was.
- A field the payload leaves out or sends as null does not erase a stored course value (a hidden
  syllabus does not wipe the one we have). Grades are Canvas's truth and are always copied.
- **Due dates:** `assessments.canvas_due_at` is what Canvas last reported; `due_at` is what Runway
  believes. When Canvas reports the same instant as before, `due_at` is left alone, so a date
  Runway applied from an announcement survives the next sync. When Canvas's own date changes,
  Canvas wins: `due_at` takes the new date and `moved_from` the old one (a `due_moved` change).
- **Announcements:** a new one is stored with `state="new"`. A known one whose title or body
  changed (content hash) is updated and set back to `new`, so S1 reads it again; otherwise its state
  (`processed`, `held`) is never touched.
- **Old announcements on a course's first sync are history:** when Runway has no announcement for
  a course yet, one posted more than `HISTORY_DAYS` before the payload's `capturedAt` is stored as
  `processed`, so the AI never reads it. Without this a first sync sent the whole term (123 on a
  real account) to the model and each unclear old post became a "did something change?" question.
  It is still a change row (`docs/spec.md`), and an edit later sets it back to `new`.
- Feedback comments have no Canvas id: a comment is added when that submission has no comment
  with the same author and text; none is ever removed.
- **Course extras (migration 0004):** staff rows are only ever added (a TA who leaves still wrote
  valid posts); documents are upserted by their key (`page:77`, `file:55`, and `syllabus_body`
  for a non-empty syllabus body); external links by URL. A light payload (the 15-minute
  announcement check sends courses as `{id, name}` only) leaves all three alone.
- Calendar events and source errors are validated but not stored yet (no tables); the sync log
  counts them.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.changes import (
    DetectedChange,
    content_hash,
    detect_changes,
    load_state,
    save_changes,
    state_from_payload,
)
from app.ingest.normalize import (
    assessment_type,
    color_key,
    course_key,
    payload_hash,
    split_course_name,
)
from app.ingest.schemas import Course as CourseItem
from app.ingest.schemas import SyncPayload
from app.models import (
    Announcement,
    Assessment,
    AssignmentGroup,
    Course,
    CourseDocument,
    CourseFile,
    CourseStaff,
    ExternalLink,
    FeedbackComment,
    Submission,
    Sync,
)

STATUS_QUEUED = "queued"
STATUS_FAILED = "failed"
# Written by process_sync (app/pipeline/process.py) when it finishes; read by B4.
STATUS_DONE = "done"

SYLLABUS_KEY = "syllabus_body"
# On a course's first sync, announcements older than this are history, not news (see above).
HISTORY_DAYS = 7
# A document whose read failed this time keeps the text from the last good read.
_KEEP_TEXT_STATUSES = {"error"}


@dataclass(frozen=True)
class IngestResult:
    sync: Sync
    changes: list[DetectedChange]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _store_courses(user_id: int, db: Session, payload: SyncPayload) -> dict[int, Course]:
    stored = {
        c.canvas_course_id: c for c in db.scalars(select(Course).where(Course.user_id == user_id))
    }
    taken = {c.key for c in stored.values()}
    colors = [c.color_key for c in stored.values()]
    for item in payload.courses:
        code, title = split_course_name(item.name)
        row = stored.get(item.id)
        if row is None:
            key = course_key(item.name, taken)
            taken.add(key)
            color = color_key(key, colors)
            colors.append(color)
            row = Course(
                user_id=user_id,
                canvas_course_id=item.id,
                key=key,
                code=code,
                name=title,
                color_key=color,
            )
            db.add(row)
            stored[item.id] = row
        else:
            row.code, row.name = code, title
        if item.instructor_name is not None:
            row.instructor = item.instructor_name[:200]
        if item.term is not None:
            row.term = item.term[:64]
        if item.term_start is not None:
            row.term_start = item.term_start
        if item.term_end is not None:
            row.term_end = item.term_end
        if item.syllabus_body is not None:
            row.syllabus_text = item.syllabus_body
        # Canvas's own grade. A full sync always sends both fields (null when the course hides
        # totals, which clears an old value); the 15-minute announcement check leaves them out,
        # which keeps what the last full sync stored.
        if "canvas_current_score" in item.model_fields_set:
            row.canvas_current_score = item.canvas_current_score
        if "canvas_current_grade" in item.model_fields_set:
            grade = item.canvas_current_grade
            row.canvas_current_grade = grade[:32] if grade is not None else None
        if item.time_zone is not None:
            row.time_zone = item.time_zone[:64]
        if item.term_source is not None:
            row.term_source = item.term_source[:32]
        if item.apply_assignment_group_weights is not None:
            row.apply_assignment_group_weights = item.apply_assignment_group_weights
    db.flush()
    _store_course_extras(user_id, db, payload, stored)
    return stored


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _store_course_extras(
    user_id: int, db: Session, payload: SyncPayload, courses: dict[int, Course]
) -> None:
    """Staff, documents and external links, per course (spec sections 3.3, 3.5 and 5.2)."""
    staff = {
        (r.course_id, r.canvas_user_id): r
        for r in db.scalars(select(CourseStaff).where(CourseStaff.user_id == user_id))
    }
    documents = {
        (r.course_id, r.canvas_key): r
        for r in db.scalars(select(CourseDocument).where(CourseDocument.user_id == user_id))
    }
    links = {
        (r.course_id, r.url): r
        for r in db.scalars(select(ExternalLink).where(ExternalLink.user_id == user_id))
    }
    for item in payload.courses:
        course_id = courses[item.id].id
        _store_staff(user_id, db, item, course_id, staff)
        _store_documents(user_id, db, item, course_id, documents, payload.captured_at)
        for link in item.external_links:
            url = link.url[:2000]
            row = links.get((course_id, url))
            if row is None:
                row = links[(course_id, url)] = ExternalLink(
                    user_id=user_id, course_id=course_id, url=url, title=""
                )
                db.add(row)
            row.title = (link.title or url)[:500]
            row.kind = None if link.kind is None else link.kind[:32]
    db.flush()


def _store_staff(user_id: int, db: Session, item: CourseItem, course_id: int, staff: dict) -> None:
    for member in item.staff:
        # Canvas user ids are numbers sent as text; anything else cannot match a poster.
        if not member.id.isascii() or not member.id.isdigit():
            continue
        canvas_user_id = int(member.id)
        row = staff.get((course_id, canvas_user_id))
        if row is None:
            row = staff[(course_id, canvas_user_id)] = CourseStaff(
                user_id=user_id, course_id=course_id, canvas_user_id=canvas_user_id
            )
            db.add(row)
        if member.name is not None or row.name is None:
            row.name = (member.name or "")[:200]
        row.role = member.role
        if member.role_label is not None:
            row.role_label = member.role_label[:100]


RESERVED_DOCUMENT_KEYS = frozenset({"student_paste"})  # see `app.pipeline.syllabus_step.PASTE_KEY`


def _store_documents(
    user_id: int,
    db: Session,
    item: CourseItem,
    course_id: int,
    documents: dict,
    captured_at: datetime,
) -> None:
    found: list[tuple[str, str | None, str | None, str | None, str, str | None]] = [
        (d.id, d.purpose, d.title, d.source, d.status, d.text)
        for d in item.documents
        if d.id[:64] not in RESERVED_DOCUMENT_KEYS  # the student's own paste is never replaced
    ]
    if item.syllabus_body:
        found.append((SYLLABUS_KEY, "syllabus", "Syllabus", SYLLABUS_KEY, "ok", item.syllabus_body))
    for key, purpose, title, source, status, text in found:
        canvas_key = key[:64]
        row = documents.get((course_id, canvas_key))
        if row is None:
            row = documents[(course_id, canvas_key)] = CourseDocument(
                user_id=user_id, course_id=course_id, canvas_key=canvas_key, title=""
            )
            db.add(row)
        row.title = (title or canvas_key)[:500]
        if purpose is not None:
            row.purpose = purpose[:32]
        if source is not None:
            row.source = source[:32]
        row.status = status[:32]
        if status == "ok" and text is not None:
            new_hash = _text_hash(text)
            if row.content_hash != new_hash:
                row.text, row.content_hash = text, new_hash
            row.fetched_at = captured_at
        elif status not in _KEEP_TEXT_STATUSES:
            row.text = row.content_hash = None


def _by_canvas_id(db: Session, model, user_id: int) -> dict[tuple[int, int], object]:
    rows = db.scalars(select(model).where(model.user_id == user_id))
    return {(r.course_id, r.canvas_id): r for r in rows}


def _store_items(
    user_id: int, db: Session, payload: SyncPayload, courses: dict[int, Course]
) -> dict[str, int]:
    course_row = {canvas: row.id for canvas, row in courses.items()}

    groups = _by_canvas_id(db, AssignmentGroup, user_id)
    group_name: dict[int, str] = {}
    for item in payload.assignment_groups:
        key = (course_row[item.course_id], item.id)
        row = groups.get(key)
        if row is None:
            row = groups[key] = AssignmentGroup(
                user_id=user_id, course_id=key[0], canvas_id=item.id, name=item.name[:200]
            )
            db.add(row)
        row.name = item.name[:200]
        row.weight_pct = item.weight
        row.rules = (
            None
            if item.rules is None
            else {
                "drop_lowest": item.rules.drop_lowest,
                "drop_highest": item.rules.drop_highest,
                "never_drop": list(item.rules.never_drop),
            }
        )
        group_name[item.id] = item.name
    db.flush()
    group_row = {canvas_id: row.id for (_, canvas_id), row in groups.items()}

    assessments = _by_canvas_id(db, Assessment, user_id)
    for item in payload.assignments:
        key = (course_row[item.course_id], item.id)
        row = assessments.get(key)
        if row is None:
            row = assessments[key] = Assessment(
                user_id=user_id,
                course_id=key[0],
                canvas_id=item.id,
                name=item.name[:255],
                type=assessment_type(
                    item.name, group_name.get(item.group_id or -1), is_quiz=item.is_quiz
                ),
                due_at=item.due_at,
                canvas_due_at=item.due_at,
            )
            db.add(row)
        elif row.canvas_due_at != item.due_at:
            # Canvas's own date changed: Canvas wins over anything Runway applied before.
            if row.due_at != item.due_at:
                row.moved_from = row.due_at
            row.due_at = item.due_at
            row.canvas_due_at = item.due_at
            row.due_source = "canvas"
        row.name = item.name[:255]
        # Re-derived every sync (nothing else writes it), so a renamed item or a rule fix reaches
        # rows stored before it.
        row.type = assessment_type(
            item.name, group_name.get(item.group_id or -1), is_quiz=item.is_quiz
        )
        row.points_possible = item.points_possible
        row.omit_from_final_grade = item.omit_from_final_grade
        row.unlock_at = item.unlock_at
        row.lock_at = item.lock_at
        row.submission_types = [t[:100] for t in item.submission_types] or None
        row.group_id = None if item.group_id is None else group_row.get(item.group_id)
    db.flush()
    assessment_row = {canvas_id: row for (_, canvas_id), row in assessments.items()}

    submissions = {
        s.assessment_id: s
        for s in db.scalars(select(Submission).where(Submission.user_id == user_id))
    }
    comments: dict[int, set[tuple[str | None, str]]] = {}
    for c in db.scalars(select(FeedbackComment).where(FeedbackComment.user_id == user_id)):
        comments.setdefault(c.submission_id, set()).add((c.author, c.text))
    new_comments = 0
    for item in payload.submissions:
        assessment = assessment_row[item.assignment_id]
        row = submissions.get(assessment.id)
        if row is None:
            row = submissions[assessment.id] = Submission(
                user_id=user_id, assessment_id=assessment.id
            )
            db.add(row)
        row.score = item.score
        row.submitted_at = item.submitted_at
        row.graded_at = item.graded_at
        row.class_mean = item.class_mean
        if item.comments:
            db.flush()
            seen = comments.setdefault(row.id, set())
            for comment in item.comments:
                author = None if comment.author is None else comment.author[:200]
                if (author, comment.text) in seen:
                    continue
                seen.add((author, comment.text))
                db.add(
                    FeedbackComment(
                        user_id=user_id, submission_id=row.id, author=author, text=comment.text
                    )
                )
                new_comments += 1

    announcements = _by_canvas_id(db, Announcement, user_id)
    courses_with_announcements = {course_id for course_id, _ in announcements}
    history_before = payload.captured_at - timedelta(days=HISTORY_DAYS)
    for item in payload.announcements:
        key = (course_row[item.course_id], item.id)
        row = announcements.get(key)
        author = None if item.author_name is None else item.author_name[:200]
        new_hash = content_hash(item.title, item.body)
        if row is None:
            row = announcements[key] = Announcement(
                user_id=user_id,
                course_id=key[0],
                canvas_id=item.id,
                title=item.title,
                body=item.body,
                state=(
                    "processed"
                    if key[0] not in courses_with_announcements and item.posted_at < history_before
                    else "new"
                ),
            )
            db.add(row)
        else:
            # Rows stored before migration 0004 have no hash yet: compute it from the text.
            old_hash = row.content_hash or content_hash(row.title, row.body)
            if old_hash != new_hash:
                row.title, row.body, row.state = item.title, item.body, "new"
                row.previous_hash = old_hash
        row.content_hash = new_hash
        row.author = author
        row.author_canvas_id = None if item.author_id is None else item.author_id[:64]
        row.posted_at = item.posted_at
        row.posted_at_source = item.posted_at_source
        row.is_section_specific = item.is_section_specific
        row.has_images = item.has_images
        row.attachments = [
            {"id": a.id, "displayName": a.display_name, "contentType": a.content_type}
            for a in item.attachments
        ] or None
        row.links = [{"url": link.url, "kind": link.kind} for link in item.links] or None

    files = _by_canvas_id(db, CourseFile, user_id)
    for item in payload.files:
        key = (course_row[item.course_id], item.id)
        row = files.get(key)
        if row is None:
            row = files[key] = CourseFile(
                user_id=user_id, course_id=key[0], canvas_id=item.id, display_name=item.display_name
            )
            db.add(row)
        row.display_name = item.display_name
    db.flush()
    return {"comments": new_comments}


def ingest(user_id: int, device_id: int | None, db: Session, payload: SyncPayload) -> IngestResult:
    """Store `payload` for `user_id` and record what changed. Does not commit."""
    previous = load_state(user_id, db)
    courses = _store_courses(user_id, db, payload)
    _store_items(user_id, db, payload, courses)
    found = detect_changes(previous, state_from_payload(payload))

    log = [
        {"text": f"Connected to {payload.canvas_host}", "done": True},
        {"text": f"Found your courses · {_plural(len(payload.courses), 'course')}", "done": True},
        {
            "text": (
                "Read assignments and announcements · "
                f"{_plural(len(payload.assignments), 'assignment')} · "
                f"{_plural(len(payload.announcements), 'announcement')}"
            ),
            "done": True,
        },
        {"text": f"Found what changed · {_plural(len(found), 'change')}", "done": True},
    ]
    sync = Sync(
        user_id=user_id,
        device_id=device_id,
        payload_hash=payload_hash(payload),
        status=STATUS_QUEUED,
        log=log,
    )
    db.add(sync)
    db.flush()
    save_changes(user_id, db, sync.id, found)
    return IngestResult(sync, found)
