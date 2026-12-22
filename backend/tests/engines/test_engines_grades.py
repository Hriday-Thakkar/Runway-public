"""Tests for app.engines.grades."""

import math

import pytest

from app.engines.grades import (
    AssignmentGroup,
    GradedItem,
    GradeStatus,
    Letter,
    NeededStatus,
    course_grade,
    grade_needed,
    grade_needed_for_letter,
    letter_for,
    percent_of,
)


@pytest.mark.parametrize(
    ("pct", "letter"),
    [
        (100.0, Letter.A),
        (93.0, Letter.A),
        (92.99, Letter.AB),
        (88.0, Letter.AB),
        (87.99, Letter.B),
        (83.0, Letter.B),
        (82.99, Letter.BC),
        (78.0, Letter.BC),
        (77.99, Letter.C),
        (70.0, Letter.C),
        (69.99, Letter.D),
        (0.0, Letter.D),
    ],
)
def test_letter_boundaries(pct, letter):
    assert letter_for(pct) is letter


def test_letter_float_noise_at_edge():
    assert letter_for(92.9999999) is Letter.A
    assert letter_for(0.1 * 3 + 92.7) is Letter.A  # float arithmetic lands near 93.0


def test_letter_rejects_nan():
    with pytest.raises(ValueError):
        letter_for(float("nan"))


def g(name, weight, *items):
    return AssignmentGroup(name, weight, tuple(GradedItem(s, p) for s, p in items))


def test_weighted_grade():
    groups = [g("Exams", 50, (80, 100)), g("Quizzes", 20, (18, 20)), g("HW", 30, (50, 50))]
    result = course_grade(groups)
    assert result.status is GradeStatus.GRADED
    assert result.percent == pytest.approx((50 * 80 + 20 * 90 + 30 * 100) / 100)
    assert result.letter is Letter.AB
    assert result.groups_counted == 3 and result.groups_ignored == 0


def test_ungraded_group_equals_absent_group():
    with_empty = [
        g("Exams", 50, (80, 100)),
        g("Quizzes", 20, (18, 20)),
        g("Final", 30, (None, 100)),
    ]
    without = [g("Exams", 50, (80, 100)), g("Quizzes", 20, (18, 20))]
    a, b = course_grade(with_empty), course_grade(without)
    assert a.percent == b.percent
    assert a.letter == b.letter
    assert a.groups_ignored == 1 and b.groups_ignored == 0


def test_empty_group_is_not_zero():
    result = course_grade([g("A", 50, (90, 100)), g("B", 50)])
    assert result.percent == 90.0


@pytest.mark.parametrize("groups", [[], [g("A", 50)], [g("A", 50, (None, 10)), g("B", 50)]])
def test_no_grade_yet(groups):
    result = course_grade(groups)
    assert result.status is GradeStatus.NO_GRADE_YET
    assert result.percent is None and result.letter is None
    assert not result.has_grade


def test_points_weighted_within_group():
    # 10/10 and 5/20 pool to 15/30 = 50%, not the mean of 100 and 25.
    assert course_grade([g("Q", 100, (10, 10), (5, 20))]).percent == 50.0


def test_extra_credit_and_zero_point_items():
    assert course_grade([g("Q", 100, (22, 20), (3, 0))]).percent == 110.0
    assert course_grade([g("Q", 100, (3, 0))]).status is GradeStatus.NO_GRADE_YET


def test_all_zero_weights_fall_back_to_pooled_points():
    assert course_grade([g("A", 0, (10, 10)), g("B", 0, (0, 10))]).percent == 50.0


def test_zero_weight_group_ignored_when_others_weighted():
    assert course_grade([g("A", 0, (0, 10)), g("B", 100, (9, 10))]).percent == 90.0


@pytest.mark.parametrize(
    "bad",
    [
        [g("A", -1, (1, 1))],
        [g("A", float("nan"), (1, 1))],
        [g("A", 10, (-1, 10))],
        [g("A", 10, (float("inf"), 10))],
    ],
)
def test_bad_inputs_raise(bad):
    with pytest.raises(ValueError):
        course_grade(bad)


def test_percent_of():
    assert percent_of([GradedItem(12.5, 20)]) == 62.5
    assert percent_of([GradedItem(None, 20)]) is None


def test_stat301_grade_needed():
    ab = grade_needed(84.6, 0.30, 88)
    b = grade_needed(84.6, 0.30, 83)
    assert ab.status is NeededStatus.REACHABLE and b.status is NeededStatus.REACHABLE
    assert round(ab.needed, 1) == 95.9
    assert round(b.needed, 1) == 79.3
    assert grade_needed_for_letter(84.6, 0.30, Letter.AB) == ab


def test_target_above_100_is_not_reachable():
    r = grade_needed(84.6, 0.30, 101)
    assert r.status is NeededStatus.NOT_REACHABLE
    assert r.needed > 100  # raw value kept, but status says unreachable
    assert grade_needed(100, 0.5, 101).status is NeededStatus.NOT_REACHABLE


def test_needed_exactly_100_is_reachable():
    # (89.5 - 85 * 0.7) / 0.3 = 100
    r = grade_needed(85, 0.3, 89.5)
    assert r.needed == 100.0 and r.status is NeededStatus.REACHABLE


def test_already_secured():
    r = grade_needed(95, 0.2, 70)  # (70 - 76) / 0.2 = -30
    assert r.status is NeededStatus.ALREADY_SECURED and r.needed < 0
    zero = grade_needed(90, 0.5, 45)  # exactly 0 needed
    assert zero.needed == 0.0 and zero.status is NeededStatus.ALREADY_SECURED


def test_weight_zero_is_typed_not_division():
    r = grade_needed(84.6, 0, 88)
    assert r.status is NeededStatus.NO_FINAL_WEIGHT and r.needed is None


def test_weight_one_is_the_target():
    r = grade_needed(50, 1, 88)
    assert r.status is NeededStatus.REACHABLE and r.needed == 88.0


@pytest.mark.parametrize("w", [-0.1, 1.01, 30, float("nan"), float("inf")])
def test_bad_weight_raises_value_error(w):
    with pytest.raises(ValueError):
        grade_needed(84.6, w, 88)


@pytest.mark.parametrize(("cur", "tgt"), [(math.nan, 88), (84.6, math.nan)])
def test_nan_inputs_raise(cur, tgt):
    with pytest.raises(ValueError):
        grade_needed(cur, 0.3, tgt)


@pytest.mark.parametrize(
    ("cur", "tgt"),
    [
        (-50, 88),
        (-0.01, 88),
        (150.01, 88),
        (84.6, -1),
        (84.6, 151),
        (math.inf, 88),
        (84.6, -math.inf),
    ],
)
def test_current_and_target_out_of_range_raise(cur, tgt):
    with pytest.raises(ValueError):
        grade_needed(cur, 0.3, tgt)


def test_extra_credit_headroom_is_accepted():
    r = grade_needed(105, 0.3, 70)  # a course grade above 100 is a valid current grade
    assert r.status is NeededStatus.ALREADY_SECURED
    assert grade_needed(0, 0.3, 0).status is NeededStatus.ALREADY_SECURED


@pytest.mark.parametrize("bad", [True, False, "88", None])
def test_bool_and_non_numbers_rejected_everywhere(bad):
    with pytest.raises(ValueError):
        grade_needed(bad, 0.3, 88)
    with pytest.raises(ValueError):
        grade_needed(84.6, bad, 88)
    with pytest.raises(ValueError):
        grade_needed(84.6, 0.3, bad)
    with pytest.raises(ValueError):
        letter_for(bad)
    with pytest.raises(ValueError):
        course_grade([g("A", bad, (1, 1))])
    if bad is not None:  # a None score means "not graded yet"
        with pytest.raises(ValueError):
            course_grade([g("A", 10, (bad, 1))])
    with pytest.raises(ValueError):
        course_grade([g("A", 10, (1, bad))])


@pytest.mark.parametrize(
    ("edge", "above", "below"),
    [
        (93, Letter.A, Letter.AB),
        (88, Letter.AB, Letter.B),
        (83, Letter.B, Letter.BC),
        (78, Letter.BC, Letter.C),
        (70, Letter.C, Letter.D),
    ],
)
def test_every_letter_edge_exactly_on_and_just_below(edge, above, below):
    assert letter_for(edge) is above
    assert letter_for(edge + 0.5) is above
    assert letter_for(edge - 0.01) is below
    assert letter_for(edge - 0.000001) is below
    assert letter_for(edge - 0.0000001) is above  # inside the round(x, 6) tolerance
    # Through the course grade path too (single group, percent computed from points).
    assert course_grade([g("A", 100, (edge, 100))]).letter is above
    assert course_grade([g("A", 100, (edge - 0.01, 100))]).letter is below


def test_letter_floor_values():
    from app.engines.grades import letter_floor

    letters = (Letter.A, Letter.AB, Letter.B, Letter.BC, Letter.C, Letter.D)
    assert [letter_floor(x) for x in letters] == [93.0, 88.0, 83.0, 78.0, 70.0, 0.0]


def test_renormalisation_is_not_dropping_or_zeroing_the_ungraded_group():
    full = [g("Exams", 60, (50, 100)), g("HW", 40, (None, 10), (None, 10))]
    # Counting the ungraded group as zero would give 30. Correct renormalisation gives 50.
    assert course_grade(full).percent == 50.0
    two = [g("Exams", 60, (50, 100)), g("HW", 40, (100, 100)), g("Final", 0, (None, 1))]
    assert course_grade(two).percent == 70.0
    assert course_grade(two).groups_ignored == 1


def test_weight_scale_does_not_matter():
    a = course_grade([g("A", 20, (90, 100)), g("B", 80, (70, 100))]).percent
    b = course_grade([g("A", 0.2, (90, 100)), g("B", 0.8, (70, 100))]).percent
    assert a == b == 74.0


def test_grade_needed_boundaries_between_statuses():
    assert grade_needed(90, 0.5, 45).status is NeededStatus.ALREADY_SECURED
    assert grade_needed(90, 0.5, 45.5).status is NeededStatus.REACHABLE
    assert grade_needed(85, 0.3, 89.5).status is NeededStatus.REACHABLE
    assert grade_needed(85, 0.3, 89.6).status is NeededStatus.NOT_REACHABLE


def test_grade_needed_exact_values():
    assert grade_needed(80, 0.25, 85).needed == 100.0  # (85 - 60) / 0.25
    assert grade_needed(80, 0.2, 80).needed == 80.0  # (80 - 64) / 0.2
    r = grade_needed(84.6, 0.3, 88)
    assert (r.current, r.target, r.final_weight) == (84.6, 88.0, 0.3)
