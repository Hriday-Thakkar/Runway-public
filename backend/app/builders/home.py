"""`GET /api/home`: everything on the Home screen in one object (docs/api-contract.md 3.3)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.builders.cards import card_view, is_unresolved, needs_you_cards
from app.builders.classes import class_summary, upcoming
from app.builders.common import iso, round1
from app.builders.student import StudentData, habits_of, monday_of
from app.engines.busyness import Assessment as BusyAssessment
from app.engines.busyness import AssessmentType, week_busyness
from app.models import Assessment

DAY_COUNT = 7
COMING_UP_DAYS = 14
COMING_WEEKS = 3
BUSY_TYPES = {t.value for t in AssessmentType}
PLURAL = {
    "exam": "exams",
    "final": "finals",
    "project": "projects",
    "essay": "essays",
    "quiz": "quizzes",
}
SUMMARY_ORDER = ("final", "exam", "project", "essay", "quiz")


def _dated(data: StudentData) -> list[tuple[Assessment, date]]:
    """Every assessment with a due date, with that date in the student's zone."""
    rows = []
    for cd in data.courses:
        for a in cd.assessments:
            if a.due_at is not None and a.status != "Cancelled":
                rows.append((a, data.local(a.due_at).date()))
    return rows


def _term(data: StudentData) -> dict[str, int]:
    """Week number and the count of teaching weeks. Finals week is not counted, so the demo
    reads "Week 14 of 15" (Dec 14 starts finals). Without finals the weeks run to the term's end."""
    starts = [c.course.term_start for c in data.courses if c.course.term_start]
    ends = [c.course.term_end for c in data.courses if c.course.term_end]
    if not starts or not ends:
        return {"week": 1, "weeks": 1}
    first = monday_of(min(starts))
    finals = [
        data.local(a.due_at).date()
        for cd in data.courses
        for a in cd.assessments
        if a.type == "final" and a.due_at is not None and a.status != "Cancelled"
    ]
    if finals:
        weeks = (monday_of(min(finals)) - first).days // 7
    else:
        weeks = (monday_of(max(ends)) - first).days // 7 + 1
    week = (monday_of(data.today) - first).days // 7 + 1
    weeks = max(weeks, 1)
    return {"week": max(1, min(week, weeks)), "weeks": weeks}


def week_blocks(data: StudentData, start: date):
    """Study blocks of the current plan that start in the week beginning `start`."""
    end = start + timedelta(days=DAY_COUNT)
    return [
        b for b in data.blocks if not b.skipped and start <= data.local(b.starts_at).date() < end
    ]


def hours_of(blocks) -> float:
    return sum((b.ends_at - b.starts_at).total_seconds() for b in blocks) / 3600


def summary_of(counts: dict[str, int]) -> str:
    parts = [
        f"{counts[k]} {PLURAL[k] if counts[k] != 1 else k}" for k in SUMMARY_ORDER if counts.get(k)
    ]
    return " + ".join(parts)


def _coming_weeks(data: StudentData, dated) -> list[dict[str, Any]]:
    this_week = monday_of(data.today)
    busy = [BusyAssessment(day, a.type) for a, day in dated if a.type in BUSY_TYPES]
    weeks = []
    for n in range(1, COMING_WEEKS + 1):
        start = this_week + timedelta(weeks=n)
        end = start + timedelta(days=DAY_COUNT)
        types: dict[str, int] = {}
        for a, day in dated:
            if start <= day < end and a.type in BUSY_TYPES:
                types[a.type] = types.get(a.type, 0) + 1
        if not types:
            continue
        # No calendar events are stored yet, and only this week has planned hours.
        result = week_busyness(start, busy, [], hours_of(week_blocks(data, start)))
        weeks.append(
            {"weekStart": start.isoformat(), "band": result.band, "summary": summary_of(types)}
        )
    return weeks


def _also_today(data: StudentData) -> list[dict[str, Any]]:
    out = []
    for card in data.cards:
        if card.kind == "held" and card.state == "open":
            out.append(
                {
                    "kind": card.kind,
                    "title": card.title,
                    "body": card.explanation_text or "",
                    "href": "/notifications",
                }
            )
    return out


def home_view(data: StudentData) -> dict[str, Any]:
    today = data.today
    week_start = monday_of(today)
    dated = _dated(data)
    habits = habits_of(data)
    blocks = week_blocks(data, week_start)

    summaries = [class_summary(data, cd) for cd in data.courses]
    focus = [s for s in summaries if s["label"] == "Needs attention"]
    focus_key = min(focus, key=lambda s: s["confidence"])["key"] if focus else None
    due_this_week = [
        a
        for a, day in dated
        if a.type != "final"
        and a.status != "Done"
        and today <= day < today + timedelta(days=DAY_COUNT)
    ]
    starts_today = [
        b
        for b in data.blocks
        if not b.done and not b.skipped and data.local(b.starts_at).date() >= today
    ]
    starts_today.sort(key=lambda b: (b.starts_at, b.id))
    next_block = starts_today[0] if starts_today else None

    by_day: dict[date, float] = {}
    for b in blocks:
        day = data.local(b.starts_at).date()
        by_day[day] = by_day.get(day, 0.0) + hours_of([b])

    coming = []
    horizon = today + timedelta(days=COMING_UP_DAYS)
    keys = data.course_keys
    for cd in data.courses:
        for a in upcoming(data, cd):
            if a.type != "final" and data.local(a.due_at).date() < horizon:
                coming.append(a)
    coming.sort(key=lambda a: (a.due_at, a.id))

    changed = next((c for c in data.cards if c.kind == "change" and c.state == "applied"), None)
    first_name = (data.user.name.split() or [""])[0]
    return {
        "today": today.isoformat(),
        "term": _term(data),
        "greeting": {
            "firstName": first_name,
            "dueThisWeek": len(due_this_week),
            "focusClassKey": focus_key,
        },
        "nextBlock": (
            None
            if next_block is None
            else {"id": next_block.block_key, "startsAt": iso(data, next_block.starts_at)}
        ),
        "needsYou": [card_view(data, c) for c in needs_you_cards(data) if is_unresolved(c)],
        "plannedThisWeek": {
            "hours": round1(hours_of(blocks)),
            "classCount": len({b.course_id for b in blocks if b.course_id is not None}),
            "onTimePct": habits.on_time_pct,
            "avgDaysEarly": habits.avg_days_early,
        },
        "classes": summaries,
        "comingUp": [
            {
                "id": f"as_{a.id}",
                "classKey": next(k for cid, k in keys.items() if cid == a.course_id),
                "title": a.name,
                "dueAt": iso(data, a.due_at),
                "status": a.status or None,
                "movedFrom": iso(data, a.moved_from),
            }
            for a in coming
        ],
        "hoursByDay": [
            {
                "date": (day := week_start + timedelta(days=n)).isoformat(),
                "hours": round1(by_day.get(day, 0.0)),
                "isToday": day == today,
            }
            for n in range(DAY_COUNT)
        ],
        "plannedAround": [],
        "comingWeeks": _coming_weeks(data, dated),
        "whatChanged": None if changed is None else card_view(data, changed),
        "alsoToday": _also_today(data),
    }
