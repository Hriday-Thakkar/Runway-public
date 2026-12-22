# Engines: grades and busyness

Plain deterministic Python, standard library only. No clock, no randomness, no I/O.

## grades.py

- Item counts as graded when `score is not None` and `points > 0`. Zero-point items are ignored.
  Scores above points (extra credit) are allowed. Negative, NaN or infinite numbers raise `ValueError`.
- Group percent = sum(score) / sum(points) over graded items (points-weighted, Canvas style).
- Course grade = weighted mean of group percents, **renormalised over groups with at least one
  graded item**. A group with no graded items is ignored, not counted as zero (`groups_ignored`).
- If the counted groups have total weight 0 (unweighted course), the grade is pooled points over them.
- **Points courses.** `course_grade(groups, weights_applied=False)` ignores group weights and
  pools points over every graded item, so a 10-point item counts twice as much as a 5-point one. Use
  it when Canvas has `apply_assignment_group_weights: false` (a surveyed course had non-zero weights
  stored but not applied). The default is `True`.
- `item_weights(groups, weights_applied=...)` returns each item's share of the course grade in
  percent, keyed by `GradedItem.id` (ungraded items count; shares add up to 100; a 0-point item is
  0). Weighted: group weight over the weight of groups holding points, times the item's share of its
  group. Points course, or a total weight of 0: points over all points (a 10-point item in a
  140-point course is 7.14%).
- Weights that add up to 82 (seen in a surveyed course) are read as ratios and renormalised.
- **Canvas group rules** are applied to a group's graded items before its percentage is taken:
  `AssignmentGroup(drop_lowest=, drop_highest=, never_drop=)` (`never_drop` holds `GradedItem.id`
  values, so ingest passes the Canvas assignment id as text). `dropped_indexes(group)` says which
  items are left out, for the "Quiz 3 was dropped" line on a screen. Rules: only graded items
  (a score, points above 0) can be dropped; at least one graded item is always kept; protected items
  stay; `drop_highest` runs first and takes the highest percentages; `drop_lowest` keeps the items
  that give the group its highest total, which is how Canvas behaves (0/1, 5/20 and 10/10 with one
  drop leaves out the 5/20, not the 0/1) and equals "lowest percentage" only when points are equal.
  Exact arithmetic (`Fraction`); a brute-force test over 60 random groups checks the choice. **Checked
  against real Canvas (probe 3, Dec 3 2026):** in 5 of 5 surveyed courses with graded work, all with
  rules, our result equals Canvas's `current_score` to 0.00 points; ignoring the rules would have been
  off by 0.06, 0.95, 4.46, 4.50 and 6.12. One of the five has `apply_assignment_group_weights: false`
  (points mode) and one has weights adding up to 82 (renormalised); both matched. The probe reported
  only differences, so it does not say which rule types (`drop_highest`, `never_drop`) those courses
  use: only `drop_lowest` is known to be exercised. It comes from Canvas's documented behaviour, not
  its source (`docs/research/canvas-probe-3-prompt.md`). `item_weights`
  and `percent_of` ignore the rules.
- Nothing graded gives `CourseGrade(status=NO_GRADE_YET, percent=None, letter=None)`.
- Letters (UW): A 93, AB 88, B 83, BC 78, C 70, else D. Percentages are rounded once with
  `round(x, 6)` and edges compare on that value (92.9999999 is A, 92.99 is AB).
- `grade_needed(current, final_weight, target)`: `needed = (target - current*(1-w)) / w`, `w` a
  fraction (0.30 for a 30% final), `needed` rounded to 6 places. Status:
  `REACHABLE` (0 < needed <= 100), `ALREADY_SECURED` (needed <= 0, even a 0 meets the target),
  `NOT_REACHABLE` (needed > 100; the raw value stays in `needed` so a screen can show the gap),
  `NO_FINAL_WEIGHT` (w == 0, `needed` is None). w == 1 is valid (needed == target).
  w < 0, w > 1, NaN, infinite or bool inputs raise `ValueError`. Never `ZeroDivisionError`.
  `current` and `target` must be within 0 to 150 (above 100 is extra-credit headroom only), else `ValueError`.
- `grade_needed_for_letter(current, w, Letter.AB)` uses the letter's floor as target.
- Demo check: current 84.6, final 30%: AB needs 95.9, B needs 79.3.

## busyness.py

`score = clamp(floor(0.5 + A + E + P), 0, 100)`

| Term | Rule |
| --- | --- |
| A | quiz 6, essay 10, project 17, exam 24, final 30, for each assessment due in `[week_start, week_start + 7 days)` |
| E | 1.2 points per hour of calendar events inside the week (clipped at the week edges) |
| P | 0.8 points per planned study hour |

All terms are non-negative and non-decreasing, so more items never lower the score and a heavier
type never scores lower than a lighter one. Rounding is half up (34.5 gives 35, 79.5 gives 80), never Python banker rounding.
Bad input (bool, NaN, infinite or negative hours, non-int `planned_blocks`, non-date values) raises `ValueError`.

- Bands: Light 0-34, Normal 35-59, Heavy 60-79, Crunch 80-100; scores above 100 clamp to Crunch.
- Per-day overlap: items on a day = assessments due + events touching the day (an overnight event
  counts on both days) + planned blocks (parameter). Calm 0-2, Busy 3-4, Overlap 5 and up.
- Datetimes are naive local wall-clock times; `tzinfo` is ignored.

### Demo weeks

| Week | Inputs | Score |
| --- | --- | --- |
| Nov 30 | quiz + essay (6 + 10), 15 h of calendar events (Tue and Thu shifts, career fair, dinner: 18), 31.5 planned hours (25.2) | 59 |
| Dec 7 | project + 2 exams (17 + 48) | 65 |
| Dec 14 | 4 finals (120, clamped) | 100 |
| Nov 16 | synthetic: quiz + essay, 12 h events, 20 planned hours | 46 |
| Nov 23 | synthetic: 1 quiz, 5 h events, 12 planned hours | 22 |

Differences from the demo data: `demo-data.json` has events and planned hours only for the week of
Nov 30, so Dec 7 and Dec 14 are rebuilt from assessments alone (Dec 7 = 65 holds only with no events or
planned hours in that week; 10 planned hours would give 73, tested). Nov 16 and Nov 23 have scores only, so their inputs in
the tests are synthetic and chosen to match. The weights were tuned to hit these numbers; change them
and the demo tests fail on purpose.
