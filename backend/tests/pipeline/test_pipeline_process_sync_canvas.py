"""process_sync when Canvas itself moved a due date (`due_moved`), and the baseline race."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Assessment, DecisionCard, Fact, PlanBlock, PlanVersion, repo
from app.pipeline import store as store_module
from app.pipeline.store import ensure_baseline
from tests.pipeline.world import (
    NOW,
    add_change,
    chicago,
    counts,
    current_version,
    get,
    make_student,
    run,
    sync_row,
    table,
)


def canvas_moves(engine, world, assessment_id, due):
    """What ingest stores when Canvas reports a new date: both columns follow Canvas."""
    with Session(engine) as db, db.begin():
        row = repo.get_owned(world.user_id, db, Assessment, assessment_id)
        row.due_at = due
        row.canvas_due_at = due
    add_change(engine, world, "due_moved", "assessment", assessment_id)


def test_a_due_date_canvas_moved_replans_and_says_so(engine, kit):
    world = make_student(engine)
    before = current_version(engine, world.user_id)
    canvas_moves(engine, world, world.mt2, chicago("2026-12-11T11:00"))
    gw, provider = kit.gateway(*kit.agent_flow())  # only the planning agent: nothing to extract
    run(engine, world, gw)

    after = current_version(engine, world.user_id)
    assert after.version_no == before.version_no + 1
    blocks = [b for b in table(engine, world.user_id, PlanBlock) if b.plan_version_id == after.id]
    mt2 = [b for b in blocks if b.assessment_id == world.mt2]
    assert mt2 and all(b.ends_at <= chicago("2026-12-11T11:00") for b in mt2)
    from app.engines.plantypes import Plan

    planned = {i.assessment_id: i for i in Plan.from_dict(after.snapshot).items}
    assert planned[str(world.mt2)].due == chicago("2026-12-11T11:00")  # the plan knows the new date
    (card,) = table(engine, world.user_id, DecisionCard)
    assert (card.kind, card.state) == ("update", "applied")
    assert card.title == "STAT 301: a due date changed in Canvas"
    assert (card.plan_from, card.plan_to) == (before.version_no, after.version_no)
    assert card.effects[-1] == f"Plan: v{before.version_no} → v{after.version_no}"
    assert table(engine, world.user_id, Fact) == []  # Canvas's own change is not an AI fact
    assert len(provider.calls) > 0
    assert sync_row(engine, world).status == "done"


def test_a_moved_date_that_changes_nothing_in_the_plan_writes_no_card(engine, kit):
    world = make_student(engine)
    # The baseline plan was built before any class had a confidence. Score the classes and settle
    # the plan on those values first, so that nothing is left to change when the date "moves".
    from app.pipeline.confidence_step import compute_course_confidence, save_snapshot

    with Session(engine) as db, db.begin():
        for course in repo.list_courses(world.user_id, db):
            result, _ = compute_course_confidence(world.user_id, db, course, now=NOW)
            save_snapshot(world.user_id, db, course, result, NOW)
        store_module.replan_for_confidence_change(db, world.user_id, now=NOW, reason="settle")
    before = counts(engine, world.user_id)
    add_change(engine, world, "due_moved", "assessment", world.mt2)  # nothing actually changed
    gw, _ = kit.gateway(*kit.agent_flow())
    run(engine, world, gw)
    after = counts(engine, world.user_id)
    assert table(engine, world.user_id, DecisionCard) == []
    assert after["plan_versions"] == before["plan_versions"]
    assert sync_row(engine, world).status == "done"


def test_two_moved_dates_in_two_courses_are_one_replan_and_one_card_each(engine, kit):
    world = make_student(engine)
    before = current_version(engine, world.user_id)
    canvas_moves(engine, world, world.mt2, chicago("2026-12-11T11:00"))
    canvas_moves(engine, world, world.quiz8, chicago("2026-12-06T23:59"))
    gw, _ = kit.gateway(*kit.agent_flow())
    run(engine, world, gw)
    assert current_version(engine, world.user_id).version_no == before.version_no + 1
    cards = table(engine, world.user_id, DecisionCard)
    assert {c.title for c in cards} == {
        "STAT 301: a due date changed in Canvas",
        "ECON 101: a due date changed in Canvas",
    }
    assert {(c.plan_from, c.plan_to) for c in cards} == {(before.version_no, before.version_no + 1)}


def test_a_moved_date_whose_assessment_cannot_be_found_still_replans_without_a_course(engine, kit):
    world = make_student(engine)
    with Session(engine) as db, db.begin():
        row = repo.get_owned(world.user_id, db, Assessment, world.mt2)
        row.due_at = chicago("2026-12-11T11:00")
    add_change(engine, world, "due_moved", "mystery", 1)  # ingest named something we cannot read
    gw, _ = kit.gateway(*kit.agent_flow())
    run(engine, world, gw)
    (card,) = table(engine, world.user_id, DecisionCard)
    assert card.title == "A due date changed in Canvas"
    assert card.course_id is None


def test_another_students_assessment_id_in_a_moved_date_is_not_followed(engine, kit):
    a = make_student(engine, "a@example.com")
    b = make_student(engine, "b@example.com")
    b_before = counts(engine, b.user_id)
    add_change(engine, a, "due_moved", "assessment", b.mt2)  # A's sync names B's row
    gw, _ = kit.gateway(*kit.agent_flow())
    run(engine, a, gw)
    assert counts(engine, b.user_id) == b_before
    assert get(engine, b.user_id, Assessment, b.mt2).due_at == chicago("2026-12-09T11:00")
    assert all(c.course_id != b.stat for c in table(engine, a.user_id, DecisionCard))


def test_a_moved_date_and_an_announcement_in_one_sync_both_land_in_order(engine, kit):
    from tests.pipeline.world import add_announcement, change, extraction

    world = make_student(engine)
    canvas_moves(engine, world, world.quiz8, chicago("2026-12-06T23:59"))
    add_announcement(engine, world, sync_id=world.sync_id)
    # the Canvas replan first, then the extractor, then the agent for the announcement
    gw, _ = kit.gateway(*kit.agent_flow(), extraction(change()), *kit.agent_flow())
    run(engine, world, gw)
    versions = table(engine, world.user_id, PlanVersion)
    assert [v.version_no for v in versions][-1] == 3
    assert [v.is_current for v in versions].count(True) == 1
    assert get(engine, world.user_id, Assessment, world.mt2).due_at == chicago("2026-12-11T11:00")
    assert {c.kind for c in table(engine, world.user_id, DecisionCard)} == {"update", "change"}


# --- two first syncs at once --------------------------------------------------------------------


def test_the_loser_of_a_baseline_race_reads_the_winners_plan(engine, monkeypatch):
    world = make_student(engine)  # the winner has already saved v1
    winner = current_version(engine, world.user_id)

    def lost(*args, **kwargs):
        raise IntegrityError("insert", {}, Exception("duplicate version_no 1"))

    monkeypatch.setattr(store_module, "_ensure_baseline", lost)
    view = ensure_baseline(engine, world.user_id, now=NOW)
    assert view.version_id == f"v{winner.version_no}"


def test_a_baseline_error_with_no_plan_saved_is_not_hidden(engine, monkeypatch):
    world = make_student(engine, baseline=False)

    def broken(*args, **kwargs):
        raise IntegrityError("insert", {}, Exception("something else"))

    monkeypatch.setattr(store_module, "_ensure_baseline", broken)
    with pytest.raises(IntegrityError):
        ensure_baseline(engine, world.user_id, now=NOW)
