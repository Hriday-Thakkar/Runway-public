"""What the student can do with a decision card: Undo, Redo, Revert the date, Answer (S3).

Plain code, no model. Every function takes the signed-in student's `user_id`, locks the card row,
changes rows inside the caller's transaction and never commits (the router commits, and retries
once if another request took the next plan version number first).

**Idempotent.** An action the card is already in does nothing and returns the card as it is:
undo on an undone card, redo on an applied one, the same answer twice. No second plan version.

**Plan changes are copies.** Undo, Redo and Revert save a *new* `plan_versions` row that is a
column-by-column copy of an older one (`store.copy_version`); no version is ever edited. Whether the
plan is still "what Runway left" is judged by its content (block keys, times, text), not by its
number, because Undo and Redo each make a new number: after v14 -> v15 -> Undo (v16) -> Redo (v17),
v17 has v15's content and the card still says v14 -> v15. If anything else changed the plan
(another change, a manual edit), the action is `409 plan_conflict` and nothing is written.

**The student's own marks survive.** `done` and `skipped` on the plan being replaced are copied onto
the same block (same `block_key`) of the restored plan, in the rows and in the snapshot. A mark on a
block the restored plan does not have is dropped, and the new version's `reason` says how many.
Marks are left out of the content check, so marking a block done never blocks an Undo.

**The dates.** `assessments.due_at` and `moved_from` move with the fact; `canvas_due_at` is never
touched, so the next sync does not undo the student's choice. A date is only restored while it is
still what the card left (another move in between is `409 plan_conflict`).

**Answer** applies a stored proposal only if its fact is `verified` (written by the `ask_first`
path). A question the AI was *unsure* about has no proposed date: the answer is recorded, nothing
changes, and the card's `effects` say so. It never claims a change it did not make.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.strategies import simulate_strategy, violations
from app.agents.types import DEFAULT_STRATEGY
from app.engines.plandiff import diff as plan_diff
from app.engines.plantypes import Plan
from app.errors import ApiError
from app.models import (
    Assessment,
    Course,
    DecisionCard,
    Fact,
    PlanBlock,
    PlanVersion,
    User,
    repo,
)
from app.pipeline import cards, store
from app.pipeline.context import CANCELLED, DONE
from app.pipeline.timeutil import to_local, zone_for

NOT_FOUND = ("not_found", "We couldn't find that.")
_CARD_ID = re.compile(r"dc_([1-9][0-9]{0,17})")


def conflict() -> ApiError:
    return ApiError(
        409, "plan_conflict", "Your plan changed while you were looking. Reload to see the latest."
    )


def not_available() -> ApiError:
    return ApiError(409, "action_not_available", "That isn't available for this card.")


def parse_card_id(raw: str) -> int | None:
    """`dc_15` -> 15. Anything else (or a number too big for the database) is no card."""
    match = _CARD_ID.fullmatch(raw)
    return None if match is None else int(match.group(1))


def lock_card(db: Session, user_id: int, raw_id: str) -> DecisionCard:
    """This student's card, locked. Missing, malformed and someone else's all raise the same 404."""
    number = parse_card_id(raw_id)
    card = None
    if number is not None:
        card = db.scalar(
            select(DecisionCard)
            .where(DecisionCard.user_id == user_id, DecisionCard.id == number)
            .with_for_update()
        )
    if card is None:
        raise ApiError(404, *NOT_FOUND)
    return card


def get_card(db: Session, user_id: int, raw_id: str) -> DecisionCard:
    number = parse_card_id(raw_id)
    card = None if number is None else repo.get_owned(user_id, db, DecisionCard, number)
    if card is None:
        raise ApiError(404, *NOT_FOUND)
    return card


# --- plan --------------------------------------------------------------------------------------


def _content(rows: list[PlanBlock]) -> list[tuple[Any, ...]]:
    """What a plan *is*: the blocks without the student's marks."""
    return sorted(
        (r.block_key, r.course_id, r.assessment_id, r.title, r.starts_at, r.ends_at, r.why_text)
        for r in rows
    )


def _rows(db: Session, user_id: int, version: PlanVersion) -> list[PlanBlock]:
    return repo.list_plan_blocks(user_id, db, version.id)


def _copy_plan(
    db: Session,
    user_id: int,
    *,
    expect_no: int | None,
    target_no: int | None,
    label: str,
    title: str,
    now: datetime,
) -> bool:
    """Make the current plan a copy of version `target_no`, only while the current plan still
    has the content of version `expect_no`. True when a new version was saved.

    With no version numbers on the card (the plan was never changed, "Plan: not updated yet") there
    is nothing to restore: False. Anything unexpected is `409 plan_conflict`, nothing written."""
    if expect_no is None or target_no is None:
        return False
    current = store.lock_current_version(db, user_id)
    expect = repo.get_plan_version(user_id, db, expect_no)
    target = repo.get_plan_version(user_id, db, target_no)
    if current is None or expect is None or target is None:
        raise conflict()
    current_rows = _rows(db, user_id, current)
    if _content(current_rows) != _content(_rows(db, user_id, expect)):
        raise conflict()
    target_rows = _rows(db, user_id, target)
    if _content(current_rows) == _content(target_rows):
        return False  # already the plan we want
    marks = {r.block_key: (r.done, r.skipped) for r in current_rows}
    have = {r.block_key for r in target_rows}
    dropped = sum(
        1 for key, (done, skipped) in marks.items() if (done or skipped) and key not in have
    )
    reason = f"{label}: {title}"
    if dropped:
        reason = (
            f"{reason[:440]} ({dropped} done mark{'s' if dropped != 1 else ''} not carried over)"
        )
    try:
        store.copy_version(db, user_id, target, reason=reason, now=now, marks=marks)
    except store.NoSnapshotError:
        raise conflict() from None
    return True


# --- facts and dates ---------------------------------------------------------------------------


def _value(fact: Fact) -> dict[str, Any]:
    """The fact's stored value, or {} if it is not a mapping (the pipeline never writes that)."""
    return fact.value if isinstance(fact.value, dict) else {}


def _moment(text: Any) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        return datetime.fromisoformat(text).astimezone(UTC)
    except ValueError:
        return None


def _fact_of(db: Session, user_id: int, card: DecisionCard) -> Fact:
    fact = None if card.fact_id is None else repo.get_owned(user_id, db, Fact, card.fact_id)
    if fact is None:
        raise not_available()
    return fact


def _assessment_of(db: Session, user_id: int, fact: Fact) -> Assessment:
    row = (
        None
        if fact.assessment_id is None
        else repo.get_owned(user_id, db, Assessment, fact.assessment_id)
    )
    if row is None:
        raise conflict()
    return row


def _take_back(db: Session, user_id: int, fact: Fact) -> Assessment:
    """Put the assessment back as it was before the fact; the fact becomes `reverted`."""
    assessment = _assessment_of(db, user_id, fact)
    value = _value(fact)
    if fact.kind == "cancellation":
        if assessment.status != CANCELLED:
            raise conflict()
        assessment.status = value.get("status_before") or "Not started"
    elif fact.kind == "completion":
        if assessment.status != DONE:
            raise conflict()
        assessment.status = value.get("status_before") or "Not started"
    else:
        if assessment.due_at != _moment(value.get("to")):
            raise conflict()  # moved again since: do not overwrite the newer date
        old = _moment(value.get("from"))
        if value.get("from") is not None and old is None:
            raise conflict()  # an unreadable stored date: never write NULL over the real one
        assessment.due_at = old
        assessment.moved_from = None
    fact.status = "reverted"
    return assessment


def _put_back(db: Session, user_id: int, fact: Fact) -> Assessment:
    """Apply the fact again (Redo, or "Yes"); the fact becomes `active`."""
    assessment = _assessment_of(db, user_id, fact)
    value = _value(fact)
    if fact.kind == "cancellation":
        if assessment.status == CANCELLED:
            raise conflict()
        assessment.status = CANCELLED
    elif fact.kind == "completion":
        if assessment.status in (CANCELLED, DONE):
            raise conflict()
        assessment.status = DONE
    else:
        old, new = _moment(value.get("from")), _moment(value.get("to"))
        if new is None or assessment.due_at != old:
            raise conflict()
        assessment.moved_from = old
        assessment.due_at = new
    fact.status = "active"
    return assessment


# --- change cards ------------------------------------------------------------------------------


def _change_card(card: DecisionCard) -> None:
    if card.kind != "change":
        raise not_available()


def undo(db: Session, user_id: int, card_id: str, *, now: datetime) -> DecisionCard:
    """Undo the plan, keep the new date: applied -> undone."""
    card = lock_card(db, user_id, card_id)
    _change_card(card)
    if card.state != "applied":
        return card  # already undone, or the date was reverted too
    if card.plan_from is None or card.plan_to is None:
        raise not_available()  # the plan was never changed, so there is no plan to undo
    _copy_plan(
        db,
        user_id,
        expect_no=card.plan_to,
        target_no=card.plan_from,
        label="Undo",
        title=card.title,
        now=now,
    )
    card.state = "undone"
    _sync_siblings(db, user_id, card, "undone")
    return card


def redo(db: Session, user_id: int, card_id: str, *, now: datetime) -> DecisionCard:
    """Redo whatever was undone (the plan) or reverted (the date and the plan)."""
    card = lock_card(db, user_id, card_id)
    _change_card(card)
    if card.state == "applied":
        return card
    fact = _fact_of(db, user_id, card) if card.state == "reverted" else None
    if fact is not None:
        _put_back(db, user_id, fact)
    _copy_plan(
        db,
        user_id,
        expect_no=card.plan_from,
        target_no=card.plan_to,
        label="Redo",
        title=card.title,
        now=now,
    )
    card.state = "applied"
    _sync_siblings(db, user_id, card, "applied")
    return card


def revert_date(db: Session, user_id: int, card_id: str, *, now: datetime) -> DecisionCard:
    """Undo the date too: the fact is reverted, the date is back, and so is the plan."""
    card = lock_card(db, user_id, card_id)
    _change_card(card)
    if card.state == "reverted":
        return card
    fact = _fact_of(db, user_id, card)
    # From `applied` the plan is still the new one; from `undone` it is already the old one.
    if card.state == "applied":
        _copy_plan(
            db,
            user_id,
            expect_no=card.plan_to,
            target_no=card.plan_from,
            label="Revert date",
            title=card.title,
            now=now,
        )
        _sync_siblings(db, user_id, card, "undone")
    else:
        _expect_plan(db, user_id, card.plan_from if card.plan_to is not None else None)
    _take_back(db, user_id, fact)
    card.state = "reverted"
    return card


def _sync_siblings(db: Session, user_id: int, card: DecisionCard, state: str) -> None:
    """One announcement can move several dates in one re-plan, so its change cards share the same
    `plan_from` and `plan_to`. Moving the plan moves it for all of them: the others that were
    `applied` or `undone` follow, so no card keeps claiming a plan change that is not in place.
    (A sibling whose date was reverted is left alone.)"""
    if card.plan_from is None or card.plan_to is None:
        return
    siblings = db.scalars(
        select(DecisionCard).where(
            DecisionCard.user_id == user_id,
            DecisionCard.id != card.id,
            DecisionCard.kind == "change",
            DecisionCard.plan_from == card.plan_from,
            DecisionCard.plan_to == card.plan_to,
            DecisionCard.state.in_(("applied", "undone")),
        )
    )
    for sibling in siblings:
        sibling.state = state


def _expect_plan(db: Session, user_id: int, version_no: int | None) -> None:
    """The current plan must still be what version `version_no` says (no version: no check)."""
    if version_no is None:
        return
    current = store.lock_current_version(db, user_id)
    expect = repo.get_plan_version(user_id, db, version_no)
    if current is None or expect is None:
        raise conflict()
    if _content(_rows(db, user_id, current)) != _content(_rows(db, user_id, expect)):
        raise conflict()


# --- question cards ----------------------------------------------------------------------------


def _is_proposal(fact: Fact | None) -> bool:
    """A question whose answer "yes" can apply: a verified fact with a stored date or
    cancellation. (An unsure question has neither a verified fact nor a proposed date.)"""
    if fact is None or not fact.verified or fact.assessment_id is None:
        return False
    value = _value(fact)
    if fact.kind == "cancellation":
        return True
    return fact.kind == "date_change" and _moment(value.get("to")) is not None


def answer(db: Session, user_id: int, card_id: str, choice: str, *, now: datetime) -> DecisionCard:
    """Record "yes" or "no". Calling again changes the answer ("Change answer")."""
    card = lock_card(db, user_id, card_id)
    if card.kind != "question":
        raise not_available()
    if card.state == "answered" and card.answer == choice:
        return card
    fact = None if card.fact_id is None else repo.get_owned(user_id, db, Fact, card.fact_id)
    if not _is_proposal(fact):
        card.effects = [f"You answered {choice.capitalize()}.", cards.NOTHING_TO_APPLY]
    elif choice == "yes":
        _apply_answer(db, user_id, card, fact, now=now)
    else:
        _reject_answer(db, user_id, card, fact, now=now)
    card.state = "answered"
    card.answer = choice
    return card


def _apply_answer(
    db: Session, user_id: int, card: DecisionCard, fact: Fact, *, now: datetime
) -> None:
    """Yes: do what an automatic change does (the date, then one re-plan of the current plan)."""
    value = _value(fact)
    assessment = _put_back(db, user_id, fact)
    user = db.get(User, user_id)
    zone = zone_for(None if user is None else user.timezone)
    old, new = _moment(value.get("from")), _moment(value.get("to"))
    if fact.kind == "cancellation":
        effects = cards.cancel_effects(
            assessment.type, None if old is None else to_local(old, zone)
        )
    else:
        effects = cards.date_effects(
            assessment.type,
            None if old is None else to_local(old, zone),
            to_local(new, zone),
        )
    _replan(db, user_id, card, effects, reason=f"You said yes: {card.title}", now=now)


def _replan(
    db: Session,
    user_id: int,
    card: DecisionCard,
    effects: list[str],
    *,
    reason: str,
    now: datetime,
) -> None:
    """One re-plan of the current plan after a date or cancellation was applied, the way an
    automatic change does it. Sets the card's plan numbers, `changed` and `effects`."""
    card.changed = None
    card.plan_from = card.plan_to = None
    current = store.lock_current_version(db, user_id)
    if current is None or current.snapshot is None:
        card.effects = [*effects, "Plan: not updated yet"]
        return
    user = db.get(User, user_id)
    zone = zone_for(None if user is None else user.timezone)
    base = Plan.from_dict(current.snapshot)
    inputs = store.planner_inputs_for(user_id, db, zone)
    local_now = to_local(now, zone)
    plan = simulate_strategy(base, inputs, local_now, DEFAULT_STRATEGY)
    if violations(plan, inputs, local_now):
        card.effects = [*effects, "Plan: not updated yet"]
        return
    delta = plan_diff(base, plan)
    if delta.is_empty:
        card.changed = cards.NO_PLAN_CHANGE
        card.effects = [*effects, cards.plan_effect(None, None)]
        return
    current.is_current = False
    db.flush()
    latest = repo.list_plan_versions(user_id, db)[0]
    row = store._insert_version(
        db,
        user_id,
        plan,
        version_no=latest.version_no + 1,
        reason=reason,
        now=max(now, latest.created_at),
    )
    card.plan_from, card.plan_to = current.version_no, row.version_no
    card.changed = cards.plan_changed_text(delta)
    card.effects = [*effects, cards.plan_effect(card.plan_from, card.plan_to)]


def _reject_answer(
    db: Session, user_id: int, card: DecisionCard, fact: Fact, *, now: datetime
) -> None:
    """ "No": nothing is applied; if a "yes" had applied it, take it back (date and plan)."""
    if fact.status == "active":
        _copy_plan(
            db,
            user_id,
            expect_no=card.plan_to,
            target_no=card.plan_from,
            label="Undo",
            title=card.title,
            now=now,
        )
        _take_back(db, user_id, fact)
    else:
        fact.status = "reverted"
    card.changed = None
    card.plan_from = card.plan_to = None
    card.effects = ["You answered No.", cards.ANSWERED_NO]


# --- corrections the student makes in Study Buddy ----------------------------------------------

STUDENT_SOURCE = "You, in Study Buddy"
STUDENT_EXPLANATION = (
    "You told Runway this in Study Buddy, so it changed the item and re-planned. "
    "If that was a mistake, undo it here."
)
MAX_SAID_CHARS = 500


def apply_correction(
    db: Session,
    user_id: int,
    assessment_id: int,
    kind: str,
    new_due: datetime | None,
    said: str,
    *,
    now: datetime,
) -> DecisionCard:
    """The student said an item is cancelled (or only a placeholder), or that its date moved, and
    pressed Apply. Plain code: the model only suggested which item; this checks it again. The
    result is an ordinary applied change card, so Undo, Redo and Revert work as for an
    announcement, and `canvas_due_at` is never touched."""
    if kind not in ("cancellation", "date_change", "completion"):
        raise ApiError(400, "validation_failed", "That change isn't supported.", fields=["kind"])
    assessment = db.scalar(
        select(Assessment)
        .where(Assessment.user_id == user_id, Assessment.id == assessment_id)
        .with_for_update()
    )
    course = (
        None if assessment is None else repo.get_owned(user_id, db, Course, assessment.course_id)
    )
    if assessment is None or course is None:
        raise ApiError(404, *NOT_FOUND)
    if assessment.status == CANCELLED:
        raise ApiError(409, "action_not_available", "That item is already cancelled.")
    if assessment.status == DONE:
        raise ApiError(409, "action_not_available", "That item is already marked done.")
    user = db.get(User, user_id)
    zone = zone_for(None if user is None else user.timezone)
    old = assessment.due_at
    old_local = None if old is None else to_local(old, zone)
    if kind == "date_change":
        if new_due is None or new_due.tzinfo is None:
            raise ApiError(400, "validation_failed", "Give the new date.", fields=["newDue"])
        new_due = new_due.astimezone(UTC)
        if old is not None and new_due == old.astimezone(UTC):
            raise ApiError(409, "action_not_available", "That is already its date.")
        if to_local(new_due, zone).date() < to_local(now, zone).date():
            raise ApiError(400, "validation_failed", "The new date has passed.", fields=["newDue"])
    fact = Fact(
        user_id=user_id,
        assessment_id=assessment.id,
        kind=kind,
        value={
            "item": f"{course.code} {assessment.name}",
            "from": None if old_local is None else old_local.isoformat(),
            "to": None if kind != "date_change" else to_local(new_due, zone).isoformat(),
            "status_before": assessment.status,
        },
        quote=said.strip()[:MAX_SAID_CHARS] or None,
        source_type="student",
        verified=True,
        status="pending_answer",
        created_at=now,
    )
    db.add(fact)
    db.flush()
    _put_back(db, user_id, fact)
    if kind == "cancellation":
        title = cards.cancel_title(assessment.name)
        effects = cards.cancel_effects(assessment.type, old_local)
    elif kind == "completion":
        title = cards.done_title(assessment.name)
        effects = cards.done_effects(assessment.type)
    else:
        new_local = to_local(new_due, zone)
        title = cards.move_title(assessment.name, old_local, new_local)
        effects = cards.date_effects(assessment.type, old_local, new_local)
    card = DecisionCard(
        user_id=user_id,
        course_id=course.id,
        kind="change",
        state="applied",
        fact_id=fact.id,
        title=title[:500],
        explanation_state="ai",
        explanation_text=STUDENT_EXPLANATION,
        quote_text=fact.quote,
        source_label=STUDENT_SOURCE,
        created_at=now,
        read_at=now,  # the student made it: nothing to tell them
    )
    db.add(card)
    db.flush()
    _replan(db, user_id, card, effects, reason=f"You told Study Buddy: {title}"[:480], now=now)
    return card


def current_label(db: Session, user_id: int) -> str | None:
    current = repo.current_plan_version(user_id, db)
    return None if current is None else store.version_id(current.version_no)
