"""What Canvas says: courses, grades, feedback, announcements and files.

The `canvas_*` unique constraints are what ingest upserts by, so a repeated sync adds nothing.
All text from Canvas is untrusted.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, String, Text, UniqueConstraint, false, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.types import (
    IdMixin,
    LongText,
    OwnedMixin,
    UTCDateTime,
    one_of,
    owned_by,
    utcnow,
)

ASSESSMENT_TYPES = ("quiz", "essay", "project", "exam", "final", "other")
ANNOUNCEMENT_STATES = ("new", "processed", "held")
DUE_SOURCES = ("canvas", "announcement", "syllabus", "student")
CONFLICT_STATES = ("open", "chose_announcement", "chose_canvas", "resolved_by_canvas")


class Course(IdMixin, OwnedMixin, Base):
    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("user_id", "canvas_course_id"),
        UniqueConstraint("user_id", "key"),
    )

    canvas_course_id: Mapped[int] = mapped_column(BigInteger)
    key: Mapped[str] = mapped_column(String(32))  # "STAT"
    code: Mapped[str] = mapped_column(String(64))  # "STAT 301"
    name: Mapped[str] = mapped_column(String(255))
    short_name: Mapped[str | None] = mapped_column(String(100))
    instructor: Mapped[str | None] = mapped_column(String(200))
    term: Mapped[str | None] = mapped_column(String(64))
    term_start: Mapped[date | None]
    term_end: Mapped[date | None]
    color_key: Mapped[str] = mapped_column(String(32))  # a design token name
    goal_letter: Mapped[str | None] = mapped_column(String(2))
    goal_pct: Mapped[float | None]
    syllabus_text: Mapped[str | None] = mapped_column(LongText)
    # Canvas's own current grade for the student (the Grades page total, with drop rules, excused
    # work and the course's weighting already applied). Null when the course hides totals.
    canvas_current_score: Mapped[float | None]
    canvas_current_grade: Mapped[str | None] = mapped_column(String(32))
    time_zone: Mapped[str | None] = mapped_column(String(64))  # IANA name, for local dates
    # False for a points course: the grade is total points earned over total points possible.
    apply_assignment_group_weights: Mapped[bool] = mapped_column(
        default=True, server_default=true()
    )
    term_source: Mapped[str | None] = mapped_column(String(32))  # which source gave the term dates
    # Migration 0006: what the syllabus extractor (`app/ai/syllabus.py`) found, kept per course.
    # `grading_scale`: {"source": "syllabus", "cutoffs": [{"letter", "minPct", "quote"}], ...}; the
    # letter-grade boundaries of THIS class. Null when the syllabus gave none (the default UW scale
    # applies). `syllabus_context`: weights, dated assessments, policies and what was dropped.
    grading_scale: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    syllabus_context: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    syllabus_hash: Mapped[str | None] = mapped_column(String(64))  # of the text last extracted


class CourseStaff(IdMixin, OwnedMixin, Base):
    """Who teaches a course, to tell an instructor's post from anyone else's. Rows are only added:
    a TA who leaves still wrote valid posts."""

    __tablename__ = "course_staff"
    __table_args__ = (
        owned_by("course_id", "courses"),
        UniqueConstraint("course_id", "canvas_user_id"),
    )

    course_id: Mapped[int]
    canvas_user_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(32))  # Canvas enrollment type, e.g. TeacherEnrollment
    role_label: Mapped[str | None] = mapped_column(String(100))
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AssignmentGroup(IdMixin, OwnedMixin, Base):
    __tablename__ = "assignment_groups"
    __table_args__ = (
        owned_by("course_id", "courses"),
        UniqueConstraint("course_id", "canvas_id"),
    )

    course_id: Mapped[int]
    canvas_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(200))
    weight_pct: Mapped[float | None]
    # Canvas's drop rules (drop_lowest, drop_highest, never_drop), as the grade engine reads them.
    rules: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))


class Assessment(IdMixin, OwnedMixin, Base):
    __tablename__ = "assessments"
    __table_args__ = (
        owned_by("course_id", "courses"),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("course_id", "canvas_id"),
        one_of("type", *ASSESSMENT_TYPES),
        one_of("due_source", *DUE_SOURCES),
    )

    course_id: Mapped[int]
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("assignment_groups.id", ondelete="SET NULL")
    )
    canvas_id: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(String(255))
    type: Mapped[str] = mapped_column(String(16), default="other")
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # what Runway believes
    # What Canvas last reported. It differs from `due_at` after Runway applies an announced
    # change, so the next sync does not undo it (gap B1 in docs/task-briefs/gaps.md).
    canvas_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    moved_from: Mapped[datetime | None] = mapped_column(UTCDateTime)
    points_possible: Mapped[float | None]
    status: Mapped[str] = mapped_column(String(32), default="Not started")
    # Where `due_at` came from, so a later sync does not overwrite a date the student chose.
    due_source: Mapped[str] = mapped_column(String(16), default="canvas", server_default="canvas")
    omit_from_final_grade: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Study minutes the student asked for in Study Buddy (add or remove a block). None = the
    # planner's own figure; 0 = no study blocks for this item. Sync never writes it.
    plan_minutes: Mapped[int | None] = mapped_column(default=None)
    unlock_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    lock_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    submission_types: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))


class Submission(IdMixin, OwnedMixin, Base):
    __tablename__ = "submissions"
    __table_args__ = (
        owned_by("assessment_id", "assessments"),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("assessment_id"),
    )

    assessment_id: Mapped[int]
    score: Mapped[float | None]
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    graded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    class_mean: Mapped[float | None]


class FeedbackComment(IdMixin, OwnedMixin, Base):
    __tablename__ = "feedback_comments"
    __table_args__ = (owned_by("submission_id", "submissions"),)

    submission_id: Mapped[int]
    author: Mapped[str | None] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)


class Announcement(IdMixin, OwnedMixin, Base):
    __tablename__ = "announcements"
    __table_args__ = (
        owned_by("course_id", "courses"),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("course_id", "canvas_id"),
        one_of("state", *ANNOUNCEMENT_STATES),
    )

    course_id: Mapped[int]
    canvas_id: Mapped[int] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(LongText)
    author: Mapped[str | None] = mapped_column(String(200))
    posted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    state: Mapped[str] = mapped_column(String(16), default="new")
    author_canvas_id: Mapped[str | None] = mapped_column(String(64))  # matches course_staff
    posted_at_source: Mapped[str | None] = mapped_column(String(32))  # which Canvas field gave it
    # Canvas has no edited time, so an edit is a changed hash (docs/canvas-ingest-spec.md 5).
    content_hash: Mapped[str | None] = mapped_column(String(64))
    previous_hash: Mapped[str | None] = mapped_column(String(64))
    is_section_specific: Mapped[bool] = mapped_column(default=False, server_default=false())
    attachments: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))
    links: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))
    has_images: Mapped[bool] = mapped_column(default=False, server_default=false())


class CourseFile(IdMixin, OwnedMixin, Base):
    __tablename__ = "course_files"
    __table_args__ = (
        owned_by("course_id", "courses"),
        UniqueConstraint("course_id", "canvas_id"),
    )

    course_id: Mapped[int]
    canvas_id: Mapped[int] = mapped_column(BigInteger)
    display_name: Mapped[str] = mapped_column(String(500))
    text: Mapped[str | None] = mapped_column(LongText)


class CourseDocument(IdMixin, OwnedMixin, Base):
    """A syllabus or other course page, kept as text for the syllabus extractor."""

    __tablename__ = "course_documents"
    __table_args__ = (
        owned_by("course_id", "courses"),
        UniqueConstraint("course_id", "canvas_key"),
    )

    course_id: Mapped[int]
    canvas_key: Mapped[str] = mapped_column(String(64))  # "page:77", "file:55", "syllabus_body"
    purpose: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(500))
    source: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str | None] = mapped_column(String(32))
    text: Mapped[str | None] = mapped_column(LongText)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ExternalLink(IdMixin, OwnedMixin, Base):
    """A link found in a course that leads outside Canvas. Only recorded, never followed."""

    __tablename__ = "external_links"
    __table_args__ = (owned_by("course_id", "courses"),)

    course_id: Mapped[int]
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str] = mapped_column(String(2000))
    kind: Mapped[str | None] = mapped_column(String(32))


class DateConflict(IdMixin, OwnedMixin, Base):
    """An announcement says one date and Canvas shows another (docs/canvas-ingest-spec.md 7)."""

    __tablename__ = "date_conflicts"
    __table_args__ = (
        owned_by("assessment_id", "assessments"),
        owned_by("announcement_id", "announcements"),
        one_of("state", *CONFLICT_STATES),
    )

    assessment_id: Mapped[int]
    announcement_id: Mapped[int]
    announcement_due_at: Mapped[datetime] = mapped_column(UTCDateTime)
    canvas_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    quote: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(24), default="open")
    chosen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
