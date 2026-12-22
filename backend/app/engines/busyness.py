"""Week busyness score (0 to 100), bands and per-day overlap words. Standard library only.

score = clamp(floor(0.5 + A + E + P), 0, 100) where

* A = sum of TYPE_WEIGHTS[type] over assessments due in the 7 days from week_start
  (quiz 6, essay 10, project 17, exam 24, final 30; strictly increasing, all positive),
* E = EVENT_POINTS_PER_HOUR (1.2) * hours of calendar events inside the week,
* P = PLANNED_POINTS_PER_HOUR (0.8) * planned study hours.

Every term is non-negative and non-decreasing in its input, so adding an assessment, event time
or planned hours never lowers the score, and a heavier type never scores lower than a lighter one.
The weights were tuned so the demo weeks reproduce exactly (see README_grades_busyness.md).

Inputs are plain values: dates and naive local datetimes (tzinfo is ignored). Nothing reads the
clock; the week is a parameter. Unknown assessment types, negative or non-finite hours raise
ValueError.

Bands: Light 0-34, Normal 35-59, Heavy 60-79, Crunch 80-100 (scores above 100 clamp to Crunch).
Note: the demo's Dec 7 = 65 holds only when that week has no planned study hours or events; any
planned hours add 0.8 points each (see README_grades_busyness.md).
Rounding is half up (34.5 -> 35, 79.5 -> 80), not Python's banker's rounding.
Per-day overlap, from the number of items on a day: Calm 0-2, Busy 3-4, Overlap 5 and up.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum

MAX_SCORE = 100


class AssessmentType(StrEnum):
    QUIZ = "quiz"
    ESSAY = "essay"
    PROJECT = "project"
    EXAM = "exam"
    FINAL = "final"


TYPE_WEIGHTS: dict[AssessmentType, float] = {
    AssessmentType.QUIZ: 6.0,
    AssessmentType.ESSAY: 10.0,
    AssessmentType.PROJECT: 17.0,
    AssessmentType.EXAM: 24.0,
    AssessmentType.FINAL: 30.0,
}
EVENT_POINTS_PER_HOUR = 1.2
PLANNED_POINTS_PER_HOUR = 0.8

# (band name, highest score in the band), ascending.
BANDS: tuple[tuple[str, int], ...] = (("Light", 34), ("Normal", 59), ("Heavy", 79), ("Crunch", 100))

CALM_MAX = 2
BUSY_MAX = 4


@dataclass(frozen=True)
class Assessment:
    due: date | datetime
    kind: AssessmentType | str

    @property
    def due_date(self) -> date:
        return _as_date(self.due)

    @property
    def type(self) -> AssessmentType:
        try:
            return AssessmentType(self.kind)
        except ValueError:
            raise ValueError(f"unknown assessment type {self.kind!r}") from None


@dataclass(frozen=True)
class CalendarEvent:
    start: datetime
    end: datetime


class OverlapWord(StrEnum):
    CALM = "Calm"
    BUSY = "Busy"
    OVERLAP = "Overlap"


@dataclass(frozen=True)
class WeekBusyness:
    week_start: date
    score: int
    band: str
    exams: int  # exams plus finals due that week


def _as_date(value: date | datetime) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raise ValueError(f"expected a date or datetime, got {value!r}")


def _naive(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError(f"expected a datetime, got {value!r}")
    return value.replace(tzinfo=None)


def _check_hours(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{name} must be a number, got {value!r}")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and not negative, got {value!r}")
    return float(value)


def assessment_points(assessments: Iterable[Assessment], week_start: date) -> float:
    start = _as_date(week_start)
    end = start + timedelta(days=7)
    return math.fsum(TYPE_WEIGHTS[a.type] for a in assessments if start <= a.due_date < end)


def event_hours(events: Iterable[CalendarEvent], week_start: date) -> float:
    """Hours of events inside [week_start, week_start + 7 days); overruns are clipped."""
    start = datetime.combine(_as_date(week_start), time.min)
    end = start + timedelta(days=7)
    total = 0.0
    for event in events:
        lo = max(_naive(event.start), start)
        hi = min(_naive(event.end), end)
        if hi > lo:
            total += (hi - lo).total_seconds() / 3600.0
    return total


def week_score(
    week_start: date,
    assessments: Iterable[Assessment],
    events: Iterable[CalendarEvent],
    planned_hours: float,
) -> int:
    """Busyness score 0 to 100 for the 7 days starting at week_start."""
    planned = _check_hours(planned_hours, "planned_hours")
    raw = (
        assessment_points(assessments, week_start)
        + EVENT_POINTS_PER_HOUR * event_hours(events, week_start)
        + PLANNED_POINTS_PER_HOUR * planned
    )
    return max(0, min(MAX_SCORE, math.floor(raw + 0.5)))


def band(score: float) -> str:
    """Band word for a score. Clamps to 0..100 and rounds half up first."""
    if isinstance(score, bool) or not isinstance(score, int | float) or math.isnan(score):
        raise ValueError(f"score must be a number, got {score!r}")
    clamped = max(0.0, min(float(MAX_SCORE), float(score)))  # also handles +/- infinity
    s = math.floor(clamped + 0.5)
    for name, top in BANDS:
        if s <= top:
            return name
    return BANDS[-1][0]  # pragma: no cover


def week_busyness(
    week_start: date,
    assessments: Iterable[Assessment],
    events: Iterable[CalendarEvent],
    planned_hours: float,
) -> WeekBusyness:
    items = list(assessments)
    score = week_score(week_start, items, events, planned_hours)
    start = _as_date(week_start)
    end = start + timedelta(days=7)
    exams = sum(
        1
        for a in items
        if start <= a.due_date < end and a.type in (AssessmentType.EXAM, AssessmentType.FINAL)
    )
    return WeekBusyness(start, score, band(score), exams)


def overlap_word(item_count: int) -> OverlapWord:
    """Calm 0-2, Busy 3-4, Overlap 5 and up."""
    if isinstance(item_count, bool) or not isinstance(item_count, int) or item_count < 0:
        raise ValueError(f"item_count must be a non-negative int, got {item_count!r}")
    if item_count <= CALM_MAX:
        return OverlapWord.CALM
    if item_count <= BUSY_MAX:
        return OverlapWord.BUSY
    return OverlapWord.OVERLAP


def day_item_count(
    day: date,
    assessments: Iterable[Assessment],
    events: Iterable[CalendarEvent],
    planned_blocks: int = 0,
) -> int:
    """Items on a day: assessments due, events touching the day, plus planned blocks."""
    if (
        isinstance(planned_blocks, bool)
        or not isinstance(planned_blocks, int)
        or planned_blocks < 0
    ):
        raise ValueError(f"planned_blocks must be a non-negative int, got {planned_blocks!r}")
    d = _as_date(day)
    day_start = datetime.combine(d, time.min)
    day_end = day_start + timedelta(days=1)
    due = sum(1 for a in assessments if a.due_date == d)
    touching = sum(1 for e in events if _naive(e.start) < day_end and _naive(e.end) > day_start)
    return due + touching + planned_blocks


def day_overlap(
    day: date,
    assessments: Iterable[Assessment],
    events: Iterable[CalendarEvent],
    planned_blocks: int = 0,
) -> OverlapWord:
    return overlap_word(day_item_count(day, assessments, events, planned_blocks))
