"""PUT /api/classes/{key}/goal: a student sets the grade they are aiming for in one class (G1)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Course, User
from app.models.pipeline import ConfidenceSnapshot
from app.models.plans import PlanBlock, PlanVersion
from tests.api.seeded import Demo, make_demo
from tests.helpers import assert_not_visible
from tests.ts_contract import check

LETTERS = {"A": 93.0, "AB": 88.0, "B": 83.0, "BC": 78.0, "C": 70.0}


@pytest.fixture
def demo() -> Demo:
    return make_demo()  # one per test: these tests change the data


def course_row(demo: Demo, key: str, owner: str | None = None) -> tuple:
    with Session(demo.engine) as db:
        query = select(Course).where(Course.key == key)
        if owner:
            query = query.join(User, User.id == Course.user_id).where(User.email == owner)
        c = db.scalars(query).one()
        return c.goal_letter, c.goal_pct


def snapshots(demo: Demo, key: str = "STAT") -> list[tuple]:
    with Session(demo.engine) as db:
        rows = db.scalars(
            select(ConfidenceSnapshot)
            .join(Course, Course.id == ConfidenceSnapshot.course_id)
            .where(Course.key == key)
            .order_by(ConfidenceSnapshot.id)
        )
        return [
            (r.id, r.value, r.label, r.runway_value, r.student_value, r.created_at) for r in rows
        ]


def plan_versions(demo: Demo) -> int:
    with Session(demo.engine) as db:
        return len(db.scalars(select(PlanVersion)).all())


def put(client, letter, key="STAT"):
    return client.put(f"/api/classes/{key}/goal", json={"letter": letter})


# --- The happy path ----------------------------------------------------------------------


@pytest.mark.parametrize("letter", list(LETTERS))
def test_each_letter_stores_its_own_percent(demo: Demo, letter: str):
    response = put(demo.maya, letter)
    assert response.status_code == 200
    body = response.json()
    assert body["goal"] == {"letter": letter, "pct": LETTERS[letter]}
    assert course_row(demo, "STAT") == (letter, LETTERS[letter])
    # The class page and Home now say the same thing.
    assert demo.maya.get("/api/classes/STAT").json()["goal"] == body["goal"]
    home = demo.maya.get("/api/home").json()["classes"]
    assert next(c for c in home if c["key"] == "STAT")["goal"] == body["goal"]


def test_response_fits_the_contract(demo: Demo):
    check(put(demo.maya, "B").json(), "GoalResult")


def test_only_the_chosen_class_changes(demo: Demo):
    before = course_row(demo, "ENGL")
    put(demo.maya, "C")
    assert course_row(demo, "ENGL") == before


def test_a_class_with_no_goal_gets_one(demo: Demo):
    with Session(demo.engine) as db:
        stat = db.scalars(select(Course).where(Course.key == "STAT")).one()
        stat.goal_letter = stat.goal_pct = None
        db.commit()
    assert demo.maya.get("/api/classes/STAT").json()["goal"] is None
    assert put(demo.maya, "AB").json()["goal"] == {"letter": "AB", "pct": 88.0}
    assert demo.maya.get("/api/classes/STAT").json()["goal"] == {"letter": "AB", "pct": 88.0}


def test_a_goal_on_a_class_with_no_grades_scores_it(demo: Demo):
    """A brand new class: no work, no snapshot. Setting a goal must not fail and rates it."""
    with Session(demo.engine) as db:
        owner = db.scalars(select(User).where(User.email == "other@example.com")).one()
        db.add(
            Course(
                user_id=owner.id,
                canvas_course_id=9,
                key="NEW",
                code="NEW 100",
                name="New class",
                color_key="class-stat",
            )
        )
        db.commit()
    assert demo.other.get("/api/classes/NEW").json()["confidence"] is None
    response = put(demo.other, "A", key="NEW")
    assert response.status_code == 200, response.text
    assert response.json()["goal"] == {"letter": "A", "pct": 93.0}
    assert response.json()["confidence"] is not None


# --- Confidence and the plan follow the goal ---------------------------------------------


def test_confidence_is_scored_again_and_older_rows_stay(demo: Demo):
    before = snapshots(demo)
    body = put(demo.maya, "A").json()
    after = snapshots(demo)
    assert len(after) == len(before) + 1
    assert after[: len(before)] == before  # append-only: no earlier row was edited
    newest = after[-1]
    assert body["confidence"]["value"] == newest[3]
    assert body["confidence"]["blend"] == newest[1]
    assert body["confidence"]["previous"] == before[-1][3]
    assert body["confidence"]["value"] != before[-1][3]  # a harder goal moved the number
    assert demo.maya.get("/api/classes/STAT").json()["confidence"] == body["confidence"]


def test_a_higher_goal_lowers_confidence_and_a_lower_one_raises_it(demo: Demo):
    low = put(demo.maya, "C").json()["confidence"]["value"]
    high = put(demo.maya, "A").json()["confidence"]["value"]
    assert high < low


def test_the_students_own_confidence_survives_a_new_goal(demo: Demo):
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.4})
    body = put(demo.maya, "A").json()
    assert body["confidence"]["student"] == 0.4
    assert body["confidence"]["blend"] == round((body["confidence"]["value"] + 0.4) / 2, 3)


def test_the_plan_is_replanned(demo: Demo):
    before = plan_versions(demo)
    put(demo.maya, "C")
    put(demo.maya, "A")
    assert plan_versions(demo) > before


def test_setting_the_same_goal_twice_changes_nothing_the_second_time(demo: Demo):
    first = put(demo.maya, "B").json()
    rows, versions = snapshots(demo), plan_versions(demo)
    second = put(demo.maya, "B")
    assert second.status_code == 200
    assert second.json() == first
    assert (snapshots(demo), plan_versions(demo)) == (rows, versions)


# --- Bad requests change nothing ---------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        '{"letter": "D"}',
        '{"letter": "a"}',
        '{"letter": "A+"}',
        '{"letter": ""}',
        '{"letter": null}',
        '{"letter": 93}',
        '{"letter": ["A"]}',
        '{"letter": "A", "pct": 50}',
        '{"pct": 50}',
        '{"letter": "AB", "pct": 88}',
        "{}",
        "[]",
        "null",
        "not json",
    ],
)
def test_bad_bodies_are_400_and_store_nothing(demo: Demo, raw: str):
    goal, rows, versions = course_row(demo, "STAT"), snapshots(demo), plan_versions(demo)
    response = demo.maya.put(
        "/api/classes/STAT/goal", content=raw, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400, raw
    assert response.json()["error"]["code"] == "validation_failed"
    assert course_row(demo, "STAT") == goal
    assert (snapshots(demo), plan_versions(demo)) == (rows, versions)


def test_the_client_cannot_choose_the_percent(demo: Demo):
    response = demo.maya.put("/api/classes/STAT/goal", json={"letter": "C", "pct": 99})
    assert response.status_code == 400
    assert course_row(demo, "STAT") == ("AB", 88.0)


# --- Who may call it ---------------------------------------------------------------------


def test_another_students_class_is_404_and_unchanged(demo: Demo):
    before = (course_row(demo, "STAT"), snapshots(demo), plan_versions(demo))
    assert_not_visible(demo.other, "/api/classes/STAT/goal", method="PUT", json={"letter": "C"})
    assert (course_row(demo, "STAT"), snapshots(demo), plan_versions(demo)) == before


def test_an_unknown_class_is_404(demo: Demo):
    assert put(demo.maya, "A", key="NOPE").status_code == 404


def test_a_visitor_gets_401(demo: Demo):
    response = put(demo.anonymous, "C")
    assert response.status_code == 401
    assert course_row(demo, "STAT") == ("AB", 88.0)


@pytest.mark.parametrize("who", ["supporter", "admin"])
def test_supporters_and_admins_get_403(demo: Demo, who: str):
    response = put(getattr(demo, who), "C")
    assert response.status_code == 403
    assert course_row(demo, "STAT") == ("AB", 88.0)


def test_the_csrf_header_is_required(demo: Demo):
    del demo.maya.headers["X-CSRF-Token"]
    assert put(demo.maya, "C").status_code == 403
    assert course_row(demo, "STAT") == ("AB", 88.0)


# --- What the goal changes, beyond the stored letter (gaps found by the G1 review) ---------


def stat_prep(demo: Demo) -> tuple:
    """(earliest start, total minutes, block count) of STAT's blocks in the current plan."""
    with Session(demo.engine) as db:
        stat = db.scalars(select(Course).where(Course.key == "STAT")).one()
        rows = db.execute(
            select(PlanBlock.starts_at, PlanBlock.ends_at)
            .join(PlanVersion, PlanVersion.id == PlanBlock.plan_version_id)
            .where(PlanVersion.is_current.is_(True), PlanBlock.course_id == stat.id)
        ).all()
    minutes = sum((end - start).total_seconds() / 60 for start, end in rows)
    return min(start for start, _ in rows), minutes, len(rows)


def test_prep_time_follows_the_goal(demo: Demo):
    """A higher goal lowers confidence, so prep starts earlier or takes more time."""
    put(demo.maya, "C")
    easy = stat_prep(demo)
    put(demo.maya, "A")
    hard = stat_prep(demo)
    assert hard != easy
    assert hard[0] < easy[0] or hard[1] > easy[1]


def test_the_new_plan_version_says_why(demo: Demo):
    put(demo.maya, "C")
    put(demo.maya, "A")
    with Session(demo.engine) as db:
        newest = db.scalars(select(PlanVersion).order_by(PlanVersion.id.desc())).first()
        assert newest.reason == "You set your STAT 301 goal to A"


def test_final_needed_follows_the_goal(demo: Demo):
    put(demo.maya, "A")
    assert demo.maya.get("/api/classes/STAT").json()["finalNeeded"] == {"AB": 95.9}
    put(demo.maya, "C")
    assert demo.maya.get("/api/classes/STAT").json()["finalNeeded"] == {"C": 35.9}


def test_home_and_the_class_list_show_the_new_confidence(demo: Demo):
    body = put(demo.maya, "A").json()
    classes = demo.maya.get("/api/classes").json()["classes"]
    home = demo.maya.get("/api/home").json()["classes"]
    for listing in (classes, home):
        stat = next(c for c in listing if c["key"] == "STAT")
        assert stat["confidence"] == body["confidence"]["blend"]
        assert stat["label"] == body["confidence"]["label"]


def test_the_default_target_row_gives_way_to_the_goal_row(demo: Demo):
    from app.models.types import utcnow
    from app.pipeline.confidence_step import compute_course_confidence, save_snapshot

    with Session(demo.engine) as db:  # a class with no goal, scored the way a sync scores it
        stat = db.scalars(select(Course).where(Course.key == "STAT")).one()
        stat.goal_letter = stat.goal_pct = None
        result, _ = compute_course_confidence(stat.user_id, db, stat, now=utcnow())
        save_snapshot(stat.user_id, db, stat, result, utcnow())
        db.commit()
    before = [w["text"] for w in demo.maya.get("/api/classes/STAT").json()["why"]]
    assert any("have not set a target" in t and "90%" in t for t in before), before
    put(demo.maya, "B")
    after = [w["text"] for w in demo.maya.get("/api/classes/STAT").json()["why"]]
    assert after != before
    assert not any("have not set a target" in t for t in after), after
    assert any("83%" in t for t in after), after


def test_a_failure_after_the_goal_is_stored_rolls_it_back(demo: Demo, monkeypatch):
    from app.routers import read

    def boom(*args, **kwargs):
        raise RuntimeError("replan failed")

    monkeypatch.setattr(read.store, "replan_for_confidence_change", boom)
    rows = snapshots(demo)
    response = put(demo.maya, "C")
    assert response.status_code == 500
    assert course_row(demo, "STAT") == ("AB", 88.0)
    assert snapshots(demo) == rows


# --- A class whose syllabus has its own letter boundaries (A5) ------------------------------


def with_syllabus_scale(demo: Demo) -> None:
    with Session(demo.engine) as db:
        stat = db.scalars(select(Course).where(Course.key == "STAT")).one()
        stat.grading_scale = {
            "source": "syllabus",
            "cutoffs": [
                {"letter": "A", "minPct": 94.0},
                {"letter": "B", "minPct": 85.0},
                {"letter": "C", "minPct": 72.0},
                {"letter": "D", "minPct": 60.0},
            ],
        }
        db.commit()


def test_the_goal_percent_comes_from_the_classs_own_scale(demo: Demo):
    with_syllabus_scale(demo)
    body = put(demo.maya, "B").json()
    assert body["goal"] == {"letter": "B", "pct": 85.0}
    assert course_row(demo, "STAT") == ("B", 85.0)  # scoring reads the stored percent
    assert demo.maya.get("/api/classes/STAT").json()["goal"] == {"letter": "B", "pct": 85.0}


def test_a_letter_the_classs_scale_does_not_have_is_400_and_changes_nothing(demo: Demo):
    with_syllabus_scale(demo)
    before = (course_row(demo, "STAT"), snapshots(demo), plan_versions(demo))
    response = put(demo.maya, "AB")  # this syllabus has no AB
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"
    assert response.json()["error"]["fields"] == ["letter"]
    assert (course_row(demo, "STAT"), snapshots(demo), plan_versions(demo)) == before


def test_other_classes_keep_the_default_scale(demo: Demo):
    with_syllabus_scale(demo)
    assert put(demo.maya, "AB", key="ENGL").json()["goal"] == {"letter": "AB", "pct": 88.0}
