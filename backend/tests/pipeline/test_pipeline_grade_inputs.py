"""Canvas's grade rules reach the grade engine (`app.pipeline.grade_inputs`, spec 5.7).

Unit tests on in-memory rows, then the two callers end to end: the class page's own grade
(`grade_of`) and the confidence step.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.models import Assessment, AssignmentGroup, Course, Submission, User
from app.pipeline.confidence_step import compute_course_confidence
from app.pipeline.grade_inputs import engine_groups, grade_for
from tests.api.seeded import Demo, make_demo


def course(weighted: bool | None = True) -> Course:
    return Course(id=1, apply_assignment_group_weights=weighted)


def group(gid: int, weight: float, rules=None) -> AssignmentGroup:
    return AssignmentGroup(
        id=gid, canvas_id=900 + gid, name=f"g{gid}", weight_pct=weight, rules=rules
    )


def item(aid: int, gid: int | None, points: float, *, omit: bool = False) -> Assessment:
    # Row id `aid`, Canvas id `aid + 1000`: the two must never be confused.
    return Assessment(
        id=aid,
        canvas_id=aid + 1000,
        group_id=gid,
        points_possible=points,
        omit_from_final_grade=omit,
    )


def scores(table: dict[int, float | None]):
    return lambda a: table.get(a.id)


QUIZZES = [item(1, 1, 10), item(2, 1, 10), item(3, 1, 10)]
SCORES = {1: 2.0, 2: 9.0, 3: 10.0}  # 70% with nothing dropped; 95% with the lowest dropped


def test_drop_lowest_is_applied():
    plain = grade_for(course(), [group(1, 100)], QUIZZES, scores(SCORES))
    dropped = grade_for(
        course(),
        [group(1, 100, {"drop_lowest": 1, "drop_highest": None, "never_drop": []})],
        QUIZZES,
        scores(SCORES),
    )
    assert plain.percent == pytest.approx(70.0)
    assert dropped.percent == pytest.approx(95.0)


def test_never_drop_is_translated_from_canvas_ids_to_row_ids():
    # Canvas id 1001 is row 1, the lowest score: protected, so the next lowest (row 2) is dropped.
    rules = {"drop_lowest": 1, "never_drop": [1001]}
    grade = grade_for(course(), [group(1, 100, rules)], QUIZZES, scores(SCORES))
    assert grade.percent == pytest.approx(60.0)  # (2 + 10) / 20
    (built,) = engine_groups([group(1, 100, rules)], QUIZZES, scores(SCORES))
    assert built.never_drop == ("1",)
    # A Canvas id that names nothing in the course is ignored, not an error.
    (built,) = engine_groups([group(1, 100, {"never_drop": [1, 77777]})], QUIZZES, scores(SCORES))
    assert built.never_drop == ()


def test_drop_highest_is_applied():
    grade = grade_for(course(), [group(1, 100, {"drop_highest": 1})], QUIZZES, scores(SCORES))
    assert grade.percent == pytest.approx(55.0)  # (2 + 9) / 20


def test_omitted_work_does_not_count():
    work = [*QUIZZES, item(4, 1, 10, omit=True)]
    grade = grade_for(course(), [group(1, 100)], work, scores({**SCORES, 4: 0.0}))
    assert grade.percent == pytest.approx(70.0)
    (built,) = engine_groups([group(1, 100)], work, scores(SCORES))
    assert [i.id for i in built.items] == ["1", "2", "3"]


def test_a_points_course_ignores_the_group_weights():
    # Group 1: 10/10 on 10 points; group 2: 50/100. Weighted 50/50 → 75%; by points → 60/110.
    work = [item(1, 1, 10), item(2, 2, 100)]
    table = {1: 10.0, 2: 50.0}
    groups = [group(1, 50), group(2, 50)]
    assert grade_for(course(True), groups, work, scores(table)).percent == pytest.approx(75.0)
    assert grade_for(course(False), groups, work, scores(table)).percent == pytest.approx(
        60 / 110 * 100, abs=1e-6
    )
    # A course stored before migration 0004 (flag not set) counts as weighted.
    assert grade_for(course(None), groups, work, scores(table)).percent == pytest.approx(75.0)


@pytest.mark.parametrize(
    "rules",
    [
        None,
        "drop lowest",
        [1],
        {"drop_lowest": "1"},
        {"drop_lowest": -1},
        {"drop_lowest": True},
        {"never_drop": "1001"},
        {"never_drop": [True, "1001", 1.5]},
    ],
)
def test_malformed_rules_count_as_no_rules(rules):
    grade = grade_for(course(), [group(1, 100, rules)], QUIZZES, scores(SCORES))
    assert grade.percent == pytest.approx(70.0)


def test_work_outside_a_known_group_is_ungrouped():
    built = engine_groups(
        [group(1, 100)], [item(1, 1, 10), item(2, 99, 10), item(3, None, 10)], scores({})
    )
    assert [(g.name, len(g.items)) for g in built] == [("g1", 1), ("Ungrouped", 2)]


# ----- the two callers, end to end ------------------------------------------------------------
def _course_with_rules(demo: Demo, *, rules, weighted=True, omit_low=False) -> tuple[int, int]:
    with Session(demo.engine) as db:
        uid = db.query(User).filter(User.email == "other@example.com").one().id
        row = Course(
            user_id=uid,
            canvas_course_id=1,
            key="ODD",
            code="ODD 1",
            name="Odd",
            color_key="class-stat",
            goal_letter="A",
            goal_pct=93,
            apply_assignment_group_weights=weighted,
        )
        db.add(row)
        db.flush()
        quizzes = AssignmentGroup(
            user_id=uid, course_id=row.id, canvas_id=1, name="Quizzes", weight_pct=100, rules=rules
        )
        db.add(quizzes)
        db.flush()
        for n, score in enumerate((2.0, 9.0, 10.0), 1):
            work = Assessment(
                user_id=uid,
                course_id=row.id,
                group_id=quizzes.id,
                canvas_id=500 + n,
                name=f"Quiz {n}",
                type="quiz",
                points_possible=10,
                status="Done",
                omit_from_final_grade=omit_low and n == 1,
            )
            db.add(work)
            db.flush()
            db.add(Submission(user_id=uid, assessment_id=work.id, score=score))
        db.commit()
        return uid, row.id


@pytest.mark.parametrize(
    ("rules", "omit_low", "expected"),
    [(None, False, 70.0), ({"drop_lowest": 1}, False, 95.0), (None, True, 95.0)],
)
def test_class_page_and_confidence_use_the_rules(rules, omit_low, expected):
    demo = make_demo()
    uid, course_id = _course_with_rules(demo, rules=rules, omit_low=omit_low)
    page = demo.other.get("/api/classes/ODD").json()
    assert page["grade"]["forConfidence"] == expected
    with Session(demo.engine) as db:
        found = compute_course_confidence(uid, db, db.get(Course, course_id))
        assert found is not None
        _, numbers = found
        assert numbers.grade_pct == pytest.approx(expected)
        assert numbers.graded_count == (2 if omit_low else 3)


def test_never_drop_takes_only_whole_number_ids():
    # `true` and 1.0 equal 1 in Python; neither may protect the assignment whose Canvas id is 1.
    work = [
        Assessment(id=7, canvas_id=1, group_id=1, points_possible=10, omit_from_final_grade=False)
    ]
    for odd in ([True], [1.0]):
        (built,) = engine_groups([group(1, 100, {"never_drop": odd})], work, scores({}))
        assert built.never_drop == ()
    (built,) = engine_groups([group(1, 100, {"never_drop": [1]})], work, scores({}))
    assert built.never_drop == ("7",)
