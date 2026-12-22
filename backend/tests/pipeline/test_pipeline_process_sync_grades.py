"""process_sync and grades: a new grade gives a confidence snapshot; a new label, a re-plan."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.engines.confidence import CONFIG, label_for
from app.models import (
    Assessment,
    AssignmentGroup,
    ConfidenceSnapshot,
    Course,
    DecisionCard,
    PlanVersion,
    Submission,
    Sync,
    User,
    repo,
)
from tests.pipeline.world import (
    NOW,
    add_change,
    chicago,
    counts,
    current_version,
    make_student,
    run,
    sync_row,
    table,
    utc,
)

# STAT after Quiz 3, rebuilt from the README's demo numbers: ten items worth 100 points each, the
# newest (Quiz 3) at 62.5% with a class mean of 40.5%, a pooled grade of 84.5 and a trend of +2.5.
PERCENTS = [83, 83, 83, 83, 83, 86, 83, 99.25, 99.25, 62.5]


def demo_grades(engine, world, *, with_quiz3: bool = True) -> int:
    """Replace STAT's assessments with ten graded items; return the newest item's submission id."""
    with Session(engine) as db, db.begin():
        for a in list(repo.list_assessments(world.user_id, db, world.stat)):
            db.delete(a)
        db.flush()
        group = (
            db.query(AssignmentGroup).filter_by(user_id=world.user_id, course_id=world.stat).first()
        )
        group.weight_pct = 100.0
        last = None
        count = len(PERCENTS) if with_quiz3 else len(PERCENTS) - 1
        for i, pct in enumerate(PERCENTS[:count]):
            a = Assessment(
                user_id=world.user_id,
                course_id=world.stat,
                group_id=group.id,
                canvas_id=500 + i,
                name=f"Item {i + 1}" if i < 9 else "Quiz 3",
                type="quiz",
                due_at=chicago("2026-10-01T23:59"),
                canvas_due_at=chicago("2026-10-01T23:59"),
                points_possible=100.0,
            )
            db.add(a)
            db.flush()
            sub = Submission(
                user_id=world.user_id,
                assessment_id=a.id,
                score=pct,
                graded_at=utc(f"2026-10-{i + 1:02d}T12:00"),
                class_mean=40.5 if i == 9 else None,
            )
            db.add(sub)
            db.flush()
            last = sub.id
        db.add(  # something still to prepare for, so the plan has STAT blocks
            Assessment(
                user_id=world.user_id,
                course_id=world.stat,
                group_id=group.id,
                canvas_id=599,
                name="Midterm 2",
                type="exam",
                due_at=chicago("2026-12-09T11:00"),
                canvas_due_at=chicago("2026-12-09T11:00"),
                points_possible=100.0,
            )
        )
        return last


def snapshots(engine, world):
    return [
        s for s in table(engine, world.user_id, ConfidenceSnapshot) if s.course_id == world.stat
    ]


def test_a_posted_grade_adds_a_confidence_snapshot_with_its_signals(engine, kit):
    world = make_student(engine)
    sub = demo_grades(engine, world)
    with Session(engine) as db, db.begin():
        db.add(
            ConfidenceSnapshot(
                user_id=world.user_id,
                course_id=world.stat,
                value=0.82,
                label="On track",
                runway_value=0.82,
                reasons=[],
                config_version=CONFIG.version,
                created_at=utc("2026-11-29T12:00"),
            )
        )
    add_change(engine, world, "grade_posted", "submission", sub)
    gw, provider = kit.gateway()  # grades need no model
    run(engine, world, gw)

    old, new = snapshots(engine, world)
    assert old.value == 0.82
    assert new.label == "On track"
    # the value now comes from the spec's formula (docs/confidence-spec.md), not the old demo number
    assert 0.70 <= new.value <= 0.85 and new.label == label_for(new.value)
    assert new.runway_value == new.value and new.student_value is None
    assert any(r["text"].startswith("Grade is") for r in new.reasons)
    # the snapshot is reproducible and explainable (R16)
    assert new.config_version == CONFIG.version and new.sync_id == world.sync_id
    assert new.signals["values"]["L"] is not None and new.signals["values"]["V"] is None
    assert "V" in new.signals["dropped"] and new.signals["target_defaulted"] is False
    assert provider.calls == []  # no model for numbers
    # the label did not change, so there is no card; but lead time follows the number (R25, R27),
    # so the plan was re-planned quietly with the new planning confidence
    assert table(engine, world.user_id, DecisionCard) == []
    versions = table(engine, world.user_id, PlanVersion)
    assert len(versions) == 2 and versions[-1].reason == "Your grades moved your confidence"
    assert sync_row(engine, world).status == "done"


def test_the_same_grade_in_a_later_sync_adds_no_second_snapshot(engine, kit):
    world = make_student(engine)
    sub = demo_grades(engine, world)
    add_change(engine, world, "grade_posted", "submission", sub)
    gw, _ = kit.gateway()
    run(engine, world, gw)
    assert len(snapshots(engine, world)) == 1

    with Session(engine) as db, db.begin():
        later = Sync(user_id=world.user_id, payload_hash="q" * 64, status="queued")
        db.add(later)
        db.flush()
        later_id = later.id
    add_change_for(engine, world, later_id, sub)
    run(engine, world, gw, sync_id=later_id)
    assert len(snapshots(engine, world)) == 1


def add_change_for(engine, world, sync_id, submission_id):
    from app.models import Change

    with Session(engine) as db, db.begin():
        db.add(
            Change(
                user_id=world.user_id,
                sync_id=sync_id,
                kind="grade_posted",
                entity_type="submission",
                entity_id=submission_id,
            )
        )


def test_a_changed_label_replans_and_says_so_in_an_update_card(engine, kit):
    world = make_student(engine, baseline=False)
    sub = demo_grades(engine, world)
    with Session(engine) as db, db.begin():
        db.add(
            ConfidenceSnapshot(
                user_id=world.user_id,
                course_id=world.stat,
                value=0.92,
                label="Strong",
                runway_value=0.92,
                reasons=[],
                config_version=CONFIG.version,
                created_at=utc("2026-11-29T12:00"),
            )
        )
    from app.pipeline.store import ensure_baseline

    ensure_baseline(engine, world.user_id, now=NOW)  # planned while STAT was Strong
    add_change(engine, world, "grade_posted", "submission", sub)
    # STAT now reads On track, so its lead times grow; the agent re-plans
    gw, _ = kit.gateway(*kit.agent_flow())
    run(engine, world, gw)

    assert snapshots(engine, world)[-1].label == "On track"
    (card,) = table(engine, world.user_id, DecisionCard)
    assert (card.kind, card.state) == ("update", "applied")
    assert card.title == "STAT 301 is now On track"
    assert (card.plan_from, card.plan_to) == (1, 2)
    assert current_version(engine, world.user_id).version_no == 2
    assert card.effects[-1] == "Plan: v1 → v2"


def test_a_course_with_no_goal_uses_the_default_target_and_says_so(engine, kit):
    world = make_student(engine)
    sub = demo_grades(engine, world)
    with Session(engine) as db, db.begin():
        db.get(Course, world.stat).goal_pct = None
    add_change(engine, world, "grade_posted", "submission", sub)
    gw, _ = kit.gateway()
    run(engine, world, gw)
    (snap,) = snapshots(engine, world)
    assert snap.signals["target_defaulted"] is True and snap.signals["target_pct"] == 90
    assert any("not set a target" in r["text"] for r in snap.reasons)
    assert sync_row(engine, world).status == "done"


def test_a_grade_change_that_names_a_missing_row_is_skipped_and_the_classes_are_still_scored(
    engine, kit
):
    world = make_student(engine)
    add_change(engine, world, "grade_posted", "submission", 987654)
    add_change(engine, world, "grade_posted", "mystery", 1)
    before = counts(engine, world.user_id)
    gw, _ = kit.gateway()
    run(engine, world, gw)
    assert sync_row(engine, world).status == "done"
    # every class is scored after every sync (R1); the missing rows changed nothing else
    assert counts(engine, world.user_id)["confidence_snapshots"] == 2
    assert counts(engine, world.user_id)["decision_cards"] == before["decision_cards"]


def test_a_grade_on_an_assessment_change_is_read_too(engine, kit):
    world = make_student(engine)
    demo_grades(engine, world)
    with Session(engine) as db:
        first = repo.list_assessments(world.user_id, db, world.stat)[0].id
    add_change(engine, world, "grade_posted", "assessment", first)
    gw, _ = kit.gateway()
    run(engine, world, gw)
    assert len(snapshots(engine, world)) == 1


def test_another_students_submission_id_is_not_followed(engine, kit):
    a = make_student(engine, "a@example.com")
    b = make_student(engine, "b@example.com")
    demo_grades(engine, b)
    with Session(engine) as db:
        b_sub = db.query(Submission).filter_by(user_id=b.user_id).first().id
    add_change(engine, a, "grade_posted", "submission", b_sub)  # A's sync names B's row
    gw, _ = kit.gateway()
    run(engine, a, gw)
    mine = table(engine, a.user_id, ConfidenceSnapshot)
    assert len(mine) == 2 and all(s.sync_id == a.sync_id for s in mine)  # A's own classes only
    assert {s.user_id for s in mine} == {a.user_id}
    assert table(engine, b.user_id, ConfidenceSnapshot) == []  # A's sync wrote nothing for B


def test_the_confidence_step_reads_a_students_own_value_from_the_last_snapshot(engine, kit):
    world = make_student(engine)
    sub = demo_grades(engine, world)
    with Session(engine) as db, db.begin():
        db.add(
            ConfidenceSnapshot(
                user_id=world.user_id,
                course_id=world.stat,
                value=0.83,
                label="On track",
                runway_value=0.8,
                student_value=0.86,
                reasons=[],
                config_version=CONFIG.version,
                created_at=utc("2026-11-29T12:00"),
            )
        )
    add_change(engine, world, "grade_posted", "submission", sub)
    gw, _ = kit.gateway()
    run(engine, world, gw)
    new = snapshots(engine, world)[-1]
    assert new.student_value == pytest.approx(0.86)  # carried
    assert new.value == pytest.approx(round((new.runway_value + 0.86) / 2, 2), abs=0.011)


def test_users_timezone_and_other_columns_are_untouched_by_the_job(engine, kit):
    world = make_student(engine)
    sub = demo_grades(engine, world)
    add_change(engine, world, "grade_posted", "submission", sub)
    gw, _ = kit.gateway()
    run(engine, world, gw)
    with Session(engine) as db:
        user = db.get(User, world.user_id)
        assert (user.timezone, user.autonomy) == ("America/Chicago", "do_and_tell")


def test_an_extra_credit_grade_does_not_fail_the_sync_or_the_re_plan(engine, kit):
    """2 of 1 point is 200%, past the confidence engine's 150. It used to raise ValueError, which
    failed the whole sync (the announcement in it stayed unread) and the agent's get_confidence
    tool (so a re-plan touching the course could not commit)."""
    from app.models import Announcement, DecisionCard
    from tests.pipeline.world import add_announcement, change, extraction

    world = make_student(engine)
    with Session(engine) as db, db.begin():
        bonus = Assessment(
            user_id=world.user_id,
            course_id=world.stat,
            canvas_id=900,
            name="Bonus survey",
            type="other",
            due_at=chicago("2026-11-25T23:59"),
            canvas_due_at=chicago("2026-11-25T23:59"),
            points_possible=1.0,
        )
        db.add(bonus)
        db.flush()
        sub = Submission(
            user_id=world.user_id,
            assessment_id=bonus.id,
            score=2.0,
            graded_at=utc("2026-11-29T12:00"),
        )
        db.add(sub)
        db.flush()
        sub_id = sub.id
    add_change(engine, world, "grade_posted", "submission", sub_id)
    ann = add_announcement(engine, world, sync_id=world.sync_id)
    before = current_version(engine, world.user_id)
    gw, _ = kit.gateway(
        extraction(change()),
        [kit.call("get_confidence", course_id=str(world.stat))],
        *kit.agent_flow(),
    )
    run(engine, world, gw)

    assert sync_row(engine, world).status == "done"
    (snap,) = snapshots(engine, world)  # confidence was computed
    assert not any("Bonus survey" in r["text"] for r in snap.reasons)  # no made-up percent shown
    with Session(engine) as db:
        assert db.get(Announcement, ann).state == "processed"
    (card,) = [c for c in table(engine, world.user_id, DecisionCard) if c.kind == "change"]
    assert card.plan_to == before.version_no + 1  # the re-plan committed
