"""A later sync's new exam or quiz gets study blocks, even when no grade or date moved."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Assessment, PlanBlock, Sync
from tests.pipeline.world import NOW, Kit, chicago, current_version, make_student, run


def _blocks_for(engine, user_id: int, canvas_id: int) -> tuple[int, int]:
    """(current plan version number, study blocks for the item with this Canvas id)."""
    current = current_version(engine, user_id)
    with Session(engine) as db:
        item = db.scalar(select(Assessment).where(Assessment.canvas_id == canvas_id))
        count = db.scalar(
            select(func.count())
            .select_from(PlanBlock)
            .where(PlanBlock.plan_version_id == current.id, PlanBlock.assessment_id == item.id)
        )
    return current.version_no, count


def _second_sync(engine, world) -> tuple[int, object]:
    later = NOW + timedelta(minutes=30)
    with Session(engine) as db, db.begin():
        sync = Sync(
            user_id=world.user_id, payload_hash="i" * 64, status="queued", received_at=later
        )
        db.add(sync)
        db.flush()
        return sync.id, later


def _add_quiz(engine, world, canvas_id: int, **fields) -> None:
    with Session(engine) as db, db.begin():
        db.add(
            Assessment(
                user_id=world.user_id,
                canvas_id=canvas_id,
                course_id=world.stat,
                name="Quiz 9",
                type="quiz",
                due_at=chicago("2026-12-08T11:00"),
                **fields,
            )
        )


def test_a_quiz_a_later_sync_brings_in_gets_study_blocks(engine):
    world = make_student(engine)
    gateway, _ = Kit().gateway()
    run(engine, world, gateway)  # the first sync: confidence numbers appear
    _add_quiz(engine, world, 777)
    sync_id, later = _second_sync(engine, world)

    run(engine, world, gateway, sync_id=sync_id, now=later)  # nothing else changed

    version, blocks = _blocks_for(engine, world.user_id, 777)
    assert blocks > 0, "the new quiz has no study blocks"
    assert version >= 3


def test_a_sync_with_nothing_new_does_not_save_a_new_plan_version(engine):
    world = make_student(engine)
    gateway, _ = Kit().gateway()
    run(engine, world, gateway)
    settled = current_version(engine, world.user_id).version_no
    sync_id, later = _second_sync(engine, world)

    run(engine, world, gateway, sync_id=sync_id, now=later)

    assert current_version(engine, world.user_id).version_no == settled


def test_an_item_the_student_took_out_of_the_plan_is_not_planned_again(engine):
    world = make_student(engine)
    gateway, _ = Kit().gateway()
    run(engine, world, gateway)
    _add_quiz(engine, world, 778, plan_minutes=0)  # "no study blocks for this one"
    sync_id, later = _second_sync(engine, world)

    run(engine, world, gateway, sync_id=sync_id, now=later)

    assert _blocks_for(engine, world.user_id, 778)[1] == 0
