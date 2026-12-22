"""Reads an announcement with the model, then lets the verifier decide.

    process_announcement(gateway, announcement, context, act_threshold=0.8) -> Outcome

One structured-output call goes through the gateway (`announcement_prompts.build_request`), then
the parsed answer goes to `verify_extraction` with the full original announcement, and the
verifier's `Outcome` is returned unchanged.

One repair pass (S6d): when that Outcome is an ASK only because the model copied its evidence
badly (a quote that is not an exact copy, a quote without the assessment's name, date words the
code cannot read), the model is asked once more with a plain note about what to copy more
carefully. The second answer goes through the same verifier, and it replaces the first only if it
is an ACT on exactly the same new dates (and kinds of change) the first answer concluded. So the
repair can fix the evidence but never change the conclusion, and the verifier is still the only
judge. It never runs for HOLD or for ambiguity reasons.

It raises `LLMError` when the model is unavailable (the worker keeps the announcement queued). A
model answer that cannot be parsed (`BAD_OUTPUT`) gives a HOLD outcome so nothing is stuck. It
never raises for a hostile or confusing announcement: those return an `Outcome`. See
`ANNOUNCEMENTS.md`.
"""

from __future__ import annotations

from app.ai.announcement_prompts import REPAIRABLE, build_repair_request, build_request
from app.ai.contracts import AnnouncementInput, CourseContext, Decision, Outcome
from app.ai.dates import parse_guess
from app.ai.llm import ErrorKind, LLMError, LLMGateway
from app.ai.verifier import verify_extraction


def _conclusion(parsed: object) -> tuple[list[str], set]:
    """What an extraction concluded, as (kinds of change, the new dates it guessed)."""
    kinds: list[str] = []
    dates: set = set()
    for change in getattr(parsed, "changes", None) or []:
        kind = getattr(getattr(change, "type", None), "value", getattr(change, "type", None))
        if kind not in ("date_change", "new_assessment", "cancellation"):
            continue
        kinds.append(kind)
        if kind != "cancellation":
            dates.add(parse_guess(getattr(change, "new_datetime_guess", None)))
    return sorted(kinds), dates


def _same_conclusion(first: object, outcome: Outcome) -> bool:
    """True if `outcome` (a repaired ACT) says what the first answer said, no more and no less."""
    kinds, dates = _conclusion(first)
    got_kinds = sorted(f.kind for f in outcome.facts)
    if not outcome.facts or got_kinds != kinds:
        return False
    return all(f.kind == "cancellation" or f.new_due in dates for f in outcome.facts)


def process_announcement(
    gateway: LLMGateway,
    announcement: AnnouncementInput,
    context: CourseContext,
    *,
    act_threshold: float = 0.8,
    repair: bool = True,
) -> Outcome:
    # Nothing here logs announcement text.
    try:
        result = gateway.generate(build_request(announcement, context))
    except LLMError as exc:
        if exc.kind is not ErrorKind.BAD_OUTPUT:
            raise  # the model is unavailable: the worker keeps the announcement queued
        # The model answered but not in the agreed shape (even after the gateway's retry). Retrying
        # forever would leave the announcement stuck, so it is held. The code-side detector still
        # runs, so its signals are on the outcome.
        return verify_extraction(None, announcement, context, act_threshold=act_threshold)  # type: ignore[arg-type]
    # The verifier gets the full text; the gateway only shows the model the first 20,000 chars.
    outcome = verify_extraction(result.parsed, announcement, context, act_threshold=act_threshold)
    if not repair or outcome.decision is not Decision.ASK or not outcome.reasons:
        return outcome
    if not set(outcome.reasons) <= REPAIRABLE:
        return outcome  # ambiguity, a date outside the term, a hedge ...: asking is the answer
    try:
        again = gateway.generate(build_repair_request(announcement, context, outcome.reasons))
    except LLMError:
        return outcome  # the repair is optional: keep the first answer
    second = verify_extraction(again.parsed, announcement, context, act_threshold=act_threshold)
    if second.decision is Decision.ACT and _same_conclusion(result.parsed, second):
        return second
    return outcome
