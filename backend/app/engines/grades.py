"""Course grades, UW letters and "grade needed on the final" (plain code, standard library only).

Rules (also listed in README_grades_busyness.md):

* A graded item has a score and points. An item counts only when its score is not None and
  points > 0 (zero-point items are ignored). Scores above points (extra credit) are allowed.
  Negative, NaN or infinite numbers raise ValueError.
* A group's percentage is sum(score) / sum(points) over its graded items (Canvas style).
* The course grade is the weighted mean of group percentages, renormalised over the groups that
  have at least one graded item: a group with no graded items is ignored, never counted as zero.
* If the counted groups have a total weight of 0 (for example an unweighted Canvas course), the
  grade falls back to pooled points over the counted groups.
* `weights_applied=False` is a points course: Canvas has `apply_assignment_group_weights: false`
  (seen with non-zero weights still stored on the groups), so every item counts by its points and
  the group weights are ignored. A 10-point item then counts twice as much as a 5-point one.
  `item_weights` gives each item's share of the course grade under either rule.
* Canvas group rules (`drop_lowest`, `drop_highest`, `never_drop`) are applied to a group's graded
  items before its percentage is taken; see `dropped_indexes`. `item_weights` ignores them (which
  item is dropped depends on scores, so a future item's weight is stated as if nothing is dropped).
* No graded items at all gives a typed "no grade yet" result, not 0 and not an exception.
* Float safety: every percentage is rounded with round(x, 6) once, and all band edge comparisons
  use that rounded value. 92.9999999 is therefore an A and 92.99 is an AB.
* Letters (UW): A >= 93, AB >= 88, B >= 83, BC >= 78, C >= 70, otherwise D.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction

PRECISION = 6
MAX_PERCENT = 150.0  # extra-credit headroom for a percentage input; below 0 is never valid


class Letter(StrEnum):
    A = "A"
    AB = "AB"
    B = "B"
    BC = "BC"
    C = "C"
    D = "D"


# Highest first. D is anything below the last threshold.
LETTER_THRESHOLDS: tuple[tuple[Letter, float], ...] = (
    (Letter.A, 93.0),
    (Letter.AB, 88.0),
    (Letter.B, 83.0),
    (Letter.BC, 78.0),
    (Letter.C, 70.0),
)


def _check_finite(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{name} must be a number, got {value!r}")
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return float(value)


def _check_percent(value: float, name: str) -> float:
    v = _check_finite(value, name)
    if v < 0 or v > MAX_PERCENT:
        raise ValueError(f"{name} must be between 0 and {MAX_PERCENT:g}, got {value!r}")
    return v


def letter_for(percent: float) -> Letter:
    """UW letter for a percentage (compared after round(x, 6))."""
    p = round(_check_finite(percent, "percent"), PRECISION)
    for letter, floor in LETTER_THRESHOLDS:
        if p >= floor:
            return letter
    return Letter.D


def letter_floor(letter: Letter) -> float:
    """Minimum percentage for a letter (D has no floor, returns 0.0)."""
    for known, floor in LETTER_THRESHOLDS:
        if known == letter:
            return floor
    return 0.0


# The scale used when a class's syllabus gave none: the UW cut-offs above, best first,
# with D below C.
DEFAULT_CUTOFFS: tuple[tuple[str, float], ...] = (
    ("A", 93.0),
    ("AB", 88.0),
    ("B", 83.0),
    ("BC", 78.0),
    ("C", 70.0),
    ("D", 0.0),
)


def scale_letter(percent: float, cutoffs: Sequence[tuple[str, float]] = DEFAULT_CUTOFFS) -> str:
    """The letter for a percentage on one class's own scale (`cutoffs`: best letter first, each
    with the lowest percentage that earns it). Below the lowest cut-off is "F"."""
    p = round(_check_finite(percent, "percent"), PRECISION)
    for letter, floor in cutoffs:
        if p >= floor:
            return letter
    return "F"


def scale_standing(
    percent: float, cutoffs: Sequence[tuple[str, float]] = DEFAULT_CUTOFFS
) -> dict[str, object]:
    """Where a grade sits on a class's scale: the letter, the floor it stands on, how far above it,
    and the next better letter with how many points away it is (None at the top)."""
    p = round(_check_finite(percent, "percent"), PRECISION)
    letter = scale_letter(p, cutoffs)
    idx = next((i for i, (name, _) in enumerate(cutoffs) if name == letter), len(cutoffs))
    floor = cutoffs[idx][1] if idx < len(cutoffs) else 0.0
    better = cutoffs[idx - 1] if idx > 0 else None
    return {
        "letter": letter,
        "floorPct": floor,
        "pointsAboveFloor": round(p - floor, 1),
        "nextLetter": None if better is None else better[0],
        "nextAtPct": None if better is None else better[1],
        "pointsToNext": None if better is None else round(better[1] - p, 1),
    }


@dataclass(frozen=True)
class GradedItem:
    """One assignment. score None means not graded yet."""

    score: float | None
    points: float
    id: str | None = None  # only needed for `item_weights`


@dataclass(frozen=True)
class AssignmentGroup:
    name: str
    weight: float  # percent of the course, e.g. 20 for 20%; only ratios matter
    items: tuple[GradedItem, ...] = ()
    # Canvas group rules. `never_drop` holds `GradedItem.id` values. See `dropped_indexes`.
    drop_lowest: int = 0
    drop_highest: int = 0
    never_drop: tuple[str, ...] = ()


class GradeStatus(StrEnum):
    GRADED = "graded"
    NO_GRADE_YET = "no_grade_yet"


@dataclass(frozen=True)
class CourseGrade:
    status: GradeStatus
    percent: float | None  # None when NO_GRADE_YET
    letter: Letter | None  # None when NO_GRADE_YET
    groups_counted: int
    groups_ignored: int  # groups with no graded items

    @property
    def has_grade(self) -> bool:
        return self.status is GradeStatus.GRADED


def _count(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a whole number, 0 or more, got {value!r}")
    return value


def _graded(group: AssignmentGroup) -> list[tuple[int, float, float]]:
    """(index, score, points) of the graded items: a score, points above 0."""
    rows = []
    for index, item in enumerate(group.items):
        if item.score is None:
            continue
        score = _check_finite(item.score, "score")
        points = _check_finite(item.points, "points")
        if score < 0 or points < 0:
            raise ValueError("score and points must not be negative")
        if points == 0:
            continue
        rows.append((index, score, points))
    return rows


def _best_total(
    fixed: tuple[Fraction, Fraction], pool: list[tuple[int, Fraction, Fraction]], keep: int
) -> set[int]:
    """The `keep` items of `pool` that give the highest total (fixed score + kept scores) over
    (fixed points + kept points). Dinkelbach's method: rank by score - ratio * points, recompute
    the ratio, repeat until it stops rising. Exact (Fractions); ties go to the earlier index."""
    if keep >= len(pool):
        return {i for i, _, _ in pool}
    if keep <= 0:
        return set()
    ratio = (fixed[0] + sum(s for _, s, _ in pool)) / (fixed[1] + sum(p for _, _, p in pool))
    chosen: set[int] = set()
    for _ in range(len(pool) + 2):  # converges in a few rounds; the bound is a safety net
        ranked = sorted(pool, key=lambda row: (-(row[1] - ratio * row[2]), row[0]))[:keep]
        chosen = {i for i, _, _ in ranked}
        new_ratio = (fixed[0] + sum(s for _, s, _ in ranked)) / (
            fixed[1] + sum(p for _, _, p in ranked)
        )
        if new_ratio <= ratio:
            break
        ratio = new_ratio
    return chosen


def dropped_indexes(group: AssignmentGroup) -> tuple[int, ...]:
    """Positions in `group.items` that Canvas's group rules leave out of the group's grade.

    Only graded items (a score, points above 0) can be dropped, and at least one graded item is
    always kept, like Canvas. Items listed in `never_drop` (by `GradedItem.id`) stay. Order:
    `drop_highest` first, taking the highest percentages (ties: more points first); then
    `drop_lowest`, which keeps the items that give the group its highest total (this is Canvas's
    behaviour and differs from "lowest percentage" when point values differ: 0/1, 5/20 and 10/10
    with one drop leaves out the 5/20, not the 0/1). Written from Canvas's documented behaviour,
    not its source: compare with Canvas's `current_score` before trusting it on a new course shape.
    """
    low = _count(group.drop_lowest, "drop_lowest")
    high = _count(group.drop_highest, "drop_highest")
    if isinstance(group.never_drop, str) or not all(isinstance(x, str) for x in group.never_drop):
        raise ValueError("never_drop must be a tuple of item ids")
    if not (low or high):
        return ()
    protected = set(group.never_drop)
    rows = _graded(group)
    fixed_rows = [r for r in rows if group.items[r[0]].id in protected]
    pool = [r for r in rows if group.items[r[0]].id not in protected]
    floor = 0 if fixed_rows else 1  # never drop every graded item
    dropped: list[int] = []

    take_high = min(high, max(len(pool) - floor, 0))
    if take_high:
        by_percent = sorted(pool, key=lambda r: (-(r[1] / r[2]), -r[2], r[0]))[:take_high]
        dropped += [i for i, _, _ in by_percent]
        gone = set(dropped)
        pool = [r for r in pool if r[0] not in gone]

    take_low = min(low, max(len(pool) - floor, 0))
    if take_low:
        exact = [(i, Fraction(s), Fraction(p)) for i, s, p in pool]
        fixed = (
            sum((Fraction(s) for _, s, _ in fixed_rows), Fraction(0)),
            sum((Fraction(p) for _, _, p in fixed_rows), Fraction(0)),
        )
        kept = _best_total(fixed, exact, len(pool) - take_low)
        dropped += [i for i, _, _ in pool if i not in kept]
    return tuple(sorted(dropped))


def _group_totals(
    group: AssignmentGroup, *, check_weight: bool = True
) -> tuple[float, float] | None:
    """(score_sum, points_sum) over graded items, or None when the group has none.

    Items left out by the group's rules (`dropped_indexes`) are not counted."""
    if check_weight:
        weight = _check_finite(group.weight, f"weight of group {group.name!r}")
        if weight < 0:
            raise ValueError(f"weight of group {group.name!r} must not be negative")
    out = set(dropped_indexes(group))
    score_sum = 0.0
    points_sum = 0.0
    for index, score, points in _graded(group):
        if index in out:
            continue
        score_sum += score
        points_sum += points
    if points_sum == 0:
        return None
    return score_sum, points_sum


def course_grade(groups: Iterable[AssignmentGroup], *, weights_applied: bool = True) -> CourseGrade:
    """Course grade, renormalised over groups with at least one graded item.

    `weights_applied=True` weights each group's percentage by the group weight. `False` is a points
    course: every graded item counts by its points and the group weights are ignored."""
    counted: list[tuple[float, float, float]] = []  # weight, score_sum, points_sum
    ignored = 0
    for group in groups:
        totals = _group_totals(group, check_weight=weights_applied)
        if totals is None:
            ignored += 1
            continue
        counted.append((float(group.weight) if weights_applied else 0.0, totals[0], totals[1]))

    if not counted:
        return CourseGrade(GradeStatus.NO_GRADE_YET, None, None, 0, ignored)

    total_weight = math.fsum(w for w, _, _ in counted)
    if total_weight > 0:
        percent = math.fsum(w * (s / p * 100.0) for w, s, p in counted) / total_weight
    else:
        percent = math.fsum(s for _, s, _ in counted) / math.fsum(p for _, _, p in counted) * 100.0
    percent = round(percent, PRECISION)
    return CourseGrade(GradeStatus.GRADED, percent, letter_for(percent), len(counted), ignored)


def item_weights(
    groups: Iterable[AssignmentGroup], *, weights_applied: bool = True
) -> dict[str, float]:
    """What each item (by `GradedItem.id`) is worth, in percent of the whole course grade.

    Ungraded items count: this is for planning, so a future exam's weight is known before it is
    graded. Weighted course: the group's weight over the total weight of the groups holding points,
    times the item's share of its group. Points course (or a total weight of 0): the item's points
    over all points. Items without an id are skipped but still count toward their group's points.
    A repeated id, a negative or non-finite number raises `ValueError`. The shares add up to 100
    (when any item has points) and an item with 0 points is worth 0.
    """
    rows = []  # (group, weight, points per item, total points of the group)
    for group in groups:
        weight = 0.0
        if weights_applied:
            weight = _check_finite(group.weight, f"weight of group {group.name!r}")
            if weight < 0:
                raise ValueError(f"weight of group {group.name!r} must not be negative")
        points = [_check_finite(item.points, "points") for item in group.items]
        if any(p < 0 for p in points):
            raise ValueError("points must not be negative")
        rows.append((group, weight, points, math.fsum(points)))

    total_points = math.fsum(group_points for _, _, _, group_points in rows)
    counted_weight = math.fsum(w for _, w, _, group_points in rows if group_points > 0)
    by_weight = weights_applied and counted_weight > 0

    shares: dict[str, float] = {}
    for group, weight, points, group_points in rows:
        for item, p in zip(group.items, points, strict=True):
            if item.id is None:
                continue
            if item.id in shares:
                raise ValueError(f"item id {item.id!r} appears twice")
            if p == 0:
                share = 0.0
            elif by_weight:
                share = weight / counted_weight * p / group_points
            else:
                share = p / total_points
            shares[item.id] = round(share * 100.0, PRECISION)
    return shares


def percent_of(items: Sequence[GradedItem]) -> float | None:
    """Percentage of one set of items (None when nothing is graded)."""
    totals = _group_totals(AssignmentGroup("items", 1.0, tuple(items)))
    if totals is None:
        return None
    return round(totals[0] / totals[1] * 100.0, PRECISION)


class NeededStatus(StrEnum):
    REACHABLE = "reachable"  # 0 < needed <= 100
    ALREADY_SECURED = "already_secured"  # needed <= 0: even a 0 on the final meets the target
    NOT_REACHABLE = "not_reachable"  # needed > 100
    NO_FINAL_WEIGHT = "no_final_weight"  # weight 0: the final cannot change the grade


@dataclass(frozen=True)
class GradeNeeded:
    status: NeededStatus
    # Raw required percentage (round(x, 6)), also set for ALREADY_SECURED (<= 0) and
    # NOT_REACHABLE (> 100) so a screen can say how far off it is. None for NO_FINAL_WEIGHT.
    needed: float | None
    target: float
    current: float
    final_weight: float  # fraction 0..1


def grade_needed(current: float, final_weight: float, target: float) -> GradeNeeded:
    """Score needed on the final to finish at `target` percent.

    needed = (target - current * (1 - w)) / w, with w the final's weight as a fraction.
    `current` is the grade on the work that is not the final (percent).

    * 0 < needed <= 100: REACHABLE.
    * needed <= 0: ALREADY_SECURED (documented choice).
    * needed > 100: NOT_REACHABLE (never a number above 100 presented as reachable).
    * w == 0: NO_FINAL_WEIGHT (typed result, no division). w == 1 is valid (needed == target).
    * w < 0, w > 1, NaN, infinite or bool inputs raise ValueError.
    * `current` and `target` must be between 0 and MAX_PERCENT (150) or ValueError is raised.
      Values above 100 are allowed only as extra-credit headroom (a course grade can exceed 100).
    """
    cur = _check_percent(current, "current")
    tgt = _check_percent(target, "target")
    w = _check_finite(final_weight, "final_weight")
    if w < 0 or w > 1:
        raise ValueError(f"final_weight must be a fraction between 0 and 1, got {final_weight!r}")
    if w == 0:
        return GradeNeeded(NeededStatus.NO_FINAL_WEIGHT, None, tgt, cur, w)
    needed = round((tgt - cur * (1.0 - w)) / w, PRECISION)
    if needed <= 0:
        status = NeededStatus.ALREADY_SECURED
    elif needed > 100:
        status = NeededStatus.NOT_REACHABLE
    else:
        status = NeededStatus.REACHABLE
    return GradeNeeded(status, needed, tgt, cur, w)


def grade_needed_for_letter(current: float, final_weight: float, letter: Letter) -> GradeNeeded:
    """grade_needed with the target set to the letter's floor (D has floor 0)."""
    return grade_needed(current, final_weight, letter_floor(letter))
