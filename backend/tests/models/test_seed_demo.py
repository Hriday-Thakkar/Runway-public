"""The seed script loads the demo numbers, only once, and only into the demo student."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.passwords import verify_password
from app.db import Base, make_engine
from app.engines import grades, planner
from app.engines.plantypes import Assessment as PlannerAssessment
from app.engines.plantypes import CalendarEvent, Plan
from app.models import (
    Assessment,
    Course,
    DecisionCard,
    Device,
    Fact,
    PlanBlock,
    Share,
    Submission,
    User,
    ViewLogEntry,
    repo,
)
from scripts import seed_demo

DATA = json.loads(seed_demo.DEFAULT_DATA.read_text(encoding="utf-8"))
ENV = {"SEED_STUDENT_PASSWORD": "test-only-password"}
TZ = ZoneInfo("America/Chicago")


@pytest.fixture
def db():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def run(db, env=ENV, **kwargs) -> User:
    seed_demo.seed(db, DATA, env, **kwargs)
    db.commit()
    return db.scalar(select(User).where(User.email == "maya@example.com"))


def row_counts(db) -> dict[str, int]:
    return {
        name: db.scalar(select(func.count()).select_from(table))
        for name, table in Base.metadata.tables.items()
    }


def course_grade(db, user_id, course, extra=None) -> float:
    """The grade from the stored rows; `extra` replaces scores by assessment name."""
    assessments = repo.list_assessments(user_id, db, course.id)
    subs = repo.list_submissions(user_id, db, [a.id for a in assessments])
    scores = {s.assessment_id: s.score for s in subs}
    for a in assessments:
        if extra and a.name in extra:
            scores[a.id] = extra[a.name]
    groups = [
        grades.AssignmentGroup(
            g.name,
            g.weight_pct,
            tuple(
                grades.GradedItem(scores.get(a.id), a.points_possible)
                for a in assessments
                if a.group_id == g.id
            ),
        )
        for g in repo.list_assignment_groups(user_id, db, course.id)
    ]
    return grades.course_grade(groups).percent


NEW_CONFIDENCE = {
    "STAT": (0.859, "Strong"),
    "ENGL": (0.785, "On track"),
    "MATH": (0.913, "Strong"),
    "CS": (0.853, "Strong"),
    "ECON": (0.871, "Strong"),
}


def test_loads_the_demo_numbers(db):
    maya = run(db)
    assert (maya.name, maya.role, maya.year) == ("Maya Okafor", "student", "Junior")

    courses = {c.key: c for c in repo.list_courses(maya.id, db)}
    assert [c.code for c in courses.values()] == [c["code"] for c in DATA["classes"]]
    for info in DATA["classes"]:
        course = courses[info["key"]]
        assert course_grade(db, maya.id, course) == info["grade"]
        snapshot = repo.latest_confidence(maya.id, db, course.id)
        # Scored from the seeded grades by the real pipeline code (docs/confidence-spec.md). These
        # differ from the old numbers in demo-data.json on purpose: the seeded scores are flat
        # within a class, so there is no falling trend and no feedback for the formula to react to.
        assert (snapshot.value, snapshot.label) == NEW_CONFIDENCE[info["key"]]
        assert snapshot.reasons and snapshot.config_version and snapshot.signals["values"]

        upcoming = {a.name: a for a in repo.list_assessments(maya.id, db, course.id)}
        next_due = upcoming[info["next"]["item"]].due_at.astimezone(TZ)
        assert next_due == datetime.fromisoformat(info["next"]["due"]).replace(tzinfo=TZ)

    names = {a.name for a in repo.list_assessments(maya.id, db)}
    for item in DATA["assessments"]:
        assert any(item["name"].endswith(f" {name}") for name in names), item["name"]


def test_quiz_3_is_ungraded_and_gives_the_class_page_grade(db):
    maya = run(db)
    stat = repo.get_course_by_key(maya.id, db, "STAT")
    after = course_grade(db, maya.id, stat, {"Quiz 3": 12.5})
    assert round(after, 1) == DATA["stat301AfterQuiz3"]["canvasGrade"]
    for letter, needed in DATA["stat301AfterQuiz3"]["finalNeeded"].items():
        result = grades.grade_needed_for_letter(84.6, 0.30, grades.Letter(letter))
        assert round(result.needed, 1) == needed


def test_midterm_keeps_the_date_canvas_still_shows(db):
    maya = run(db)
    midterm = db.scalar(select(Assessment).where(Assessment.canvas_id == 77))
    assert midterm.user_id == maya.id
    assert midterm.due_at.astimezone(TZ).day == 11
    assert midterm.canvas_due_at == midterm.moved_from
    assert midterm.moved_from.astimezone(TZ).day == 9


def test_habits_match_the_demo(db):
    run(db)
    due = {a.id: a.due_at for a in db.scalars(select(Assessment))}
    early = [
        (due[s.assessment_id] - s.submitted_at).total_seconds() / 86400
        for s in db.scalars(select(Submission))
    ]
    on_time = sum(days >= 0 for days in early) / len(early)
    assert round(on_time * 100) == DATA["thisWeek"]["onTimePct"]
    assert round(sum(early) / len(early), 1) == DATA["thisWeek"]["avgDaysEarly"]


def test_plans_hold_the_demo_week(db):
    maya = run(db)
    versions = repo.list_plan_versions(maya.id, db)
    assert [v.version_no for v in versions] == [15, 14, 13, 12]
    assert repo.current_plan_version(maya.id, db).version_no == 15

    for version in versions[:2]:
        plan = Plan.from_dict(version.snapshot)
        rows = repo.list_plan_blocks(maya.id, db, version.id)
        assert [(r.block_key, r.starts_at, r.ends_at) for r in rows] == [
            (b.id, b.start, b.end) for b in plan.blocks
        ]
        assert sum(b.minutes for b in plan.blocks) == DATA["thisWeek"]["totalHours"] * 60

    current = Plan.from_dict(versions[0].snapshot)
    days = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    for index, day in enumerate(days):
        minutes = sum(b.minutes for b in current.blocks if b.start.weekday() == index)
        assert minutes == DATA["thisWeek"]["hoursByDay"][day] * 60
    # v14 differs from v15 by two STAT blocks and one CS block.
    earlier = Plan.from_dict(versions[1].snapshot)
    moved = set(current.blocks) - set(earlier.blocks)
    assert sorted(b.class_key for b in moved if b.start != earlier.block(b.id).start) == [
        "CS",
        "STAT",
        "STAT",
    ]


@pytest.mark.parametrize("version_no", [14, 15])
def test_plan_snapshots_break_no_planner_rule_but_one(db, version_no):
    """The demo has one 3 hour block; the planner itself never makes one over 2.5 hours."""
    maya = run(db)
    plan = Plan.from_dict(repo.get_plan_version(maya.id, db, version_no).snapshot)
    monday = {"Mon": 30, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
    events = [
        CalendarEvent(
            f"ev_{n}",
            e["title"],
            datetime(2026, 12, monday[e["day"]], e["start"], tzinfo=TZ),
            datetime(2026, 12, monday[e["day"]], e["end"], tzinfo=TZ),
        )
        for n, e in enumerate(DATA["thisWeek"]["calendar"])
    ]
    problems = planner.plan_violations(
        plan,
        assessments=[
            PlannerAssessment(i.assessment_id, i.class_key, i.title, i.kind, i.due, i.minutes)
            for i in plan.items
        ],
        events=events,
        now=datetime(2026, 11, 30, 9, 12, tzinfo=TZ),
    )
    assert len(problems) == 1 and problems[0].endswith("lasts 180 minutes")


def test_cards_match_the_notifications(db):
    maya = run(db)
    cards = repo.list_cards(maya.id, db)
    assert sorted(c.kind for c in cards) == ["change", "held", "question", "update", "update"]
    notes = DATA["notifications"]
    assert {c.title for c in cards} == {n["title"] for n in notes["needsYou"] + notes["updates"]}
    change = next(c for c in cards if c.kind == "change")
    assert (change.state, change.plan_from, change.plan_to) == ("applied", 14, 15)
    assert change.quote_text == notes["needsYou"][0]["quote"]
    question = next(c for c in cards if c.kind == "question")
    assert (question.state, question.certainty) == ("open", 0.48)
    for card in cards:
        if card.fact_id:
            assert db.get(Fact, card.fact_id).user_id == maya.id


def test_running_again_changes_nothing(db):
    run(db)
    before = row_counts(db)
    run(db)
    assert row_counts(db) == before
    run(db, {})  # no password is needed once the account exists
    assert row_counts(db) == before


def test_reset_reloads_and_keeps_the_account_and_devices(db):
    maya = run(db)
    db.add(Device(user_id=maya.id, name="Laptop", token_hash="hash"))
    db.scalar(select(DecisionCard).where(DecisionCard.kind == "question")).state = "answered"
    db.commit()
    before, old_hash, old_id = row_counts(db), maya.password_hash, maya.id

    maya = run(db, {}, reset=True)
    assert row_counts(db) == before
    assert (maya.id, maya.password_hash) == (old_id, old_hash)
    assert db.scalar(select(DecisionCard).where(DecisionCard.kind == "question")).state == "open"


def test_another_students_data_is_not_touched_or_linked(db):
    other = User(email="other@example.com", name="Other Student")
    db.add(other)
    db.flush()
    course = Course(
        user_id=other.id,
        canvas_course_id=4411,
        key="STAT",
        code="STAT 301",
        name="Statistics",
        color_key="class-stat",
    )
    db.add(course)
    db.commit()

    run(db)
    maya = run(db, reset=True)
    assert [c.id for c in repo.list_courses(other.id, db)] == [course.id]
    assert repo.list_cards(other.id, db) == []
    owner = {c.id: c.user_id for c in db.scalars(select(Course))}
    for model in (PlanBlock, DecisionCard):
        for row in db.scalars(select(model)):
            assert row.user_id == maya.id
            assert row.course_id is None or owner[row.course_id] == maya.id


def test_password_is_hashed(db):
    maya = run(db)
    assert ENV["SEED_STUDENT_PASSWORD"] not in maya.password_hash
    assert verify_password(maya.password_hash, ENV["SEED_STUDENT_PASSWORD"])
    assert not verify_password(maya.password_hash, "wrong-password")
    assert not verify_password("not-a-hash", "anything")


@pytest.mark.parametrize("env", [{}, {"SEED_STUDENT_PASSWORD": "short"}])
def test_needs_a_usable_password(db, env):
    with pytest.raises(seed_demo.SeedError):
        seed_demo.seed(db, DATA, env)
    assert db.scalar(select(func.count()).select_from(User)) == 0


def test_supporter_and_admin_only_with_their_passwords(db):
    run(db)
    assert [u.role for u in db.scalars(select(User))] == ["student"]
    run(db, {"SEED_SUPPORTER_PASSWORD": "test-only-2", "SEED_ADMIN_PASSWORD": "test-only-3"})
    roles = {u.email: u.role for u in db.scalars(select(User))}
    assert roles == {
        "maya@example.com": "student",
        "supporter@example.com": "supporter",
        "admin@example.com": "admin",
    }


@pytest.mark.parametrize("name, role", [("Someone Else", "student"), ("Maya Okafor", "admin")])
def test_refuses_to_take_over_another_account(db, name, role):
    db.add(User(email="maya@example.com", name=name, role=role))
    db.commit()
    with pytest.raises(seed_demo.SeedError):
        seed_demo.seed(db, DATA, ENV, reset=True)
    assert db.scalar(select(func.count()).select_from(Course)) == 0


def test_command_line(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path}/seed.db"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("SEED_STUDENT_PASSWORD", "test-only-password")

    assert seed_demo.main([]) == 1  # no tables yet
    assert "alembic upgrade head" in capsys.readouterr().err

    engine = make_engine(url)
    Base.metadata.create_all(engine)
    assert seed_demo.main([]) == 0
    assert seed_demo.main(["--data", str(tmp_path / "missing.json")]) == 1
    output = capsys.readouterr()
    assert "test-only-password" not in output.out + output.err
    engine.dispose()


def test_the_demo_supporter_already_sees_maya(db):
    """B2: the seeded share gives Settings a supporter and a view log, and Kelly a student."""
    env = ENV | {"SEED_SUPPORTER_PASSWORD": "test-only-2"}
    run(db, env)
    run(db, env)  # again: no second share
    shares = db.scalars(select(Share)).all()
    assert [(s.relationship, s.scopes, s.status) for s in shares] == [
        ("Advisor", ["status", "schedule"], "active")
    ]
    events = sorted(e.event for e in db.scalars(select(ViewLogEntry)))
    assert events == ["accepted", "viewed", "viewed"]


def test_no_share_without_a_supporter_account(db):
    run(db)
    assert db.scalars(select(Share)).all() == []
