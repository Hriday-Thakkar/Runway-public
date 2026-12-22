"""process_sync, the path where Runway acts: a clear change moves a date and the plan."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.agents.types import StaleVersionError
from app.ai.llm import ErrorKind, LLMError
from app.models import (
    AgentRun,
    Announcement,
    Assessment,
    DecisionCard,
    Fact,
    PlanBlock,
    PlanVersion,
    User,
    repo,
)
from app.pipeline.store import DbAgentStore
from tests.pipeline.world import (
    NOW,
    QUOTE,
    add_announcement,
    change,
    chicago,
    counts,
    current_version,
    extraction,
    get,
    make_student,
    run,
    steps_of,
    sync_row,
    table,
    utc,
)


@pytest.fixture(autouse=True)
def no_confidence_replan(monkeypatch):
    """These tests are about announcements. Their plan was built before any confidence number
    existed, which is the state of every existing user's plan on the first sync after deploy.
    The re-plan that follows a class's first number is tested in test_pipeline_confidence.py."""
    monkeypatch.setattr("app.pipeline.process._replan_quietly", lambda job: None)


def _moved(engine, world):
    """Run the demo story; return the objects the assertions read."""
    ann = add_announcement(engine, world, sync_id=world.sync_id)
    return ann


def test_a_clear_move_changes_the_date_the_plan_and_writes_the_card(engine, kit):
    world = make_student(engine)
    ann = _moved(engine, world)
    before = current_version(engine, world.user_id)
    gw, provider = kit.gateway(extraction(change()), *kit.agent_flow())

    run(engine, world, gw)

    # the date moved, and the old one is kept
    mt2 = get(engine, world.user_id, Assessment, world.mt2)
    assert mt2.due_at == chicago("2026-12-11T11:00")
    assert mt2.moved_from == chicago("2026-12-09T11:00")
    # Canvas's own date is untouched, so the next sync does not undo the move (gap B1)
    assert mt2.canvas_due_at == chicago("2026-12-09T11:00")
    # one verified fact with the exact quote
    (fact,) = table(engine, world.user_id, Fact)
    assert (fact.kind, fact.status, fact.verified) == ("date_change", "active", True)
    assert fact.quote == QUOTE
    assert fact.assessment_id == world.mt2
    assert (fact.source_type, fact.source_id) == ("announcement", ann)
    assert fact.value["item"] == "STAT 301 Midterm 2"
    assert fact.value["from"] == "2026-12-09T11:00:00-06:00"
    assert fact.value["to"] == "2026-12-11T11:00:00-06:00"
    # a new plan version, current, one number up
    after = current_version(engine, world.user_id)
    assert after.version_no == before.version_no + 1
    versions = table(engine, world.user_id, PlanVersion)
    assert [v.is_current for v in versions].count(True) == 1
    # one change card that matches the stored rows (nothing hard-coded)
    (card,) = table(engine, world.user_id, DecisionCard)
    assert (card.kind, card.state) == ("change", "applied")
    assert card.title == "Midterm 2 moved: Wed Dec 9 → Fri Dec 11"
    assert card.effects[0] == "Exam date: Dec 9 → Dec 11"
    assert card.effects[-1] == f"Plan: v{before.version_no} → v{after.version_no}"
    assert (card.plan_from, card.plan_to) == (before.version_no, after.version_no)
    assert card.quote_text == QUOTE
    assert card.source_ref == "src_ann301"
    assert card.source_label == "Prof. Dana Lee · STAT 301 · Canvas announcement"
    assert card.fact_id == fact.id
    assert card.explanation_state == "ai" and card.numbers_checked
    assert card.changed and "STAT" in card.changed
    # announcement processed, sync done
    assert get(engine, world.user_id, Announcement, ann).state == "processed"
    assert sync_row(engine, world).status == "done"
    assert provider.calls  # the model was used (extractor and agent)


def test_an_explanation_with_an_unchecked_number_becomes_a_basic_update(engine, kit):
    """The number guard blanks text that quotes a number no tool returned (S2); the card must not
    claim to be AI-written then."""
    world = make_student(engine)
    _moved(engine, world)
    gw, _ = kit.gateway(
        extraction(change()), *kit.agent_flow(text="I moved 7000 study blocks for you.")
    )
    run(engine, world, gw)
    (card,) = table(engine, world.user_id, DecisionCard)
    assert card.explanation_state == "basic"
    assert card.explanation_text is None
    assert card.numbers_checked is False
    assert card.plan_to == 2  # the plan itself was still re-made
    assert "7000" not in str(card.changed) + str(card.effects)


def test_the_plan_blocks_follow_the_new_date(engine, kit):
    world = make_student(engine)
    _moved(engine, world)
    gw, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    run(engine, world, gw)

    version = current_version(engine, world.user_id)
    blocks = [b for b in table(engine, world.user_id, PlanBlock) if b.plan_version_id == version.id]
    mt2_blocks = [b for b in blocks if b.assessment_id == world.mt2]
    assert mt2_blocks
    new_due = chicago("2026-12-11T11:00")
    assert all(b.ends_at <= new_due for b in mt2_blocks)
    # Blocks are planned in the student's zone: nothing starts at 2 a.m. Chicago time.
    for b in blocks:
        local_hour = (b.starts_at.hour - 6) % 24
        assert 8 <= local_hour < 22, b.starts_at


def test_the_trace_is_readable_and_numbered_and_holds_no_text(engine, kit):
    world = make_student(engine)
    _moved(engine, world)
    gw, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    run(engine, world, gw)

    (agent_run,) = table(engine, world.user_id, AgentRun)
    steps = steps_of(engine, world.user_id, agent_run.id)
    assert [s.n for s in steps] == list(range(1, len(steps) + 1))
    names = [s.name for s in steps]
    assert names[:2] == ["announcement_extract", "verify_extraction"]
    assert "commit_plan" in names
    assert agent_run.finished_at is not None
    assert agent_run.result == "act:committed"
    assert agent_run.input_tokens > 0
    text = " ".join(f"{s.input_summary} {s.output_summary}" for s in steps)
    assert "Midterm" not in text and "Prof." not in text and "moving" not in text
    assert "decision=act" in text


def test_falls_back_to_the_code_planner_when_the_agent_model_fails(engine, kit):
    world = make_student(engine)
    _moved(engine, world)
    before = current_version(engine, world.user_id)
    down = LLMError(ErrorKind.UNAVAILABLE, "down")
    gw, _ = kit.gateway(extraction(change()), down, down)  # the gateway retries once
    run(engine, world, gw)

    # the extractor answered, the agent could not: code re-makes the plan ("Basic update")
    after = current_version(engine, world.user_id)
    assert after.version_no == before.version_no + 1
    (card,) = table(engine, world.user_id, DecisionCard)
    assert card.explanation_state == "basic"
    assert card.explanation_text is None
    assert card.plan_to == after.version_no
    assert get(engine, world.user_id, Assessment, world.mt2).due_at == chicago("2026-12-11T11:00")


def test_if_the_planner_blows_up_the_date_still_stands_and_the_job_does_not_raise(
    engine, kit, monkeypatch
):
    world = make_student(engine)
    _moved(engine, world)
    before = current_version(engine, world.user_id)

    def boom(*args, **kwargs):
        raise RuntimeError("planner exploded")

    monkeypatch.setattr("app.pipeline.process.run_planning_agent", boom)
    gw, _ = kit.gateway(extraction(change()))
    run(engine, world, gw)  # must not raise

    assert get(engine, world.user_id, Assessment, world.mt2).due_at == chicago("2026-12-11T11:00")
    assert current_version(engine, world.user_id).version_no == before.version_no
    (card,) = table(engine, world.user_id, DecisionCard)
    assert card.plan_to is None
    assert "Plan: not updated yet" in card.effects
    assert sync_row(engine, world).status == "done"


def test_a_plan_conflict_leaves_the_plan_and_says_so(engine, kit, monkeypatch):
    world = make_student(engine)
    _moved(engine, world)
    before = current_version(engine, world.user_id)

    def stale(self, *args, **kwargs):
        raise StaleVersionError("someone else saved a plan")

    monkeypatch.setattr(DbAgentStore, "commit_plan", stale)
    gw, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    run(engine, world, gw)

    assert current_version(engine, world.user_id).version_no == before.version_no
    (card,) = table(engine, world.user_id, DecisionCard)
    assert card.plan_to is None
    assert card.state == "applied"


def test_a_plan_saved_by_someone_else_mid_run_becomes_the_cards_plan_from(engine, kit):
    """Another writer saves v2 while the agent works on v1: the agent's commit is stale, it
    retries from v2 and saves v3. The card must say v2 -> v3 (Undo goes back to plan_from), not
    v1 -> v3, which would roll back past the other writer's version."""
    world = make_student(engine)
    _moved(engine, world)
    store = DbAgentStore(engine, now_factory=lambda: NOW)

    def simulate_then_another_writer_saves(mc):
        cur = store.current_plan(world.user_id)
        store.commit_plan(
            world.user_id, plan=cur.plan, based_on=cur.version_id, run_id="x", reason="other"
        )
        return [kit.call("simulate_plan", strategy="minimal_change")]

    gw, _ = kit.gateway(
        extraction(change()), simulate_then_another_writer_saves, kit.commit_last(), "done"
    )
    run(engine, world, gw)

    final = current_version(engine, world.user_id).version_no
    (card,) = table(engine, world.user_id, DecisionCard)
    assert (card.plan_from, card.plan_to) == (final - 1, final)
    assert card.effects[-1] == f"Plan: v{final - 1} → v{final}"


def test_a_cancellation_cancels_the_assessment_and_drops_its_blocks(engine, kit):
    world = make_student(engine)
    quote = "Midterm 2 is cancelled."
    add_announcement(engine, world, body=f"Hello.\n\n{quote}\n\nProf. Lee", sync_id=world.sync_id)
    cancel = change(
        type_="cancellation", date_text=None, old=None, guess=None, quote=quote.rstrip(".")
    )
    gw, _ = kit.gateway(extraction(cancel), *kit.agent_flow())
    run(engine, world, gw)

    mt2 = get(engine, world.user_id, Assessment, world.mt2)
    assert mt2.status == "Cancelled"
    assert mt2.due_at == chicago("2026-12-09T11:00")  # kept, so Undo can restore it
    (fact,) = table(engine, world.user_id, Fact)
    assert fact.kind == "cancellation"
    assert fact.value["status_before"] == "Not started"
    (card,) = table(engine, world.user_id, DecisionCard)
    assert card.title == "Midterm 2 cancelled"
    version = current_version(engine, world.user_id)
    blocks = [b for b in table(engine, world.user_id, PlanBlock) if b.plan_version_id == version.id]
    assert not [b for b in blocks if b.assessment_id == world.mt2]


def test_a_cancelled_exam_is_not_offered_to_the_verifier_again(engine, kit):
    world = make_student(engine)
    with Session(engine) as db, db.begin():
        repo.get_owned(world.user_id, db, Assessment, world.mt2).status = "Cancelled"
    add_announcement(engine, world, sync_id=world.sync_id)
    gw, _ = kit.gateway(extraction(change()), extraction(change()))  # one more for the repair pass
    run(engine, world, gw)
    # Midterm 2 is not in the course any more, so the move matches nothing: a question, no change
    assert table(engine, world.user_id, DecisionCard)[0].kind == "question"
    assert get(engine, world.user_id, Assessment, world.mt2).due_at == chicago("2026-12-09T11:00")


def test_two_changes_in_one_announcement_give_two_cards_and_one_plan_version(engine, kit):
    world = make_student(engine)
    body = (
        "Hello.\n\nMidterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time "
        "(11:00 am).\n\nThe Final Exam is moving to Thursday, December 17 at 10:05 am."
    )
    add_announcement(engine, world, body=body, sync_id=world.sync_id)
    final = change(
        name="Final Exam",
        kind="final",
        date_text="Thursday, December 17 at 10:05 am",
        old=None,
        guess="2026-12-17T10:05",
        quote="The Final Exam is moving to Thursday, December 17 at 10:05 am",
    )
    before = current_version(engine, world.user_id)
    gw, _ = kit.gateway(extraction(change(), final), *kit.agent_flow())
    run(engine, world, gw)

    cards = table(engine, world.user_id, DecisionCard)
    assert len(cards) == 2
    assert {c.title for c in cards} == {
        "Midterm 2 moved: Wed Dec 9 → Fri Dec 11",
        "Final Exam moved: Wed Dec 16 → Thu Dec 17",
    }
    assert {(c.plan_from, c.plan_to) for c in cards} == {(before.version_no, before.version_no + 1)}
    assert len(table(engine, world.user_id, PlanVersion)) == before.version_no + 1
    assert len(table(engine, world.user_id, Fact)) == 2


def test_two_announcements_are_read_oldest_first_so_the_second_sees_the_first(engine, kit):
    world = make_student(engine)
    first_posted = utc("2026-11-29T15:00")
    add_announcement(engine, world, canvas_id=300, posted=first_posted, sync_id=world.sync_id)
    second_quote = (
        "Midterm 2 is now moving from Friday, December 11 to Monday, December 14, same time."
    )
    add_announcement(
        engine,
        world,
        canvas_id=302,
        title="Midterm 2 again",
        body=f"Sorry!\n\n{second_quote}",
        posted=utc("2026-11-30T15:00"),
        sync_id=world.sync_id,
    )
    second = change(
        date_text="Monday, December 14, same time",
        old="Friday, December 11",
        guess="2026-12-14T11:00",
        quote=second_quote.rstrip("."),
    )
    # newest is listed last in the script because it is read last
    gw, _ = kit.gateway(
        extraction(change()), *kit.agent_flow(), extraction(second), *kit.agent_flow()
    )
    run(engine, world, gw)

    assert get(engine, world.user_id, Assessment, world.mt2).due_at == chicago("2026-12-14T11:00")
    cards = table(engine, world.user_id, DecisionCard)
    assert len(cards) == 2
    versions = table(engine, world.user_id, PlanVersion)
    assert [v.is_current for v in versions].count(True) == 1
    assert current_version(engine, world.user_id).version_no == 3  # baseline v1, then v2, v3


def test_ask_first_turns_a_confident_change_into_a_question_and_changes_nothing(engine, kit):
    world = make_student(engine, autonomy="ask_first")
    _moved(engine, world)
    before = counts(engine, world.user_id)
    gw, _ = kit.gateway(extraction(change()))
    run(engine, world, gw)

    assert get(engine, world.user_id, Assessment, world.mt2).due_at == chicago("2026-12-09T11:00")
    (card,) = table(engine, world.user_id, DecisionCard)
    assert (card.kind, card.state) == ("question", "open")
    assert card.title == "Is Midterm 2 moving to Fri Dec 11?"
    assert card.quote_text == QUOTE
    assert card.certainty == pytest.approx(0.95)
    (fact,) = table(engine, world.user_id, Fact)
    assert fact.status == "pending_answer" and fact.verified
    assert fact.value["to"] == "2026-12-11T11:00:00-06:00"  # the proposal S3 applies on "yes"
    after = counts(engine, world.user_id)
    assert after["plan_versions"] == before["plan_versions"]
    assert after["plan_blocks"] == before["plan_blocks"]


def test_an_undated_assessment_in_the_course_does_not_hold_the_announcement(engine, kit):
    world = make_student(engine)
    with Session(engine) as db, db.begin():
        db.add(
            Assessment(
                user_id=world.user_id,
                course_id=world.stat,
                canvas_id=99,
                name="Reading Response",
                type="other",
                due_at=None,
                canvas_due_at=None,
            )
        )
    _moved(engine, world)
    gw, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    run(engine, world, gw)
    assert get(engine, world.user_id, Assessment, world.mt2).due_at == chicago("2026-12-11T11:00")


def test_an_unknown_author_and_no_staff_list_still_acts(engine, kit):
    world = make_student(engine)
    add_announcement(engine, world, author=None, sync_id=world.sync_id)
    gw, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    run(engine, world, gw)
    (card,) = table(engine, world.user_id, DecisionCard)
    assert card.kind == "change"
    assert card.source_label == "STAT 301 · Canvas announcement"
    (agent_run,) = table(engine, world.user_id, AgentRun)
    steps = steps_of(engine, world.user_id, agent_run.id)
    assert any("author=unknown" in s.output_summary for s in steps)


def test_a_date_in_another_time_zone_is_stored_as_the_right_instant(engine, kit):
    """A student in Los Angeles: "11:00 am" is 19:00 UTC in December, not 17:00."""
    world = make_student(engine, timezone="America/Los_Angeles")
    with Session(engine) as db, db.begin():
        # the stored due date is 11:00 Wed Dec 9 in Los Angeles
        repo.get_owned(world.user_id, db, Assessment, world.mt2).due_at = utc("2026-12-09T19:00")
    add_announcement(engine, world, sync_id=world.sync_id)
    gw, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    run(engine, world, gw)
    mt2 = get(engine, world.user_id, Assessment, world.mt2)
    assert mt2.due_at == utc("2026-12-11T19:00")
    assert mt2.moved_from == utc("2026-12-09T19:00")
    (fact,) = table(engine, world.user_id, Fact)
    assert fact.value["to"] == "2026-12-11T11:00:00-08:00"


def test_an_unknown_time_zone_name_falls_back_to_chicago(engine, kit):
    world = make_student(engine)
    with Session(engine) as db, db.begin():
        db.get(User, world.user_id).timezone = "Mars/Olympus"
    _moved(engine, world)
    gw, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    run(engine, world, gw)
    assert get(engine, world.user_id, Assessment, world.mt2).due_at == chicago("2026-12-11T11:00")


def test_the_first_sync_with_no_plan_saves_a_baseline_then_the_change(engine, kit):
    world = make_student(engine, baseline=False)
    assert current_version(engine, world.user_id) is None
    _moved(engine, world)
    gw, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    run(engine, world, gw)

    versions = table(engine, world.user_id, PlanVersion)
    assert [(v.version_no, v.reason) for v in versions][0] == (1, "Baseline plan")
    assert current_version(engine, world.user_id).version_no == 2
    (card,) = table(engine, world.user_id, DecisionCard)
    assert (card.plan_from, card.plan_to) == (1, 2)


def test_a_posted_time_is_read_in_the_students_zone(engine, kit):
    """Posted 9:02 am Chicago on Mon Nov 30: "Friday" means Dec 4, whatever the server's clock."""
    world = make_student(engine)
    quote = "Quiz 8 is now due Friday at 11:59 pm."
    add_announcement(
        engine,
        world,
        course="econ",
        canvas_id=305,
        body=quote,
        author="Dr. S. Novak",
        sync_id=world.sync_id,
    )
    quiz = change(
        name="Quiz 8",
        kind="quiz",
        date_text="Friday at 11:59 pm",
        old=None,
        guess="2026-12-04T23:59",
        quote=quote.rstrip("."),
    )
    gw, _ = kit.gateway(extraction(quiz), *kit.agent_flow())
    run(engine, world, gw)
    # Friday Dec 4 11:59 pm Chicago is Sat Dec 5 05:59 UTC
    assert get(engine, world.user_id, Assessment, world.quiz8).due_at == datetime(
        2026, 12, 5, 5, 59, tzinfo=UTC
    )
    assert NOW  # (the posted time is 15:02 UTC on Nov 30)
