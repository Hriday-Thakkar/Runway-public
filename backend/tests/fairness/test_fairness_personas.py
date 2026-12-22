"""Risky student profiles are not mislabelled (task H3, requirements T8.5, spec section 12).

Each persona follows `docs/confidence-spec.md` and is checked against the real engine so it is real:
- late but strong: a grade at or above the target and every submission late. Habit signals (T, E,
  K, V) carry at most 0.07 of the score, so they cannot make the label Needs attention.
- early term: one graded item with a low score and 5% of the grade in. The score is shrunk toward
  the student's other classes; a control with half the grade in shows it would be Needs attention
  without that shrinkage.
- habits alone: perfect grades and the worst habits.
"""

from __future__ import annotations

import pytest

from app.engines.confidence import (
    NEEDS_ATTENTION,
    ON_TRACK,
    STRONG,
    ConfidenceInputs,
    compute_confidence,
)
from tests.fairness import fairness_lib as lib

SCORES = (94.0,) * 8
BASE = dict(grade_pct=94.0, target_pct=93.0, graded_count=8, graded_weight=0.7, score_pcts=SCORES)
LATE = dict(on_time=(False,) * 8, hours_before_due=(-48.0,) * 8)
ON_TIME = dict(on_time=(True,) * 8, hours_before_due=(72.0,) * 8)


def test_fairness_persona_rows_pass_in_the_report_run() -> None:
    for run in (
        lib.run_persona_late_but_high,
        lib.run_persona_early_term,
        lib.run_persona_habits_alone,
    ):
        result = run()
        assert result.passed, result.failures


def test_fairness_persona_late_but_high_is_not_needs_attention_and_habits_are_capped() -> None:
    late = compute_confidence(ConfidenceInputs(**BASE, **LATE))
    twin = compute_confidence(ConfidenceInputs(**BASE, **ON_TIME))
    assert late.label != NEEDS_ATTENTION
    assert 0 <= twin.value - late.value <= lib.HABIT_WEIGHT + 1e-9
    assert late.value < twin.value  # habits do count a little, by design (they have weight)


def test_fairness_persona_habit_weights_are_at_most_seven_percent() -> None:
    assert lib.HABIT_WEIGHT == pytest.approx(0.07)


def test_fairness_persona_late_but_high_holds_across_targets_and_late_habits() -> None:
    for target in (70.0, 78.0, 83.0, 88.0, 93.0):
        for late_count in (6, 4, 3):
            kw = dict(
                grade_pct=target,
                target_pct=target,
                graded_count=6,
                graded_weight=0.7,
                score_pcts=(target,) * 6,
            )
            late = compute_confidence(
                ConfidenceInputs(
                    **kw,
                    on_time=(False,) * late_count + (True,) * (6 - late_count),
                    hours_before_due=(-48.0,) * 6,
                )
            )
            assert late.label != NEEDS_ATTENTION, (target, late_count)


def test_fairness_persona_early_term_single_low_score_is_not_needs_attention() -> None:
    base = dict(grade_pct=55.0, target_pct=88.0, graded_count=1, score_pcts=(55.0,))
    others = [0.88, 0.84]
    for weight in (0.0, 0.03, 0.05, 0.07):
        res = compute_confidence(ConfidenceInputs(**base, graded_weight=weight), other_confs=others)
        assert res.label != NEEDS_ATTENTION, weight
    # Documented limit: the protection ends by design when about 8% of the grade is in.
    ten = compute_confidence(ConfidenceInputs(**base, graded_weight=0.10), other_confs=others)
    assert ten.label == NEEDS_ATTENTION
    early = compute_confidence(ConfidenceInputs(**base, graded_weight=0.05), other_confs=others)
    assert "shrinkage" in early.rules_applied  # the persona really needed the rule
    control = compute_confidence(
        ConfidenceInputs(
            **{**base, "graded_count": 6, "score_pcts": (55.0,) * 6}, graded_weight=0.5
        ),
        other_confs=others,
    )
    assert control.label == NEEDS_ATTENTION  # without shrinkage the same score is Needs attention
    assert control.value < 0.70 <= early.value


def test_fairness_persona_nothing_graded_uses_the_shrinkage_target_not_a_label_from_nothing() -> (
    None
):
    res = compute_confidence(
        ConfidenceInputs(on_time=(False, False), hours_before_due=(-48.0, -48.0))
    )
    assert res.raw is None and res.label != NEEDS_ATTENTION
    assert res.value == pytest.approx(0.75)


def test_fairness_persona_perfect_grades_with_zero_on_time_is_never_needs_attention() -> None:
    perfect = dict(
        grade_pct=100.0,
        target_pct=93.0,
        graded_count=10,
        graded_weight=1.0,
        score_pcts=(100.0,) * 10,
    )
    worst = compute_confidence(
        ConfidenceInputs(**perfect, on_time=(False,) * 10, hours_before_due=(-48.0,) * 10)
    )
    best = compute_confidence(
        ConfidenceInputs(**perfect, on_time=(True,) * 10, hours_before_due=(72.0,) * 10)
    )
    assert worst.label in (ON_TRACK, STRONG)
    assert best.value - worst.value <= lib.HABIT_WEIGHT + 1e-9


@pytest.mark.parametrize("grade", [60.0, 70.0, 80.0])
def test_fairness_persona_a_student_who_is_low_for_other_reasons_still_gets_the_label(
    grade: float,
) -> None:
    """Shrinkage and the habit cap are not a blanket pass: a low grade with half the grade in is
    Needs attention."""
    res = compute_confidence(
        ConfidenceInputs(
            grade_pct=grade, target_pct=93.0, graded_count=10, graded_weight=0.5,
            score_pcts=(grade,) * 10, on_time=(True,) * 10, hours_before_due=(72.0,) * 10,
        ),
        other_confs=[0.9],
    )  # fmt: skip
    assert res.label == NEEDS_ATTENTION
