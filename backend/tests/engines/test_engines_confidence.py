"""The confidence engine against docs/confidence-spec.md: vectors, boundaries, invariants."""

from __future__ import annotations

import copy
import inspect
import json
import random
from datetime import datetime, timedelta

import pytest

from app.engines import confidence as conf
from app.engines.confidence import (
    CONFIG,
    ConfidenceInputs,
    ConfigError,
    FeedbackScore,
    GradedPoint,
    StandingItem,
    blend,
    class_standing,
    combine,
    compute_confidence,
    confidence_for_label,
    consistency,
    critical_gap_level,
    early_start,
    feedback_strength,
    hours_multiplier,
    label_for,
    lead_days,
    level,
    load_config,
    on_time,
    parse_config,
    round3,
    same_type,
    should_make_card,
    shrink,
    stress,
    trend,
)

T0 = datetime(2026, 10, 1, 12, 0)


def sigs(L, R, A, T, F, E, K, V, Z=None):
    return dict(L=L, R=R, A=A, Z=Z, T=T, F=F, E=E, K=K, V=V)


# --- the vectors of section 11 ------------------------------------------------------------------


def test_vector_a_english():
    L = level(78, 90)
    assert L == pytest.approx(0.651, abs=0.001)
    out = combine(sigs(L, 0.40, 0.55, 0.80, 0.45, 0.50, 0.60, 0.60))
    assert out.g == pytest.approx(0.598, abs=0.005)
    assert round3(out.value) == pytest.approx(0.596, abs=0.005)
    assert label_for(round3(out.value)) == "Needs attention"
    assert lead_days(3.5, round3(out.value)) == pytest.approx(7.74, abs=0.05)


def test_vector_b_math():
    out = combine(sigs(level(95, 90), 0.75, 0.90, 0.90, 0.70, 0.60, 0.70, 0.60))
    assert out.g == pytest.approx(0.948, abs=0.005)
    assert round3(out.value) == pytest.approx(0.924, abs=0.005)
    assert label_for(round3(out.value)) == "Strong"
    assert lead_days(3.5, round3(out.value)) == pytest.approx(4.30, abs=0.05)


def test_vector_c_class_standing_present():
    out = combine(sigs(level(78, 90), 0.40, 0.55, 0.80, 0.45, 0.50, 0.60, 0.60, Z=0.30))
    assert out.g == pytest.approx(0.581, abs=0.005)
    assert round3(out.value) == pytest.approx(0.580, abs=0.005)
    assert not out.z_folded


def test_vector_d_missing_feedback_renormalises():
    out = combine(sigs(level(78, 90), 0.40, 0.55, 0.80, None, 0.50, 0.60, 0.60))
    assert round3(out.value) == pytest.approx(0.600, abs=0.005)
    assert "F" in out.dropped
    assert sum(out.weights_used.values()) == pytest.approx(1.0)


def test_vector_e_early_term_shrinkage():
    final, lam, target = shrink(0.60, 0.10, [0.92, 0.80])
    assert lam == pytest.approx(0.4)
    assert target == pytest.approx(0.86)
    assert final == pytest.approx(0.756, abs=0.005)
    assert shrink(0.60, 0.10, [])[0] == pytest.approx(0.690, abs=0.005)


def test_vector_f_student_adjustment_and_lead():
    planning = blend(0.60, 0.80)
    assert planning == pytest.approx(0.70)
    assert lead_days(3.5, planning) == pytest.approx(6.65, abs=0.05)
    assert lead_days(3.5, 0.60) != pytest.approx(lead_days(3.5, planning), abs=0.5)


@pytest.mark.parametrize(
    ("value", "label"),
    [
        (0.699, "Needs attention"),
        (0.70, "On track"),
        (0.85, "On track"),
        (0.851, "Strong"),
        (0.0, "Needs attention"),
        (1.0, "Strong"),
    ],
)
def test_boundaries(value, label):
    assert label_for(value) == label


# --- invariants ---------------------------------------------------------------------------------


def _random_signals(rng: random.Random):
    s = {k: rng.random() for k in conf.SIGNALS}
    for k in ("R", "A", "Z", "T", "F", "E", "K", "V"):
        if rng.random() < 0.3:
            s[k] = None
    return s


def test_invariants_range_monotone_and_weights_sum_to_one():
    rng = random.Random(639)
    for _ in range(400):
        s = _random_signals(rng)
        out = combine(s)
        assert out.value is not None and 0.0 <= out.value <= 1.0
        assert sum(out.weights_used.values()) == pytest.approx(1.0)
        # raising any single present signal never lowers confidence
        for k in conf.SIGNALS:
            if s[k] is None or s[k] >= 0.999:
                continue
            higher = dict(s)
            higher[k] = min(1.0, s[k] + 0.2)
            assert combine(higher).value >= out.value - 1e-12


def test_same_input_twice_gives_the_same_output():
    inputs = ConfidenceInputs(
        grade_pct=81.0,
        target_pct=90,
        graded_count=5,
        graded_weight=0.4,
        score_pcts=(80.0, 82.0, 79.0, 85.0, 80.0),
    )
    assert compute_confidence(inputs) == compute_confidence(inputs)


def test_lead_time_is_non_increasing_as_confidence_rises():
    values = [lead_days(3.5, c / 100) for c in range(0, 101)]
    assert all(a >= b for a, b in zip(values, values[1:], strict=False))
    assert hours_multiplier(0.85) == pytest.approx(1.0)
    assert hours_multiplier(0.5) > hours_multiplier(0.85) > hours_multiplier(1.0)


def test_confidence_is_always_between_zero_and_one():
    rng = random.Random(7)
    for _ in range(200):
        inputs = ConfidenceInputs(
            grade_pct=rng.uniform(0, 120),
            target_pct=rng.choice([None, 70, 90, 100]),
            graded_count=rng.randint(1, 12),
            graded_weight=rng.random(),
            score_pcts=tuple(rng.uniform(0, 110) for _ in range(rng.randint(1, 9))),
        )
        r = compute_confidence(
            inputs, other_confs=[rng.random()], student_value=rng.choice([None, rng.random()])
        )
        assert 0.0 <= r.value <= 1.0 and 0.0 <= r.effective <= 1.0


# --- each signal --------------------------------------------------------------------------------


def test_level_is_capped_at_one_and_uses_the_power():
    assert level(100, 90) == 1.0
    assert level(45, 90) == pytest.approx(0.125)
    assert level(None, 90) is None
    with pytest.raises(ValueError):
        level(80, 0)


def test_trend_flat_rising_falling_and_no_data():
    flat = [GradedPoint(T0 + timedelta(weeks=i), 80.0) for i in range(4)]
    assert trend(flat)[0] == pytest.approx(0.5)
    up = [GradedPoint(T0 + timedelta(weeks=i), 60.0 + 10 * i) for i in range(4)]
    assert trend(up)[0] == pytest.approx(1.0) and trend(up)[1] == pytest.approx(10.0)
    down = [GradedPoint(T0 + timedelta(weeks=i), 90.0 - 15 * i) for i in range(4)]
    assert trend(down)[0] == 0.0
    assert trend(up[:2]) == (None, None)  # fewer than 3 items
    same_day = [GradedPoint(T0, 70.0 + i) for i in range(4)]
    assert trend(same_day) == (None, None)  # no slope exists


def test_trend_uses_only_the_last_five():
    pts = [GradedPoint(T0 + timedelta(weeks=i), 50.0 if i < 5 else 80.0) for i in range(10)]
    assert trend(pts)[0] == pytest.approx(0.5)  # the last five are all 80


def test_same_type_is_the_mean_relative_to_target():
    assert same_type([80.0, 100.0], 90) == pytest.approx(1.0)
    assert same_type([45.0], 90) == pytest.approx(0.5)
    assert same_type([], 90) is None


def test_class_standing_uses_sd_or_quartiles_and_never_invents_sigma():
    items = [StandingItem(score_pct=80, mean_pct=70, sd_pct=10)]
    z, mean_z = class_standing(items)
    assert mean_z == pytest.approx(1.0) and z == pytest.approx(0.75)
    q = class_standing([StandingItem(score_pct=70, mean_pct=70, q1_pct=60, q3_pct=80)])
    assert q[0] == pytest.approx(0.5)
    assert class_standing([StandingItem(score_pct=95, mean_pct=70)]) == (None, None)  # a mean alone
    assert class_standing([]) == (None, None)
    assert class_standing([StandingItem(score_pct=1, mean_pct=70, sd_pct=0)]) == (None, None)


def test_on_time_early_consistency_stress_and_feedback():
    assert on_time([True, True, False, True]) == pytest.approx(0.75)
    assert on_time([]) is None
    assert early_start([72, 36, -5]) == pytest.approx((1 + 0.5 + 0) / 3)
    assert early_start([]) is None
    assert consistency([80, 80, 80], [10, 10]) is None  # fewer than 4 graded items
    steady = consistency([80, 80, 80, 80], [10, 10, 10])
    assert steady == pytest.approx(1.0)
    assert consistency([40, 100, 40, 100], [0, 200]) < steady
    assert stress([0.2, 0.4]) == pytest.approx(0.7)
    assert stress([]) is None
    f = feedback_strength([FeedbackScore(0.2), FeedbackScore(0.8)])
    assert 0.5 < f < 0.8  # the newer comment weighs a little more
    assert feedback_strength([]) is None


# --- combining, folding and the rules around it -------------------------------------------------


def test_z_with_no_data_folds_into_l():
    out = combine(sigs(1.0, 0.0, 0.0, None, None, None, None, None))
    assert out.z_folded
    assert out.g == pytest.approx(0.70)  # L counts 0.70 and R and A count 0.15 each


def test_no_grade_means_no_score_and_the_shrink_target_is_used():
    r = compute_confidence(ConfidenceInputs(on_time=(True, True)), other_confs=[0.9, 0.7])
    assert r.raw is None and r.value == pytest.approx(0.8)
    assert "no_grades" in r.rules_applied
    assert any("Not enough data" in w.text for w in r.why)
    assert compute_confidence(ConfidenceInputs()).value == pytest.approx(0.75)


def test_default_target_is_used_and_the_why_panel_says_so():
    r = compute_confidence(
        ConfidenceInputs(grade_pct=81, graded_count=4, graded_weight=1.0, score_pcts=(81.0,) * 4)
    )
    assert r.target_defaulted and r.target_pct == 90
    assert any("not set a target" in w.text for w in r.why)
    given = compute_confidence(
        ConfidenceInputs(
            grade_pct=81, target_pct=80, graded_count=4, graded_weight=1.0, score_pcts=(81.0,) * 4
        )
    )
    assert not given.target_defaulted and given.value > r.value


def test_why_panel_names_dropped_signals_and_shrinkage():
    r = compute_confidence(
        ConfidenceInputs(
            grade_pct=88, target_pct=90, graded_count=1, graded_weight=0.1, score_pcts=(88.0,)
        ),
        other_confs=[0.86],
    )
    texts = " ".join(w.text for w in r.why)
    assert "Not enough data yet for" in texts and "reweighted" in texts
    assert "Only 10% of your grade is in" in texts
    assert "shrinkage" in r.rules_applied and r.shrink_lambda == pytest.approx(0.4)
    assert r.config_version == CONFIG.version


def test_why_rows_are_ranked_by_contribution():
    r = compute_confidence(
        ConfidenceInputs(
            grade_pct=60,
            target_pct=90,
            graded_count=6,
            graded_weight=1.0,
            score_pcts=(60.0,) * 6,
            on_time=(True,) * 6,
        )
    )
    signal_rows = [w for w in r.why if w.source != "rule"]
    assert [abs(w.delta) for w in signal_rows] == sorted(
        (abs(w.delta) for w in signal_rows), reverse=True
    )
    assert signal_rows[0].dir == "down"


# --- fairness and persona rules (section 12) ----------------------------------------------------


def test_late_but_strong_student_is_not_needs_attention_from_habits_alone():
    strong = compute_confidence(
        ConfidenceInputs(
            grade_pct=93,
            target_pct=90,
            graded_count=8,
            graded_weight=1.0,
            points=tuple(GradedPoint(T0 + timedelta(weeks=i), 93.0) for i in range(5)),
            score_pcts=(93.0,) * 8,
            on_time=(False,) * 8,
            hours_before_due=(-20.0,) * 8,
        )
    )
    assert strong.label != "Needs attention"
    assert 0.07 >= sum(w for k, w in strong.weights_used.items() if k in "TEKV")


def test_early_term_student_with_one_graded_item_is_not_labelled_from_that_item():
    r = compute_confidence(
        ConfidenceInputs(
            grade_pct=40, target_pct=90, graded_count=1, graded_weight=0.05, score_pcts=(40.0,)
        ),
        other_confs=[0.9, 0.88],
    )
    assert r.value > 0.70 and r.label != "Needs attention"


def test_stress_moves_confidence_by_at_most_its_weight():
    base = dict(L=0.8, R=0.5, A=0.8, Z=None, T=0.9, F=0.5, E=0.5, K=0.7)
    best = combine({**base, "V": 1.0}).value
    worst = combine({**base, "V": 0.0}).value
    assert best - worst <= CONFIG.weights["V"] + 1e-9


def test_no_demographic_input_exists():
    allowed = set(conf.ALLOWED_INPUTS)
    for banned in ("name", "email", "gender", "race", "age", "major", "year", "nationality"):
        assert banned not in allowed
        assert banned not in inspect.signature(compute_confidence).parameters
    with pytest.raises(TypeError):
        ConfidenceInputs(name="Maya")  # type: ignore[call-arg]
    r1 = conf.confidence_from_record(
        {"grade_pct": 80, "graded_count": 3, "graded_weight": 1.0, "name": "A", "gender": "x"}
    )
    r2 = conf.confidence_from_record(
        {"grade_pct": 80, "graded_count": 3, "graded_weight": 1.0, "name": "B", "gender": "y"}
    )
    assert r1 == r2


# --- student adjustment, cards, gaps ------------------------------------------------------------


def test_planning_uses_the_average_and_both_values_are_in_the_result():
    r = compute_confidence(
        ConfidenceInputs(
            grade_pct=78, target_pct=90, graded_count=5, graded_weight=1.0, score_pcts=(78.0,) * 5
        ),
        student_value=0.9,
    )
    assert r.blend == pytest.approx(round((r.value + 0.9) / 2, 3), abs=0.0005)
    assert r.effective == r.blend and r.student == 0.9
    none = compute_confidence(
        ConfidenceInputs(grade_pct=78, graded_count=5, graded_weight=1.0, score_pcts=(78.0,) * 5)
    )
    assert none.blend is None and none.effective == none.value


def test_a_card_for_a_label_change_or_a_drop_of_a_tenth():
    assert should_make_card("On track", "Needs attention", 0.72, 0.68)
    assert should_make_card("On track", "On track", 0.84, 0.73)  # a drop of 0.11, no label change
    assert not should_make_card("On track", "On track", 0.80, 0.75)
    assert not should_make_card(None, "On track", None, 0.8)
    assert should_make_card("On track", "Strong", 0.80, 0.90)  # any label change makes a card
    assert not should_make_card(
        "On track", "On track", 0.80, 0.90
    )  # a rise inside a label does not


def test_critical_gap_needs_a_wide_and_widening_gap_and_escalates():
    assert critical_gap_level(None, 0.5, None, 0) == 0
    assert critical_gap_level(0.60, 0.5, None, 0) == 0  # gap 0.10 < 0.15
    assert critical_gap_level(0.70, 0.5, None, 0) == 1
    assert critical_gap_level(0.75, 0.5, 0.20, 1) == 2
    assert critical_gap_level(0.80, 0.5, 0.25, 5) == 3  # capped at three levels
    assert critical_gap_level(0.70, 0.5, 0.20, 1) == 0  # the gap did not widen (0.20 vs 0.20)
    assert critical_gap_level(0.60, 0.5, 0.30, 2) == 0  # student not above by 0.15


# --- config -------------------------------------------------------------------------------------


def _good() -> dict:
    return json.loads(conf.CONFIG_PATH.read_text())


def test_config_is_versioned_and_valid():
    assert CONFIG.version
    assert sum(CONFIG.weights.values()) == pytest.approx(1.0)
    assert sum(CONFIG.g_weights.values()) == pytest.approx(1.0)
    assert (CONFIG.needs_attention_below, CONFIG.strong_above) == (0.70, 0.85)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["weights"].update(G=0.95),
        lambda d: d["grades_block"].update(L=0.9),
        lambda d: d.pop("version"),
        lambda d: d["labels"].update(strong_above=0.5),
        lambda d: d["level"].update(k="three"),
        lambda d: d["lead"]["base_days"].pop("other"),
        lambda d: d["weights"].update(F=-0.03, G=0.96),
    ],
)
def test_a_bad_config_is_refused(mutate):
    d = copy.deepcopy(_good())
    mutate(d)
    with pytest.raises(ConfigError):
        parse_config(d)


def test_a_changed_config_changes_the_result_and_the_version_travels(tmp_path):
    d = _good()
    d["version"] = "test-k1"
    d["level"]["k"] = 1
    path = tmp_path / "c.json"
    path.write_text(json.dumps(d))
    other = load_config(path)
    inputs = ConfidenceInputs(
        grade_pct=78, target_pct=90, graded_count=5, graded_weight=1.0, score_pcts=(78.0,) * 5
    )
    a, b = compute_confidence(inputs), compute_confidence(inputs, cfg=other)
    assert b.config_version == "test-k1" and a.config_version == CONFIG.version
    assert b.value > a.value  # a gentler exponent costs the shortfall less


def test_a_missing_config_file_is_a_clear_error(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.json")


# --- edge cases the Opus review listed ---------------------------------------------------------


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_values_are_refused_not_passed_along(bad):
    with pytest.raises(ValueError):
        label_for(bad)
    with pytest.raises(ValueError):
        critical_gap_level(bad, 0.5, None, 0)
    with pytest.raises(ValueError):
        critical_gap_level(0.9, bad, None, 0)
    with pytest.raises(ValueError):
        confidence_for_label(bad, "Strong")


@pytest.mark.parametrize("runway,student", [(-0.1, 0.5), (0.5, 1.1), (2.0, 0.5)])
def test_blend_refuses_values_outside_zero_to_one(runway, student):
    with pytest.raises(ValueError):
        blend(runway, student)
