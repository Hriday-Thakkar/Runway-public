"""The planner follows the confidence spec: lead time (R23), study minutes (R24), planning
confidence (R25) and the collision rule (R26). docs/confidence-spec.md, section 9."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.engines.confidence import CONFIG, hours_multiplier, lead_days
from app.engines.planner import (
    DEFAULT_SETTINGS,
    LeadTimePolicy,
    PlannerInputError,
    build_plan,
    replan,
)
from app.engines.plantypes import Assessment

NOW = datetime(2026, 11, 30, 8, 0)  # a Monday, 8 am
POLICY = LeadTimePolicy()


def exam(id_, cls, days_ahead, kind="exam", **kw):
    due = (NOW + timedelta(days=days_ahead)).replace(hour=11, minute=0)
    return Assessment(id=id_, class_key=cls, title=f"{cls} {kind}", kind=kind, due=due, **kw)


def item(plan, aid):
    return next(i for i in plan.items if i.assessment_id == aid)


# --- R23: the lead time ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "confidence", "expected"),
    [
        ("exam", 0.596, 8),  # 3.5 * (1 + 3 * 0.404) = 7.74, rounded up
        ("exam", 0.70, 7),  # 6.65
        ("exam", 0.924, 5),  # 4.30
        ("exam", 1.0, 4),  # 3.5
        ("quiz", 0.5, 3),  # 1 * 2.5
        ("quiz", 1.0, 1),
        ("final", 0.8, 10),  # 6 * 1.6 = 9.6
        ("essay", 0.6, 11),  # 5 * 2.2
        ("project", 0.9, 7),  # 5 * 1.3 = 6.5
    ],
)
def test_lead_days_follow_the_formula_rounded_up(kind, confidence, expected):
    assert POLICY.lead_days("On track", kind, confidence) == expected


def test_the_policy_is_the_formula_in_whole_days_for_every_kind_and_confidence():
    for kind in ("quiz", "exam", "final", "essay", "project"):
        for c in range(0, 101, 5):
            planning = c / 100
            exact = lead_days(CONFIG.base_days[kind], planning)
            got = POLICY.lead_days("On track", kind, planning)
            assert exact <= got < exact + 1  # never later than the formula, under a day earlier


def test_without_a_confidence_the_label_table_is_the_fallback():
    assert POLICY.lead_days("Needs attention", "exam") == 7
    assert POLICY.lead_days("On track", "quiz") == 4
    assert POLICY.lead_days("Strong", "final") == 5


def test_a_lower_confidence_starts_prep_earlier_in_the_plan():
    items = [exam("a", "STAT", 10)]
    weak = build_plan(assessments=items, labels={}, confidence={"STAT": 0.5}, now=NOW)
    strong = build_plan(assessments=items, labels={}, confidence={"STAT": 0.95}, now=NOW)
    first = lambda p: min(b.start for b in p.blocks)  # noqa: E731
    assert first(weak) < first(strong)
    assert item(weak, "a").lead_days > item(strong, "a").lead_days


def test_a_class_with_no_confidence_still_uses_its_label():
    items = [exam("a", "STAT", 10)]
    by_label = build_plan(assessments=items, labels={"STAT": "Needs attention"}, now=NOW)
    assert item(by_label, "a").lead_days == 7  # the table
    mixed = build_plan(
        assessments=[exam("a", "STAT", 10), exam("b", "ENGL", 10)],
        labels={"STAT": "Needs attention", "ENGL": "Strong"},
        confidence={"ENGL": 0.5},
        now=NOW,
    )
    assert item(mixed, "a").lead_days == 7  # label table
    assert item(mixed, "b").lead_days == POLICY.lead_days("Strong", "exam", 0.5)  # the formula


def test_a_confidence_outside_zero_to_one_is_refused():
    with pytest.raises(PlannerInputError):
        build_plan(
            assessments=[exam("a", "STAT", 10)], labels={}, confidence={"STAT": 1.2}, now=NOW
        )


# --- R24: study minutes ---------------------------------------------------------------------


def test_study_minutes_scale_with_confidence_and_equal_the_default_at_the_reference():
    ref = CONFIG.hours_reference
    assert hours_multiplier(ref) == pytest.approx(1.0)
    default = DEFAULT_SETTINGS.default_minutes_by_kind["exam"]
    at_ref = build_plan(assessments=[exam("a", "S", 20)], labels={}, confidence={"S": ref}, now=NOW)
    weak = build_plan(assessments=[exam("a", "S", 20)], labels={}, confidence={"S": 0.5}, now=NOW)
    strong = build_plan(assessments=[exam("a", "S", 20)], labels={}, confidence={"S": 1.0}, now=NOW)
    assert item(at_ref, "a").minutes == default
    assert item(weak, "a").minutes > default > item(strong, "a").minutes


def test_explicit_minutes_are_not_scaled():
    a = exam("a", "S", 20, minutes=90)
    plan = build_plan(assessments=[a], labels={}, confidence={"S": 0.3}, now=NOW)
    assert item(plan, "a").minutes == 90


# --- R26: the collision rule ----------------------------------------------------------------


def test_two_classes_due_within_a_week_the_weaker_starts_first_and_the_stronger_sprints():
    weak, strong = exam("w", "ENGL", 12), exam("s", "STAT", 14)
    plan = build_plan(
        assessments=[weak, strong], labels={}, confidence={"ENGL": 0.60, "STAT": 0.95}, now=NOW
    )
    w, s = item(plan, "w"), item(plan, "s")
    w_start = w.due.date() - timedelta(days=w.lead_days + w.busy_pull_days)
    s_start = s.due.date() - timedelta(days=s.lead_days + s.busy_pull_days)
    assert w_start < s_start  # the lower-confidence class starts first
    assert s.lead_days <= CONFIG.sprint_days  # the stronger class gets a short sprint


def test_the_weaker_class_is_lengthened_when_it_would_otherwise_start_later():
    # Weaker class due later than the stronger one: left alone it would start after it.
    plan = build_plan(
        assessments=[exam("s", "STAT", 12), exam("w", "ENGL", 15)],
        labels={},
        confidence={"STAT": 0.95, "ENGL": 0.9},
        now=NOW,
    )
    w, s = item(plan, "w"), item(plan, "s")
    assert w.due.date() - timedelta(days=w.lead_days) < s.due.date() - timedelta(days=s.lead_days)


def test_no_collision_rule_when_due_dates_are_more_than_a_week_apart_or_same_class():
    far = build_plan(
        assessments=[exam("a", "ENGL", 5), exam("b", "STAT", 20)],
        labels={},
        confidence={"ENGL": 0.6, "STAT": 0.95},
        now=NOW,
    )
    assert item(far, "b").lead_days == POLICY.lead_days("Strong", "exam", 0.95)  # no sprint cap
    same = build_plan(
        assessments=[exam("a", "STAT", 12), exam("b", "STAT", 14, kind="quiz")],
        labels={},
        confidence={"STAT": 0.9},
        now=NOW,
    )
    assert item(same, "a").lead_days == POLICY.lead_days("Strong", "exam", 0.9)


def test_equal_confidences_do_not_collide_and_unknown_ones_are_ignored():
    plan = build_plan(
        assessments=[exam("a", "A", 12), exam("b", "B", 13)],
        labels={},
        confidence={"A": 0.8, "B": 0.8},
        now=NOW,
    )
    assert item(plan, "a").lead_days == POLICY.lead_days("On track", "exam", 0.8)
    only_one = build_plan(
        assessments=[exam("a", "A", 12), exam("b", "B", 13)],
        labels={},
        confidence={"A": 0.5},
        now=NOW,
    )
    assert item(only_one, "b").lead_days == POLICY.lead_days("On track", "exam")  # B: label table


def test_a_past_due_assessment_takes_no_part_in_a_collision():
    gone = Assessment("g", "ENGL", "old", "exam", due=NOW - timedelta(days=1))
    plan = build_plan(
        assessments=[gone, exam("s", "STAT", 3)],
        labels={},
        confidence={"ENGL": 0.4, "STAT": 0.95},
        now=NOW,
    )
    assert item(plan, "s").lead_days == POLICY.lead_days("Strong", "exam", 0.95)


# --- the plan follows a changed confidence (R25, R27) -----------------------------------------


def test_replan_moves_blocks_when_the_planning_confidence_changes_and_not_otherwise():
    items = [exam("a", "STAT", 14)]
    before = build_plan(assessments=items, labels={}, confidence={"STAT": 0.9}, now=NOW)
    same = replan(before, assessments=items, labels={}, confidence={"STAT": 0.9}, now=NOW)
    assert same.blocks == before.blocks  # nothing changed, nothing moved
    lower = replan(before, assessments=items, labels={}, confidence={"STAT": 0.4}, now=NOW)
    assert lower.blocks != before.blocks
    assert min(b.start for b in lower.blocks) < min(b.start for b in before.blocks)


def test_the_plan_is_deterministic_for_the_same_confidences():
    items = [exam("a", "STAT", 14), exam("b", "ENGL", 12)]
    args = dict(assessments=items, labels={}, confidence={"STAT": 0.7, "ENGL": 0.55}, now=NOW)
    assert build_plan(**args) == build_plan(**args)


# --- R26 with three or more classes (the Opus review found this broken) ------------------------


def starts(plan, aid):
    i = item(plan, aid)
    return i.due.date() - timedelta(days=i.lead_days + i.busy_pull_days)


def test_a_chain_of_three_classes_starts_in_order_of_confidence():
    # A 0.9 due day 10, B 0.7 day 12, C 0.5 day 14: each weaker class must start before the
    # stronger ones it collides with (before the fix B started after A).
    plan = build_plan(
        assessments=[exam("a", "A", 10), exam("b", "B", 12), exam("c", "C", 14)],
        labels={},
        confidence={"A": 0.9, "B": 0.7, "C": 0.5},
        now=NOW,
    )
    assert starts(plan, "c") < starts(plan, "b") < starts(plan, "a")


def test_every_colliding_pair_holds_over_many_random_plans():
    import random

    rng = random.Random(26)
    for _ in range(300):
        n = rng.randint(2, 6)
        classes = [f"C{i}" for i in range(n)]
        conf = {c: round(rng.uniform(0.3, 1.0), 2) for c in classes}
        assessments = [exam(f"x{i}", c, rng.randint(2, 20)) for i, c in enumerate(classes)]
        plan = build_plan(assessments=assessments, labels={}, confidence=conf, now=NOW)
        for a in assessments:
            for b in assessments:
                ia, ib = item(plan, a.id), item(plan, b.id)
                near = abs(ia.due - ib.due) <= timedelta(days=CONFIG.collision_days)
                if a.class_key != b.class_key and near and conf[a.class_key] < conf[b.class_key]:
                    assert starts(plan, a.id) < starts(plan, b.id), (conf, a.id, b.id)


def test_stagger_leads_is_the_function_the_plan_uses():
    from app.engines.planner import stagger_leads

    rows = [
        ("a", "A", NOW + timedelta(days=10), 5, 0),
        ("b", "B", NOW + timedelta(days=12), 6, 0),
    ]
    got = stagger_leads(rows, {"A": 0.9, "B": 0.5}, NOW)
    assert got["a"] == min(5, CONFIG.sprint_days)  # the stronger class sprints
    assert got["b"] >= 6
    assert stagger_leads(rows, None, NOW) == {"a": 5, "b": 6}  # no confidences: untouched
