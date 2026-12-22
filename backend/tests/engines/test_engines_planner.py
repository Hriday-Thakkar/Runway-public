"""Planner: lead-time policy, hard rules, not-everything-fits, determinism, demo week.

The seeded random invariant tests (200 inputs) live at the bottom.
"""

from __future__ import annotations

import ast
import json
import os
import random
import subprocess
import sys
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest

from app.engines.planner import (
    LeadTimePolicy,
    PlannerInputError,
    PlannerSettings,
    build_plan,
    fmt_day,
    mark_done,
    monday_of,
    plan_violations,
    replan,
)
from app.engines.plantypes import Assessment, CalendarEvent

BACKEND = Path(__file__).resolve().parents[2]
DEMO = json.loads((BACKEND.parent / "design" / "data" / "demo-data.json").read_text())
NOW = datetime(2026, 11, 30, 8, 0)  # demo "today", Monday 8 am


def _dt(s: str) -> datetime:
    # Date-only finals ("2026-12-16") are read as 9 am exams (documented in README).
    return (
        datetime.fromisoformat(s) if "T" in s else datetime.combine(date.fromisoformat(s), time(9))
    )


def demo_inputs():
    assessments = [
        Assessment(
            id=f"as_{i}",
            class_key=a["key"],
            title=a["name"].split(" ", 2)[-1] if a["key"] != "CS" else a["name"].split(" ", 3)[-1],
            kind=a["type"],
            due=_dt(a["due"]),
        )
        for i, a in enumerate(DEMO["assessments"], start=1)
    ]
    labels = {c["key"]: c["label"] for c in DEMO["classes"]}
    days = {d: i for i, d in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))}
    events = []
    for i, c in enumerate(DEMO["thisWeek"]["calendar"], start=1):
        day = NOW.date() + timedelta(days=days[c["day"]])
        events.append(
            CalendarEvent(
                id=f"ev_{i}",
                title=c["title"],
                start=datetime.combine(day, time(c["start"])),
                end=datetime.combine(day, time(c["end"])),
            )
        )
    busy = {date.fromisoformat(w["week"]): w["score"] for w in DEMO["busyness"]}
    return assessments, labels, events, busy


DEFAULT_SETTINGS = PlannerSettings()


def ok(plan, assessments, events, now=NOW, settings=DEFAULT_SETTINGS):
    v = plan_violations(plan, assessments=assessments, events=events, now=now, settings=settings)
    assert v == [], v


# --- demo week ----------------------------------------------------------------------


def test_demo_week_plan_obeys_every_rule():
    assessments, labels, events, busy = demo_inputs()
    plan = build_plan(
        assessments=assessments, labels=labels, events=events, now=NOW, week_busyness=busy
    )
    ok(plan, assessments, events)
    assert plan.blocks
    by_id = {a.id: a for a in assessments}
    for b in plan.blocks:
        assert b.reason.assessment_id == b.assessment_id
        assert by_id[b.assessment_id].title in b.why
        assert any(ch.isdigit() for ch in b.why)


def test_demo_lead_days_match_display_rule():
    rule = DEMO["leadDaysDisplayRule"]
    p = LeadTimePolicy()
    for label in ("Needs attention", "On track", "Strong"):
        for kind, extra in rule["extra"].items():
            assert p.lead_days(label, kind) == rule[label] + extra


def test_busy_exam_week_pulls_work_earlier():
    a = Assessment("as_f", "STAT", "Final", "final", datetime(2026, 12, 16, 9, 0), minutes=60)
    labels = {"STAT": "On track"}
    calm = build_plan(assessments=[a], labels=labels, now=NOW)
    crunch = build_plan(
        assessments=[a], labels=labels, now=NOW, week_busyness={date(2026, 12, 14): 100}
    )
    heavy = build_plan(
        assessments=[a], labels=labels, now=NOW, week_busyness={date(2026, 12, 14): 65}
    )
    first = [p.blocks[0].start for p in (calm, heavy, crunch)]
    assert first[0] - first[1] == timedelta(days=1)
    assert first[0] - first[2] == timedelta(days=2)
    assert crunch.blocks[0].reason.busy_pull_days == 2
    assert "busy (100/100)" in crunch.blocks[0].why
    # A busy week that is not the due week changes nothing; empty map degrades to no pull.
    other = build_plan(
        assessments=[a], labels=labels, now=NOW, week_busyness={date(2026, 12, 7): 100}
    )
    assert other == calm


def test_weaker_class_starts_earlier():
    due = datetime(2026, 12, 11, 11, 0)
    weak = Assessment("as_w", "ENGL", "Midterm", "exam", due, minutes=120)
    mid = Assessment("as_m", "ECON", "Midterm", "exam", due, minutes=120)
    strong = Assessment("as_s", "MATH", "Midterm", "exam", due, minutes=120)
    labels = {"ENGL": "Needs attention", "ECON": "On track", "MATH": "Strong"}
    plan = build_plan(assessments=[strong, mid, weak], labels=labels, now=NOW)
    first = {
        aid: min(b.start for b in plan.blocks if b.assessment_id == aid)
        for aid in ("as_w", "as_m", "as_s")
    }
    assert first["as_w"] < first["as_m"] < first["as_s"]
    assert first["as_w"].date() == date(2026, 12, 4)  # 6 + 1 days before Dec 11
    assert first["as_s"].date() == date(2026, 12, 8)  # 2 + 1 days before Dec 11


def test_custom_policy_changes_lead():
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 10, 23, 59), minutes=60)
    p = LeadTimePolicy(on_track_days=1)
    plan = build_plan(assessments=[a], labels={"ECON": "On track"}, now=NOW, policy=p)
    assert plan.blocks[0].start.date() == date(2026, 12, 9)


def test_missing_label_defaults_to_on_track_and_bad_label_rejected():
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 10, 23, 59), minutes=60)
    plan = build_plan(assessments=[a], labels={}, now=NOW)
    assert plan.items[0].label == "On track"
    with pytest.raises(ValueError):
        build_plan(assessments=[a], labels={"ECON": "Great"}, now=NOW)


# --- adversarial cases from the brief ------------------------------------------------


def test_due_in_20_minutes_gets_no_block_and_a_cut_reason():
    now = datetime(2026, 12, 1, 14, 0)
    a = Assessment("as_x", "ECON", "Quiz 8", "quiz", now + timedelta(minutes=20), minutes=60)
    plan = build_plan(assessments=[a], labels={"ECON": "On track"}, now=now)
    assert plan.blocks == ()
    assert len(plan.not_fitting) == 1
    nf = plan.not_fitting[0]
    assert nf.kind == "cut" and nf.reason_code == "due_too_soon"
    assert nf.text == "1 h of ECON Quiz 8 prep, because it is due in 20 minutes."


def test_due_in_40_minutes_gets_at_most_a_30_minute_block_before_due():
    now = datetime(2026, 12, 1, 14, 0)
    a = Assessment("as_x", "ECON", "Quiz 8", "quiz", now + timedelta(minutes=40), minutes=60)
    plan = build_plan(assessments=[a], labels={"ECON": "On track"}, now=now)
    assert [b.minutes for b in plan.blocks] == [30]
    assert plan.blocks[0].end <= a.due
    assert plan.not_fitting[0].minutes == 30


def test_two_exams_same_day_only_slot_covered_by_event():
    now = datetime(2026, 12, 9, 8, 0)
    due = datetime(2026, 12, 9, 22, 0)
    exams = [
        Assessment("as_1", "STAT", "Midterm 2", "exam", due, minutes=120),
        Assessment("as_2", "MATH", "Midterm 2", "exam", due, minutes=120),
    ]
    events = [CalendarEvent("ev_1", "Shift", now, due)]
    plan = build_plan(
        assessments=exams, labels={"STAT": "On track", "MATH": "Strong"}, events=events, now=now
    )
    assert plan.blocks == ()
    assert [(n.kind, n.assessment_id, n.minutes) for n in plan.not_fitting] == [
        ("cut", "as_1", 120),
        ("cut", "as_2", 120),
    ]
    assert all("no free 30-minute slot" in n.text for n in plan.not_fitting)
    # Open a single 30-minute gap: exactly one exam gets it, the other is cut.
    events = [CalendarEvent("ev_1", "Shift", now, due - timedelta(minutes=30))]
    plan = build_plan(
        assessments=exams, labels={"STAT": "On track", "MATH": "Strong"}, events=events, now=now
    )
    ok(plan, exams, events, now)
    assert len(plan.blocks) == 1 and plan.blocks[0].minutes == 30
    assert sum(n.minutes for n in plan.not_fitting) == 240 - 30


def test_empty_inputs():
    plan = build_plan(assessments=[], labels={}, now=NOW)
    assert plan.blocks == () and plan.not_fitting == () and plan.items == ()
    assert replan(plan, assessments=[], labels={}, now=NOW) == plan


def test_due_date_in_the_past_plans_nothing_and_lists_nothing():
    a = Assessment("as_p", "ECON", "Quiz 7", "quiz", NOW - timedelta(days=1), minutes=60)
    plan = build_plan(assessments=[a], labels={"ECON": "On track"}, now=NOW)
    assert plan.blocks == () and plan.not_fitting == ()  # never an overdue list


def test_window_full_moves_work_earlier_with_reason():
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 10, 22, 0), minutes=120)
    # Fill the whole 4-day lead window (Dec 6 to Dec 10) with events.
    events = [
        CalendarEvent(
            f"ev_{i}", "Busy", datetime(2026, 12, 6 + i, 8), datetime(2026, 12, 6 + i, 22)
        )
        for i in range(5)
    ]
    plan = build_plan(assessments=[a], labels={"ECON": "On track"}, events=events, now=NOW)
    ok(plan, [a], events)
    assert plan.blocks and all(b.end <= datetime(2026, 12, 6, 8) for b in plan.blocks)
    assert plan.blocks[0].reason.code == "moved_earlier"
    nf = plan.not_fitting
    assert [n.kind for n in nf] == ["moved"]
    assert (
        nf[0].text == "2 h of ECON Quiz 8 prep to Sat Dec 5, because the 4 days before it are full."
    )


def test_everything_fits_means_empty_not_fitting():
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 10, 22, 0), minutes=180)
    plan = build_plan(assessments=[a], labels={"ECON": "On track"}, now=NOW)
    assert plan.not_fitting == ()
    assert sum(b.minutes for b in plan.blocks) == 180


def test_block_ids_are_deterministic_and_sessions_spread_over_days():
    a = Assessment("as_e", "ENGL", "Essay 3", "essay", datetime(2026, 12, 4, 23, 59), minutes=360)
    plan = build_plan(assessments=[a], labels={"ENGL": "Needs attention"}, now=NOW)
    assert [b.id for b in plan.blocks] == ["blk_as_e_1", "blk_as_e_2", "blk_as_e_3"]
    assert len({b.start.date() for b in plan.blocks}) == 3
    assert plan.blocks[0].why == (
        "Essay 3 is due Fri Dec 4. ENGL needs attention, so prep starts 6 days ahead."
    )


def test_aware_datetimes_work():

    tz = timezone(timedelta(hours=-6))
    now = NOW.replace(tzinfo=tz)
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 3, 23, 59, tzinfo=tz))
    plan = build_plan(assessments=[a], labels={}, now=now)
    ok(plan, [a], [], now)
    assert plan.blocks[0].start.tzinfo == tz


def test_mark_done():
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 3, 23, 59), minutes=60)
    plan = build_plan(assessments=[a], labels={}, now=NOW)
    done = mark_done(plan, "blk_as_q_1")
    assert done.blocks[0].done and not plan.blocks[0].done
    with pytest.raises(KeyError):
        mark_done(plan, "nope")


def test_settings_validation():
    with pytest.raises(ValueError):
        PlannerSettings(block_minutes=180)
    with pytest.raises(ValueError):
        PlannerSettings(block_minutes=50)
    with pytest.raises(ValueError):
        PlannerSettings(day_start=time(22), day_end=time(8))


def test_fmt_day_does_not_depend_on_locale():
    assert fmt_day(date(2026, 12, 7)) == "Mon Dec 7"
    assert monday_of(date(2026, 12, 13)) == date(2026, 12, 7)


# --- replan ---------------------------------------------------------------------------


def test_replan_after_stat_midterm_moved_later():
    assessments, labels, events, busy = demo_inputs()
    old = [a for a in assessments if a.class_key == "STAT" and a.kind == "exam"][0]
    before_move = [
        a
        if a.id != old.id
        else Assessment(a.id, a.class_key, a.title, a.kind, datetime(2026, 12, 9, 11, 0))
        for a in assessments
    ]
    p1 = build_plan(
        assessments=before_move, labels=labels, events=events, now=NOW, week_busyness=busy
    )
    p1 = mark_done(p1, p1.blocks[0].id)
    p2 = replan(
        p1, assessments=assessments, labels=labels, events=events, now=NOW, week_busyness=busy
    )
    ok(p2, assessments, events)
    old_by_id = {b.id: b for b in p1.blocks}
    new_by_id = {b.id: b for b in p2.blocks}
    for b in p1.blocks:
        if b.done or b.assessment_id != old.id:
            assert new_by_id[b.id] == b  # byte-identical
    moved = [b for b in p2.blocks if b.assessment_id == old.id]
    assert moved and all("Fri Dec 11" in b.why for b in moved)
    assert {b.id for b in moved} <= set(old_by_id) | {f"blk_{old.id}_{i}" for i in range(1, 9)}


def test_replan_keeps_done_blocks_even_after_due_moves_earlier():
    a = Assessment("as_e", "ENGL", "Essay 3", "essay", datetime(2026, 12, 4, 23, 59), minutes=240)
    p1 = build_plan(assessments=[a], labels={"ENGL": "On track"}, now=NOW)
    p1 = mark_done(p1, p1.blocks[-1].id)
    earlier = Assessment("as_e", "ENGL", "Essay 3", "essay", datetime(2026, 12, 2, 12, 0), 240)
    p2 = replan(p1, assessments=[earlier], labels={"ENGL": "On track"}, now=NOW)
    assert p1.blocks[-1] in p2.blocks
    ok(p2, [earlier], [])


def test_replan_after_confidence_change_starts_earlier_and_reuses_ids():
    a = Assessment("as_m", "MATH", "Midterm 2", "exam", datetime(2026, 12, 10, 19, 15), 240)
    b = Assessment("as_c", "CS", "P5", "project", datetime(2026, 12, 8, 22, 0), 240)
    p1 = build_plan(assessments=[a, b], labels={"MATH": "Strong", "CS": "On track"}, now=NOW)
    p2 = replan(
        p1, assessments=[a, b], labels={"MATH": "Needs attention", "CS": "On track"}, now=NOW
    )
    ok(p2, [a, b], [])
    m1 = [x for x in p1.blocks if x.assessment_id == "as_m"]
    m2 = [x for x in p2.blocks if x.assessment_id == "as_m"]
    assert min(x.start for x in m2) < min(x.start for x in m1)
    assert sorted(x.id for x in m2) == sorted(x.id for x in m1)
    assert [x for x in p1.blocks if x.assessment_id == "as_c"] == [
        x for x in p2.blocks if x.assessment_id == "as_c"
    ]


def test_replan_moves_missed_blocks_quietly():
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 3, 23, 59), minutes=120)
    p1 = build_plan(assessments=[a], labels={}, now=NOW)
    later = p1.blocks[0].end + timedelta(minutes=1)
    p2 = replan(p1, assessments=[a], labels={}, now=later)
    ok(p2, [a], [], later)
    assert [b.id for b in p2.blocks] == [b.id for b in p1.blocks]
    assert sum(b.minutes for b in p2.blocks) == 120


def test_replan_new_event_moves_only_the_block_it_hits():
    a = Assessment("as_e", "ENGL", "Essay 3", "essay", datetime(2026, 12, 4, 23, 59), minutes=360)
    p1 = build_plan(assessments=[a], labels={"ENGL": "Needs attention"}, now=NOW)
    hit = p1.blocks[1]
    ev = [CalendarEvent("ev_new", "Dentist", hit.start, hit.end)]
    p2 = replan(p1, assessments=[a], labels={"ENGL": "Needs attention"}, events=ev, now=NOW)
    ok(p2, [a], ev)
    assert p1.blocks[0] in p2.blocks and p1.blocks[2] in p2.blocks
    assert hit not in p2.blocks and p2.block(hit.id) is not None


# --- engine purity ----------------------------------------------------------------------

STDLIB_OK = {
    "__future__",
    "bisect",
    "collections",
    "dataclasses",
    "datetime",
    "decimal",
    "math",
    "types",
    "typing",
    "app",
}


def test_engines_import_only_the_standard_library():
    pkg = BACKEND / "app" / "engines"
    for path in sorted(pkg.glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = [n.name.split(".")[0] for n in node.names]
            elif isinstance(node, ast.ImportFrom):
                roots = [(node.module or "").split(".")[0]]
                if roots == ["app"]:
                    assert (node.module or "").startswith("app.engines"), (path, node.module)
            else:
                continue
            for r in roots:
                assert r in STDLIB_OK or r in sys.stdlib_module_names, (path.name, r)
        src = path.read_text()
        assert "datetime.now" not in src and ".today()" not in src, path.name
        assert "import random" not in src, path.name


# --- determinism under hash seeds -------------------------------------------------------

_SCRIPT = """
import json, sys
sys.path.insert(0, {backend!r})
from datetime import date, datetime, time, timedelta, timezone
from app.engines.planner import build_plan, replan
from app.engines.plantypes import Assessment, CalendarEvent
now = datetime(2026, 11, 30, 8)
labels = {{"ENGL": "Needs attention", "MATH": "Strong", "STAT": "On track", "CS": "On track"}}
a = [Assessment("as_%d" % i, k, "Item %d" % i, kind, now + timedelta(days=d, hours=h))
     for i, (k, kind, d, h) in enumerate([("ENGL","essay",4,15), ("MATH","exam",3,11),
     ("STAT","exam",4,3), ("CS","project",8,14), ("ENGL","final",14,1)])]
ev = [CalendarEvent("ev_%d" % i, "E", now + timedelta(days=i, hours=2),
                    now + timedelta(days=i, hours=6)) for i in range(8)]
p = build_plan(assessments=a, labels=labels, events=ev, now=now,
               week_busyness={{date(2026, 12, 7): 65, date(2026, 12, 14): 100}})
p2 = replan(p, assessments=a, labels={{**labels, "MATH": "Needs attention"}}, events=ev, now=now)
print(repr(p)); print(repr(p2))
"""


def test_output_identical_under_different_hash_seeds():
    script = _SCRIPT.format(backend=str(BACKEND))
    outs = []
    for seed in ("1", "2", "random"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        r = subprocess.run(
            [sys.executable, "-c", script], env=env, capture_output=True, text=True, check=True
        )
        outs.append(r.stdout)
    assert outs[0] == outs[1] == outs[2]
    assert "blk_as_" in outs[0]


# --- seeded random invariants (200 inputs) -----------------------------------------------

LABELS = ("Needs attention", "On track", "Strong")
KINDS = ("quiz", "essay", "project", "exam", "final")


def random_case(rng: random.Random):
    now = datetime(2026, 11, 30, 0, 0) + timedelta(minutes=rng.randrange(0, 7 * 24 * 60))
    keys = ("STAT", "ENGL", "MATH", "CS", "ECON")
    assessments = []
    for i in range(rng.randint(0, 7)):
        due = now + timedelta(minutes=rng.randrange(-24 * 60, 16 * 24 * 60))
        minutes = rng.choice([None, 15, 30, 45, 60, 100, 180, 400, 700])
        assessments.append(
            Assessment(f"as_{i}", rng.choice(keys), f"Item {i}", rng.choice(KINDS), due, minutes)
        )
    events = []
    for i in range(rng.randint(0, 12)):
        start = now + timedelta(minutes=rng.randrange(-24 * 60, 16 * 24 * 60))
        events.append(
            CalendarEvent(f"ev_{i}", "E", start, start + timedelta(minutes=rng.randint(10, 600)))
        )
    labels = {k: rng.choice(LABELS) for k in keys if rng.random() < 0.9}
    busy = {}
    if rng.random() < 0.6:
        for w in range(4):
            busy[monday_of(now.date()) + timedelta(weeks=w)] = rng.randint(0, 100)
    settings = PlannerSettings(
        block_minutes=rng.choice([30, 60, 90, 120, 150]),
        max_minutes_per_day=rng.choice([120, 240, 360, 600]),
    )
    return assessments, labels, events, now, busy, settings


def test_planner_invariants_over_200_seeded_inputs():
    rng = random.Random(20261201)
    nonempty = 0
    for _ in range(200):
        assessments, labels, events, now, busy, settings = random_case(rng)
        kw = dict(
            assessments=assessments,
            labels=labels,
            events=events,
            now=now,
            week_busyness=busy,
            settings=settings,
        )
        plan = build_plan(**kw)
        ok(plan, assessments, events, now, settings)
        assert repr(build_plan(**kw)) == repr(plan)  # byte-identical on a second run
        # Shuffled input order gives the same plan.
        shuffled = dict(kw, assessments=list(reversed(assessments)), events=list(reversed(events)))
        assert build_plan(**shuffled) == plan
        # Every minute is accounted for: placed + cut == needed (for items not past due).
        for item in plan.items:
            if item.due <= now:
                continue
            placed = sum(b.minutes for b in plan.blocks if b.assessment_id == item.assessment_id)
            cut = sum(
                n.minutes
                for n in plan.not_fitting
                if n.assessment_id == item.assessment_id and n.kind == "cut"
            )
            assert placed + cut == item.minutes, item
        for n in plan.not_fitting:
            assert n.text and any(ch.isdigit() for ch in n.text)
        nonempty += bool(plan.blocks)
    assert nonempty > 100  # the generator exercises real plans


# --- review fixes ----------------------------------------------------------------------


def test_replan_with_unchanged_input_is_a_no_op_over_600_inputs():
    rng = random.Random(4242)
    for _ in range(600):
        assessments, labels, events, now, busy, settings = random_case(rng)
        # Add seconds and microseconds to `now` half the time (off-grid clock).
        if rng.random() < 0.5:
            now = now.replace(second=31, microsecond=5)
        kw = dict(
            assessments=assessments,
            labels=labels,
            events=events,
            now=now,
            week_busyness=busy,
            settings=settings,
        )
        p = build_plan(**kw)
        for b in p.blocks:
            if rng.random() < 0.3:
                p = mark_done(p, b.id)
        assert replan(p, **kw) == p


def test_short_remainder_is_placed_as_a_30_minute_session():
    # Only a 30-minute gap before the due time; 45 minutes needed.
    now = datetime(2026, 12, 1, 8, 0)
    due = datetime(2026, 12, 1, 12, 0)
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", due, minutes=45)
    ev = [CalendarEvent("ev", "Class", now, due - timedelta(minutes=30))]
    plan = build_plan(assessments=[a], labels={}, events=ev, now=now)
    assert [b.minutes for b in plan.blocks] == [30]
    assert [(n.kind, n.minutes) for n in plan.not_fitting] == [("cut", 15)]
    assert replan(plan, assessments=[a], labels={}, events=ev, now=now) == plan


def test_a_failed_session_does_not_cut_the_rest():
    # Two 30-minute gaps; 150 minutes needed in sessions of 60: the first 60 shrinks to
    # 30, the rest still gets the second gap.
    now = datetime(2026, 12, 1, 8, 0)
    due = datetime(2026, 12, 1, 12, 0)
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", due, minutes=150)
    ev = [
        CalendarEvent("e1", "A", now, datetime(2026, 12, 1, 9, 0)),
        CalendarEvent("e2", "B", datetime(2026, 12, 1, 9, 30), datetime(2026, 12, 1, 11, 30)),
    ]
    s = PlannerSettings(block_minutes=60)
    plan = build_plan(assessments=[a], labels={}, events=ev, now=now, settings=s)
    assert [b.minutes for b in plan.blocks] == [30, 30]
    assert sum(n.minutes for n in plan.not_fitting) == 90


def test_replan_keeps_moved_note_when_all_blocks_are_kept():
    a = Assessment("as_q", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 10, 22, 0), minutes=240)
    events = [
        CalendarEvent(
            f"ev_{i}", "Busy", datetime(2026, 12, 6 + i, 8), datetime(2026, 12, 6 + i, 22)
        )
        for i in range(5)
    ]
    plan = build_plan(assessments=[a], labels={}, events=events, now=NOW)
    assert [n.kind for n in plan.not_fitting] == ["moved"]
    # Two moved sessions: ids follow time order, moved_to is the earliest day.
    assert [b.id for b in plan.blocks] == ["blk_as_q_1", "blk_as_q_2"]
    assert plan.blocks[0].start.date() == date(2026, 12, 4)
    assert plan.not_fitting[0].moved_to == date(2026, 12, 4)
    assert replan(plan, assessments=[a], labels={}, events=events, now=NOW) == plan


def test_moved_sessions_never_end_after_the_due_time():
    # Lead 0 days and a 7 am due: the lead window would start after the due time.
    p = LeadTimePolicy(strong_days=0)
    a = Assessment("as_q", "MATH", "Quiz", "quiz", datetime(2026, 12, 3, 7, 0), minutes=60)
    plan = build_plan(assessments=[a], labels={"MATH": "Strong"}, now=NOW, policy=p)
    ok(plan, [a], [])
    assert plan.blocks and all(b.end <= a.due for b in plan.blocks)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"on_track_days": -3},
        {"strong_days": 1.5},
        {"needs_attention_days": float("nan")},
        {"heavy_pull_days": -1},
        {"extra_days_by_kind": {"quiz": -1}},
        {"crunch_week_score": 120},
    ],
)
def test_lead_time_policy_rejects_bad_values(kwargs):
    with pytest.raises(PlannerInputError):
        LeadTimePolicy(**kwargs)


def _one(**changes):
    base = dict(
        id="as_q",
        class_key="ECON",
        title="Quiz",
        kind="quiz",
        due=datetime(2026, 12, 3, 23, 59),
        minutes=60,
    )
    base.update(changes)
    return Assessment(**base)


@pytest.mark.parametrize(
    "assessment,field",
    [
        (_one(minutes=float("nan")), "minutes"),
        (_one(minutes=45.5), "minutes"),
        (_one(minutes=True), "minutes"),
        (_one(minutes=0), "minutes"),
        (_one(kind="lab"), "kind"),
        (_one(due="2026-12-03"), "due"),
        (_one(due=datetime(2026, 12, 3, tzinfo=UTC)), "due"),
        (_one(id=""), "id"),
    ],
)
def test_bad_assessment_input_names_the_field(assessment, field):
    with pytest.raises(PlannerInputError, match=field):
        build_plan(assessments=[assessment], labels={}, now=NOW)


@pytest.mark.parametrize(
    "busy",
    [
        {datetime(2026, 12, 7): 50},  # datetime, not date
        {date(2026, 12, 8): 50},  # not a Monday
        {date(2026, 12, 7): float("nan")},
        {date(2026, 12, 7): 101},
        {date(2026, 12, 7): True},
    ],
)
def test_bad_week_busyness_is_rejected(busy):
    with pytest.raises(PlannerInputError, match="week_busyness"):
        build_plan(assessments=[_one()], labels={}, now=NOW, week_busyness=busy)


def test_mixed_naive_and_aware_and_bad_now_are_rejected():
    aware = datetime(2026, 12, 1, 9, tzinfo=UTC)
    ev = [CalendarEvent("ev", "E", aware, aware + timedelta(hours=1))]
    with pytest.raises(PlannerInputError, match="naive"):
        build_plan(assessments=[_one()], labels={}, events=ev, now=NOW)
    with pytest.raises(PlannerInputError, match="now"):
        build_plan(assessments=[_one()], labels={}, now=date(2026, 11, 30))
    with pytest.raises(PlannerInputError, match="labels"):
        build_plan(assessments=[_one()], labels={"ECON": "Great"}, now=NOW)
    with pytest.raises(PlannerInputError):
        replan(None, assessments=[], labels={}, now=NOW)


def test_date_only_due_is_read_as_9am():
    a = _one(kind="final", due=date(2026, 12, 16), minutes=120)
    plan = build_plan(assessments=[a], labels={}, now=NOW)
    assert plan.items[0].due == datetime(2026, 12, 16, 9, 0)
    assert all(b.end <= datetime(2026, 12, 16, 9, 0) for b in plan.blocks)
    ok(plan, [a], [])
    assert replan(plan, assessments=[a], labels={}, now=NOW) == plan


def test_daily_cap_is_respected():
    due = datetime(2026, 12, 3, 22, 0)
    items = [
        _one(id=f"as_{i}", class_key=k, due=due, minutes=240)
        for i, k in enumerate(("ECON", "MATH", "STAT"))
    ]
    s = PlannerSettings(max_minutes_per_day=120)
    plan = build_plan(assessments=items, labels={}, now=NOW, settings=s)
    per_day = {}
    for b in plan.blocks:
        per_day[b.start.date()] = per_day.get(b.start.date(), 0) + b.minutes
    assert per_day and max(per_day.values()) <= 120
    ok(plan, items, [], settings=s)


def test_now_with_seconds_never_puts_a_block_in_the_past():
    now = datetime(2026, 12, 1, 8, 0, 30, 5)
    a = _one(due=datetime(2026, 12, 1, 12, 0), minutes=60)
    plan = build_plan(assessments=[a], labels={}, now=now)
    assert plan.blocks[0].start == datetime(2026, 12, 1, 8, 15)


def test_due_exactly_now_and_exactly_30_minutes_away():
    now = datetime(2026, 12, 1, 10, 0)
    at_now = build_plan(assessments=[_one(due=now)], labels={}, now=now)
    assert at_now.blocks == () and at_now.not_fitting == ()
    soon = build_plan(assessments=[_one(due=now + timedelta(minutes=30))], labels={}, now=now)
    assert [(b.start, b.end) for b in soon.blocks] == [(now, now + timedelta(minutes=30))]
    assert soon.not_fitting[0].minutes == 30


def test_replan_keeps_done_blocks_of_a_removed_assessment():
    a = _one(minutes=120)
    p = mark_done(build_plan(assessments=[a], labels={}, now=NOW), "blk_as_q_1")
    q = replan(p, assessments=[], labels={}, now=NOW)
    assert q.blocks == (p.blocks[0],) and q.blocks[0].done
    assert [b.id for b in replan(p, assessments=[a], labels={}, now=NOW).blocks][0] == "blk_as_q_1"


def test_plan_violations_catches_each_broken_rule():
    from dataclasses import replace as dc_replace

    a = _one(due=datetime(2026, 12, 3, 23, 59), minutes=240)
    plan = build_plan(assessments=[a], labels={}, now=NOW)
    b0 = plan.blocks[0]
    ev = [CalendarEvent("ev_x", "E", b0.start, b0.end)]
    assert any(
        "overlaps event" in v for v in plan_violations(plan, assessments=[a], events=ev, now=NOW)
    )
    # Daily cap.
    tight = PlannerSettings(max_minutes_per_day=60)
    assert any(
        "daily cap" in v
        for v in plan_violations(plan, assessments=[a], events=[], now=NOW, settings=tight)
    )
    # Lead window: a lead_time block moved two days before its window.
    early = dc_replace(b0, start=b0.start - timedelta(days=3), end=b0.end - timedelta(days=3))
    bad = dc_replace(
        plan, blocks=tuple(sorted((early, *plan.blocks[1:]), key=lambda b: (b.start, b.id)))
    )
    assert any(
        "lead window" in v
        for v in plan_violations(bad, assessments=[a], events=[], now=NOW - timedelta(days=5))
    )
    # Overlap with a block that is not the immediate neighbour.
    long = dc_replace(b0, id="x_long", end=b0.start + timedelta(minutes=150))
    mid = dc_replace(
        b0, id="x_mid", start=b0.start + timedelta(minutes=15), end=b0.start + timedelta(minutes=45)
    )
    late = dc_replace(
        b0,
        id="x_late",
        start=b0.start + timedelta(minutes=60),
        end=b0.start + timedelta(minutes=90),
    )
    nested = dc_replace(plan, blocks=(long, mid, late))
    msgs = plan_violations(nested, assessments=[a], events=[], now=NOW)
    assert any("x_late overlaps x_long" in v for v in msgs)


def test_cut_by_the_daily_cap_says_so_not_no_free_slot():
    # Plenty of free hours, but a 1-hour daily cap: the cut is the cap, and the text must say so.
    now = datetime(2026, 12, 1, 8, 0)
    a = Assessment("as_x", "ECON", "Quiz 8", "quiz", datetime(2026, 12, 2, 23, 0), minutes=240)
    settings = PlannerSettings(max_minutes_per_day=60)
    plan = build_plan(assessments=[a], labels={"ECON": "On track"}, now=now, settings=settings)
    cut = [n for n in plan.not_fitting if n.kind == "cut"]
    assert len(cut) == 1 and cut[0].reason_code == "no_free_time"
    assert "daily limit" in cut[0].text and "1 h of study" in cut[0].text
    assert "no free 30-minute slot" not in cut[0].text


def test_cut_with_a_full_calendar_still_says_no_free_slot():
    now = datetime(2026, 12, 1, 8, 0)
    due = datetime(2026, 12, 1, 23, 0)
    busy = CalendarEvent("ev_1", "Work shift", now, due)
    a = Assessment("as_x", "ECON", "Quiz 8", "quiz", due, minutes=60)
    plan = build_plan(assessments=[a], labels={"ECON": "On track"}, now=now, events=[busy])
    cut = [n for n in plan.not_fitting if n.kind == "cut"]
    assert len(cut) == 1 and "no free 30-minute slot" in cut[0].text
