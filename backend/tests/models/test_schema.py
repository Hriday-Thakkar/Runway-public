"""The table list, the constraints other tracks rely on, and the column types."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError, StatementError

from app.db import Base
from app.models import (
    Announcement,
    Assessment,
    Course,
    DecisionCard,
    Device,
    PlanBlock,
    PlanVersion,
    Sync,
    User,
)

# Build plan I1. Migration 1.
SLICE_TABLES = {
    "users", "sessions", "devices", "pair_codes", "courses", "assignment_groups", "assessments",
    "submissions", "feedback_comments", "announcements", "course_files", "syncs", "changes",
    "facts", "confidence_snapshots", "plan_versions", "plan_blocks", "decision_cards",
    "agent_runs", "agent_steps",
}  # fmt: skip


# Migration 3. A share belongs to two people, so these have no `user_id` (see
# tests/models/test_sharing_tables.py). The other tables of migration 2 are not built yet.
SHARING_TABLES = {"shares", "view_log", "supporter_notes"}


# Migration 4: what the Canvas survey found we need (docs/canvas-ingest-spec.md section 6).
SURVEY_TABLES = {"course_staff", "course_documents", "external_links", "date_conflicts"}


def test_exactly_the_built_tables():
    assert set(Base.metadata.tables) == SLICE_TABLES | SHARING_TABLES | SURVEY_TABLES


def test_every_student_table_has_an_indexed_user_id():
    for name, table in Base.metadata.tables.items():
        if name == "users" or name in SHARING_TABLES:
            continue
        assert not table.c.user_id.nullable, name
        assert any(next(iter(ix.columns)).name == "user_id" for ix in table.indexes), name


def rejected(db, row):
    db.add(row)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def course(user_id: int, **changes) -> Course:
    values = {"canvas_course_id": 4411, "key": "NEW", "code": "X 1", "name": "X"}
    return Course(user_id=user_id, color_key="class-stat", **(values | changes))


def test_ingest_upsert_keys_are_unique(db, a):
    uid, cid = a.user.id, a.course.id
    rejected(db, course(uid))
    rejected(db, course(a.user.id, canvas_course_id=1, key="STAT"))
    rejected(db, Assessment(user_id=a.user.id, course_id=a.course.id, canvas_id=77, name="x"))
    rejected(
        db,
        Announcement(user_id=a.user.id, course_id=a.course.id, canvas_id=301, title="x", body="y"),
    )
    assert (uid, cid) == (a.user.id, a.course.id)


def test_two_students_can_share_canvas_ids(db, a, b):
    assert a.course.canvas_course_id == b.course.canvas_course_id
    assert a.assessment.canvas_id == b.assessment.canvas_id


def test_a_child_cannot_point_at_another_students_parent(db, a, b):
    rejected(db, Assessment(user_id=b.user.id, course_id=a.course.id, canvas_id=5, name="x"))
    rejected(
        db,
        PlanBlock(
            user_id=b.user.id, plan_version_id=a.version.id, block_key="k", title="x",
            starts_at=a.block.starts_at, ends_at=a.block.ends_at,
        ),
    )  # fmt: skip


def test_two_writers_cannot_save_the_same_plan_version(db, a):
    rejected(db, PlanVersion(user_id=a.user.id, version_no=14, reason="again"))


def test_unknown_values_are_rejected(db, a):
    rejected(db, User(email="c@example.com", name="C", role="root"))
    rejected(db, DecisionCard(user_id=a.user.id, kind="change", state="deleted", title="x"))


def count(db, model, user_id: int) -> int:
    column = model.id if model is User else model.user_id
    return db.scalar(select(func.count()).select_from(model).where(column == user_id))


def test_deleting_a_user_removes_all_their_rows_and_no_one_elses(db, a, b):
    skipped = {"pair_codes"} | SHARING_TABLES
    tables = [m.class_ for m in Base.registry.mappers if m.class_.__tablename__ not in skipped]
    uid, other = a.user.id, b.user.id
    before = {m: count(db, m, other) for m in tables}

    db.execute(delete(User).where(User.id == uid))
    db.commit()

    assert {m.__tablename__: count(db, m, uid) for m in tables if count(db, m, uid)} == {}
    assert {m: count(db, m, other) for m in tables} == before


def test_deleting_a_device_keeps_its_syncs(db, a):
    db.execute(delete(Device).where(Device.id == a.device.id))
    db.commit()
    assert db.get(Sync, a.sync.id).device_id is None


def test_times_are_stored_as_utc(db, a):
    chicago = timezone(timedelta(hours=-6))
    a.assessment.due_at = datetime(2026, 12, 11, 11, 0, 0, 123456, tzinfo=chicago)
    db.commit()
    db.expire_all()

    assert a.assessment.due_at.isoformat() == "2026-12-11T17:00:00+00:00"


def test_a_time_without_a_timezone_is_refused(db, a):
    a.assessment.due_at = datetime(2026, 12, 11, 11, 0)
    with pytest.raises(StatementError, match="timezone"):
        db.commit()


def test_an_empty_json_value_is_sql_null(db, a):
    assert db.scalar(select(func.count()).where(PlanVersion.snapshot.is_(None))) == 1
