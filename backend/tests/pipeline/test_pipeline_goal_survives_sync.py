"""A student's goal is theirs: a sync scores against it and never rewrites it (G1)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import ConfidenceSnapshot, Course
from tests.pipeline.test_pipeline_process_sync_grades import demo_grades, snapshots
from tests.pipeline.world import add_change, make_student, run


def test_a_sync_keeps_the_goal_and_scores_against_it(engine, kit):
    world = make_student(engine)
    sub = demo_grades(engine, world)
    with Session(engine) as db, db.begin():
        course = db.get(Course, world.stat)
        course.goal_letter, course.goal_pct = "B", 83.0
    add_change(engine, world, "grade_posted", "submission", sub)
    gw, _ = kit.gateway()
    run(engine, world, gw)

    with Session(engine) as db:
        course = db.get(Course, world.stat)
        assert (course.goal_letter, course.goal_pct) == ("B", 83.0)
    newest = snapshots(engine, world)[-1]
    assert isinstance(newest, ConfidenceSnapshot)
    assert newest.signals["target_defaulted"] is False  # it used the student's goal, not 90
