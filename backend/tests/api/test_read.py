"""Home, classes and notifications read from the database (S4a).

The numbers are the demo student's (design/data/demo-data.json), loaded by the seed script."""

from __future__ import annotations

import re

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Course, CourseDocument, DecisionCard
from app.models.types import utcnow
from tests.api.seeded import Demo, make_demo
from tests.helpers import assert_not_visible

READ_ROUTES = ["/api/home", "/api/classes", "/api/classes/STAT", "/api/notifications"]
OFFSET = re.compile(r"T\d\d:\d\d:\d\d[+-]\d\d:\d\d$")


@pytest.fixture
def demo() -> Demo:
    return make_demo()


def by_key(items: list[dict], key: str) -> dict:
    return next(item for item in items if item["key"] == key)


# --- Home ----------------------------------------------------------------------------------


def test_home_has_the_demo_numbers(demo: Demo):
    response = demo.maya.get("/api/home")
    assert response.status_code == 200
    home = response.json()
    assert home["today"] == "2026-11-30"
    assert home["term"] == {"week": 14, "weeks": 15}
    assert home["greeting"] == {
        "firstName": "Maya",
        "dueThisWeek": 2,
        "focusClassKey": None,
    }  # no class is Needs attention under the spec formula
    assert home["plannedThisWeek"] == {
        "hours": 31.5,
        "classCount": 5,
        "onTimePct": 94,
        "avgDaysEarly": 1.2,
    }
    assert [c["key"] for c in home["classes"]] == ["STAT", "ENGL", "MATH", "CS", "ECON"]
    stat = by_key(home["classes"], "STAT")
    assert (stat["grade"], stat["letter"], stat["confidence"], stat["label"]) == (
        84.6,
        "B",
        0.859,
        "Strong",
    )
    assert stat["goal"] == {"letter": "AB", "pct": 88}
    assert stat["next"] == {"item": "Midterm 2", "dueAt": "2026-12-11T11:00:00-06:00"}
    assert (
        by_key(home["classes"], "ENGL")["label"] == "On track"
    )  # 0.785: flat scores, 5.9 points under
    assert by_key(home["classes"], "MATH")["label"] == "Strong"
    assert by_key(home["classes"], "ECON")["confidence"] == 0.871


def test_home_week_and_cards(demo: Demo):
    home = demo.maya.get("/api/home").json()
    assert home["nextBlock"]["startsAt"] == "2026-11-30T10:00:00-06:00"
    assert [d["hours"] for d in home["hoursByDay"]] == [5, 3.5, 3, 4.5, 6, 3.5, 6]
    assert [d["isToday"] for d in home["hoursByDay"]] == [True] + [False] * 6
    assert [(w["weekStart"], w["band"]) for w in home["comingWeeks"]] == [
        ("2026-12-07", "Heavy"),
        ("2026-12-14", "Crunch"),
    ]
    assert [c["kind"] for c in home["needsYou"]] == ["change", "question"]
    assert home["whatChanged"]["title"] == "Midterm 2 moved: Wed Dec 9 → Fri Dec 11"
    assert [a["kind"] for a in home["alsoToday"]] == ["held"]
    assert [c["title"] for c in home["comingUp"]] == [
        "Quiz 8",
        "Essay 3",
        "Project P5",
        "Midterm 2",
        "Midterm 2",
    ]
    moved = home["comingUp"][-1]
    assert (moved["status"], moved["movedFrom"]) == ("Date changed", "2026-12-09T11:00:00-06:00")
    assert home["plannedAround"] == []  # no calendar events are stored yet


def test_home_is_empty_but_valid_for_a_student_with_no_data(demo: Demo):
    home = demo.other.get("/api/home")
    assert home.status_code == 200
    body = home.json()
    assert body["classes"] == [] and body["needsYou"] == [] and body["comingUp"] == []
    assert body["nextBlock"] is None and body["whatChanged"] is None
    assert body["plannedThisWeek"]["hours"] == 0
    assert body["greeting"]["firstName"] == "Sam"
    assert len(body["hoursByDay"]) == 7


def test_home_uses_the_real_date_when_none_is_pinned():
    demo = make_demo()
    demo.app.state.settings = type(demo.app.state.settings)(
        database_url="sqlite://", queue_mode="inline", today=None
    )
    assert demo.maya.get("/api/home").json()["today"] != "2026-11-30"


# --- Classes -------------------------------------------------------------------------------


def test_classes_list(demo: Demo):
    body = demo.maya.get("/api/classes").json()
    assert [c["key"] for c in body["classes"]] == ["STAT", "ENGL", "MATH", "CS", "ECON"]
    assert body["classes"] == demo.maya.get("/api/home").json()["classes"]


def test_class_page_for_stat(demo: Demo):
    response = demo.maya.get("/api/classes/STAT")
    assert response.status_code == 200
    page = response.json()
    assert page["class"] == {
        "key": "STAT",
        "code": "STAT 301",
        "name": "Intro to Statistical Methods",
        "instructor": "Prof. Dana Lee",
    }
    assert page["grade"] == {"canvas": 84.6, "forConfidence": 84.6, "letter": "B"}
    assert page["goal"] == {"letter": "AB", "pct": 88}
    assert page["confidence"]["value"] == 0.859 and page["confidence"]["student"] is None
    # From the grade engine: the final is 30% of STAT.
    assert page["finalNeeded"] == {"AB": 95.9, "B": 79.3}
    assert page["why"] and all(
        w["dir"] in ("up", "down", "flat") and w["source"]["id"].startswith("src_")
        for w in page["why"]
    )
    assert [c["kind"] for c in page["comingUp"]] == ["exam", "final"]
    assert {t["topic"] for t in page["toStudy"]} == {"Midterm 2 review", "Practice exam"}


def test_unknown_class_is_404_in_the_error_shape(demo: Demo):
    for key in ("NOPE", "x" * 10_000, "..%2F..%2Fetc", "stat%00"):
        response = demo.maya.get(f"/api/classes/{key}")
        assert response.status_code == 404, key
        assert response.json()["error"]["code"] == "not_found"


def test_another_student_cannot_see_a_class(demo: Demo):
    assert_not_visible(demo.other, "/api/classes/STAT", owner=demo.maya)


# --- The student's own confidence ----------------------------------------------------------


def test_put_confidence_returns_the_blend_and_keeps_it(demo: Demo):
    response = demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.85})
    assert response.status_code == 200
    assert response.json() == {"student": 0.85, "runway": 0.859, "blend": 0.855}
    page = demo.maya.get("/api/classes/STAT").json()
    assert page["confidence"]["student"] == 0.85
    assert page["confidence"]["blend"] == 0.855
    assert page["confidence"]["value"] == 0.859  # Runway's own number does not move
    stat = by_key(demo.maya.get("/api/home").json()["classes"], "STAT")
    assert (stat["confidence"], stat["label"]) == (0.855, "Strong")


def test_put_confidence_can_change_the_label(demo: Demo):
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 1})
    stat = by_key(demo.maya.get("/api/home").json()["classes"], "STAT")
    assert (stat["confidence"], stat["label"]) == (0.93, "Strong")
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0})
    stat = by_key(demo.maya.get("/api/home").json()["classes"], "STAT")
    assert (stat["confidence"], stat["label"]) == (0.43, "Needs attention")


def test_put_confidence_needs_the_csrf_header(demo: Demo):
    del demo.maya.headers["X-CSRF-Token"]
    response = demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.85})
    assert response.status_code == 403


@pytest.mark.parametrize(
    "raw",
    [
        '{"student": 1.5}',
        '{"student": -0.1}',
        '{"student": "0.8"}',
        '{"student": null}',
        '{"student": NaN}',
        '{"student": true}',
        '{"student": 0.5, "runway": 0.9}',
        "{}",
        "[]",
        "not json",
    ],
)
def test_put_confidence_rejects_bad_values(demo: Demo, raw: str):
    response = demo.maya.put(
        "/api/classes/STAT/confidence", content=raw, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400, raw
    assert response.json()["error"]["code"] == "validation_failed"
    # Nothing was stored.
    assert demo.maya.get("/api/classes/STAT").json()["confidence"]["student"] is None


def test_put_confidence_for_another_students_class_is_404(demo: Demo):
    assert_not_visible(
        demo.other, "/api/classes/STAT/confidence", method="PUT", json={"student": 0.5}
    )
    assert demo.maya.get("/api/classes/STAT").json()["confidence"]["student"] is None


# --- Notifications -------------------------------------------------------------------------


def test_needs_you_and_updates_tabs(demo: Demo):
    needs = demo.maya.get("/api/notifications?tab=needs-you").json()
    assert [c["kind"] for c in needs["items"]] == ["change", "question"]
    assert needs["counts"] == {"needsYou": 2, "updates": 3}
    change = needs["items"][0]
    assert change["actions"] == ["undo_plan", "revert_date", "see_source"]
    assert change["plan"] == {"from": "v14", "to": "v15"}
    assert change["date"]["item"] == "STAT 301 Midterm 2"
    assert change["quote"]["sourceLabel"].startswith("Prof. Dana Lee")
    question = needs["items"][1]
    assert question["certainty"] == 0.48
    assert question["actions"] == ["answer_yes", "answer_no", "see_source"]

    updates = demo.maya.get("/api/notifications?tab=updates").json()
    assert [c["kind"] for c in updates["items"]] == ["held", "update", "update"]
    assert updates["counts"] == needs["counts"]
    assert updates["items"][0]["actions"] == ["read_source"]


def test_default_tab_is_needs_you(demo: Demo):
    assert (
        demo.maya.get("/api/notifications").json()
        == demo.maya.get("/api/notifications?tab=needs-you").json()
    )


@pytest.mark.parametrize(
    "tab", ["<script>", "Needs-You", "all", "", "x" * 5000, "needs-you,updates"]
)
def test_bad_tab_is_400(demo: Demo, tab: str):
    response = demo.maya.get("/api/notifications", params={"tab": tab})
    assert response.status_code == 400
    assert response.json()["error"]["fields"] == ["tab"]


def test_a_student_with_no_data_has_no_notifications(demo: Demo):
    for tab in ("needs-you", "updates"):
        body = demo.other.get(f"/api/notifications?tab={tab}").json()
        assert body == {"items": [], "counts": {"needsYou": 0, "updates": 0}}


def test_read_and_answered_cards_move_and_count(demo: Demo):
    with Session(demo.engine) as db:
        db.execute(
            update(DecisionCard)
            .where(DecisionCard.kind == "question")
            .values(state="answered", answer="yes")
        )
        db.execute(update(DecisionCard).where(DecisionCard.kind == "change").values(state="undone"))
        db.commit()
    needs = demo.maya.get("/api/notifications?tab=needs-you").json()
    assert needs["counts"]["needsYou"] == 0  # nothing waits on the student
    assert [c["state"] for c in needs["items"]] == ["undone", "answered"]  # still listed
    assert needs["items"][0]["actions"] == ["redo_plan", "revert_date", "see_source"]
    assert needs["items"][1]["answer"] == "yes"
    assert needs["items"][1]["actions"] == ["change_answer", "see_source"]
    assert demo.maya.get("/api/home").json()["needsYou"] == []

    with Session(demo.engine) as db:
        db.execute(
            update(DecisionCard).where(DecisionCard.kind == "change").values(read_at=utcnow())
        )
        db.commit()
    assert [
        c["kind"] for c in demo.maya.get("/api/notifications?tab=needs-you").json()["items"]
    ] == ["question"]
    assert len(demo.maya.get("/api/notifications?tab=updates").json()["items"]) == 4


def test_reads_still_work_when_the_explanation_is_basic(demo: Demo):
    with Session(demo.engine) as db:
        db.execute(update(DecisionCard).values(explanation_state="basic"))
        db.commit()
    for url in ("/api/notifications?tab=needs-you", "/api/home"):
        assert demo.maya.get(url).status_code == 200
    card = demo.maya.get("/api/notifications?tab=needs-you").json()["items"][0]
    assert card["explanation"] == {"text": None, "state": "basic", "numbersChecked": False}


# --- Access --------------------------------------------------------------------------------


@pytest.mark.parametrize("url", READ_ROUTES)
def test_signed_out_is_401(demo: Demo, url: str):
    response = demo.anonymous.get(url)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_signed_in"


@pytest.mark.parametrize("url", READ_ROUTES)
def test_supporters_and_admins_get_403(demo: Demo, url: str):
    for client in (demo.supporter, demo.admin):
        response = client.get(url)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "wrong_role"
    assert (
        demo.supporter.put("/api/classes/STAT/confidence", json={"student": 0.5}).status_code == 403
    )


def test_responses_leak_nothing_private(demo: Demo):
    text = "".join(demo.maya.get(url).text for url in READ_ROUTES)
    # The class page now shows what was read from the syllabus (A5), so the word itself is fine;
    # what must never appear is the stored syllabus text or its digest.
    for secret in ("password", "syllabus_text", "syllabustext", "syllabus_hash", "@example.com"):
        assert secret not in text.lower(), secret
    for secret in ("token", "other@"):
        assert secret not in text.lower(), secret


def test_keys_are_camel_case_and_times_have_an_offset(demo: Demo):
    def walk(value, path=""):
        if isinstance(value, dict):
            for key, item in value.items():
                assert "_" not in key, f"{path}.{key} is not camelCase"
                if key.endswith("At") and isinstance(item, str):
                    assert OFFSET.search(item), f"{path}.{key}={item!r} has no offset"
                walk(item, f"{path}.{key}")
        elif isinstance(value, list):
            for n, item in enumerate(value):
                walk(item, f"{path}[{n}]")

    for url in (*READ_ROUTES, "/api/notifications?tab=updates"):
        walk(demo.maya.get(url).json(), url)


# --- Odd stored data must not break a screen (found in review) -------------------------------


def _course_with(demo: Demo, score: float, *, weights=(40, 60), with_final=False):
    from app.models import Assessment, AssignmentGroup, Course, Submission, User

    with Session(demo.engine) as db:
        uid = db.query(User).filter(User.email == "other@example.com").one().id
        course = Course(
            user_id=uid,
            canvas_course_id=1,
            key="ODD",
            code="ODD 1",
            name="Odd",
            color_key="class-stat",
            goal_letter="A",
            goal_pct=93,
        )
        db.add(course)
        db.flush()
        groups = [
            AssignmentGroup(
                user_id=uid, course_id=course.id, canvas_id=n, name=f"g{n}", weight_pct=w
            )
            for n, w in enumerate(weights, 1)
        ]
        db.add_all(groups)
        db.flush()
        work = Assessment(
            user_id=uid,
            course_id=course.id,
            group_id=groups[0].id,
            canvas_id=1,
            name="HW",
            type="other",
            points_possible=10,
            status="Done",
        )
        db.add(work)
        if with_final:
            db.add(
                Assessment(
                    user_id=uid,
                    course_id=course.id,
                    group_id=groups[1].id,
                    canvas_id=2,
                    name="Final",
                    type="final",
                    points_possible=100,
                    status="Not started",
                )
            )
        db.flush()
        db.add(Submission(user_id=uid, assessment_id=work.id, score=score))
        db.commit()


@pytest.mark.parametrize("score", [-3.0, float("inf")])
def test_a_bad_stored_score_does_not_break_the_screens(demo: Demo, score: float):
    _course_with(demo, score)
    for url in ("/api/home", "/api/classes", "/api/classes/ODD"):
        assert demo.other.get(url).status_code == 200, url
    assert demo.other.get("/api/classes/ODD").json()["grade"]["canvas"] is None


def test_extra_credit_over_150_percent_does_not_break_the_class_page(demo: Demo):
    _course_with(demo, 16.0, with_final=True)
    for url in ("/api/home", "/api/classes", "/api/classes/ODD"):
        assert demo.other.get(url).status_code == 200, url
    assert demo.other.get("/api/classes/ODD").json()["finalNeeded"] == {}


# --- the slider keeps a history and the plan follows it (spec R16, R19, R27) ----------------


def _history(demo: Demo, key: str = "STAT") -> list:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models import ConfidenceSnapshot, Course

    with Session(demo.engine) as db:
        cid = db.scalar(select(Course.id).where(Course.key == key))
        rows = db.scalars(
            select(ConfidenceSnapshot)
            .where(ConfidenceSnapshot.course_id == cid)
            .order_by(ConfidenceSnapshot.id)
        ).all()
        return [(r.id, r.value, r.runway_value, r.student_value, r.label) for r in rows]


def test_put_confidence_appends_to_the_history_and_never_edits_a_row(demo: Demo):
    before = _history(demo)
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.30})
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.30})  # the same value again
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.95})
    after = _history(demo)
    assert after[: len(before)] == before  # nothing written before was changed
    assert len(after) == len(before) + 2  # the repeat added nothing
    assert [r[3] for r in after[len(before) :]] == [0.30, 0.95]
    assert len({r[2] for r in after}) == 1  # Runway's own value is the same in every row


def test_put_confidence_replans_so_prep_follows_the_planning_confidence(demo: Demo):
    versions = lambda: len(demo.maya.get("/api/plan/versions").json()["versions"])  # noqa: E731
    start = versions()
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.0})  # far below Runway's
    assert versions() == start + 1  # the plan changed, so a version was saved
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.0})
    assert versions() == start + 1  # nothing changed the second time, so none was added
    note = demo.maya.get("/api/plan/versions").json()["versions"][0]["reason"]
    assert "STAT 301" in note and not any(ch.isdigit() for ch in note.replace("STAT 301", ""))


def test_put_confidence_for_another_students_class_is_not_found_and_changes_nothing(demo: Demo):
    before = _history(demo)
    response = demo.other.put("/api/classes/STAT/confidence", json={"student": 0.2})
    assert response.status_code == 404
    assert _history(demo) == before


# --- a class's own letter boundaries ------------------------------------------------------------


def _set_scale(demo: Demo, key: str, cutoffs) -> None:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models import Course

    with Session(demo.engine) as db, db.begin():
        course = db.scalar(select(Course).where(Course.key == key))
        course.grading_scale = {"source": "syllabus", "cutoffs": cutoffs}


PM = [
    {"letter": "A", "minPct": 93}, {"letter": "A-", "minPct": 90}, {"letter": "B+", "minPct": 87},
    {"letter": "B", "minPct": 83}, {"letter": "B-", "minPct": 80}, {"letter": "C", "minPct": 70},
]  # fmt: skip


def test_a_class_with_a_syllabus_scale_shows_its_own_letter_and_standing(demo: Demo):
    before = by_key(demo.maya.get("/api/home").json()["classes"], "STAT")
    assert before["scale"]["source"] == "default" and before["letter"] == "B"  # 84.6 on UW's scale
    _set_scale(demo, "STAT", PM)
    home = demo.maya.get("/api/home").json()
    stat = by_key(home["classes"], "STAT")
    assert stat["scale"]["source"] == "syllabus" and stat["letter"] == "B"
    assert stat["standing"] == {
        "letter": "B", "floorPct": 83.0, "pointsAboveFloor": 1.6,
        "nextLetter": "B+", "nextAtPct": 87.0, "pointsToNext": 2.4,
    }  # fmt: skip
    # another class keeps the default scale: each class has its own
    math = by_key(home["classes"], "MATH")
    assert math["scale"]["source"] == "default" and math["standing"]["letter"] == "A"


def test_a_scale_that_is_not_consistent_is_ignored_and_the_default_is_used(demo: Demo):
    _set_scale(
        demo,
        "STAT",
        [
            {"letter": "A", "minPct": 80},
            {"letter": "B", "minPct": 90},
            {"letter": "C", "minPct": 70},
        ],
    )
    stat = by_key(demo.maya.get("/api/home").json()["classes"], "STAT")
    assert stat["scale"]["source"] == "default" and stat["letter"] == "B"
    _set_scale(demo, "STAT", "not a list")
    assert (
        by_key(demo.maya.get("/api/home").json()["classes"], "STAT")["scale"]["source"] == "default"
    )
    _set_scale(demo, "STAT", [{"letter": "A"}, {"letter": "B", "minPct": "x"}, {"minPct": 5}])
    assert (
        by_key(demo.maya.get("/api/home").json()["classes"], "STAT")["scale"]["source"] == "default"
    )


def test_another_students_scale_is_not_visible(demo: Demo):
    _set_scale(demo, "STAT", PM)
    assert demo.other.get("/api/classes").json()["classes"] == []


# --- A syllabus the student pastes in ------------------------------------------------------

PASTED = "STAT 301 syllabus. Homework 20%. A 93-100, AB 88-92.9, B 83-87.9. Late work loses 10%."


@pytest.fixture
def queued(monkeypatch) -> list[tuple]:
    calls: list[tuple] = []
    monkeypatch.setattr("app.routers.read.enqueue", lambda *args: calls.append(args))
    return calls


def _pasted_rows(demo: Demo) -> list[CourseDocument]:
    with Session(demo.engine) as db:
        rows = list(
            db.scalars(select(CourseDocument).where(CourseDocument.canvas_key == "student_paste"))
        )
        for row in rows:
            db.expunge(row)
        return rows


def test_a_pasted_syllabus_is_kept_as_a_document_and_a_read_is_queued(demo: Demo, queued):
    response = demo.maya.put("/api/classes/STAT/syllabus", json={"text": PASTED})
    assert response.status_code == 202 and response.json() == {"status": "queued"}
    (row,) = _pasted_rows(demo)
    assert (row.purpose, row.source, row.status, row.text) == ("syllabus", "student", "ok", PASTED)
    assert len(queued) == 1 and queued[0][0] == "read_syllabus"


def test_pasting_again_replaces_the_earlier_paste_and_clears_the_hash(demo: Demo, queued):
    with Session(demo.engine) as db, db.begin():
        db.scalars(select(Course).where(Course.code == "STAT 301")).first().syllabus_hash = "old"
    demo.maya.put("/api/classes/STAT/syllabus", json={"text": PASTED})
    demo.maya.put("/api/classes/STAT/syllabus", json={"text": PASTED + " Updated."})
    (row,) = _pasted_rows(demo)
    assert row.text.endswith("Updated.")
    with Session(demo.engine) as db:
        assert (
            db.scalars(select(Course).where(Course.code == "STAT 301")).first().syllabus_hash
            is None
        )


@pytest.mark.parametrize(
    "body", [{}, {"text": ""}, {"text": "   \n "}, {"text": "x" * 60_001}, {"text": "a", "x": 1}]
)
def test_a_bad_paste_is_rejected_and_nothing_is_stored(demo: Demo, queued, body):
    assert demo.maya.put("/api/classes/STAT/syllabus", json=body).status_code in (400, 422)
    assert _pasted_rows(demo) == [] and queued == []


def test_pasting_for_another_students_class_is_not_found(demo: Demo, queued):
    assert demo.other.put("/api/classes/STAT/syllabus", json={"text": PASTED}).status_code == 404
    assert _pasted_rows(demo) == []


def test_pasting_needs_a_signed_in_student(demo: Demo, queued):
    for client in (demo.anonymous, demo.supporter, demo.admin):
        assert client.put("/api/classes/STAT/syllabus", json={"text": PASTED}).status_code in (
            401,
            403,
        )
    assert _pasted_rows(demo) == []


def test_a_queue_failure_still_keeps_the_paste(demo: Demo, monkeypatch):
    def boom(*args):
        raise RuntimeError("redis is down")

    monkeypatch.setattr("app.routers.read.enqueue", boom)
    response = demo.maya.put("/api/classes/STAT/syllabus", json={"text": PASTED})
    assert response.status_code == 202 and response.json() == {"status": "saved"}  # not "queued"
    assert len(_pasted_rows(demo)) == 1


# --- What was read from the syllabus, on the class page ------------------------------------

CONTEXT = {
    "status": "ok",
    "extractedAt": "2026-12-06T14:00:00+00:00",
    "sources": [{"id": "syllabus_body", "title": "STAT 301 Syllabus"}],
    "groups": [{"name": "Exams", "weightPct": 60, "quote": "Exams 60%"}],
    "assessments": [
        {"name": "Midterm 2", "kind": "exam", "date": "2026-12-11", "quote": "Midterm 2: Dec 11"}
    ],
    "policies": [{"topic": "late_work", "quote": "Late work loses 10% per day."}],
    "conflicts": [
        {
            "name": "Midterm 2",
            "syllabusDate": "2026-12-11",
            "canvasDate": "2026-12-09",
            "quote": "Midterm 2: Dec 11",
        }
    ],
    "dropped": {"quote_not_found": 2},
}


def _set_context(demo: Demo, value) -> None:
    with Session(demo.engine) as db, db.begin():
        course = db.scalars(select(Course).where(Course.code == "STAT 301")).first()
        course.syllabus_context = value
        course.syllabus_hash = "secret-digest"


def test_a_class_with_no_syllabus_read_says_none_and_still_has_a_scale(demo: Demo):
    view = demo.maya.get("/api/classes/STAT").json()["syllabus"]
    assert view["status"] == "none" and view["groups"] == [] and view["sources"] == []
    assert view["scale"]["source"] == "default" and view["standing"]["letter"] == "B"


def test_the_class_page_shows_what_was_read_and_nothing_else(demo: Demo):
    _set_context(demo, CONTEXT)
    response = demo.maya.get("/api/classes/STAT")
    view = response.json()["syllabus"]
    assert view["status"] == "ok" and view["sources"] == ["STAT 301 Syllabus"]
    assert view["groups"] == [{"name": "Exams", "weightPct": 60}]
    assert view["assessments"] == [{"name": "Midterm 2", "kind": "exam", "date": "2026-12-11"}]
    assert view["policies"] == [{"topic": "late_work", "quote": "Late work loses 10% per day."}]
    assert view["conflicts"][0]["canvasDate"] == "2026-12-09"
    assert "secret-digest" not in response.text and "dropped" not in response.text


def test_a_held_syllabus_shows_its_status_and_no_facts(demo: Demo):
    _set_context(demo, {**CONTEXT, "status": "held", "reasons": ["instruction_like"]})
    view = demo.maya.get("/api/classes/STAT").json()["syllabus"]
    assert view["status"] == "held" and view["groups"] == [] and view["policies"] == []


@pytest.mark.parametrize(
    "value", ["text", 5, ["x"], {"status": "weird"}, {"status": "ok", "groups": 3}]
)
def test_a_damaged_stored_context_never_breaks_the_page(demo: Demo, value):
    _set_context(demo, value)
    response = demo.maya.get("/api/classes/STAT")
    assert response.status_code == 200 and response.json()["syllabus"]["status"] in (
        "none",
        "empty",
        "ok",
    )


def test_the_goal_and_the_score_needed_on_the_final_follow_the_class_scale(demo: Demo):
    """Found by the Opus review of A5: the letter followed the class's scale but 'You need X% on
    the final for an AB' still used the standard floor."""
    before = demo.maya.get("/api/classes/STAT").json()
    assert before["goal"] == {"letter": "AB", "pct": 88}
    _set_scale(
        demo,
        "STAT",
        [
            {"letter": "A", "minPct": 95},
            {"letter": "AB", "minPct": 89},
            {"letter": "B", "minPct": 84},
            {"letter": "C", "minPct": 70},
            {"letter": "D", "minPct": 60},
        ],
    )
    after = demo.maya.get("/api/classes/STAT").json()
    assert after["goal"] == {"letter": "AB", "pct": 89}  # AB means 89 in this syllabus
    assert after["finalNeeded"]["AB"] > before["finalNeeded"]["AB"]  # a higher floor needs more
    assert after["finalNeeded"]["B"] > before["finalNeeded"]["B"]
    assert set(after["finalNeeded"]) == {"AB", "B"}  # the letter below AB on this scale is B


def test_a_class_whose_read_has_not_finished_shows_none_not_empty(demo: Demo):
    _set_context(demo, {"status": "pending", "triedDigest": "x", "triedAt": "2026-12-06T12:00:00"})
    assert demo.maya.get("/api/classes/STAT").json()["syllabus"]["status"] == "none"


def test_the_class_page_lists_the_syllabus_files_runway_downloaded_by_name_and_status(demo: Demo):
    with Session(demo.engine) as db, db.begin():
        course = db.scalars(select(Course).where(Course.code == "STAT 301")).first()
        for key, title, status in [
            ("file:1", "STAT 301 Syllabus.pdf", "ok"),
            ("file:2", "Scanned syllabus.pdf", "unsupported"),
        ]:
            db.add(
                CourseDocument(
                    user_id=course.user_id, course_id=course.id, canvas_key=key, title=title,
                    source="file_download", purpose="syllabus", status=status,
                    text="x" * 40 if status == "ok" else None,
                )
            )  # fmt: skip
    response = demo.maya.get("/api/classes/STAT")
    files = response.json()["syllabus"]["files"]
    assert files == [
        {"name": "STAT 301 Syllabus.pdf", "status": "ok"},
        {"name": "Scanned syllabus.pdf", "status": "unsupported"},
    ]
    assert "x" * 40 not in response.text  # the text of a file never leaves the server
    assert demo.other.get("/api/classes").json()["classes"] == []
