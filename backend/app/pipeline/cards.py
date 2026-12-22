"""Words for decision cards, filled from code values only (plain code, no model).

Nothing here puts announcement or model text into a sentence except a verified quote, which goes in
its own field. Day and month names come from the planner's fixed tables, not the locale.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from app.ai.contracts import ReasonCode
from app.engines.plandiff import PlanDiff
from app.engines.planner import fmt_day

EFFECT_LABEL = {
    "exam": "Exam date",
    "final": "Exam date",
    "quiz": "Quiz date",
    "essay": "Due date",
    "project": "Due date",
    "other": "Due date",
}

HELD_INSTRUCTIONS = (
    "It contained instructions addressed to Runway. Runway never acts on those. Nothing changed."
)
HELD_CHARACTERS = (
    "It contained hidden or unusual characters, so Runway did not act on it. Nothing changed."
)
HELD_UNREADABLE = "Runway could not read it safely, so it did not act on it. Nothing changed."
NEW_ASSESSMENT = "A new assessment was mentioned. Runway cannot add it to your plan yet."
NO_PLAN_CHANGE = "Your study plan did not need to change."
ASK_FALLBACK = "Runway was not sure what this announcement changes. Please read it and tell it."
# Answering a question Runway had no proposed date for: the answer is kept, nothing is applied.
NOTHING_TO_APPLY = (
    "Runway had no new date to apply, so no date or plan changed. "
    "If a date moved, check the announcement and Canvas."
)
ANSWERED_NO = "Nothing changed."


def short_date(moment: datetime) -> str:
    """'Dec 9'."""
    return fmt_day(moment).split(" ", 1)[1]


def clock(moment: datetime) -> str:
    """'11:00 am'."""
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'am' if moment.hour < 12 else 'pm'}"


def move_title(name: str, old: datetime | None, new: datetime) -> str:
    if old is None:
        return f"{name} set for {fmt_day(new)}"
    return f"{name} moved: {fmt_day(old)} → {fmt_day(new)}"


def cancel_title(name: str) -> str:
    return f"{name} cancelled"


def done_title(name: str) -> str:
    return f"{name} marked done"


def done_effects(kind: str) -> list[str]:
    label = EFFECT_LABEL.get(kind, "Due date")
    return [f"{label}: marked done"]


def date_effects(kind: str, old: datetime | None, new: datetime) -> list[str]:
    label = EFFECT_LABEL.get(kind, "Due date")
    if old is None:
        return [f"{label}: {short_date(new)}, {clock(new)}"]
    if old.date() == new.date():
        return [f"{label}: {clock(old)} → {clock(new)}"]
    effects = [f"{label}: {short_date(old)} → {short_date(new)}"]
    if old.time() != new.time():
        effects.append(f"Time: {clock(old)} → {clock(new)}")
    return effects


def cancel_effects(kind: str, old: datetime | None) -> list[str]:
    label = EFFECT_LABEL.get(kind, "Due date")
    return [f"{label}: cancelled" + ("" if old is None else f" (was {short_date(old)})")]


def plan_effect(plan_from: int | None, plan_to: int | None) -> str:
    if plan_from is None or plan_to is None:
        return "Plan: unchanged"
    return f"Plan: v{plan_from} → v{plan_to}"


def question_title(name: str, new: datetime) -> str:
    return f"Is {name} moving to {fmt_day(new)}?"


def source_label(author: str | None, course_code: str) -> str:
    parts = [p for p in (author, course_code, "Canvas announcement") if p]
    return " · ".join(parts)


def source_ref(canvas_id: int) -> str:
    return f"src_ann{canvas_id}"


def ask_title(course_code: str) -> str:
    """The title of a question card when the AI was unsure and has no date to propose."""
    return f"{course_code}: did something change?"


def held_title(course_code: str) -> str:
    return f"{course_code} announcement held for review"


def held_text(reasons: tuple[ReasonCode, ...]) -> str:
    """What to tell the student, by why it was held (fixed sentences)."""
    if (
        ReasonCode.INSTRUCTION_LIKE_TEXT in reasons
        or ReasonCode.MODEL_FLAGGED_INSTRUCTIONS in reasons
    ):
        return HELD_INSTRUCTIONS
    if ReasonCode.UNUSUAL_CHARACTERS in reasons:
        return HELD_CHARACTERS
    return HELD_UNREADABLE


def held_reason(reasons: tuple[ReasonCode, ...]) -> str:
    """The reason codes joined, for `facts.held_reason` (codes only, never text)."""
    return ",".join(str(r) for r in reasons)[:255]


def plan_changed_text(diff: PlanDiff) -> str:
    """ "2 STAT study blocks moved, 1 added." from a plan diff (class keys and counts only)."""
    if diff.is_empty:
        return NO_PLAN_CHANGE
    counts: dict[str, Counter] = {}
    for block in diff.added:
        counts.setdefault(block.class_key, Counter())["added"] += 1
    for block in diff.removed:
        counts.setdefault(block.class_key, Counter())["removed"] += 1
    for change in diff.changed:
        counts.setdefault(change.after.class_key, Counter())[change.kind] += 1
    sentences = []
    for class_key in sorted(counts):
        parts = []
        for verb in ("moved", "added", "removed", "changed"):
            n = counts[class_key][verb]
            if n:
                parts.append((n, verb))
        if not parts:
            continue
        first_n, first_verb = parts[0]
        noun = "block" if first_n == 1 else "blocks"
        text = f"{first_n} {class_key} study {noun} {first_verb}"
        for n, verb in parts[1:]:
            text += f", {n} {verb}"
        sentences.append(text + ".")
    return " ".join(sentences) or NO_PLAN_CHANGE
