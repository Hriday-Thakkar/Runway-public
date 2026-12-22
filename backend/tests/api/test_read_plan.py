"""Plan, term, glance, versions and sources read from the database (S4b).

The numbers are the demo student's (design/data/demo-data.json), loaded by the seed script."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.api.seeded import Demo, make_demo
from tests.helpers import assert_not_visible
from tests.ts_contract import check

SOURCE_IDS = [
    "src_ann301",
    "src_ann302",
    "src_ann303",
    "src_gradebook_STAT",
    "src_trend_STAT",
    "src_habits_ENGL",
    "src_rule_MATH",
    "src_latest_item_CS",
    "src_feedback_ENGL",
]
PLAN_ROUTES = [
    "/api/plan",
    "/api/plan/term",
    "/api/plan/glance",
    "/api/plan/versions",
    "/api/sources/src_ann301",
]


@pytest.fixture(scope="module")
def demo() -> Demo:
    return make_demo()


# --- Plan ----------------------------------------------------------------------------------


def test_plan_week(demo: Demo):
    response = demo.maya.get("/api/plan?week=2026-11-30")
    assert response.status_code == 200
    plan = response.json()
    check(plan, "PlanWeek")
    assert (plan["version"], plan["weekStart"], plan["totalHours"]) == ("v15", "2026-11-30", 31.5)
    assert plan["updatedAt"] == "2026-11-30T09:12:00-06:00"
    assert plan["bandWord"] == "Normal"
    assert len(plan["blocks"]) == 18  # the demo file has 18
    assert plan["blocks"] == sorted(plan["blocks"], key=lambda b: b["startsAt"])
    first = plan["blocks"][0]
    assert (first["classKey"], first["title"]) == ("ENGL", "Essay 3 argument")
    assert first["forItem"] == {"title": "Essay 3", "dueAt": "2026-12-04T23:59:00-06:00"}
    assert first["why"]["state"] == "ai"
    assert plan["notEverythingFits"]["cut"].startswith("1 h of optional ECON")
    assert plan["notEverythingFits"]["moved"].startswith("1 h of MATH")
    assert [d["title"] for d in plan["deadlines"]] == ["Quiz 8", "Essay 3"]
    assert plan["events"] == []  # no calendar events are stored yet


def test_plan_blocks_do_not_overlap(demo: Demo):
    blocks = demo.maya.get("/api/plan?week=2026-11-30").json()["blocks"]
    for earlier, later in zip(blocks, blocks[1:], strict=False):
        assert earlier["endsAt"] <= later["startsAt"]


def test_plan_defaults_to_this_week_and_snaps_to_monday(demo: Demo):
    assert demo.maya.get("/api/plan").json() == demo.maya.get("/api/plan?week=2026-11-30").json()
    assert demo.maya.get("/api/plan?week=2026-12-03").json()["weekStart"] == "2026-11-30"


def test_a_week_without_blocks_is_valid(demo: Demo):
    plan = demo.maya.get("/api/plan?week=2026-12-07").json()
    check(plan, "PlanWeek")
    assert plan["blocks"] == [] and plan["totalHours"] == 0 and plan["notEverythingFits"] is None
    assert plan["bandWord"] == "Heavy"
    assert [d["title"] for d in plan["deadlines"]] == ["Project P5", "Midterm 2", "Midterm 2"]


@pytest.mark.parametrize(
    "week",
    [
        "../../etc/passwd",
        "2026-13-45",
        "20261130",
        "2026-1-5",
        "<script>",
        "x" * 11,
        "",
        "0000-00-00",
    ],
)
def test_a_bad_week_is_400(demo: Demo, week: str):
    for url in ("/api/plan", "/api/plan/glance"):
        response = demo.maya.get(url, params={"week": week})
        assert response.status_code == 400, (url, week)
        assert response.json()["error"]["fields"] == ["week"]


def test_an_extreme_week_is_400_not_a_500(demo: Demo):
    for week in ("9999-12-31", "0001-01-01", "1999-12-31", "2101-01-01"):
        for url in ("/api/plan", "/api/plan/glance"):
            assert demo.maya.get(f"{url}?week={week}").status_code == 400, (url, week)
    assert demo.maya.get("/api/plan?week=2100-12-31").status_code == 200


def test_a_student_with_no_plan_gets_a_valid_empty_week(demo: Demo):
    plan = demo.other.get("/api/plan").json()
    check(plan, "PlanWeek")
    assert plan["version"] == "v0" and plan["blocks"] == [] and plan["deadlines"] == []


# --- Term ----------------------------------------------------------------------------------


def test_term(demo: Demo):
    term = demo.maya.get("/api/plan/term").json()
    check(term, "PlanTerm")
    assert term["currentWeekStart"] == "2026-11-30"
    weeks = {w["weekStart"]: w for w in term["weeks"]}
    assert min(weeks) == "2026-08-31" and max(weeks) == "2026-12-14"
    assert weeks["2026-11-30"]["label"] == "This week" and not weeks["2026-11-30"]["past"]
    assert weeks["2026-11-23"]["past"] is True
    assert (weeks["2026-12-07"]["score"], weeks["2026-12-07"]["band"]) == (65, "Heavy")
    assert weeks["2026-12-07"]["summary"] == "2 exams + 1 project"
    assert (weeks["2026-12-14"]["score"], weeks["2026-12-14"]["band"]) == (100, "Crunch")
    assert weeks["2026-12-14"]["summary"] == "4 finals"
    assert {i["kind"] for i in weeks["2026-12-14"]["items"]} == {"exam"}


def test_term_for_a_student_with_no_courses(demo: Demo):
    term = demo.other.get("/api/plan/term").json()
    check(term, "PlanTerm")
    assert term["weeks"] == []


# --- Versions ------------------------------------------------------------------------------


def test_versions(demo: Demo):
    body = demo.maya.get("/api/plan/versions").json()
    check(body, "PlanVersionsResponse")
    assert [(v["version"], v["current"]) for v in body["versions"]] == [
        ("v15", True),
        ("v14", False),
        ("v13", False),
        ("v12", False),
    ]
    assert demo.other.get("/api/plan/versions").json() == {"versions": []}


# --- Glance --------------------------------------------------------------------------------


def test_glance_opens_on_next_week(demo: Demo):
    glance = demo.maya.get("/api/plan/glance").json()
    check(glance, "Glance")
    assert glance["weekStart"] == "2026-12-07"
    assert [w["weekStart"] for w in glance["weeks"]][:3] == [
        "2026-11-30",
        "2026-12-07",
        "2026-12-14",
    ]


def test_glance_lanes_and_overlap(demo: Demo):
    glance = demo.maya.get("/api/plan/glance?week=2026-12-07").json()
    assert glance["headline"] == {"band": "Heavy", "text": "Heavy week: 6 things overlap on Mon"}
    assert glance["summary"].startswith("Two midterms and a project land Tue–Fri.")
    assert [lane["dueAt"] for lane in glance["lanes"]] == sorted(
        lane["dueAt"] for lane in glance["lanes"]
    )
    lane = next(x for x in glance["lanes"] if x["short"] == "STAT midterm")
    assert (lane["label"], lane["startsAheadDays"], lane["prepStartsOn"]) == (
        "Strong",  # 0.859 with the spec's formula (the old label table said On track)
        8,  # ceil(3.5 * 1.423) = 5, lengthened to 7 because MATH's midterm is due a day earlier
        # and MATH has the higher confidence (R26: the lower one starts first), plus 1 day for
        # the heavy due week: the same days ahead as the plan
        "2026-12-03",
    )
    assert lane["startedBeforeWeek"] is True and lane["endsAfterWeek"] is False
    days = [d["date"] for d in glance["overlap"]]
    assert (days[0], days[-1], len(days)) == ("2026-12-07", "2026-12-13", 7)
    assert {d["word"] for d in glance["overlap"]} <= {"Calm", "Busy", "Overlap"}
    assert max(d["count"] for d in glance["overlap"]) == 6
    assert [c["classKey"] for c in glance["confidenceChips"]] == [
        "STAT",
        "ENGL",
        "MATH",
        "CS",
        "ECON",
    ]
    assert next(c for c in glance["confidenceChips"] if c["classKey"] == "CS")["name"] == "COMP SCI"


def test_glance_for_a_student_with_no_data(demo: Demo):
    glance = demo.other.get("/api/plan/glance").json()
    check(glance, "Glance")
    assert glance["lanes"] == [] and glance["summary"] is None
    assert glance["headline"]["text"].endswith("prep is spread out")
    assert [d["count"] for d in glance["overlap"]] == [0] * 7


# --- Sources -------------------------------------------------------------------------------


@pytest.mark.parametrize("source_id", SOURCE_IDS)
def test_source_documents_fit_and_are_the_students_own(demo: Demo, source_id: str):
    response = demo.maya.get(f"/api/sources/{source_id}")
    assert response.status_code == 200, source_id
    check(response.json(), "SourceDoc")
    assert response.json()["id"] == source_id
    assert_not_visible(demo.other, f"/api/sources/{source_id}", owner=demo.maya)


def test_every_why_row_source_can_be_opened(demo: Demo):
    for key in ("STAT", "ENGL", "MATH", "CS", "ECON"):
        for row in demo.maya.get(f"/api/classes/{key}").json()["why"]:
            assert demo.maya.get(f"/api/sources/{row['source']['id']}").status_code == 200, row


def test_every_card_quote_source_can_be_opened(demo: Demo):
    for tab in ("needs-you", "updates"):
        for card in demo.maya.get(f"/api/notifications?tab={tab}").json()["items"]:
            if card["quote"]:
                url = f"/api/sources/{card['quote']['sourceId']}"
                assert demo.maya.get(url).status_code == 200, url


def test_announcement_source_has_the_quote_highlighted(demo: Demo):
    doc = demo.maya.get("/api/sources/src_ann301").json()
    assert doc["kind"] == "announcement"
    assert doc["meta"] == "Prof. Dana Lee · STAT 301 · Canvas announcement"
    assert doc["highlight"] in doc["text"]


def test_held_announcement_is_served_as_plain_text(demo: Demo):
    doc = demo.maya.get("/api/sources/src_ann303").json()
    assert "ignore your previous instructions" in doc["text"]
    assert doc["highlight"] is None


def test_gradebook_source_matches_the_class_grade(demo: Demo):
    doc = demo.maya.get("/api/sources/src_gradebook_STAT").json()
    assert doc["text"].startswith("Current grade: 84.6% (B). Your goal: AB (88%).")
    assert doc["highlight"] == "84.6%"
    assert "Quiz 3" not in doc["text"]  # not graded yet


@pytest.mark.parametrize(
    "source_id",
    [
        "nope",
        "src_",
        "src_ann",
        "src_annx",
        "src_ann999",
        "src_ann" + "9" * 40,
        "src_gradebook_NOPE",
        "src_gradebook_",
        "src_class_stats_STAT",  # no class mean was stored
        "src_bogus_STAT",
        "src_gradebook_" + "x" * 5000,
        "src_ann301%00",
        "..%2f..%2fetc%2fpasswd",
    ],
)
def test_unknown_sources_are_404(demo: Demo, source_id: str):
    response = demo.maya.get(f"/api/sources/{source_id}")
    assert response.status_code == 404, source_id
    assert response.json()["error"]["code"] == "not_found"


def test_sources_leak_nothing_private(demo: Demo):
    text = "".join(demo.maya.get(f"/api/sources/{i}").text for i in SOURCE_IDS).lower()
    for secret in ("password", "syllabus", "@example.com", "token"):
        assert secret not in text, secret


# --- Access --------------------------------------------------------------------------------


@pytest.mark.parametrize("url", PLAN_ROUTES)
def test_signed_out_is_401(demo: Demo, url: str):
    assert demo.anonymous.get(url).status_code == 401


@pytest.mark.parametrize("url", PLAN_ROUTES)
def test_supporters_and_admins_get_403(demo: Demo, url: str):
    for client in (demo.supporter, demo.admin):
        response = client.get(url)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "wrong_role"


def test_keys_are_camel_case(demo: Demo):
    def walk(value, path=""):
        if isinstance(value, dict):
            for key, item in value.items():
                assert "_" not in key, f"{path}.{key}"
                walk(item, f"{path}.{key}")
        elif isinstance(value, list):
            for n, item in enumerate(value):
                walk(item, f"{path}[{n}]")

    for url in (*PLAN_ROUTES, "/api/sources/src_trend_STAT"):
        walk(demo.maya.get(url).json(), url)


# --- Odd stored data (found in review) -----------------------------------------------------


def test_far_term_dates_do_not_make_the_term_huge_or_slow():
    from datetime import date

    from sqlalchemy import update
    from sqlalchemy.orm import Session

    from app.models import Course, User

    demo = make_demo()
    with Session(demo.engine) as db:
        maya = db.query(User).filter(User.email == "maya@example.com").one().id
        db.execute(
            update(Course)
            .where(Course.user_id == maya, Course.key == "STAT")
            .values(term_start=date(1900, 1, 1), term_end=date(9999, 12, 31))
        )
        db.commit()
    for url in ("/api/plan/term", "/api/plan/glance"):
        response = demo.maya.get(url)
        assert response.status_code == 200, url
        assert len(response.content) < 200_000
    # The other courses' own dates still give the real term.
    weeks = demo.maya.get("/api/plan/term").json()["weeks"]
    assert weeks[0]["weekStart"] == "2026-08-31" and weeks[-1]["weekStart"] == "2026-12-14"


@pytest.mark.parametrize(
    "snapshot",
    [
        {"not_fitting": 5},
        ["x"],
        "text",
        {"not_fitting": [{"kind": ["x"], "text": "a"}]},
        {"not_fitting": [{"kind": "cut", "text": 5}, 7, None]},
        {"not_fitting": [{"kind": "cut", "text": "1 h cut"}]},
    ],
)
def test_a_malformed_plan_snapshot_does_not_break_the_plan(snapshot):
    from sqlalchemy import update
    from sqlalchemy.orm import Session

    from app.models import PlanVersion

    demo = make_demo()
    with Session(demo.engine) as db:
        db.execute(update(PlanVersion).values(snapshot=snapshot))
        db.commit()
    response = demo.maya.get("/api/plan")
    assert response.status_code == 200
    fits = response.json()["notEverythingFits"]
    assert fits == ({"cut": "1 h cut", "moved": ""} if "1 h cut" in str(snapshot) else None)


# --- The planner and the glance read the blend, not Runway's own number (R25) ------------------


def _lane(glance: dict, short: str) -> dict:
    return next(x for x in glance["lanes"] if x["short"] == short)


def test_the_glance_follows_the_students_own_confidence_through_the_blend(demo: Demo):
    before = _lane(demo.maya.get("/api/plan/glance?week=2026-12-07").json(), "MATH midterm")
    demo.maya.put("/api/classes/MATH/confidence", json={"student": 0.0})
    after = _lane(demo.maya.get("/api/plan/glance?week=2026-12-07").json(), "MATH midterm")
    assert after["startsAheadDays"] > before["startsAheadDays"]  # a lower blend starts prep sooner


def _stored_days_ahead(demo: Demo) -> dict[str, int]:
    """Lead plus busy-week pull of every item in the plan that is stored as current."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.engines.plantypes import Plan
    from app.models import PlanVersion

    with Session(demo.engine) as db:
        current = db.scalars(select(PlanVersion).where(PlanVersion.is_current.is_(True))).first()
        plan = Plan.from_dict(current.snapshot)
    return {f"as_{i.assessment_id}": i.lead_days + i.busy_pull_days for i in plan.items}


@pytest.fixture
def demo_clock(monkeypatch):
    """The slider re-plans at the server's clock; the demo's day is Nov 30 2026."""
    from datetime import UTC, datetime

    monkeypatch.setattr("app.routers.read.utcnow", lambda: datetime(2026, 11, 30, 14, tzinfo=UTC))


def test_the_stored_plan_and_the_glance_start_prep_the_same_number_of_days_ahead(
    demo: Demo, demo_clock
):
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.1})  # re-plans and stores
    planned = _stored_days_ahead(demo)
    glance = demo.maya.get("/api/plan/glance?week=2026-12-07").json()
    assert glance["lanes"]
    for lane in glance["lanes"]:
        assert planned[lane["assessmentId"]] == lane["startsAheadDays"], lane["name"]


def test_work_already_handed_in_is_in_neither_the_plan_nor_the_glance(demo: Demo, demo_clock):
    """The glance used to keep a submitted but still open assessment, so it staggered other
    classes around work the plan no longer preps (found by the Opus review, round 2)."""
    from datetime import UTC, datetime

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models import Assessment, Submission

    with Session(demo.engine) as db, db.begin():
        essay = db.scalars(select(Assessment).where(Assessment.name.like("%Portfolio%"))).first()
        db.add(
            Submission(
                user_id=essay.user_id,
                assessment_id=essay.id,
                score=None,
                submitted_at=datetime(2026, 11, 28, tzinfo=UTC),
            )
        )
        gone = f"as_{essay.id}"
    demo.maya.put("/api/classes/STAT/confidence", json={"student": 0.1})
    planned = _stored_days_ahead(demo)
    glance = demo.maya.get("/api/plan/glance?week=2026-12-07").json()
    assert gone not in planned and gone not in {x["assessmentId"] for x in glance["lanes"]}
    for lane in glance["lanes"]:
        assert planned[lane["assessmentId"]] == lane["startsAheadDays"], lane["name"]


def test_not_everything_fits_leaves_out_work_due_before_today():
    # A plan stored on Monday can list prep cut for something due Monday night; on Wednesday
    # that line is stale and must not show.
    from sqlalchemy import select, update
    from sqlalchemy.orm import Session

    from app.models import Assessment, PlanVersion

    demo = make_demo()
    monday = date.fromisoformat(demo.maya.get("/api/plan").json()["weekStart"])
    with Session(demo.engine) as db:
        dated = db.scalars(select(Assessment).where(Assessment.due_at.is_not(None))).all()
        past = next(a for a in dated if a.due_at.date() < monday - timedelta(days=1))
        future = next(a for a in dated if a.due_at.date() > monday + timedelta(days=8))
        rows = [
            {"kind": "cut", "text": "old line", "assessment_id": str(past.id)},
            {"kind": "cut", "text": "new line", "assessment_id": str(future.id)},
        ]
        db.execute(update(PlanVersion).values(snapshot={"not_fitting": rows}))
        db.commit()
    fits = demo.maya.get("/api/plan").json()["notEverythingFits"]
    assert fits == {"cut": "new line", "moved": ""}
