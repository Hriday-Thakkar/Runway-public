"""Canvas group rules: drop_lowest, drop_highest, never_drop (seen in two surveyed courses)."""

import itertools
import random
from fractions import Fraction

import pytest

from app.engines.grades import (
    AssignmentGroup,
    GradedItem,
    GradeStatus,
    course_grade,
    dropped_indexes,
    item_weights,
    percent_of,
)


def grp(items, *, low=0, high=0, never=(), weight=100.0, name="G"):
    return AssignmentGroup(
        name,
        weight,
        tuple(GradedItem(s, p, i) for s, p, i in items),
        drop_lowest=low,
        drop_highest=high,
        never_drop=tuple(never),
    )


def pct(group, **kw):
    return course_grade([group], **kw).percent


def test_no_rules_changes_nothing():
    g = grp([(5, 10, "a"), (9, 10, "b")])
    assert dropped_indexes(g) == ()
    assert pct(g) == pytest.approx(70.0)


def test_drop_lowest_with_equal_points_drops_the_lowest_score():
    g = grp([(5, 10, "a"), (9, 10, "b"), (7, 10, "c")], low=1)
    assert dropped_indexes(g) == (0,)
    assert pct(g) == pytest.approx(80.0)  # (9 + 7) / 20


def test_drop_lowest_keeps_the_best_total_not_the_lowest_percentage():
    # 0/1 is the lowest percentage but dropping 5/20 gives the higher group total: 10/11 vs 15/30.
    g = grp([(0, 1, "tiny"), (5, 20, "big"), (10, 10, "full")], low=1)
    assert dropped_indexes(g) == (1,)
    assert pct(g) == pytest.approx(10 / 11 * 100)


def test_drop_highest_drops_the_highest_percentage():
    g = grp([(5, 10, "a"), (9, 10, "b"), (7, 10, "c")], high=1)
    assert dropped_indexes(g) == (1,)
    assert pct(g) == pytest.approx(60.0)  # (5 + 7) / 20


def test_both_rules_keep_the_middle():
    g = grp([(2, 10, "a"), (5, 10, "b"), (7, 10, "c"), (9, 10, "d")], low=1, high=1)
    assert dropped_indexes(g) == (0, 3)
    assert pct(g) == pytest.approx(60.0)


def test_never_drop_items_are_kept_even_when_lowest():
    g = grp([(2, 10, "a"), (5, 10, "b"), (9, 10, "c")], low=1, never=["a"])
    assert dropped_indexes(g) == (1,)  # a is protected, so the next lowest goes
    assert pct(g) == pytest.approx((2 + 9) / 20 * 100)


def test_never_drop_counts_toward_the_total_when_choosing():
    # Protected 0/10 stays; of the rest, dropping 1/10 leaves a higher total than dropping 9/10.
    g = grp([(0, 10, "keep"), (1, 10, "x"), (9, 10, "y")], low=1, never=["keep"])
    assert dropped_indexes(g) == (1,)


def test_at_least_one_graded_item_is_always_kept():
    g = grp([(5, 10, "a"), (9, 10, "b")], low=5, high=5)
    assert len(dropped_indexes(g)) == 1
    assert pct(g) is not None


def test_all_protected_means_nothing_is_dropped():
    g = grp([(5, 10, "a"), (9, 10, "b")], low=2, never=["a", "b"])
    assert dropped_indexes(g) == ()


def test_ungraded_and_zero_point_items_are_never_dropped_or_counted():
    g = grp([(None, 10, "u"), (5, 0, "z"), (3, 10, "a"), (8, 10, "b")], low=1)
    assert dropped_indexes(g) == (2,)
    assert pct(g) == pytest.approx(80.0)


def test_drops_apply_only_to_graded_items_so_few_graded_means_few_drops():
    g = grp([(3, 10, "a"), (None, 10, "b"), (None, 10, "c")], low=2)
    assert dropped_indexes(g) == ()  # one graded item: it is kept
    assert pct(g) == pytest.approx(30.0)


def test_ties_are_deterministic():
    g = grp([(5, 10, "a"), (5, 10, "b"), (5, 10, "c")], low=1)
    assert dropped_indexes(g) == dropped_indexes(g) == (2,)


def test_rules_work_in_weighted_and_points_courses():
    quizzes = grp([(2, 10, "q1"), (9, 10, "q2")], low=1, weight=40, name="Quizzes")
    exams = grp([(80, 100, "e1")], weight=60, name="Exams")
    assert course_grade([quizzes, exams]).percent == pytest.approx(0.4 * 90 + 0.6 * 80)
    assert course_grade([quizzes, exams], weights_applied=False).percent == pytest.approx(
        (9 + 80) / (10 + 100) * 100
    )


def test_group_with_rules_and_nothing_graded_is_ignored():
    g = grp([(None, 10, "a")], low=1)
    assert course_grade([g]).status is GradeStatus.NO_GRADE_YET


def test_percent_of_and_item_weights_do_not_apply_rules():
    g = grp([(2, 10, "a"), (9, 10, "b")], low=1)
    assert percent_of(g.items) == pytest.approx(55.0)
    assert item_weights([g]) == {"a": pytest.approx(50.0), "b": pytest.approx(50.0)}


@pytest.mark.parametrize("bad", [-1, 1.5, True, "1", None])
def test_bad_drop_counts_raise(bad):
    with pytest.raises(ValueError):
        dropped_indexes(AssignmentGroup("G", 1, (GradedItem(1, 2, "a"),), drop_lowest=bad))
    with pytest.raises(ValueError):
        dropped_indexes(AssignmentGroup("G", 1, (GradedItem(1, 2, "a"),), drop_highest=bad))


def test_bad_never_drop_raises():
    for bad in ("abc", (1, 2), [None]):
        with pytest.raises(ValueError):
            dropped_indexes(
                AssignmentGroup("G", 1, (GradedItem(1, 2, "a"),), drop_lowest=1, never_drop=bad)
            )


def test_bad_scores_still_raise_when_rules_are_set():
    with pytest.raises(ValueError):
        course_grade([grp([(-1, 10, "a"), (5, 10, "b")], low=1)])


# --- brute force: drop_lowest really keeps the best total ---------------------------------------


def _best_total_bruteforce(items, low, never):
    """Highest total over every way of dropping `low` unprotected graded items (keep >= 1)."""
    graded = [(i, s, p) for i, (s, p, _) in enumerate(items)]
    pool = [r for r in graded if items[r[0]][2] not in never]
    fixed = [r for r in graded if items[r[0]][2] in never]
    k = min(low, max(len(pool) - (0 if fixed else 1), 0))
    best = None
    for dropped in itertools.combinations(pool, k):
        gone = {r[0] for r in dropped}
        kept = [r for r in graded if r[0] not in gone]
        total = Fraction(sum(Fraction(r[1]) for r in kept)) / sum(Fraction(r[2]) for r in kept)
        best = total if best is None or total > best else best
    return best


@pytest.mark.parametrize("seed", range(60))
def test_drop_lowest_matches_brute_force(seed):
    rng = random.Random(seed)
    n = rng.randint(2, 7)
    items = [
        (rng.randint(0, 30) / rng.choice([1, 2]), rng.choice([1, 2, 5, 10, 20, 25, 30]), f"i{j}")
        for j in range(n)
    ]
    never = [f"i{j}" for j in range(n) if rng.random() < 0.2]
    low = rng.randint(1, n)
    g = grp(items, low=low, never=never)
    out = set(dropped_indexes(g))
    kept = [(Fraction(s), Fraction(p)) for j, (s, p, _) in enumerate(items) if j not in out]
    got = sum(s for s, _ in kept) / sum(p for _, p in kept)
    assert got == _best_total_bruteforce(items, low, set(never))
    assert all(items[j][2] not in never for j in out)
