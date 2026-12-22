"""A fresh in-memory database holding the same rows for two students, A and B."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from app.db import Base, make_engine
from app.models import (
    AgentRun,
    AgentStep,
    Announcement,
    Assessment,
    AssignmentGroup,
    Change,
    ConfidenceSnapshot,
    Course,
    CourseDocument,
    CourseFile,
    CourseStaff,
    DateConflict,
    DecisionCard,
    Device,
    ExternalLink,
    Fact,
    FeedbackComment,
    PlanBlock,
    PlanVersion,
    Submission,
    Sync,
    User,
)

WHEN = datetime(2026, 11, 30, 15, 12, tzinfo=UTC)


@pytest.fixture
def db():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def make_student(db: Session, email: str) -> SimpleNamespace:
    """One row in every owned table a router reads. Canvas ids are the same for every student,
    as for two students in one Canvas course."""

    def add(row):
        db.add(row)
        db.flush()
        return row

    user = add(User(email=email, name="Test Student"))
    mine = {"user_id": user.id}
    course = add(
        Course(
            **mine,
            canvas_course_id=4411,
            key="STAT",
            code="STAT 301",
            name="Statistics",
            color_key="class-stat",
        )
    )
    group = add(AssignmentGroup(**mine, course_id=course.id, canvas_id=9, name="Quizzes"))
    assessment = add(
        Assessment(
            **mine,
            course_id=course.id,
            group_id=group.id,
            canvas_id=77,
            name="Midterm 2",
            type="exam",
            due_at=WHEN,
        )
    )
    submission = add(Submission(**mine, assessment_id=assessment.id, score=12.5))
    feedback = add(FeedbackComment(**mine, submission_id=submission.id, text="Good setup."))
    announcement = add(
        Announcement(**mine, course_id=course.id, canvas_id=301, title="Date", body="Moved.")
    )
    course_file = add(
        CourseFile(**mine, course_id=course.id, canvas_id=55, display_name="Syllabus.pdf")
    )
    device = add(Device(**mine, name="Laptop", token_hash=f"hash-{user.id}"))
    sync = add(Sync(**mine, device_id=device.id, payload_hash="abc", received_at=WHEN))
    change = add(
        Change(
            **mine,
            sync_id=sync.id,
            kind="announcement",
            entity_type="announcement",
            entity_id=announcement.id,
        )
    )
    fact = add(
        Fact(
            **mine,
            change_id=change.id,
            assessment_id=assessment.id,
            kind="date_change",
            status="active",
        )
    )
    confidence = add(
        ConfidenceSnapshot(
            **mine, course_id=course.id, value=0.82, label="On track", runway_value=0.82
        )
    )
    version = add(PlanVersion(**mine, version_no=14, reason="initial", is_current=True))
    block = add(
        PlanBlock(
            **mine,
            plan_version_id=version.id,
            block_key="blk_1_1",
            course_id=course.id,
            assessment_id=assessment.id,
            title="Review",
            starts_at=WHEN,
            ends_at=WHEN,
        )
    )
    card = add(
        DecisionCard(
            **mine,
            kind="change",
            state="applied",
            course_id=course.id,
            fact_id=fact.id,
            title="Midterm 2 moved",
        )
    )
    staff = add(
        CourseStaff(
            **mine, course_id=course.id, canvas_user_id=88, name="Prof. Lee", role="Teacher"
        )
    )
    document = add(
        CourseDocument(**mine, course_id=course.id, canvas_key="syllabus_body", title="Syllabus")
    )
    link = add(ExternalLink(**mine, course_id=course.id, title="Piazza", url="https://example.com"))
    conflict = add(
        DateConflict(
            **mine,
            assessment_id=assessment.id,
            announcement_id=announcement.id,
            announcement_due_at=WHEN,
            canvas_due_at=WHEN,
            quote="Midterm 2 is moving.",
        )
    )
    run = add(AgentRun(**mine, trigger="sync"))
    step = add(AgentStep(**mine, run_id=run.id, n=1, kind="model", name="plan"))
    db.commit()

    return SimpleNamespace(
        user=user,
        course=course,
        group=group,
        assessment=assessment,
        submission=submission,
        feedback=feedback,
        announcement=announcement,
        course_file=course_file,
        staff=staff,
        document=document,
        link=link,
        conflict=conflict,
        device=device,
        sync=sync,
        change=change,
        fact=fact,
        confidence=confidence,
        version=version,
        block=block,
        card=card,
        run=run,
        step=step,
    )


@pytest.fixture
def a(db):
    return make_student(db, "a@example.com")


@pytest.fixture
def b(db):
    return make_student(db, "b@example.com")
