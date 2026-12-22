"""Edits a student makes to a saved plan: skip a block, move a block, list free time.

Pure code on `Plan` values, like `planner.py` (no database, no model, time is a parameter). The
rules are the planner's own, so an edited plan passes `plan_violations`:

- A block sits on the 15-minute grid, inside the day window of one day, ends by its due time,
  never overlaps an event or another block, and a day's study time stays under the cap.
- **Skip** ("Skip and re-plan"): the session moves quietly to the earliest free slot after it,
  preferably on another day, as long as the slot ends by the due time; if there is none the session
  is dropped and listed as cut (`not_fitting`). It is never called overdue and nothing else in the
  plan changes.
- **Move** (the student picks a start): same length; refused with `MoveRejected` when it would
  break a rule above. Moving to where it already is changes nothing.
- **Remove** and **Add** (Study Buddy): blocks the student asked to drop, or study time they asked
  for on a day. Both also say the item's new total study minutes (`Edit.plan_minutes`, saved on the
  assessment) so a later re-plan keeps the change; 0 means no study blocks for that item.
- A block marked done is history: it is never skipped or moved (`BlockDone`).

Every function returns a new `Plan` and a one-sentence note in plain words. The note starts with
`QUIET_PREFIXES` ("Skipped ", "Moved ", "Removed ", "Added ") so the plan screen can show it as
the quiet line.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta

from app.engines.planner import (
    DEFAULT_SETTINGS,
    GRID_MINUTES,
    MAX_BLOCK_MINUTES,
    MIN_BLOCK_MINUTES,
    PlannerSettings,
    _Calendar,
    _ceil_grid,
    _seq_of,
    _split,
    block_id_for,
    fmt_day,
    fmt_hours,
)
from app.engines.plantypes import Block, BlockReason, CalendarEvent, NotFit, Plan, PlannedItem

QUIET_PREFIXES = ("Skipped ", "Moved ", "Removed ", "Added ")
LONG_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MIN_FREE_MINUTES = 60  # "Add time back" lists gaps of at least an hour


class BlockNotFound(KeyError):
    """No such block in this plan."""


class BlockDone(ValueError):
    """A block marked done cannot be skipped or moved."""


class MoveRejected(ValueError):
    """The chosen start breaks a planner rule; the message says which, in plain words."""


@dataclass(frozen=True)
class Edit:
    plan: Plan
    note: str
    changed: bool  # False when nothing changed (the block is already there)
    moved_to: datetime | None  # None when the block was dropped (or nothing changed)
    # Remove and Add only: the item's new study minutes (0 = none), the blocks taken out (for the
    # inverse) and the blocks put in.
    plan_minutes: Mapping[str, int] = field(default_factory=dict)
    removed: tuple[Block, ...] = ()
    added: tuple[Block, ...] = ()


def _clock(moment: datetime) -> str:
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d} {'am' if moment.hour < 12 else 'pm'}"


def _item_of(plan: Plan, block: Block) -> PlannedItem | None:
    return next((i for i in plan.items if i.assessment_id == block.assessment_id), None)


def _due(block: Block, dues: Mapping[str, datetime] | None, tz) -> datetime:
    """The assessment's real due time when the caller knows it (`dues`, by assessment id): the
    plan's stored copy can be older, for example after an Undo that brought the old plan back."""
    real = None if dues is None else dues.get(block.assessment_id)
    return (real or block.reason.due).astimezone(tz)


def _block(plan: Plan, block_id: str) -> Block:
    found = plan.block(block_id)
    if found is None:
        raise BlockNotFound(block_id)
    if found.done:
        raise BlockDone(block_id)
    return found


def _calendar(
    plan: Plan,
    events: Sequence[CalendarEvent],
    settings: PlannerSettings,
    tz,
    *,
    without: str | None = None,
) -> _Calendar:
    """Events as busy time and every block but `without` as study time (so the daily cap counts)."""
    cal = _Calendar(settings, tz)
    for event in sorted(events, key=lambda e: (e.start, e.end, e.id)):
        cal.add_busy(event.start, event.end)
    for block in sorted(plan.blocks, key=lambda b: (b.start, b.id)):
        if block.id != without:
            cal.add_block(block.start.astimezone(tz), block.end.astimezone(tz))
    return cal


def _window_start(item: PlannedItem | None, settings: PlannerSettings, tz) -> datetime | None:
    if item is None:
        return None
    lead = item.lead_days + item.busy_pull_days
    return datetime.combine(item.due.date() - timedelta(days=lead), settings.day_start, tzinfo=tz)


def _placed(
    plan: Plan, block: Block, start: datetime, why: str, settings: PlannerSettings, tz
) -> Plan:
    """`block` at `start` (same length), with the reason code the planner's own check expects:
    `moved_earlier` only for a session that ends before its lead window opens."""
    end = start + (block.end - block.start)
    window = _window_start(_item_of(plan, block), settings, tz)
    code = "moved_earlier" if window is not None and end <= window else "lead_time"
    moved = replace(block, start=start, end=end, why=why, reason=replace(block.reason, code=code))
    blocks = tuple(sorted((moved if b.id == block.id else b for b in plan.blocks), key=_by_start))
    return replace(plan, blocks=blocks)


def _by_start(block: Block) -> tuple[datetime, str]:
    return (block.start, block.id)


def skip_block(
    plan: Plan,
    block_id: str,
    *,
    now: datetime,
    events: Sequence[CalendarEvent] = (),
    settings: PlannerSettings = DEFAULT_SETTINGS,
    dues: Mapping[str, datetime] | None = None,
) -> Edit:
    """Move the session to the earliest free slot after it (before the due time), else drop it."""
    block = _block(plan, block_id)
    tz = now.tzinfo
    local_start, local_end = block.start.astimezone(tz), block.end.astimezone(tz)
    size = block.minutes
    due = _due(block, dues, tz)
    cal = _calendar(plan, events, settings, tz, without=block.id)
    lo = max(now, local_end)
    same_item_days = [
        b.start.astimezone(tz).date()
        for b in plan.blocks
        if b.id != block.id and b.assessment_id == block.assessment_id
    ]
    # A skip means "not now": try another day, spread like the planner spreads sessions; then a day
    # that already has a session of this class; then later the same day; losing the time is last.
    own_day = local_start.date()
    slot = (
        cal.earliest(lo, due, size, [*same_item_days, own_day])
        or cal.earliest(lo, due, size, [own_day])
        or cal.earliest(lo, due, size, same_item_days)
        or cal.earliest(lo, due, size)
    )
    day, key = LONG_DAYS[local_start.weekday()], block.class_key
    if slot is not None:
        item = _item_of(plan, block)
        title = item.title if item is not None else "This work"
        why = (
            f"{title} is due {fmt_day(due)}. You skipped this session, so it moved to "
            f"{fmt_day(slot)}."
        )
        new = _placed(plan, block, slot, why, settings, tz)
        note = (
            f"Skipped {day}'s {key} block. Runway moved it to "
            f"{LONG_DAYS[slot.weekday()]} at {_clock(slot)}."
        )
        return Edit(new, note, True, slot)
    cut = NotFit(
        kind="cut",
        assessment_id=block.assessment_id,
        class_key=key,
        minutes=size,
        reason_code="no_free_time",
        text=(
            f"{fmt_hours(size)} of {key} study time, because no free slot was left before "
            f"{fmt_day(due)}."
        ),
    )
    remaining = tuple(b for b in plan.blocks if b.id != block.id)
    not_fitting = tuple(sorted((*plan.not_fitting, cut), key=lambda n: (n.kind, n.assessment_id)))
    note = (
        f"Skipped {day}'s {key} block. No free slot was left before it is due, "
        f"so those {fmt_hours(size)} were dropped."
    )
    return Edit(replace(plan, blocks=remaining, not_fitting=not_fitting), note, True, None)


def move_block(
    plan: Plan,
    block_id: str,
    start: datetime,
    *,
    now: datetime,
    events: Sequence[CalendarEvent] = (),
    settings: PlannerSettings = DEFAULT_SETTINGS,
    dues: Mapping[str, datetime] | None = None,
) -> Edit:
    """Put the session at `start` (an aware time), or raise `MoveRejected` with the reason."""
    block = _block(plan, block_id)
    tz = now.tzinfo
    start = start.astimezone(tz)
    if start == block.start.astimezone(tz):
        return Edit(plan, "", False, None)
    end = start + (block.end - block.start)
    if start.second or start.microsecond or start.minute % GRID_MINUTES:
        raise MoveRejected("Study blocks start on the quarter hour.")
    if start < now:
        raise MoveRejected("That time has already passed.")
    if start.date() != end.date() or not (
        settings.day_start <= start.time() and (end.time() <= settings.day_end)
    ):
        opens = _clock(datetime.combine(start.date(), settings.day_start))
        closes = _clock(datetime.combine(start.date(), settings.day_end))
        raise MoveRejected(f"Study blocks stay between {opens} and {closes}.")
    if end > _due(block, dues, tz):
        raise MoveRejected("That block would end after it is due.")
    cal = _calendar(plan, events, settings, tz, without=block.id)
    if cal._conflict(start, end) is not None:
        raise MoveRejected("That time overlaps something else on your plan.")
    if not cal._cap_ok(start.date(), block.minutes):
        raise MoveRejected("That day already has as much study time as Runway plans for.")
    item = _item_of(plan, block)
    title = item.title if item is not None else "This work"
    due_day = fmt_day(_due(block, dues, tz))
    why = f"{title} is due {due_day}. You moved this session to {fmt_day(start)}."
    new = _placed(plan, block, start, why, settings, tz)
    day = LONG_DAYS[block.start.astimezone(tz).weekday()]
    note = (
        f"Moved {day}'s {block.class_key} block to {LONG_DAYS[start.weekday()]} at {_clock(start)}."
    )
    return Edit(new, note, True, start)


def remove_blocks(plan: Plan, block_ids: Sequence[str]) -> Edit:
    """Take these sessions out of the plan for good. Raises `BlockNotFound` or `BlockDone`.

    The item's study minutes fall by what was removed; with no block left they are 0, and the item
    is no longer planned (a re-plan will not put the time back)."""
    ids = list(dict.fromkeys(block_ids))
    if not ids:
        raise BlockNotFound("")
    gone = [_block(plan, i) for i in ids]
    remaining = tuple(b for b in plan.blocks if b.id not in set(ids))
    totals: dict[str, int] = {}
    for b in gone:
        item = _item_of(plan, b)
        base = totals.get(b.assessment_id, item.minutes if item is not None else 0)
        totals[b.assessment_id] = base - b.minutes
    plan_minutes: dict[str, int] = {}
    items = []
    for item in plan.items:
        if item.assessment_id not in totals:
            items.append(item)
            continue
        left = any(b.assessment_id == item.assessment_id for b in remaining)
        new_total = totals[item.assessment_id]
        if not left or new_total < MIN_BLOCK_MINUTES:
            plan_minutes[item.assessment_id] = 0
            items.append(item)  # kept, so Undo can put a session back
        else:
            plan_minutes[item.assessment_id] = new_total
            items.append(replace(item, minutes=new_total))
    new = replace(plan, blocks=remaining, items=tuple(items))
    tz = gone[0].start.tzinfo
    if len(gone) == 1:
        b = gone[0]
        note = f"Removed {LONG_DAYS[b.start.astimezone(tz).weekday()]}'s {b.class_key} block."
    else:
        keys = sorted({b.class_key for b in gone})
        note = f"Removed {len(gone)} {'/'.join(keys)} blocks."
    return Edit(new, note, True, None, plan_minutes=plan_minutes, removed=tuple(gone))


def add_block(
    plan: Plan,
    assessment_id: str,
    day: date,
    minutes: int,
    *,
    start_time: time | None = None,
    now: datetime,
    events: Sequence[CalendarEvent] = (),
    settings: PlannerSettings = DEFAULT_SETTINGS,
    dues: Mapping[str, datetime] | None = None,
) -> Edit:
    """Put `minutes` of study time for one item on `day`: at `start_time` when given, else the
    earliest free time that day. Over 150 minutes is split into sessions. Raises `MoveRejected`
    (plain words) when it does not fit the planner's rules."""
    tz = now.tzinfo
    item = next((i for i in plan.items if i.assessment_id == assessment_id), None)
    if item is None:
        raise MoveRejected("Runway doesn't plan study time for that item.")
    if minutes % GRID_MINUTES or not MIN_BLOCK_MINUTES <= minutes <= 6 * 60:
        raise MoveRejected("Study blocks are between 30 minutes and 6 hours, in quarter hours.")
    due = (dues or {}).get(assessment_id) or item.due
    due = due.astimezone(tz)
    if day < now.date():
        raise MoveRejected("That day has already passed.")
    if day > due.date():
        raise MoveRejected("That day is after it is due.")
    sizes = [minutes] if minutes <= MAX_BLOCK_MINUTES else _split(minutes, MAX_BLOCK_MINUTES)
    cal = _calendar(plan, events, settings, tz)
    lo = max(now, datetime.combine(day, settings.day_start, tzinfo=tz))
    hi = min(due, datetime.combine(day, settings.day_end, tzinfo=tz))
    window = _window_start(item, settings, tz)
    seq = max((_seq_of(b.id) for b in plan.blocks if b.assessment_id == assessment_id), default=0)
    placed: list[Block] = []
    for size in sizes:
        if start_time is not None and not placed:
            start = datetime.combine(day, start_time, tzinfo=tz)
            if start.minute % GRID_MINUTES or start < now:
                raise MoveRejected("Study blocks start on the quarter hour, from now on.")
            end = start + timedelta(minutes=size)
            if start < lo or end > hi:
                raise MoveRejected("That time is outside the study day or after it is due.")
            if cal._conflict(start, end) is not None:
                raise MoveRejected("That time overlaps something else on your plan.")
            if not cal._cap_ok(day, size):
                raise MoveRejected("That day already has as much study time as Runway plans for.")
        else:
            start = cal.earliest(lo, hi, size)
            if start is None:
                raise MoveRejected("There is no free time that day.")
            end = start + timedelta(minutes=size)
        if window is not None and start < window < end:
            raise MoveRejected("That is too early for this item: Runway starts it a bit later.")
        code = "moved_earlier" if window is not None and end <= window else "lead_time"
        seq += 1
        placed.append(
            Block(
                id=block_id_for(assessment_id, seq),
                assessment_id=assessment_id,
                class_key=item.class_key,
                title=item.title,
                start=start,
                end=end,
                done=False,
                reason=BlockReason(
                    code=code,
                    assessment_id=assessment_id,
                    class_key=item.class_key,
                    kind=item.kind,
                    label=item.label,
                    due=item.due,
                    lead_days=item.lead_days,
                    busy_pull_days=item.busy_pull_days,
                    busy_week_score=None,
                ),
                why=f"{item.title} is due {fmt_day(due)}. You asked Study Buddy for this session.",
            )
        )
        cal.add_block(start, end)
    had = any(b.assessment_id == assessment_id for b in plan.blocks)
    total = (item.minutes if had else 0) + sum(b.minutes for b in placed)
    items = tuple(
        replace(i, minutes=total) if i.assessment_id == assessment_id else i for i in plan.items
    )
    blocks = tuple(sorted((*plan.blocks, *placed), key=_by_start))
    first = placed[0]
    note = (
        f"Added {fmt_hours(sum(b.minutes for b in placed))} of {item.class_key} study on "
        f"{LONG_DAYS[first.start.weekday()]} at {_clock(first.start)}."
    )
    return Edit(
        replace(plan, blocks=blocks, items=items),
        note,
        True,
        first.start,
        plan_minutes={assessment_id: total},
        added=tuple(placed),
    )


def free_slots(
    plan: Plan,
    week_start: date,
    *,
    now: datetime,
    events: Sequence[CalendarEvent] = (),
    settings: PlannerSettings = DEFAULT_SETTINGS,
    min_minutes: int = MIN_FREE_MINUTES,
) -> list[tuple[datetime, datetime]]:
    """Free gaps of at least `min_minutes` inside the day window, for the seven days from
    `week_start`, from `now` on. Study blocks and events are busy; the daily cap is not applied
    (this is a list of open time, not a plan)."""
    tz = now.tzinfo
    cal = _calendar(plan, events, settings, tz)
    slots: list[tuple[datetime, datetime]] = []
    floor = max(MIN_BLOCK_MINUTES, min_minutes)
    for n in range(7):
        day = week_start + timedelta(days=n)
        lo = datetime.combine(day, settings.day_start, tzinfo=tz)
        hi = datetime.combine(day, settings.day_end, tzinfo=tz)
        cursor = max(lo, _ceil_grid(now)) if day == now.date() else lo
        if day < now.date():
            continue
        for busy_start, busy_end in cal.busy:
            if busy_end <= cursor or busy_start >= hi:
                continue
            if busy_start > cursor and (busy_start - cursor) >= timedelta(minutes=floor):
                slots.append((cursor, busy_start))
            cursor = max(cursor, busy_end)
        if hi > cursor and (hi - cursor) >= timedelta(minutes=floor):
            slots.append((cursor, hi))
    return slots
