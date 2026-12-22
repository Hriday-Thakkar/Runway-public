"""Decision cards in the contract's shape (docs/api-contract.md section 3.5), and the two tabs."""

from __future__ import annotations

from typing import Any

from app.builders.common import ai_text, iso_required
from app.builders.student import StudentData
from app.models import DecisionCard


def actions_for(card: DecisionCard) -> list[str]:
    """The buttons a card allows: the table in contract 3.5, from the stored kind and state."""
    kind, state = card.kind, card.state
    if kind == "change":
        if state == "undone":
            return ["redo_plan", "revert_date", "see_source"]
        if state == "reverted":
            return ["redo_all", "see_source"]
        if card.plan_from is None or card.plan_to is None:
            return ["revert_date", "see_source"]  # the plan was never changed: nothing to undo
        return ["undo_plan", "revert_date", "see_source"]
    if kind == "question":
        if state == "answered":
            return ["change_answer", "see_source"]
        return ["answer_yes", "answer_no", "see_source"]
    if kind == "held":
        return ["read_source"]
    # `update`: a link to the plan when it names plan versions, and Redo once it was undone.
    if state == "undone":
        return ["redo_plan"]
    return ["open_plan"] if card.plan_to is not None else []


def card_view(data: StudentData, card: DecisionCard) -> dict[str, Any]:
    keys = data.course_keys
    view: dict[str, Any] = {
        "id": f"dc_{card.id}",
        "kind": card.kind,
        "state": card.state,
        "classKey": keys.get(card.course_id, "") if card.course_id is not None else "",
        "title": card.title,
        "createdAt": iso_required(data, card.created_at),
        "explanation": ai_text(card.explanation_text, card.explanation_state, card.numbers_checked),
        "changed": card.changed,
        "effects": list(card.effects or []),
        "quote": None,
        "certainty": card.certainty if card.kind == "question" else None,
        "actions": actions_for(card),
    }
    if card.quote_text:
        view["quote"] = {
            "text": card.quote_text,
            "sourceId": card.source_ref or "",
            "sourceLabel": card.source_label or "",
        }
    if card.kind == "question" and card.state == "answered" and card.answer in ("yes", "no"):
        view["answer"] = card.answer
    if card.plan_from is not None and card.plan_to is not None:
        view["plan"] = {"from": f"v{card.plan_from}", "to": f"v{card.plan_to}"}
    fact = data.facts.get(card.fact_id) if card.fact_id is not None else None
    value = fact.value if fact is not None else None
    # No `date` for a cancellation (no new date), nor for a question answered "yes" whose proposal
    # was never applied (an unsure question): a date there would read as "it moved". A "no" keeps
    # it, so the card can say which date stays.
    applied = fact is not None and fact.status == "active"
    shown = card.kind != "question" or card.answer != "yes" or applied
    if isinstance(value, dict) and {"item", "from", "to"} <= value.keys() and value["to"] and shown:
        view["date"] = {"item": value["item"], "from": value["from"], "to": value["to"]}
    return view


def in_needs_you(card: DecisionCard) -> bool:
    """Changes and questions stay in Needs you until the student has read them."""
    return card.kind in ("change", "question") and card.read_at is None


def is_unresolved(card: DecisionCard) -> bool:
    """What the bell counts: an open question, or a change nobody has undone or reverted."""
    if card.kind == "question":
        return card.state == "open"
    return card.kind == "change" and card.state == "applied"


def needs_you_cards(data: StudentData) -> list[DecisionCard]:
    """Newest first; a date change goes first among cards made at the same moment (contract
    section 4: it is the most prominent card)."""
    cards = [c for c in data.cards if in_needs_you(c)]
    return sorted(cards, key=lambda c: (c.created_at, c.kind == "change", c.id), reverse=True)


def update_cards(data: StudentData) -> list[DecisionCard]:
    return [c for c in data.cards if not in_needs_you(c)]


def counts(data: StudentData) -> dict[str, int]:
    return {
        "needsYou": sum(1 for c in needs_you_cards(data) if is_unresolved(c)),
        "updates": len(update_cards(data)),
    }


def notifications_view(data: StudentData, tab: str) -> dict[str, Any]:
    cards = needs_you_cards(data) if tab == "needs-you" else update_cards(data)
    return {"items": [card_view(data, c) for c in cards], "counts": counts(data)}
