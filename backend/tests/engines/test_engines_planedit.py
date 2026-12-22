"""Plan edits (skip, move, free slots): the planner's own rules still hold after every edit."""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.engines.planedit import (
    QUIET_PREFIXES,
    BlockDone,
    BlockNotFound,
    MoveRejected,
    free_slots,
    move_block,
    skip_block,
)
from app.engines.planner import DEFAULT_SETTINGS, build_plan, mark_done, plan_violations
from app.engines.plantypes import Assessment, CalendarEvent, Plan

CHI = ZoneInfo("America/Chicago")
NOW = datetime(2026, 11, 30, 9, 12, tzinfo=CHI)

ASSESSMENTS = [
    Assessment("1", "STAT", "Midterm 2", "exam", datetime(2026, 12, 11, 11, 0, tzinfo=CHI)),
    Assessment("2", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 3, 23, 59, tzinfo=CHI)),
    Assessment("3", "CS", "Project P5", "project", datetime(2026, 12, 9, 17, 0, tzinfo=CHI)),
]
LABELS = {"STAT": "On track", "ECON": "Strong", "CS": "Needs attention"}


def make_plan(events=()) -> Plan:
    return build_plan(
        assessments=ASSESSMENTS, labels=LABELS, events=events, now=NOW, week_busyness={}
    )


def violations(plan: Plan, events=()) -> list[str]:
    return plan_violations(plan, assessments=ASSESSMENTS, events=events, now=NOW)


@pytest.fixture
def plan() -> Plan:
    built = make_plan()
    assert violations(built) == []
    return built


def a_future_block(plan: Plan):
    return next(b for b in plan.blocks if b.start > NOW + timedelta(days=1))


# --- skip -------------------------------------------------------------------------------------


def test_skip_moves_the_session_later_and_the_plan_stays_valid(plan):
    block = a_future_block(plan)
    edit = skip_block(plan, block.id, now=NOW)
    assert edit.changed and edit.moved_to is not None and edit.moved_to >= block.end
    moved = edit.plan.block(block.id)
    assert (moved.end - moved.start) == (block.end - block.start)  # same length
    assert violations(edit.plan) == []
    assert edit.note.startswith(QUIET_PREFIXES) and "Skipped" in edit.note
    assert str(block.class_key) in edit.note


def test_skip_changes_nothing_else_in_the_plan(plan):
    block = a_future_block(plan)
    edit = skip_block(plan, block.id, now=NOW)
    others = lambda p: sorted((b for b in p.blocks if b.id != block.id), key=lambda b: b.id)  # noqa: E731
    assert others(edit.plan) == others(plan)
    assert edit.plan.items == plan.items and edit.plan.not_fitting == plan.not_fitting


def test_skip_is_deterministic(plan):
    block = a_future_block(plan)
    first = skip_block(plan, block.id, now=NOW)
    second = skip_block(plan, block.id, now=NOW)
    assert first == second


def test_a_skipped_session_never_lands_back_in_its_own_slot(plan):
    for block in plan.blocks:
        if block.start < NOW:
            continue
        edit = skip_block(plan, block.id, now=NOW)
        if edit.moved_to is not None:
            assert edit.moved_to != block.start and edit.moved_to >= block.end


def test_skip_drops_the_session_when_no_slot_is_left_and_says_so(plan):
    block = a_future_block(plan)
    # everything from the block's end to the due time is taken
    wall = CalendarEvent("wall", "Away", block.end, block.reason.due.astimezone(CHI))
    edit = skip_block(plan, block.id, now=NOW, events=(wall,))
    assert edit.changed and edit.moved_to is None
    assert edit.plan.block(block.id) is None
    assert len(edit.plan.blocks) == len(plan.blocks) - 1
    cut = [n for n in edit.plan.not_fitting if n.reason_code == "no_free_time"]
    assert cut and cut[-1].kind == "cut" and cut[-1].minutes == block.minutes
    assert "dropped" in edit.note and edit.note.startswith(QUIET_PREFIXES)
    assert "overdue" not in edit.note.lower()


def test_skip_refuses_a_done_block_and_an_unknown_one(plan):
    block = a_future_block(plan)
    done = mark_done(plan, block.id)
    with pytest.raises(BlockDone):
        skip_block(done, block.id, now=NOW)
    with pytest.raises(BlockNotFound):
        skip_block(plan, "blk_nope", now=NOW)


def test_skip_respects_events_and_the_daily_cap(plan):
    block = a_future_block(plan)
    event = CalendarEvent(
        "ev", "Shift", block.end, block.end + timedelta(hours=3)
    )  # right after the block
    edit = skip_block(plan, block.id, now=NOW, events=(event,))
    if edit.moved_to is not None:
        end = edit.moved_to + (block.end - block.start)
        assert not (event.start < end and event.end > edit.moved_to)
    assert violations(edit.plan, (event,)) == []


@pytest.mark.parametrize("seed", range(40))
def test_skipping_blocks_at_random_always_leaves_a_valid_plan(seed):
    rng = random.Random(seed)
    plan = make_plan()
    for _ in range(6):
        candidates = [b for b in plan.blocks if not b.done and b.start >= NOW]
        if not candidates:
            break
        block = rng.choice(candidates)
        plan = skip_block(plan, block.id, now=NOW).plan
        assert violations(plan) == []
        assert list(plan.blocks) == sorted(plan.blocks, key=lambda b: (b.start, b.id))


# --- move -------------------------------------------------------------------------------------


def free_start(plan: Plan, block, days: int = 1) -> datetime:
    """A start on the grid that is free for the block's length."""
    for slot_start, slot_end in free_slots(plan, NOW.date(), now=NOW, min_minutes=60):
        if slot_start >= block.start + timedelta(days=days - 1) and (
            slot_end - slot_start >= block.end - block.start
        ):
            return slot_start
    raise AssertionError("no free slot in the test plan")


def test_move_puts_the_block_at_the_chosen_start_and_the_plan_stays_valid(plan):
    block = a_future_block(plan)
    target = free_start(plan, block)
    edit = move_block(plan, block.id, target, now=NOW)
    if target == block.start:
        assert not edit.changed
        return
    assert edit.changed and edit.moved_to == target
    assert edit.plan.block(block.id).start == target
    assert violations(edit.plan) == []
    assert edit.note.startswith("Moved ") and "You moved" in edit.plan.block(block.id).why


def test_moving_to_where_it_already_is_changes_nothing(plan):
    block = a_future_block(plan)
    edit = move_block(plan, block.id, block.start, now=NOW)
    assert not edit.changed and edit.plan == plan


def test_a_move_off_the_quarter_hour_is_refused(plan):
    block = a_future_block(plan)
    with pytest.raises(MoveRejected):
        move_block(plan, block.id, block.start + timedelta(minutes=7), now=NOW)


def test_a_move_into_the_past_is_refused(plan):
    block = a_future_block(plan)
    with pytest.raises(MoveRejected, match="passed"):
        move_block(plan, block.id, datetime(2026, 11, 30, 8, 0, tzinfo=CHI), now=NOW)


def test_a_move_outside_the_day_window_is_refused(plan):
    block = a_future_block(plan)
    day = block.start.astimezone(CHI).date()
    for hour in (3, 23):
        with pytest.raises(MoveRejected, match="between"):
            move_block(
                plan, block.id, datetime(day.year, day.month, day.day, hour, tzinfo=CHI), now=NOW
            )


def test_a_move_past_the_due_time_is_refused(plan):
    block = a_future_block(plan)
    due = block.reason.due.astimezone(CHI)
    late = datetime.combine(due.date() + timedelta(days=1), DEFAULT_SETTINGS.day_start, tzinfo=CHI)
    with pytest.raises(MoveRejected, match="due"):
        move_block(plan, block.id, late, now=NOW)


def test_a_move_onto_another_block_or_an_event_is_refused(plan):
    a, b = [x for x in plan.blocks if x.start > NOW][:2]
    with pytest.raises(MoveRejected, match="overlaps"):
        move_block(plan, a.id, b.start, now=NOW)
    event = CalendarEvent("ev", "Shift", a.start + timedelta(days=0), a.end)
    other = next(x for x in plan.blocks if x.id != a.id and x.start > NOW)
    with pytest.raises(MoveRejected, match="overlaps"):
        move_block(plan, other.id, a.start, now=NOW, events=(event,))


def test_a_move_cannot_go_over_the_daily_cap():
    plan = make_plan()
    by_day: dict = {}
    for b in plan.blocks:
        by_day.setdefault(b.start.astimezone(CHI).date(), []).append(b)
    busy_day = max(by_day, key=lambda d: sum(b.minutes for b in by_day[d]))
    settings = replace(
        DEFAULT_SETTINGS, max_minutes_per_day=sum(b.minutes for b in by_day[busy_day])
    )
    mover = next(
        b
        for b in plan.blocks
        if b.start.astimezone(CHI).date() != busy_day
        and b.start > NOW
        and b.reason.due.astimezone(CHI).date() > busy_day
    )
    for slot_start, slot_end in free_slots(plan, busy_day, now=NOW):
        if slot_start.date() == busy_day and (slot_end - slot_start) >= (mover.end - mover.start):
            with pytest.raises(MoveRejected, match="as much study time"):
                move_block(plan, mover.id, slot_start, now=NOW, settings=settings)
            return
    pytest.skip("no free gap on the busiest day")


def test_move_refuses_a_done_block(plan):
    block = a_future_block(plan)
    with pytest.raises(BlockDone):
        move_block(mark_done(plan, block.id), block.id, free_start(plan, block), now=NOW)


# --- free slots -------------------------------------------------------------------------------


def test_free_slots_are_open_time_only(plan):
    event = CalendarEvent(
        "ev", "Shift", datetime(2026, 12, 1, 17, tzinfo=CHI), datetime(2026, 12, 1, 21, tzinfo=CHI)
    )
    slots = free_slots(plan, NOW.date(), now=NOW, events=(event,))
    assert slots == sorted(slots)
    for start, end in slots:
        assert end - start >= timedelta(minutes=60)
        assert start >= NOW and start.date() == end.date()
        assert DEFAULT_SETTINGS.day_start <= start.time() and end.time() <= DEFAULT_SETTINGS.day_end
        assert start.minute % 15 == 0
        for b in plan.blocks:
            assert not (b.start < end and b.end > start)
        assert not (event.start < end and event.end > start)


def test_a_free_slot_can_hold_a_block_and_a_busy_day_has_fewer(plan):
    slots = free_slots(plan, NOW.date(), now=NOW)
    assert slots  # the demo week has open time
    start, end = slots[0]
    assert start.date() >= NOW.date()
    empty_day = free_slots(replace(plan, blocks=()), NOW.date(), now=NOW)
    assert sum((e - s).total_seconds() for s, e in empty_day) > sum(
        (e - s).total_seconds() for s, e in slots
    )


def test_free_slots_skip_past_days(plan):
    later = NOW + timedelta(days=3)
    slots = free_slots(plan, NOW.date(), now=later)
    assert all(s >= later for s, _ in slots)


def test_the_next_sync_keeps_a_skipped_block_where_it_was_put(plan):
    """`replan` keeps blocks of unchanged assessments byte for byte, so a skip is not undone."""
    from app.engines.planner import replan

    block = a_future_block(plan)
    edited = skip_block(plan, block.id, now=NOW).plan
    again = replan(edited, assessments=ASSESSMENTS, labels=LABELS, now=NOW)
    assert again.block(block.id) == edited.block(block.id)
    assert again.blocks == edited.blocks


def test_a_skip_prefers_another_day(plan):
    block = a_future_block(plan)
    edit = skip_block(plan, block.id, now=NOW)
    if edit.moved_to is not None:
        assert edit.moved_to.date() != block.start.astimezone(CHI).date()
