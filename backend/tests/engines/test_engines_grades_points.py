"""Points courses (Canvas `apply_assignment_group_weights: false`) and what each item is worth."""

import math

import pytest

from app.engines.grades import (
    AssignmentGroup,
    GradedItem,
    GradeStatus,
    Letter,
    course_grade,
    item_weights,
)


def g(name, weight, *items):
    return AssignmentGroup(name, weight, tuple(GradedItem(s, p, i) for s, p, i in items))


# A 140-point course: weights are still stored on the groups (Canvas keeps them) but not applied.
POINTS_COURSE = [
    g("Quizzes", 50, (9, 10, "q1"), (4, 5, "q2")),  # 13 / 15
    g("Exams", 50, (45, 60, "mt"), (None, 65, "final")),  # 45 / 60 graded, final not yet
]


def test_points_course_counts_every_point_alike():
    result = course_grade(POINTS_COURSE, weights_applied=False)
    assert result.status is GradeStatus.GRADED
    assert result.percent == pytest.approx((9 + 4 + 45) / (10 + 5 + 60) * 100)  # 77.333333
    assert result.letter is Letter.C
    assert result.groups_counted == 2


def test_the_same_data_weighted_gives_a_different_grade():
    weighted = course_grade(POINTS_COURSE, weights_applied=True)
    assert weighted.percent == pytest.approx(0.5 * (13 / 15 * 100) + 0.5 * 75)  # 80.166667
    assert weighted.percent != course_grade(POINTS_COURSE, weights_applied=False).percent


def test_default_is_weighted():
    assert course_grade(POINTS_COURSE) == course_grade(POINTS_COURSE, weights_applied=True)


def test_points_course_ignores_group_weights_even_when_unusable():
    nan_weight = [g("A", math.nan, (8, 10, "a")), g("B", -5, (2, 10, "b"))]
    assert course_grade(nan_weight, weights_applied=False).percent == pytest.approx(50.0)
    with pytest.raises(ValueError):
        course_grade(nan_weight, weights_applied=True)


def test_points_course_still_rejects_bad_scores():
    with pytest.raises(ValueError):
        course_grade([g("A", 0, (-1, 10, "a"))], weights_applied=False)
    with pytest.raises(ValueError):
        course_grade([g("A", 0, (math.nan, 10, "a"))], weights_applied=False)


def test_points_course_with_nothing_graded_is_no_grade_yet():
    result = course_grade([g("A", 10, (None, 10, "a"))], weights_applied=False)
    assert result.status is GradeStatus.NO_GRADE_YET
    assert result.percent is None


def test_points_course_ignores_zero_point_items_and_allows_extra_credit():
    groups = [g("A", 0, (12, 10, "ec"), (5, 0, "free"), (5, 10, "b"))]
    assert course_grade(groups, weights_applied=False).percent == pytest.approx(85.0)


def test_weights_summing_to_82_are_renormalised():
    # Seen in a real course (C3): the groups add up to 82, not 100. The engine reads them as ratios.
    groups = [g("A", 41, (90, 100, "a")), g("B", 41, (70, 100, "b"))]
    assert course_grade(groups).percent == pytest.approx(80.0)


# --- item_weights -----------------------------------------------------------------------------


def test_points_course_item_weight_is_its_share_of_all_points():
    shares = item_weights(POINTS_COURSE, weights_applied=False)
    assert shares["q1"] == pytest.approx(10 / 140 * 100)  # a 10-point item in a 140-point course
    assert shares["q2"] == pytest.approx(5 / 140 * 100)
    assert shares["final"] == pytest.approx(65 / 140 * 100)  # ungraded items count
    assert shares["q1"] == pytest.approx(2 * shares["q2"])
    assert math.fsum(shares.values()) == pytest.approx(100.0)


def test_weighted_course_item_weight_is_group_weight_times_share_of_group():
    shares = item_weights(POINTS_COURSE, weights_applied=True)
    assert shares["q1"] == pytest.approx(50 * 10 / 15)
    assert shares["mt"] == pytest.approx(50 * 60 / 125)
    assert math.fsum(shares.values()) == pytest.approx(100.0)


def test_weighted_item_weights_renormalise_weights_that_do_not_add_to_100():
    groups = [g("A", 20, (None, 10, "a1")), g("B", 60, (None, 10, "b1"))]
    shares = item_weights(groups)
    assert shares == {"a1": pytest.approx(25.0), "b1": pytest.approx(75.0)}


def test_a_group_with_no_points_does_not_take_weight():
    groups = [g("A", 50, (None, 10, "a")), g("Empty", 50), g("Zero", 50, (None, 0, "z"))]
    shares = item_weights(groups)
    assert shares["a"] == pytest.approx(100.0)
    assert shares["z"] == 0.0


def test_total_weight_zero_falls_back_to_points():
    groups = [g("A", 0, (None, 30, "a")), g("B", 0, (None, 10, "b"))]
    assert item_weights(groups) == {"a": pytest.approx(75.0), "b": pytest.approx(25.0)}


def test_items_without_an_id_still_count_toward_the_group():
    groups = [AssignmentGroup("A", 100, (GradedItem(None, 10), GradedItem(None, 30, "big")))]
    assert item_weights(groups) == {"big": pytest.approx(75.0)}


def test_item_weights_rejects_bad_input():
    with pytest.raises(ValueError):
        item_weights([g("A", 1, (None, 10, "x"), (None, 10, "x"))])  # repeated id
    with pytest.raises(ValueError):
        item_weights([g("A", 1, (None, -1, "x"))])
    with pytest.raises(ValueError):
        item_weights([g("A", 1, (None, math.inf, "x"))])
    with pytest.raises(ValueError):
        item_weights([g("A", -1, (None, 1, "x"))])
    assert item_weights([]) == {}
    assert item_weights([g("A", 1, (None, 0, "x"))]) == {"x": 0.0}


def test_item_weights_accepts_a_generator():
    assert item_weights((grp for grp in POINTS_COURSE), weights_applied=False)["mt"] > 0
