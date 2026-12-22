"""Migration 4: staff, date conflicts, documents, links, and the columns added to old tables."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Announcement,
    Assessment,
    AssignmentGroup,
    Course,
    CourseDocument,
    CourseStaff,
    DateConflict,
    ExternalLink,
)
from tests.models.test_migrations import BACKEND
from tests.models.test_schema import rejected

WHEN = datetime(2026, 12, 11, 17, 0, tzinfo=UTC)


def test_new_columns_default_to_what_old_rows_mean(db, a):
    # A row written before migration 4 (or by ingest that does not know the columns yet).
    assert a.course.apply_assignment_group_weights is True
    assert a.course.time_zone is None and a.course.term_source is None
    assert a.assessment.due_source == "canvas"
    assert a.assessment.omit_from_final_grade is False
    assert a.assessment.submission_types is None
    assert a.group.rules is None
    assert a.announcement.is_section_specific is False and a.announcement.has_images is False
    assert a.announcement.content_hash is None and a.announcement.author_canvas_id is None


def test_rules_and_lists_round_trip_as_json(db, a):
    a.group.rules = {"drop_lowest": 1, "never_drop": [71]}
    a.assessment.submission_types = ["online_quiz"]
    a.announcement.attachments = [{"name": "key.pdf"}]
    db.commit()
    db.expire_all()
    assert db.get(AssignmentGroup, a.group.id).rules == {"drop_lowest": 1, "never_drop": [71]}
    assert db.get(Assessment, a.assessment.id).submission_types == ["online_quiz"]
    assert db.get(Announcement, a.announcement.id).attachments == [{"name": "key.pdf"}]


def test_a_due_date_source_must_be_known(db, a):
    for source in ("canvas", "announcement", "syllabus", "student"):
        a.assessment.due_source = source
        db.flush()
    a.assessment.due_source = "rumour"
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_a_conflict_state_must_be_known(db, a):
    a.conflict.state = "chose_canvas"
    db.flush()
    a.conflict.state = "maybe"
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_one_staff_row_per_person_per_course(db, a, b):
    rejected(
        db,
        CourseStaff(
            user_id=a.user.id, course_id=a.course.id, canvas_user_id=88, name="x", role="Teacher"
        ),
    )
    # The same Canvas person in another student's copy of the course is fine.
    assert b.staff.canvas_user_id == a.staff.canvas_user_id


def test_one_document_per_key_per_course(db, a):
    rejected(
        db,
        CourseDocument(
            user_id=a.user.id, course_id=a.course.id, canvas_key="syllabus_body", title="again"
        ),
    )


def test_survey_rows_cannot_point_at_another_students_parent(db, a, b):
    rejected(
        db,
        CourseStaff(
            user_id=b.user.id, course_id=a.course.id, canvas_user_id=1, name="x", role="Teacher"
        ),
    )
    rejected(db, ExternalLink(user_id=b.user.id, course_id=a.course.id, title="x", url="u"))
    rejected(
        db,
        DateConflict(
            user_id=b.user.id,
            assessment_id=a.assessment.id,
            announcement_id=b.announcement.id,
            announcement_due_at=WHEN,
            quote="q",
        ),
    )
    rejected(
        db,
        DateConflict(
            user_id=b.user.id,
            assessment_id=b.assessment.id,
            announcement_id=a.announcement.id,
            announcement_due_at=WHEN,
            quote="q",
        ),
    )


def test_deleting_an_assessment_or_announcement_removes_its_conflict(db, a):
    conflict_id = a.conflict.id
    db.delete(a.announcement)
    db.commit()
    assert db.get(DateConflict, conflict_id) is None


def test_deleting_a_course_removes_its_survey_rows(db, a):
    kept = [(CourseStaff, a.staff.id), (CourseDocument, a.document.id), (ExternalLink, a.link.id)]
    db.delete(db.get(Course, a.course.id))
    db.commit()
    for model, row_id in kept:
        assert db.get(model, row_id) is None


def test_migration_4_marks_applied_announcement_dates_and_keeps_old_rows(tmp_path, monkeypatch):
    """Rows that exist before the upgrade survive it; a date Runway moved is marked as such."""
    url = f"sqlite:///{tmp_path}/old.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(BACKEND / "alembic.ini")
    command.upgrade(config, "0003")
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO users (id, email, name, role, timezone, autonomy, plain_backdrop, "
                "created_at) VALUES (1, 'a@example.com', 'A', 'student', 'America/Chicago', "
                "'ask_first', 0, '2026-11-30 00:00:00')"
            )
        )
        c.execute(
            text(
                "INSERT INTO courses (id, user_id, canvas_course_id, key, code, name, color_key) "
                "VALUES (1, 1, 1, 'STAT', 'STAT 301', 'Stats', 'class-stat')"
            )
        )
        for aid, due, canvas in (
            (1, "2026-12-11 17:00:00", "2026-12-09 17:00:00"),
            (2, "2026-12-09 17:00:00", "2026-12-09 17:00:00"),
            (3, None, None),
        ):
            c.execute(
                text(
                    "INSERT INTO assessments (id, user_id, course_id, canvas_id, name, type, "
                    "due_at, "
                    "canvas_due_at, status) "
                    "VALUES (:i, 1, 1, :i, 'x', 'exam', :d, :c, 'Not started')"
                ),
                {"i": aid, "d": due, "c": canvas},
            )

    command.upgrade(config, "0004")
    with engine.connect() as c:
        sources = dict(c.execute(text("SELECT id, due_source FROM assessments")).all())
        weights = c.execute(text("SELECT apply_assignment_group_weights FROM courses")).scalar()
    assert sources == {1: "announcement", 2: "canvas", 3: "canvas"}
    assert weights == 1

    # The migration itself (not only the model) refuses an unknown source.
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text("UPDATE assessments SET due_source = 'rumour' WHERE id = 1"))

    command.downgrade(config, "0003")
    with Session(engine) as s:
        assert s.execute(text("SELECT count(*) FROM assessments")).scalar() == 3
    engine.dispose()
