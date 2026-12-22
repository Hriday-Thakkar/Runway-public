"""Plan diff round trip and replan minimal diff, over 200 seeded random replans each."""

from __future__ import annotations

import json
import random
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from app.engines.plandiff import PlanConflict, PlanDiff, apply, diff, invert
from app.engines.planner import (
    PlannerSettings,
    build_plan,
    mark_done,
    monday_of,
    plan_violations,
    replan,
)
from app.engines.plantypes import EMPTY_PLAN, Assessment, CalendarEvent, Plan

NOW = datetime(2026, 11, 30, 8, 0)
LABELS = ("Needs attention", "On track", "Strong")
KINDS = ("quiz", "essay", "project", "exam", "final")
KEYS = ("STAT", "ENGL", "MATH", "CS", "ECON")


def random_case(rng: random.Random):
    now = datetime(2026, 11, 30, 0, 0) + timedelta(minutes=rng.randrange(0, 7 * 24 * 60))
    assessments = []
    for i in range(rng.randint(1, 7)):
        due = now + timedelta(minutes=rng.randrange(-12 * 60, 16 * 24 * 60))
        minutes = rng.choice([None, 30, 60, 100, 180, 400])
        assessments.append(
            Assessment(f"as_{i}", rng.choice(KEYS), f"Item {i}", rng.choice(KINDS), due, minutes)
        )
    events = []
    for i in range(rng.randint(0, 10)):
        start = now + timedelta(minutes=rng.randrange(-12 * 60, 16 * 24 * 60))
        events.append(
            CalendarEvent(f"ev_{i}", "E", start, start + timedelta(minutes=rng.randint(10, 480)))
        )
    labels = {k: rng.choice(LABELS) for k in KEYS}
    busy = {}
    if rng.random() < 0.5:
        for w in range(4):
            busy[monday_of(now.date()) + timedelta(weeks=w)] = rng.randint(0, 100)
    settings = PlannerSettings(block_minutes=rng.choice([60, 90, 120, 150]))
    return assessments, labels, events, now, busy, settings


def mark_random_done(rng, plan):
    for b in plan.blocks:
        if rng.random() < 0.3:
            plan = mark_done(plan, b.id)
    return plan


def move_due(rng, assessments):
    i = rng.randrange(len(assessments))
    a = assessments[i]
    shift = timedelta(minutes=15 * rng.randint(-4 * 96, 4 * 96))
    out = list(assessments)
    out[i] = replace(a, due=a.due + shift)
    return out, a.id


# --- explicit cases --------------------------------------------------------------------


def _plan():
    a = Assessment("as_e", "ENGL", "Essay 3", "essay", datetime(2026, 12, 4, 23, 59), 360)
    b = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 3, 23, 59), 120)
    labels = {"ENGL": "Needs attention", "ECON": "On track"}
    return [a, b], labels, build_plan(assessments=[a, b], labels=labels, now=NOW)


def test_round_trip_with_added_removed_moved_and_done():
    assessments, labels, p = _plan()
    p_done = mark_done(p, p.blocks[0].id)
    moved = [replace(assessments[0], due=datetime(2026, 12, 2, 12, 0)), assessments[1]]
    extra = Assessment("as_c", "CS", "P5", "project", datetime(2026, 12, 8, 22, 0), 120)
    q = replan(p_done, assessments=[*moved, extra], labels=labels, now=NOW)
    d = diff(p, q)
    kinds = d.counts()
    assert kinds["added"] and kinds["done"] + kinds["moved"] + kinds["removed"]
    assert apply(p, d) == q
    assert apply(q, invert(d)) == p
    assert repr(apply(q, invert(d))) == repr(p)  # ids, reasons, why: exact
    assert invert(invert(d)) == d


def test_diff_of_mark_done_is_a_single_done_change_and_inverts():
    _, _, p = _plan()
    q = mark_done(p, p.blocks[1].id)
    d = diff(p, q)
    assert d.counts() == {
        "added": 0,
        "removed": 0,
        "moved": 0,
        "done": 1,
        "undone": 0,
        "changed": 0,
    }
    inv = invert(d)
    assert inv.changed[0].kind == "undone"
    assert apply(q, inv) == p


def test_empty_diff():
    _, _, p = _plan()
    d = diff(p, p)
    assert d.is_empty and apply(p, d) == p
    assert diff(EMPTY_PLAN, EMPTY_PLAN).is_empty


def test_apply_refuses_a_plan_the_diff_was_not_made_from():
    assessments, labels, p = _plan()
    q = replan(p, assessments=assessments[:1], labels=labels, now=NOW)  # removes ECON
    d = diff(p, q)
    with pytest.raises(PlanConflict):
        apply(q, d)  # already applied: the removed blocks are gone
    with pytest.raises(PlanConflict):
        apply(mark_done(p, p.blocks[0].id), d)  # a block it changes is different now
    add = diff(EMPTY_PLAN, p)
    with pytest.raises(PlanConflict):
        apply(p, add)


# --- 200 seeded random replans ---------------------------------------------------------


def test_replan_after_one_due_date_moves_is_minimal_over_200_inputs():
    rng = random.Random(639)
    checked = 0
    for _ in range(200):
        assessments, labels, events, now, busy, settings = random_case(rng)
        kw = dict(labels=labels, events=events, now=now, week_busyness=busy, settings=settings)
        p = mark_random_done(rng, build_plan(assessments=assessments, **kw))
        moved, moved_id = move_due(rng, assessments)
        q = replan(p, assessments=moved, **kw)
        v = plan_violations(q, assessments=moved, events=events, now=now, settings=settings)
        assert v == [], v
        q_ids = {b.id: b for b in q.blocks}
        for b in p.blocks:
            if b.done or b.assessment_id != moved_id:
                assert q_ids.get(b.id) == b, b.id  # byte-identical
                checked += 1
        # Replan with nothing changed is a no-op.
        assert replan(q, assessments=moved, **kw) == q
    assert checked > 300


def test_diff_round_trip_over_200_random_replans():
    rng = random.Random(1208)
    kinds_seen = {"added": 0, "removed": 0, "moved": 0, "done": 0}
    for _ in range(200):
        assessments, labels, events, now, busy, settings = random_case(rng)
        kw = dict(events=events, week_busyness=busy, settings=settings)
        p = mark_random_done(rng, build_plan(assessments=assessments, labels=labels, now=now, **kw))
        change = rng.choice(["due", "label", "event", "time", "remove", "add", "done"])
        new_assessments, new_labels, new_now = assessments, labels, now
        if change == "due":
            new_assessments, _ = move_due(rng, assessments)
        elif change == "label":
            new_labels = {**labels, rng.choice(KEYS): rng.choice(LABELS)}
        elif change == "event":
            start = now + timedelta(minutes=15 * rng.randrange(0, 96 * 10))
            kw["events"] = [
                *events,
                CalendarEvent("ev_new", "New", start, start + timedelta(hours=3)),
            ]
        elif change == "time":
            new_now = now + timedelta(minutes=rng.randrange(0, 3 * 24 * 60))
        elif change == "remove":
            new_assessments = assessments[1:]
        elif change == "add":
            due = now + timedelta(days=rng.randint(1, 12))
            new_assessments = [*assessments, Assessment("as_new", "CS", "New", "project", due)]
        q = replan(p, assessments=new_assessments, labels=new_labels, now=new_now, **kw)
        if change == "done" and p.blocks:
            q = mark_done(p, p.blocks[rng.randrange(len(p.blocks))].id, done=rng.random() < 0.7)
        d = diff(p, q)
        assert apply(p, d) == q
        undone = apply(q, invert(d))
        assert undone == p and repr(undone) == repr(p)
        assert apply(p, invert(invert(d))) == q  # redo after undo
        for k in kinds_seen:
            kinds_seen[k] += d.counts()[k]
    assert all(v > 0 for v in kinds_seen.values()), kinds_seen


def test_week_busyness_is_optional():
    a = [Assessment("as_f", "STAT", "Final", "final", datetime(2026, 12, 16, 9, 0), 120)]
    p1 = build_plan(assessments=a, labels={}, now=NOW)
    p2 = build_plan(assessments=a, labels={}, now=NOW, week_busyness={})
    p3 = replan(p1, assessments=a, labels={}, now=NOW, week_busyness={date(2026, 12, 14): 90})
    assert p1 == p2
    assert p3.blocks[0].start < p1.blocks[0].start  # busyness arriving later pulls it earlier


# --- review fixes: save and reload, stricter apply --------------------------------------


def _reload_plan(p):
    return Plan.from_dict(json.loads(json.dumps(p.to_dict())))


def test_plan_json_round_trip_and_replan_from_reloaded_plan_over_200_inputs():
    rng = random.Random(77)
    for _ in range(200):
        assessments, labels, events, now, busy, settings = random_case(rng)
        kw = dict(events=events, week_busyness=busy, settings=settings)
        p = mark_random_done(rng, build_plan(assessments=assessments, labels=labels, now=now, **kw))
        loaded = _reload_plan(p)
        assert loaded == p and repr(loaded) == repr(p)
        moved, _ = move_due(rng, assessments)
        a = replan(p, assessments=moved, labels=labels, now=now, **kw)
        b = replan(loaded, assessments=moved, labels=labels, now=now, **kw)
        assert a == b and repr(a) == repr(b)
        d = diff(p, a)
        d2 = PlanDiff.from_dict(json.loads(json.dumps(d.to_dict())))
        assert d2 == d
        assert apply(loaded, d2) == a and apply(a, invert(d2)) == p


def test_aware_plan_round_trips():
    tz = timezone(timedelta(hours=-6))
    now = NOW.replace(tzinfo=tz)
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 3, 23, 59, tzinfo=tz))
    p = build_plan(assessments=[a], labels={}, now=now)
    loaded = _reload_plan(p)
    assert loaded == p and loaded.blocks[0].start.utcoffset() == timedelta(hours=-6)
    assert replan(loaded, assessments=[a], labels={}, now=now) == p


def test_from_dict_rejects_unknown_shapes():
    _, _, p = _plan()
    d = p.to_dict()
    with pytest.raises(ValueError):
        Plan.from_dict({**d, "format": 99})
    with pytest.raises(ValueError):
        Plan.from_dict({**d, "extra": 1})
    bad_block = {**d["blocks"][0]}
    del bad_block["why"]
    with pytest.raises(ValueError):
        Plan.from_dict({**d, "blocks": [bad_block]})


def test_apply_refuses_extra_block_or_untouched_block_marked_done():
    assessments, labels, p = _plan()
    q = replan(p, assessments=assessments[:1], labels=labels, now=NOW)  # removes ECON blocks
    d = diff(p, q)
    untouched = [b for b in p.blocks if b.assessment_id == "as_e"][0]
    with pytest.raises(PlanConflict):
        apply(mark_done(p, untouched.id), d)
    extra = replace(
        untouched,
        id="blk_extra",
        start=untouched.start + timedelta(days=30),
        end=untouched.end + timedelta(days=30),
    )
    with pytest.raises(PlanConflict):
        apply(replace(p, blocks=(*p.blocks, extra)), d)
    assert apply(p, d) == q
