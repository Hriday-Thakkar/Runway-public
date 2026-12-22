"""One class's own letter boundaries: the letter, and where a grade stands on them."""

from __future__ import annotations

import pytest

from app.engines.grades import DEFAULT_CUTOFFS, Letter, letter_for, scale_letter, scale_standing

# A plus/minus scale like many syllabi give: best letter first, each with its lowest percentage.
PLUS_MINUS = (
    ("A", 93.0), ("A-", 90.0), ("B+", 87.0), ("B", 83.0), ("B-", 80.0),
    ("C+", 77.0), ("C", 73.0), ("C-", 70.0), ("D", 60.0),
)  # fmt: skip


def test_the_default_scale_gives_the_same_letters_as_letter_for():
    for p in [0, 59.99, 60, 69.99, 70, 77.99, 78, 82.99, 83, 87.99, 88, 92.99, 93, 100, 104.5]:
        assert scale_letter(p) == letter_for(p).value
    assert [name for name, _ in DEFAULT_CUTOFFS] == [letter.value for letter in Letter]


@pytest.mark.parametrize(
    ("percent", "letter"),
    [
        (100, "A"),
        (93, "A"),
        (92.99, "A-"),
        (90, "A-"),
        (89.9, "B+"),
        (83, "B"),
        (80, "B-"),
        (79.99, "C+"),
        (70, "C-"),
        (60, "D"),
        (59.99, "F"),
        (0, "F"),
    ],
)
def test_a_class_with_its_own_scale_uses_its_own_cutoffs(percent, letter):
    assert scale_letter(percent, PLUS_MINUS) == letter


def test_below_the_lowest_cutoff_is_f():
    assert scale_letter(10, (("A", 90.0), ("B", 80.0), ("C", 70.0))) == "F"


def test_standing_reports_the_floor_and_the_next_letter():
    s = scale_standing(85.1, PLUS_MINUS)
    assert s == {
        "letter": "B", "floorPct": 83.0, "pointsAboveFloor": 2.1,
        "nextLetter": "B+", "nextAtPct": 87.0, "pointsToNext": 1.9,
    }  # fmt: skip


def test_standing_at_the_top_has_no_next_letter():
    s = scale_standing(97, PLUS_MINUS)
    assert s["letter"] == "A" and s["nextLetter"] is None and s["pointsToNext"] is None
    assert s["pointsAboveFloor"] == 4.0


def test_standing_below_the_scale_points_to_the_lowest_letter():
    s = scale_standing(55, PLUS_MINUS)
    assert s["letter"] == "F" and s["floorPct"] == 0.0 and s["nextLetter"] == "D"
    assert s["pointsToNext"] == 5.0


def test_the_floor_is_inclusive_and_a_hair_under_is_not():
    assert scale_standing(88.0)["letter"] == "AB"
    assert scale_standing(87.999999999)["letter"] == "AB"  # rounded to 6 places, as letter_for does
    assert scale_standing(87.99)["letter"] == "B"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), "90", None, True])
def test_a_bad_percent_is_refused(bad):
    with pytest.raises(ValueError):
        scale_letter(bad)
    with pytest.raises(ValueError):
        scale_standing(bad)
