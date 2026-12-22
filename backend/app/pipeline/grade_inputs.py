"""Stored Canvas grade data → the grade engine's inputs (spec `docs/canvas-ingest-spec.md` 5.7).

One place builds `app.engines.grades` input from the database rows, so the screens (`grade_of`) and
the confidence step compute the same grade the way Canvas does:

* an assessment with `omit_from_final_grade` is left out (Canvas does not count it);
* each group carries Canvas's `rules`: `drop_lowest`, `drop_highest`, and `never_drop`, which ingest
  stores as **Canvas** assignment ids and the engine needs as `GradedItem.id` (here the assessment's
  row id as text), so they are translated; an id that names no assessment in the course is ignored;
* `course.apply_assignment_group_weights` false makes it a points course (`weights_applied=False`).

A malformed `rules` value (it is JSON from the database) counts as "no rules" rather than failing
every screen. Callers pick which assessments to pass (for example without cancelled ones) and how a
score is found.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from app.engines.grades import AssignmentGroup as GradeGroup
from app.engines.grades import CourseGrade, GradedItem, course_grade
from app.models import Assessment, AssignmentGroup, Course

UNGROUPED = "Ungrouped"


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _rules(group: AssignmentGroup, row_id_of: dict[int, int]) -> tuple[int, int, tuple[str, ...]]:
    rules = group.rules if isinstance(group.rules, dict) else {}
    never = rules.get("never_drop")
    never_ids = tuple(
        str(row_id_of[canvas_id])
        for canvas_id in (never if isinstance(never, list) else [])
        if type(canvas_id) is int and canvas_id in row_id_of  # not bool, not float
    )
    return _count(rules.get("drop_lowest")), _count(rules.get("drop_highest")), never_ids


def counted(assessments: Iterable[Assessment]) -> list[Assessment]:
    """The assessments that count toward the course grade (Canvas's "omit" flag left out)."""
    return [a for a in assessments if not a.omit_from_final_grade]


def engine_groups(
    groups: Iterable[AssignmentGroup],
    assessments: Iterable[Assessment],
    score_of: Callable[[Assessment], float | None],
) -> list[GradeGroup]:
    """Grade-engine groups, in group id order, with an "Ungrouped" group last when needed."""
    by_id = {g.id: g for g in groups}
    kept = counted(assessments)
    row_id_of = {a.canvas_id: a.id for a in kept}
    items: dict[int | None, list[GradedItem]] = {}
    for a in kept:
        key = a.group_id if a.group_id in by_id else None
        items.setdefault(key, []).append(
            GradedItem(score_of(a), a.points_possible or 0.0, str(a.id))
        )
    out = []
    for key, group_items in sorted(items.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
        if key is None:
            out.append(GradeGroup(UNGROUPED, 0.0, tuple(group_items)))
            continue
        group = by_id[key]
        low, high, never = _rules(group, row_id_of)
        out.append(
            GradeGroup(
                group.name,
                group.weight_pct or 0.0,
                tuple(group_items),
                drop_lowest=low,
                drop_highest=high,
                never_drop=never,
            )
        )
    return out


def weights_applied(course: Course) -> bool:
    """False for a points course. A course stored before migration 0004 counts as weighted."""
    return course.apply_assignment_group_weights is not False


def grade_for(
    course: Course,
    groups: Iterable[AssignmentGroup],
    assessments: Iterable[Assessment],
    score_of: Callable[[Assessment], float | None],
) -> CourseGrade:
    """The course grade as Canvas computes it, from the stored rows."""
    return course_grade(
        engine_groups(groups, assessments, score_of), weights_applied=weights_applied(course)
    )
