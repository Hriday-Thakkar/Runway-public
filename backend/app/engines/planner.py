"""Study planner: `build_plan` and `replan`.

Deterministic: inputs are sorted before use, no set or unsorted dict is iterated, and
time is the `now` parameter. Rules (each is tested, see README.md "Planner"):

- Prep for an assessment starts `lead_days` before its due date. With a planning confidence the
  lead is `ceil(base(kind) * (1 + 3 * (1 - confidence)))` (docs/confidence-spec.md R23); without
  one it falls back to the label table (weaker class starts earlier, plus an extra for the kind).
  Add 1 or 2 days when the due week is busy. Two classes due within a week of each other stagger
  so the lower-confidence one starts first (`stagger_leads`, R26).
- Blocks sit on a 15-minute grid, last 30 to 150 minutes, stay inside the day window,
  never end after the due time, never overlap a calendar event or another block and
  never start before `now`.
- When the lead window is full, sessions are moved earlier (reported as "moved"); when
  no 30-minute slot is left before the due time, the time is "cut". Both carry a plain
  reason and drive `notEverythingFits`.
- `replan` keeps every block marked done and every block of an assessment that did not
  change, byte for byte, and re-places only what changed.
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from types import MappingProxyType

from app.engines.confidence import (
    CONFIG,
    LABELS,
    NEEDS_ATTENTION,
    ON_TRACK,
    STRONG,
    base_lead_days,
    hours_multiplier,
)
from app.engines.confidence import lead_days as lead_days_formula
from app.engines.plantypes import (
    KINDS,
    Assessment,
    Block,
    BlockReason,
    CalendarEvent,
    NotFit,
    Plan,
    PlannedItem,
)

GRID_MINUTES = 15
MIN_BLOCK_MINUTES = 30
MAX_BLOCK_MINUTES = 150

_DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# A due given as a bare date (the demo's finals) is read as 9:00 that day: an exam on a
# date-only day is most likely in the morning, and an early due time is the safe side.
DATE_ONLY_DUE_TIME = time(9, 0)


class PlannerInputError(ValueError):
    """Bad planner input; the message names the field."""


def _frozen(d: Mapping[str, int]) -> Mapping[str, int]:
    return MappingProxyType(dict(sorted(d.items())))


def _is_int(x: object) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


@dataclass(frozen=True)
class LeadTimePolicy:
    """How many days ahead prep starts. Defaults are the demo kit's 6/4/2 (+1 exam, +3 final)."""

    needs_attention_days: int = 6
    on_track_days: int = 4
    strong_days: int = 2
    extra_days_by_kind: Mapping[str, int] = field(
        default_factory=lambda: _frozen(
            {"quiz": 0, "essay": 0, "project": 0, "exam": 1, "final": 3}
        )
    )
    heavy_week_score: int = 60  # busyness of the due week at or above this pulls work earlier
    heavy_pull_days: int = 1
    crunch_week_score: int = 80
    crunch_pull_days: int = 2

    def __post_init__(self) -> None:
        for name in (
            "needs_attention_days",
            "on_track_days",
            "strong_days",
            "heavy_pull_days",
            "crunch_pull_days",
        ):
            v = getattr(self, name)
            if not _is_int(v) or v < 0:
                raise PlannerInputError(f"LeadTimePolicy.{name} must be a non-negative int")
        for kind in sorted(self.extra_days_by_kind):
            v = self.extra_days_by_kind[kind]
            if not _is_int(v) or v < 0:
                raise PlannerInputError(
                    f"LeadTimePolicy.extra_days_by_kind[{kind!r}] must be a non-negative int"
                )
        for name in ("heavy_week_score", "crunch_week_score"):
            v = getattr(self, name)
            if not _is_int(v) or not 0 <= v <= 100:
                raise PlannerInputError(f"LeadTimePolicy.{name} must be an int from 0 to 100")

    def lead_days(self, label: str, kind: str, confidence: float | None = None) -> int:
        """Whole days of prep before the due date.

        With a planning confidence (the normal path) this is the spec's formula, rounded **up** to
        whole days because the schedule works in days: `ceil(base(kind) * (1 + 3 * (1 - c)))`
        (docs/confidence-spec.md R23). Without one it falls back to the label table below.
        """
        if confidence is not None:
            return math.ceil(lead_days_formula(base_lead_days(kind), confidence) - 1e-9)
        by_label = {
            NEEDS_ATTENTION: self.needs_attention_days,
            ON_TRACK: self.on_track_days,
            STRONG: self.strong_days,
        }
        if label not in by_label:
            raise ValueError(f"unknown confidence label {label!r}")
        return by_label[label] + self.extra_days_by_kind.get(kind, 0)

    def pull_days(self, week_score: int | None) -> int:
        if week_score is None:
            return 0
        if week_score >= self.crunch_week_score:
            return self.crunch_pull_days
        if week_score >= self.heavy_week_score:
            return self.heavy_pull_days
        return 0


@dataclass(frozen=True)
class PlannerSettings:
    day_start: time = time(8, 0)
    day_end: time = time(22, 0)
    block_minutes: int = 120  # preferred session length
    max_minutes_per_day: int = 360  # study time cap per day, across classes
    default_minutes_by_kind: Mapping[str, int] = field(
        default_factory=lambda: _frozen(
            {"quiz": 180, "essay": 360, "project": 480, "exam": 360, "final": 480}
        )
    )

    def __post_init__(self) -> None:
        if not _is_int(self.block_minutes) or not _is_int(self.max_minutes_per_day):
            raise ValueError("block_minutes and max_minutes_per_day must be ints")
        if self.max_minutes_per_day < MIN_BLOCK_MINUTES:
            raise ValueError("max_minutes_per_day must be at least 30")
        for kind in KINDS:
            v = self.default_minutes_by_kind.get(kind)
            if not _is_int(v) or v <= 0:
                raise ValueError(f"default_minutes_by_kind[{kind!r}] must be a positive int")
        if not MIN_BLOCK_MINUTES <= self.block_minutes <= MAX_BLOCK_MINUTES:
            raise ValueError("block_minutes must be between 30 and 150")
        if self.block_minutes % GRID_MINUTES:
            raise ValueError("block_minutes must be a multiple of 15")
        if self.day_end <= self.day_start:
            raise ValueError("day_end must be after day_start")
        for t in (self.day_start, self.day_end):
            if t.minute % GRID_MINUTES or t.second or t.microsecond:
                raise ValueError("day window must sit on the 15-minute grid")


DEFAULT_POLICY = LeadTimePolicy()
DEFAULT_SETTINGS = PlannerSettings()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def fmt_day(d: date | datetime) -> str:
    """'Fri Dec 4' without relying on the process locale."""
    return f"{_DAY_NAMES[d.weekday()]} {_MONTH_NAMES[d.month - 1]} {d.day}"


def fmt_hours(minutes: int) -> str:
    h = minutes / 60
    s = f"{h:.2f}".rstrip("0").rstrip(".")
    return f"{s} h"


def _days(n: int) -> str:
    return "1 day" if n == 1 else f"{n} days"


def _label_phrase(class_key: str, label: str) -> str:
    if label == NEEDS_ATTENTION:
        return f"{class_key} needs attention"
    return f"{class_key} is {label.lower()}"


def _ceil_grid(dt: datetime) -> datetime:
    base = dt.replace(second=0, microsecond=0)
    if base != dt:
        base += timedelta(minutes=1)
    rem = base.minute % GRID_MINUTES
    if rem:
        base += timedelta(minutes=GRID_MINUTES - rem)
    return base


def _floor_grid(dt: datetime) -> datetime:
    base = dt.replace(second=0, microsecond=0)
    return base - timedelta(minutes=base.minute % GRID_MINUTES)


def _round_up_minutes(m: int) -> int:
    m = max(m, MIN_BLOCK_MINUTES)
    return -(-m // GRID_MINUTES) * GRID_MINUTES


def _split(total: int, preferred: int) -> list[int]:
    """Split minutes into sessions of `preferred` length, none shorter than 30."""
    out: list[int] = []
    rem = total
    while rem > 0:
        if rem <= MAX_BLOCK_MINUTES and rem <= preferred + MIN_BLOCK_MINUTES - GRID_MINUTES:
            take = rem
        elif rem - preferred < MIN_BLOCK_MINUTES:
            take = rem - MIN_BLOCK_MINUTES
        else:
            take = preferred
        out.append(take)
        rem -= take
    return out


def _seq_of(block_id: str) -> int:
    tail = block_id.rsplit("_", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def block_id_for(assessment_id: str, seq: int) -> str:
    return f"blk_{assessment_id}_{seq}"


# ---------------------------------------------------------------------------
# Free-time search
# ---------------------------------------------------------------------------


class _Calendar:
    """Busy intervals (events and blocks) plus study minutes per day."""

    def __init__(self, settings: PlannerSettings, tz) -> None:
        self.settings = settings
        self.tz = tz
        self.busy: list[tuple[datetime, datetime]] = []
        self.study: dict[date, int] = {}

    def add_busy(self, start: datetime, end: datetime) -> None:
        bisect.insort(self.busy, (start, end))

    def add_block(self, start: datetime, end: datetime) -> None:
        self.add_busy(start, end)
        d = start.date()
        self.study[d] = self.study.get(d, 0) + int((end - start).total_seconds() // 60)

    def _conflict(self, start: datetime, end: datetime) -> tuple[datetime, datetime] | None:
        for s, e in self.busy:
            if s >= end:
                break
            if e > start:
                return (s, e)
        return None

    def _day_bounds(self, d: date, lo: datetime, hi: datetime) -> tuple[datetime, datetime]:
        ds = datetime.combine(d, self.settings.day_start, tzinfo=self.tz)
        de = datetime.combine(d, self.settings.day_end, tzinfo=self.tz)
        return max(lo, ds), min(hi, de)

    def _cap_ok(self, d: date, size: int) -> bool:
        return self.study.get(d, 0) + size <= self.settings.max_minutes_per_day

    def earliest(
        self,
        lo: datetime,
        hi: datetime,
        size: int,
        skip_days: Sequence[date] = (),
        cap: bool = True,
    ) -> datetime | None:
        """Earliest free start. `cap=False` ignores the daily cap (only to explain a cut)."""
        if hi <= lo:
            return None
        d = lo.date()
        step = timedelta(minutes=size)
        while d <= hi.date():
            if d not in skip_days and (not cap or self._cap_ok(d, size)):
                day_lo, day_hi = self._day_bounds(d, lo, hi)
                t = _ceil_grid(day_lo)
                while t + step <= day_hi:
                    c = self._conflict(t, t + step)
                    if c is None:
                        return t
                    t = _ceil_grid(c[1])
            d += timedelta(days=1)
        return None

    def latest(
        self, lo: datetime, hi: datetime, size: int, skip_days: Sequence[date] = ()
    ) -> datetime | None:
        if hi <= lo:
            return None
        d = hi.date()
        step = timedelta(minutes=size)
        while d >= lo.date():
            if d not in skip_days and self._cap_ok(d, size):
                day_lo, day_hi = self._day_bounds(d, lo, hi)
                t = _floor_grid(day_hi - step)
                while t >= day_lo:
                    c = self._conflict(t, t + step)
                    if c is None:
                        return t
                    t = _floor_grid(c[0] - step)
            d -= timedelta(days=1)
        return None


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------


def _aware(dt: datetime) -> bool:
    return dt.tzinfo is not None and dt.utcoffset() is not None


def _validate(
    assessments: Sequence[Assessment],
    events: Sequence[CalendarEvent],
    now: object,
    week_busyness: Mapping[date, int],
) -> None:
    """Reject bad input with PlannerInputError naming the field (nothing vanishes silently)."""
    if not isinstance(now, datetime):
        raise PlannerInputError("now must be a datetime")
    aware = _aware(now)

    def check_dt(value: object, field_name: str, allow_date: bool = False) -> None:
        if isinstance(value, datetime):
            if _aware(value) != aware:
                raise PlannerInputError(
                    f"{field_name} and now must both be naive or both be timezone-aware"
                )
        elif not (allow_date and isinstance(value, date)):
            raise PlannerInputError(f"{field_name} must be a datetime")

    ids = []
    for a in assessments:
        if not isinstance(a, Assessment):
            raise PlannerInputError("assessments must be Assessment objects")
        if not isinstance(a.id, str) or not a.id:
            raise PlannerInputError("assessment id must be a non-empty string")
        ids.append(a.id)
        if a.kind not in KINDS:
            raise PlannerInputError(f"assessment {a.id!r}: unknown kind {a.kind!r}")
        if a.minutes is not None and (not _is_int(a.minutes) or a.minutes <= 0):
            raise PlannerInputError(f"assessment {a.id!r}: minutes must be a positive int")
        check_dt(a.due, f"assessment {a.id!r}: due", allow_date=True)
    if len(ids) != len(sorted(set(ids))):
        raise PlannerInputError("assessment ids must be unique")
    for e in events:
        check_dt(e.start, f"event {e.id!r}: start")
        check_dt(e.end, f"event {e.id!r}: end")
        if e.end <= e.start:
            raise PlannerInputError(f"event {e.id!r}: ends before it starts")
    for k in sorted(week_busyness, key=repr):
        v = week_busyness[k]
        if isinstance(k, datetime) or not isinstance(k, date):
            raise PlannerInputError(f"week_busyness key {k!r} must be a date (a Monday)")
        if k.weekday() != 0:
            raise PlannerInputError(f"week_busyness key {k} is not a Monday")
        if isinstance(v, bool) or not isinstance(v, int | float) or not 0 <= v <= 100:
            raise PlannerInputError(f"week_busyness[{k}] must be a number from 0 to 100")


def _due_of(a: Assessment, tz) -> datetime:
    if isinstance(a.due, datetime):
        return a.due
    return datetime.combine(a.due, DATE_ONLY_DUE_TIME, tzinfo=tz)


def _item_for(
    a: Assessment,
    labels: Mapping[str, str],
    week_busyness: Mapping[date, int],
    policy: LeadTimePolicy,
    settings: PlannerSettings,
    tz,
    confidence: Mapping[str, float] | None = None,
) -> PlannedItem:
    label = labels.get(a.class_key, ON_TRACK)
    if label not in LABELS:
        raise PlannerInputError(f"labels[{a.class_key!r}]: unknown confidence label {label!r}")
    conf = (confidence or {}).get(a.class_key)
    if conf is not None and not 0.0 <= conf <= 1.0:
        raise PlannerInputError(f"confidence[{a.class_key!r}] must be between 0 and 1")
    minutes = a.minutes if a.minutes is not None else settings.default_minutes_by_kind[a.kind]
    if conf is not None and a.minutes is None:
        # Study time scales with confidence the same way the lead time does (spec R24).
        minutes = math.ceil(minutes * hours_multiplier(conf) - 1e-9)
    due = _due_of(a, tz)
    score = week_busyness.get(monday_of(due.date()))
    return PlannedItem(
        assessment_id=a.id,
        class_key=a.class_key,
        title=a.title,
        kind=a.kind,
        due=due,
        minutes=_round_up_minutes(minutes),
        label=label,
        lead_days=policy.lead_days(label, a.kind, conf),
        busy_pull_days=policy.pull_days(score),
    )


def stagger_leads(
    rows: Sequence[tuple[str, str, datetime, int, int]],
    confidence: Mapping[str, float] | None,
    now: datetime,
) -> dict[str, int]:
    """The lead days after the collision rule (spec R26), as `{id: lead_days}`.

    `rows` are `(id, class_key, due, lead_days, busy_pull_days)`. Two assessments of different
    classes due within a week of each other, both classes with a planning confidence and those
    differing: the lower-confidence class starts strictly first and the stronger class gets a short
    sprint (its lead capped at `sprint_days`). A chain of three or more classes works because every
    stronger class is capped first, and then the weaker classes are lengthened until every pair
    holds; leads only grow in that step and the weaker-than relation has no cycle, so it ends.
    Shared by the planner and the week at a glance so the two give the same dates.
    """
    lead = {r[0]: r[3] for r in rows}
    if not confidence:
        return lead
    window = timedelta(days=CONFIG.collision_days)
    ordered = sorted(rows, key=lambda r: (r[2], r[0]))
    pull = {r[0]: r[4] for r in rows}
    due = {r[0]: r[2] for r in rows}
    pairs: list[tuple[str, str]] = []  # (weaker id, stronger id)
    for a, b in itertools.combinations(ordered, 2):
        if a[1] == b[1] or a[2] <= now or b[2] <= now:
            continue
        ca, cb = confidence.get(a[1]), confidence.get(b[1])
        if ca is None or cb is None or ca == cb or abs(a[2] - b[2]) > window:
            continue
        pairs.append((a[0], b[0]) if ca < cb else (b[0], a[0]))
    for _, strong in pairs:
        lead[strong] = min(lead[strong], CONFIG.sprint_days)
    for _ in range(len(rows) + 1):
        changed = False
        for weak, strong in pairs:
            s_start = due[strong].date() - timedelta(days=lead[strong] + pull[strong])
            w_start = due[weak].date() - timedelta(days=lead[weak] + pull[weak])
            if w_start >= s_start:
                needed = (due[weak].date() - s_start).days + 1 - pull[weak]
                if needed > lead[weak]:
                    lead[weak] = needed
                    changed = True
        if not changed:
            break
    return lead


def _apply_collisions(
    items: Sequence[PlannedItem], confidence: Mapping[str, float] | None, now: datetime
) -> list[PlannedItem]:
    """`stagger_leads` applied to planned items."""
    rows = [(i.assessment_id, i.class_key, i.due, i.lead_days, i.busy_pull_days) for i in items]
    lead = stagger_leads(rows, confidence, now)
    return [replace(i, lead_days=lead[i.assessment_id]) for i in items]


def _why(item: PlannedItem, reason: BlockReason, start: datetime) -> str:
    total = item.lead_days + item.busy_pull_days
    if reason.code == "moved_earlier":
        return (
            f"{item.title} is due {fmt_day(item.due)}. The {_days(total)} before it are full, "
            f"so this session moved earlier to {fmt_day(start)}."
        )
    text = (
        f"{item.title} is due {fmt_day(item.due)}. {_label_phrase(item.class_key, item.label)}, "
        f"so prep starts {_days(item.lead_days)} ahead."
    )
    if item.busy_pull_days:
        text += (
            f" The week of {fmt_day(monday_of(item.due.date()))} is busy "
            f"({reason.busy_week_score}/100), so it starts {_days(item.busy_pull_days)} earlier."
        )
    return text


def _plan(
    *,
    assessments: Sequence[Assessment],
    labels: Mapping[str, str],
    confidence: Mapping[str, float] | None = None,
    events: Sequence[CalendarEvent],
    now: datetime,
    week_busyness: Mapping[date, int],
    policy: LeadTimePolicy,
    settings: PlannerSettings,
    keep: Sequence[Block],
    id_pool: Mapping[str, Sequence[str]],
    max_seq: Mapping[str, int],
) -> Plan:
    tz = now.tzinfo
    cal = _Calendar(settings, tz)
    for e in sorted(events, key=lambda e: (e.start, e.end, e.id)):
        cal.add_busy(e.start, e.end)
    kept_minutes: dict[str, int] = {}
    kept_days: dict[str, list[date]] = {}
    kept_moved: dict[str, list[Block]] = {}
    for b in sorted(keep, key=lambda b: (b.start, b.id)):
        cal.add_block(b.start, b.end)
        kept_minutes[b.assessment_id] = kept_minutes.get(b.assessment_id, 0) + b.minutes
        kept_days.setdefault(b.assessment_id, []).append(b.start.date())
        if b.reason.code == "moved_earlier":
            kept_moved.setdefault(b.assessment_id, []).append(b)

    items = sorted(
        _apply_collisions(
            [
                _item_for(a, labels, week_busyness, policy, settings, tz, confidence)
                for a in assessments
            ],
            confidence,
            now,
        ),
        key=lambda i: (i.due, i.assessment_id),
    )
    new_blocks: list[Block] = []
    not_fitting: list[NotFit] = []

    for item in items:
        if item.due <= now:
            continue  # past due: nothing to plan, never listed as overdue
        need = item.minutes - kept_minutes.get(item.assessment_id, 0)
        total_lead = item.lead_days + item.busy_pull_days
        window_start = datetime.combine(
            item.due.date() - timedelta(days=total_lead), settings.day_start, tzinfo=tz
        )
        lo = max(window_start, now)
        moved_hi = min(lo, item.due)  # moved sessions still end by the due time
        score = week_busyness.get(monday_of(item.due.date()))
        used_days = list(kept_days.get(item.assessment_id, []))
        placed: list[tuple[datetime, int, str]] = []  # (start, minutes, reason code)
        cut = 0
        if 0 < need < MIN_BLOCK_MINUTES:
            # Less than one minimum session is left: it cannot be scheduled, so it is cut
            # (the same answer build_plan gave for that remainder, so replan is stable).
            cut, need = need, 0
        queue = _split(need, settings.block_minutes) if need > 0 else []
        short = 0  # remainders under 30 minutes left by shortened sessions
        while queue or short >= MIN_BLOCK_MINUTES:
            if not queue:
                # Remainders add up to at least one session: try them now, so a later
                # replan with the same input finds nothing new to place.
                queue, short = _split(short, settings.block_minutes), 0
            size = queue.pop(0)
            found = None
            # Try the full session, then shorter ones down to the 30-minute minimum.
            for s in range(size, MIN_BLOCK_MINUTES - 1, -GRID_MINUTES):
                t = cal.earliest(lo, item.due, s, used_days)
                if t is None:
                    t = cal.earliest(lo, item.due, s)
                code = "lead_time"
                if t is None and moved_hi > now:
                    t = cal.latest(now, moved_hi, s, used_days) or cal.latest(now, moved_hi, s)
                    code = "moved_earlier"
                if t is not None:
                    found = (t, s, code)
                    break
            if found is None:
                cut += size  # keep trying the rest of the queue
                continue
            t, s, code = found
            rest = size - s
            if rest >= MIN_BLOCK_MINUTES:
                queue.insert(0, rest)
            else:
                short += rest
            cal.add_block(t, t + timedelta(minutes=s))
            used_days.append(t.date())
            placed.append(found)
        cut += short  # under 30 minutes left over: cannot be scheduled

        placed.sort()
        pool = list(id_pool.get(item.assessment_id, ()))
        seq = max_seq.get(item.assessment_id, 0)
        kept_moved_blocks = kept_moved.get(item.assessment_id, [])
        moved_minutes = sum(b.minutes for b in kept_moved_blocks)
        moved_to: date | None = min((b.start.date() for b in kept_moved_blocks), default=None)
        for t, s, code in placed:
            if pool:
                bid = pool.pop(0)
            else:
                seq += 1
                bid = block_id_for(item.assessment_id, seq)
            reason = BlockReason(
                code=code,
                assessment_id=item.assessment_id,
                class_key=item.class_key,
                kind=item.kind,
                label=item.label,
                due=item.due,
                lead_days=item.lead_days,
                busy_pull_days=item.busy_pull_days,
                busy_week_score=score,
            )
            new_blocks.append(
                Block(
                    id=bid,
                    assessment_id=item.assessment_id,
                    class_key=item.class_key,
                    title=item.title,
                    start=t,
                    end=t + timedelta(minutes=s),
                    done=False,
                    reason=reason,
                    why=_why(item, reason, t),
                )
            )
            if code == "moved_earlier":
                moved_minutes += s
                moved_to = t.date() if moved_to is None else min(moved_to, t.date())

        name = f"{item.class_key} {item.title}"
        if moved_minutes:
            not_fitting.append(
                NotFit(
                    kind="moved",
                    assessment_id=item.assessment_id,
                    class_key=item.class_key,
                    minutes=moved_minutes,
                    reason_code="window_full",
                    text=(
                        f"{fmt_hours(moved_minutes)} of {name} prep to {fmt_day(moved_to)}, "
                        f"because the {_days(total_lead)} before it are full."
                    ),
                    moved_to=moved_to,
                )
            )
        if cut:
            left = int((item.due - now).total_seconds() // 60)
            if left < MIN_BLOCK_MINUTES:
                code, why = "due_too_soon", f"because it is due in {left} minutes."
            elif cal.earliest(max(lo, now), item.due, MIN_BLOCK_MINUTES, cap=False) is not None:
                # Free time exists, but every day before the due date already holds the daily
                # study cap: say so, instead of claiming there is no free slot.
                code = "no_free_time"
                why = (
                    f"because the days before it is due {fmt_day(item.due)} already have "
                    f"{fmt_hours(settings.max_minutes_per_day)} of study, your daily limit."
                )
            else:
                code = "no_free_time"
                why = (
                    f"because there is no free 30-minute slot before it is due {fmt_day(item.due)}."
                )
            not_fitting.append(
                NotFit(
                    kind="cut",
                    assessment_id=item.assessment_id,
                    class_key=item.class_key,
                    minutes=cut,
                    reason_code=code,
                    text=f"{fmt_hours(cut)} of {name} prep, {why}",
                )
            )

    blocks = tuple(sorted([*keep, *new_blocks], key=lambda b: (b.start, b.id)))
    return Plan(
        blocks=blocks,
        not_fitting=tuple(sorted(not_fitting, key=lambda n: (n.kind, n.assessment_id))),
        items=tuple(sorted(items, key=lambda i: i.assessment_id)),
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def build_plan(
    *,
    assessments: Sequence[Assessment],
    labels: Mapping[str, str],
    confidence: Mapping[str, float] | None = None,
    events: Sequence[CalendarEvent] = (),
    now: datetime,
    week_busyness: Mapping[date, int] | None = None,
    policy: LeadTimePolicy = DEFAULT_POLICY,
    settings: PlannerSettings = DEFAULT_SETTINGS,
) -> Plan:
    """Build a fresh plan.

    labels: class key -> confidence label (use the blended `effective_label`); a class
        missing from the map is treated as On track.
    confidence: class key -> planning confidence in [0, 1] (the blend). When a class is in this
        map its lead time and study minutes follow the spec's formulas (R23, R24) and the
        collision rule (R26) applies; a class missing from it uses its label.
    week_busyness: Monday of a week -> busyness score 0..100 (from `busyness.week_score`);
        empty or None means no week pulls work earlier.
    """
    _validate(assessments, events, now, week_busyness or {})
    return _plan(
        assessments=assessments,
        labels=labels,
        confidence=confidence,
        events=events,
        now=now,
        week_busyness=week_busyness or {},
        policy=policy,
        settings=settings,
        keep=(),
        id_pool={},
        max_seq={},
    )


def replan(
    previous: Plan,
    *,
    assessments: Sequence[Assessment],
    labels: Mapping[str, str],
    confidence: Mapping[str, float] | None = None,
    events: Sequence[CalendarEvent] = (),
    now: datetime,
    week_busyness: Mapping[date, int] | None = None,
    policy: LeadTimePolicy = DEFAULT_POLICY,
    settings: PlannerSettings = DEFAULT_SETTINGS,
) -> Plan:
    """Re-plan after a change with a minimal diff.

    Kept byte-identical: every block marked done, and every not-done block whose
    assessment did not change (same due time, kind, minutes, label, lead and busy pull)
    and which is still valid (not in the past, not on an event). Blocks of a changed
    assessment are re-placed and reuse their old ids in time order; extra blocks get the
    next sequence numbers.
    """
    if not isinstance(previous, Plan):
        raise PlannerInputError("previous must be a Plan (use Plan.from_dict to reload one)")
    _validate(assessments, events, now, week_busyness or {})
    busyness = week_busyness or {}
    built = [
        _item_for(a, labels, busyness, policy, settings, now.tzinfo, confidence)
        for a in sorted(assessments, key=lambda a: a.id)
    ]
    new_items = {i.assessment_id: i for i in _apply_collisions(built, confidence, now)}
    old_items = {i.assessment_id: i for i in previous.items}
    sorted_events = sorted(events, key=lambda e: (e.start, e.end, e.id))

    def on_event(b: Block) -> bool:
        return any(e.start < b.end and e.end > b.start for e in sorted_events)

    keep: list[Block] = []
    pool: dict[str, list[str]] = {}
    max_seq: dict[str, int] = {}
    for b in sorted(previous.blocks, key=lambda b: (b.start, b.id)):
        max_seq[b.assessment_id] = max(max_seq.get(b.assessment_id, 0), _seq_of(b.id))
        if b.done:
            keep.append(b)
            continue
        item = new_items.get(b.assessment_id)
        if item is None:
            continue  # assessment removed: drop its open blocks
        unchanged = old_items.get(b.assessment_id) == item
        if unchanged and b.start >= now and b.end <= item.due and not on_event(b):
            keep.append(b)
        else:
            pool.setdefault(b.assessment_id, []).append(b.id)

    return _plan(
        assessments=assessments,
        labels=labels,
        confidence=confidence,
        events=events,
        now=now,
        week_busyness=busyness,
        policy=policy,
        settings=settings,
        keep=keep,
        id_pool=pool,
        max_seq=max_seq,
    )


def plan_violations(
    plan: Plan,
    *,
    assessments: Sequence[Assessment],
    events: Sequence[CalendarEvent],
    now: datetime,
    settings: PlannerSettings = DEFAULT_SETTINGS,
) -> list[str]:
    """Check a plan against the hard rules; returns plain messages (empty when valid).

    Blocks marked done are history: they are exempt from the due, past, event, window and
    day-window checks but still must not overlap another block and count toward the daily
    cap. The lead window is checked against `plan.items` (a "lead_time" block starts on or
    after the window start; a "moved_earlier" block ends by it). Usable on any plan,
    including one proposed by an agent.
    """
    out: list[str] = []
    tz = now.tzinfo
    due = {a.id: _due_of(a, tz) for a in assessments}
    items = {i.assessment_id: i for i in plan.items}
    ordered = sorted(plan.blocks, key=lambda b: (b.start, b.id))
    ids = [b.id for b in ordered]
    if len(ids) != len(sorted(set(ids))):
        out.append("duplicate block ids")
    if list(plan.blocks) != ordered:
        out.append("blocks are not sorted by (start, id)")
    latest_end: Block | None = None
    for b in ordered:
        if latest_end is not None and b.start < latest_end.end:
            out.append(f"{b.id} overlaps {latest_end.id}")
        if latest_end is None or b.end > latest_end.end:
            latest_end = b
    per_day: dict[date, int] = {}
    for b in ordered:
        per_day[b.start.date()] = per_day.get(b.start.date(), 0) + b.minutes
    for d in sorted(per_day):
        if per_day[d] > settings.max_minutes_per_day:
            out.append(f"{d} has {per_day[d]} study minutes, over the daily cap")
    for b in ordered:
        m = b.minutes
        if not MIN_BLOCK_MINUTES <= m <= MAX_BLOCK_MINUTES:
            out.append(f"{b.id} lasts {m} minutes")
        for t in (b.start, b.end):
            if t.minute % GRID_MINUTES or t.second or t.microsecond:
                out.append(f"{b.id} is off the 15-minute grid")
        if b.done:
            continue
        if b.assessment_id not in due:
            out.append(f"{b.id} has no assessment")
        elif b.end > due[b.assessment_id]:
            out.append(f"{b.id} ends after its due time")
        if b.start < now:
            out.append(f"{b.id} is in the past")
        if b.start.date() != b.end.date() or not (
            settings.day_start <= b.start.time() and b.end.time() <= settings.day_end
        ):
            out.append(f"{b.id} is outside the day window")
        for e in events:
            if e.start < b.end and e.end > b.start:
                out.append(f"{b.id} overlaps event {e.id}")
        item = items.get(b.assessment_id)
        if item is not None:
            window_start = datetime.combine(
                item.due.date() - timedelta(days=item.lead_days + item.busy_pull_days),
                settings.day_start,
                tzinfo=tz,
            )
            if b.reason.code == "moved_earlier":
                if b.end > window_start:
                    out.append(f"{b.id} is marked moved earlier but sits in its lead window")
            elif b.start < window_start:
                out.append(f"{b.id} starts before its lead window")
    return out


def mark_done(plan: Plan, block_id: str, done: bool = True) -> Plan:
    """Return the plan with one block marked done (or not done)."""
    found = False
    blocks = []
    for b in plan.blocks:
        if b.id == block_id:
            found = True
            b = replace(b, done=done)
        blocks.append(b)
    if not found:
        raise KeyError(block_id)
    return replace(plan, blocks=tuple(blocks))
