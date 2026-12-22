"""The database-backed AgentStore: what the planner sees, and the plan commit."""

from __future__ import annotations

from datetime import UTC, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.types import StaleVersionError
from app.engines.planner import build_plan
from app.models import (
    Assessment,
    ConfidenceSnapshot,
    PlanBlock,
    PlanVersion,
    Submission,
    repo,
)
from app.pipeline import store as store_module
from app.pipeline.store import DbAgentStore, ensure_baseline
from tests.pipeline.world import NOW, chicago, current_version, make_student, table, utc


def store(engine) -> DbAgentStore:
    return DbAgentStore(engine, now_factory=lambda: NOW)


def _extend(engine, world, **fields):
    with Session(engine) as db, db.begin():
        row = Assessment(user_id=world.user_id, canvas_id=fields.pop("canvas_id"), **fields)
        db.add(row)
        db.flush()
        return row.id


# --- planner inputs -----------------------------------------------------------------------------


def test_planner_inputs_are_aware_local_times_for_open_dated_assessments(engine):
    world = make_student(engine)
    inputs = store(engine).planner_inputs(world.user_id)
    by_title = {(a.class_key, a.title): a for a in inputs.assessments}
    mt2 = by_title["STAT", "Midterm 2"]
    assert mt2.id == str(world.mt2)
    assert mt2.kind == "exam"
    assert mt2.due.utcoffset() == timedelta(hours=-6)  # Chicago in December
    assert mt2.due.hour == 11  # 11:00 local, not 17:00 UTC
    assert mt2.due == chicago("2026-12-09T11:00")  # the same instant


def test_planner_inputs_leave_out_what_the_planner_cannot_prepare_for(engine):
    world = make_student(engine)
    undated = _extend(
        engine, world, canvas_id=91, course_id=world.stat, name="Reading", type="exam"
    )
    homework = _extend(
        engine,
        world,
        canvas_id=92,
        course_id=world.stat,
        name="Homework 9",
        type="other",
        due_at=chicago("2026-12-02T23:59"),
    )
    cancelled = _extend(
        engine,
        world,
        canvas_id=93,
        course_id=world.stat,
        name="Quiz 9",
        type="quiz",
        due_at=chicago("2026-12-05T23:59"),
        status="Cancelled",
    )
    graded = _extend(
        engine,
        world,
        canvas_id=94,
        course_id=world.stat,
        name="Quiz 7",
        type="quiz",
        due_at=chicago("2026-12-05T23:59"),
    )
    with Session(engine) as db, db.begin():
        db.add(Submission(user_id=world.user_id, assessment_id=graded, score=18.0))
    ids = {a.id for a in store(engine).planner_inputs(world.user_id).assessments}
    for left_out in (undated, homework, cancelled, graded, world.mt1):
        assert str(left_out) not in ids
    assert str(world.mt2) in ids


def test_planner_inputs_use_the_latest_confidence_label_and_week_scores(engine):
    world = make_student(engine)
    with Session(engine) as db, db.begin():
        db.add(
            ConfidenceSnapshot(
                user_id=world.user_id,
                course_id=world.stat,
                value=0.6,
                label="Needs attention",
                runway_value=0.6,
                reasons=[],
                created_at=utc("2026-11-29T12:00"),
            )
        )
    inputs = store(engine).planner_inputs(world.user_id)
    assert inputs.labels == {"STAT": "Needs attention"}  # ECON has none: planned as On track
    assert inputs.events == ()
    assert inputs.week_busyness  # a score for each week that holds an assessment
    assert all(day.weekday() == 0 for day in inputs.week_busyness)  # keyed by Monday


def test_courses_and_confidence_are_scoped_to_the_student(engine):
    a = make_student(engine, "a@example.com")
    b = make_student(engine, "b@example.com")
    sa = store(engine)
    assert {c.class_key for c in sa.courses(a.user_id)} == {"STAT", "ECON"}
    assert {c.course_id for c in sa.courses(a.user_id)} == {str(a.stat), str(a.econ)}
    assert sa.confidence(a.user_id, str(b.stat)) is None  # another student's course
    assert sa.confidence(a.user_id, "not-a-number") is None
    assert sa.confidence(a.user_id, "999999") is None


def test_confidence_is_computed_from_the_stored_grades(engine):
    world = make_student(engine)
    result = store(engine).confidence(world.user_id, str(world.stat))
    assert result is not None
    assert result.label in ("Strong", "On track", "Needs attention")


# --- the baseline and the current plan ------------------------------------------------------------


def test_the_baseline_is_built_once_and_matches_its_stored_blocks(engine):
    world = make_student(engine, baseline=False)
    with pytest.raises(LookupError):
        store(engine).current_plan(world.user_id)
    first = ensure_baseline(engine, world.user_id, now=NOW)
    again = ensure_baseline(engine, world.user_id, now=NOW)
    assert first.version_id == again.version_id == "v1"
    assert first.plan == again.plan
    stored = table(engine, world.user_id, PlanBlock)
    assert len(stored) == len(first.plan.blocks)
    assert {b.block_key for b in stored} == {b.id for b in first.plan.blocks}
    for block in stored:
        planned = next(b for b in first.plan.blocks if b.id == block.block_key)
        assert (block.starts_at, block.ends_at) == (planned.start, planned.end)
        assert block.why_text == planned.why


def test_the_current_plan_round_trips_through_the_database(engine):
    world = make_student(engine)
    view = store(engine).current_plan(world.user_id)
    assert view.version_id == "v1"
    assert view.plan.blocks  # reloaded from the stored JSON, with its aware times
    assert all(b.start.tzinfo is not None for b in view.plan.blocks)


# --- commit_plan ----------------------------------------------------------------------------------


def _next_plan(engine, world):
    s = store(engine)
    inputs = s.planner_inputs(world.user_id)
    base = s.current_plan(world.user_id)
    # a different plan: the same assessments planned a day later
    later = build_plan(
        assessments=inputs.assessments,
        labels={"STAT": "Needs attention", "ECON": "Needs attention"},
        now=NOW.astimezone(base.plan.blocks[0].start.tzinfo),
    )
    return s, base, later


def test_commit_plan_saves_the_next_version_and_its_blocks_atomically(engine):
    world = make_student(engine)
    s, base, plan = _next_plan(engine, world)
    assert plan != base.plan
    version = s.commit_plan(
        world.user_id, plan=plan, based_on=base.version_id, run_id="1", reason="agent:x"
    )
    assert version == "v2"
    rows = table(engine, world.user_id, PlanVersion)
    assert [(r.version_no, r.is_current, r.reason) for r in rows] == [
        (1, False, "Baseline plan"),
        (2, True, "agent:x"),
    ]
    assert current_version(engine, world.user_id).snapshot == plan.to_dict()
    new_blocks = [
        b for b in table(engine, world.user_id, PlanBlock) if b.plan_version_id == rows[1].id
    ]
    assert {b.block_key for b in new_blocks} == {b.id for b in plan.blocks}


def test_commit_plan_refuses_a_stale_base_and_writes_nothing(engine):
    world = make_student(engine)
    s, base, plan = _next_plan(engine, world)
    s.commit_plan(world.user_id, plan=plan, based_on="v1", run_id="1", reason="first")
    rows_before = len(table(engine, world.user_id, PlanBlock))
    with pytest.raises(StaleVersionError):
        s.commit_plan(world.user_id, plan=plan, based_on="v1", run_id="2", reason="second")
    assert [v.version_no for v in table(engine, world.user_id, PlanVersion)] == [1, 2]
    assert len(table(engine, world.user_id, PlanBlock)) == rows_before


@pytest.mark.parametrize("based_on", ["", "x", "v", "vv1", "v99", "1", "V1"])
def test_commit_plan_refuses_a_base_that_is_not_the_current_version(engine, based_on):
    world = make_student(engine)
    s, _, plan = _next_plan(engine, world)
    with pytest.raises(StaleVersionError):
        s.commit_plan(world.user_id, plan=plan, based_on=based_on, run_id="1", reason="r")
    assert len(table(engine, world.user_id, PlanVersion)) == 1


def test_a_failure_while_writing_blocks_rolls_the_whole_commit_back(engine, monkeypatch):
    world = make_student(engine)
    s, base, plan = _next_plan(engine, world)
    original = store_module._insert_version

    def insert_then_fail(db, *args, **kwargs):
        original(db, *args, **kwargs)
        raise RuntimeError("write failed after the blocks")

    monkeypatch.setattr(store_module, "_insert_version", insert_then_fail)
    blocks_before = len(table(engine, world.user_id, PlanBlock))
    with pytest.raises(RuntimeError):
        s.commit_plan(world.user_id, plan=plan, based_on="v1", run_id="1", reason="r")
    versions = table(engine, world.user_id, PlanVersion)
    assert [(v.version_no, v.is_current) for v in versions] == [(1, True)]  # still current
    assert len(table(engine, world.user_id, PlanBlock)) == blocks_before


def test_losing_the_race_for_the_next_number_is_a_stale_version(engine, monkeypatch):
    """The database's unique (user, version_no) decides between two writers."""
    world = make_student(engine)
    s, base, plan = _next_plan(engine, world)

    def duplicate_number(db, *args, **kwargs):
        raise IntegrityError("insert", {}, Exception("duplicate version_no"))

    monkeypatch.setattr(store_module, "_insert_version", duplicate_number)
    with pytest.raises(StaleVersionError):
        s.commit_plan(world.user_id, plan=plan, based_on="v1", run_id="1", reason="r")
    assert [(v.version_no, v.is_current) for v in table(engine, world.user_id, PlanVersion)] == [
        (1, True)
    ]


def test_the_database_rejects_two_rows_with_one_version_number(engine):
    world = make_student(engine)
    with pytest.raises(IntegrityError), Session(engine) as db, db.begin():
        db.add(PlanVersion(user_id=world.user_id, version_no=1, reason="dup", is_current=False))


def test_a_block_that_names_another_students_assessment_is_stored_unlinked(engine):
    a = make_student(engine, "a@example.com")
    b = make_student(engine, "b@example.com")
    s = store(engine)
    base = s.current_plan(a.user_id)
    inputs = s.planner_inputs(a.user_id)
    foreign = type(inputs.assessments[0])(
        id=str(b.mt2),
        class_key="STAT",
        title="Not mine",
        kind="exam",
        due=next(a.due for a in inputs.assessments if a.title == "Midterm 2"),
        minutes=None,
    )
    plan = build_plan(
        assessments=[foreign], labels={}, now=NOW.astimezone(base.plan.blocks[0].start.tzinfo)
    )
    s.commit_plan(a.user_id, plan=plan, based_on="v1", run_id="1", reason="r")
    new_id = current_version(engine, a.user_id).id
    linked = [
        b_.assessment_id
        for b_ in table(engine, a.user_id, PlanBlock)
        if b_.plan_version_id == new_id
    ]
    assert linked and all(x is None for x in linked)


def test_the_commit_stamps_the_time_it_is_given(engine):
    world = make_student(engine)
    s, base, plan = _next_plan(engine, world)
    s.commit_plan(world.user_id, plan=plan, based_on="v1", run_id="1", reason="r")
    assert current_version(engine, world.user_id).created_at == NOW.astimezone(UTC)


def test_one_student_cannot_commit_over_another_students_plan(engine):
    a = make_student(engine, "a@example.com")
    b = make_student(engine, "b@example.com")
    s, base, plan = _next_plan(engine, a)
    s.commit_plan(a.user_id, plan=plan, based_on="v1", run_id="1", reason="r")
    assert [v.version_no for v in table(engine, b.user_id, PlanVersion)] == [1]
    with Session(engine) as db:
        assert repo.current_plan_version(b.user_id, db).version_no == 1
