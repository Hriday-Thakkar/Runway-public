"""Each strategy word gives a valid, distinct plan that a later default re-plan keeps.

The demo fixture comes from the engine tests (Maya's week); the change is STAT Midterm 2 moving
from Wed Dec 9 to Fri Dec 11."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.agents.strategies import SPECS, simulate_strategy, spec_for, violations
from app.agents.types import DEFAULT_STRATEGY, STRATEGIES, PlannerInputs
from app.engines.plandiff import diff, plan_digest
from app.engines.planner import build_plan, mark_done, replan
from app.engines.plantypes import Assessment

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines"))
from test_engines_planner import NOW, demo_inputs  # noqa: E402


def _scenario(now: datetime, n_done: int):
    assessments, labels, events, busy = demo_inputs()
    exam = next(a for a in assessments if a.class_key == "STAT" and a.kind == "exam")
    before = [
        a
        if a.id != exam.id
        else Assessment(a.id, a.class_key, a.title, a.kind, datetime(2026, 12, 9, 11, 0))
        for a in assessments
    ]
    base = build_plan(assessments=before, labels=labels, events=events, now=NOW, week_busyness=busy)
    for b in [b for b in base.blocks if b.start < now][:n_done]:
        base = mark_done(base, b.id)
    inputs = PlannerInputs(tuple(assessments), labels, tuple(events), busy)
    return base, inputs


SCENARIOS = [(NOW, 0), (NOW + timedelta(days=1, hours=3), 3)]


def test_strategy_specs_match_the_names():
    assert tuple(SPECS) == STRATEGIES
    assert DEFAULT_STRATEGY == "minimal_change"
    assert spec_for("minimal_change").rebuild is False
    for bad in ("start_earlier", "", "MINIMAL_CHANGE", None, 3):
        with pytest.raises(ValueError):
            spec_for(bad)


@pytest.mark.parametrize("now,n_done", SCENARIOS)
def test_every_strategy_is_valid_distinct_and_sticky(now, n_done):
    base, inputs = _scenario(now, n_done)
    digests = set()
    for s in STRATEGIES:
        plan = simulate_strategy(base, inputs, now, s)
        assert violations(plan, inputs, now) == [], s
        again = replan(
            plan,
            assessments=inputs.assessments,
            labels=inputs.labels,
            events=inputs.events,
            now=now,
            week_busyness=inputs.week_busyness,
        )
        assert again == plan, f"{s}: a later default replan would undo it"
        assert plan_digest(plan) != plan_digest(base), s
        digests.add(plan_digest(plan))
        done_before = {b.id: b for b in base.blocks if b.done}
        assert all(plan.block(i) == b for i, b in done_before.items()), s
    assert len(digests) == len(STRATEGIES)


def test_minimal_change_is_the_a2_replan_and_moves_least():
    base, inputs = _scenario(NOW, 0)
    direct = replan(
        base,
        assessments=inputs.assessments,
        labels=inputs.labels,
        events=inputs.events,
        now=NOW,
        week_busyness=inputs.week_busyness,
    )
    assert simulate_strategy(base, inputs, NOW, "minimal_change") == direct
    moved = {
        s: len(diff(base, simulate_strategy(base, inputs, NOW, s)).changed) for s in STRATEGIES
    }
    assert moved["minimal_change"] == min(moved.values())


def test_simulate_strategy_is_deterministic():
    base, inputs = _scenario(NOW, 0)
    for s in STRATEGIES:
        assert repr(simulate_strategy(base, inputs, NOW, s)) == repr(
            simulate_strategy(base, inputs, NOW, s)
        )


def test_refuse_rejects_unknown_reason_even_without_assert():
    """A real `ValueError`, not an `assert` (asserts vanish under `python -O`)."""
    import pytest

    from app.agents.policy import Decision

    with pytest.raises(ValueError):
        Decision.refuse("not-a-reason")
