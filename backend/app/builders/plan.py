"""`GET /api/plan`, `/api/plan/term` and `/api/plan/versions` (docs/api-contract.md 3.4)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.builders.common import ai_text, iso, iso_required, round1
from app.builders.home import BUSY_TYPES, DAY_COUNT, hours_of, summary_of, week_blocks
from app.builders.student import StudentData, monday_of, term_weeks
from app.engines.busyness import Assessment as BusyAssessment
from app.engines.busyness import week_busyness
from app.engines.planedit import QUIET_PREFIXES
from app.models import Assessment, PlanBlock
from app.pipeline.context import CANCELLED

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def month_day(day: date) -> str:
    return f"{MONTHS[day.month - 1]} {day.day}"


def assessments_by_id(data: StudentData) -> dict[int, Assessment]:
    return {a.id: a for cd in data.courses for a in cd.assessments}


def busy_inputs(data: StudentData) -> list[BusyAssessment]:
    """What the busyness engine counts: dated, not cancelled, of a type it knows."""
    out = []
    for cd in data.courses:
        for a in cd.assessments:
            if a.due_at is not None and a.status != CANCELLED and a.type in BUSY_TYPES:
                out.append(BusyAssessment(data.local(a.due_at).date(), a.type))
    return out


def week_band(data: StudentData, start: date, busy: list[BusyAssessment]):
    """Busyness of one week from the engine. No calendar events are stored yet."""
    return week_busyness(start, busy, [], hours_of(week_blocks(data, start)))


def _due_before_today(data: StudentData, items: dict[int, Assessment], row: Any) -> bool:
    """True when a stored not-fitting row is about work that was due before today."""
    raw = row.get("assessment_id") if isinstance(row, dict) else None
    try:
        item = items.get(int(raw)) if raw is not None else None
    except (TypeError, ValueError):
        return False
    if item is None or item.due_at is None:
        return False
    return data.local(item.due_at).date() < data.today


def _not_everything_fits(data: StudentData) -> dict[str, str] | None:
    """What the planner cut or moved, from the stored plan. Both lines are always present: an
    absent one is an empty string. A stored plan in an unexpected shape reads as nothing cut."""
    snapshot = data.plan.snapshot if data.plan else None
    rows = snapshot.get("not_fitting") if isinstance(snapshot, dict) else None
    texts: dict[str, list[str]] = {"cut": [], "moved": []}
    items = assessments_by_id(data)
    for row in rows if isinstance(rows, list) else []:
        kind = row.get("kind") if isinstance(row, dict) else None
        text = row.get("text") if isinstance(row, dict) else None
        if _due_before_today(data, items, row):
            continue  # the plan was stored before this was due; it no longer needs prep
        if isinstance(kind, str) and kind in texts and isinstance(text, str) and text:
            texts[kind].append(text)
    if not any(texts.values()):
        return None
    return {kind: " ".join(lines) for kind, lines in texts.items()}


def _block_view(
    data: StudentData, block: PlanBlock, keys: dict[int, str], items: dict[int, Assessment]
) -> dict[str, Any]:
    target = items.get(block.assessment_id) if block.assessment_id is not None else None
    return {
        "id": block.block_key,
        "classKey": keys.get(block.course_id, "") if block.course_id is not None else "",
        "title": block.title,
        "startsAt": iso_required(data, block.starts_at),
        "endsAt": iso_required(data, block.ends_at),
        "done": block.done,
        # The planner writes these sentences from the block's reason (code, not a model).
        "why": ai_text(block.why_text, "ai" if block.why_text else "basic", True),
        "study": None,
        "material": [],
        "forItem": (
            None
            if target is None or target.due_at is None
            else {"title": target.name, "dueAt": iso(data, target.due_at)}
        ),
    }


def plan_view(data: StudentData, start: date) -> dict[str, Any]:
    """The week beginning `start` (a Monday), from the current plan version."""
    end = start + timedelta(days=DAY_COUNT)
    keys, items = data.course_keys, assessments_by_id(data)
    blocks = week_blocks(data, start)
    deadlines = sorted(
        (
            (a, data.local(a.due_at))
            for a in items.values()
            if a.due_at is not None
            and a.status != CANCELLED
            and start <= data.local(a.due_at).date() < end
        ),
        key=lambda pair: (pair[0].due_at, pair[0].id),
    )
    plan = data.plan
    return {
        "version": f"v{plan.version_no}" if plan else "v0",
        "updatedAt": iso_required(data, plan.created_at) if plan else f"{data.today}T00:00:00",
        "weekStart": start.isoformat(),
        "totalHours": round1(hours_of(blocks)),
        "bandWord": week_band(data, start, busy_inputs(data)).band,
        # What the last skip or move said (`engines.planedit`): kept in the version's reason.
        "quietNote": plan.reason if plan and plan.reason.startswith(QUIET_PREFIXES) else None,
        "notEverythingFits": _not_everything_fits(data) if start == monday_of(data.today) else None,
        "blocks": [_block_view(data, b, keys, items) for b in blocks],
        "events": [],
        "deadlines": [
            {
                "classKey": keys.get(a.course_id, ""),
                "title": a.name,
                "dueAt": iso_required(data, a.due_at),
            }
            for a, _ in deadlines
        ],
    }


def term_view(data: StudentData) -> dict[str, Any]:
    this_week = monday_of(data.today)
    bounds = term_weeks(data)
    if bounds is None:
        return {"weeks": [], "currentWeekStart": this_week.isoformat()}
    first, last = bounds
    busy = busy_inputs(data)
    keys = data.course_keys
    dated = sorted(
        (
            (a, data.local(a.due_at).date())
            for cd in data.courses
            for a in cd.assessments
            if a.due_at is not None and a.status != CANCELLED
        ),
        key=lambda pair: (pair[0].due_at, pair[0].id),
    )
    weeks = []
    start = first
    while start <= last:
        end = start + timedelta(days=DAY_COUNT)
        inside = [(a, day) for a, day in dated if start <= day < end]
        counts: dict[str, int] = {}
        for a, _ in inside:
            if a.type in BUSY_TYPES:
                counts[a.type] = counts.get(a.type, 0) + 1
        result = week_band(data, start, busy)
        weeks.append(
            {
                "weekStart": start.isoformat(),
                "label": "This week" if start == this_week else month_day(start),
                "score": result.score,
                "band": result.band,
                "past": end <= data.today,
                "summary": summary_of(counts) or None,
                "items": [
                    {
                        "classKey": keys.get(a.course_id, ""),
                        "title": a.name,
                        "dueAt": iso_required(data, a.due_at),
                        "kind": "exam" if a.type in ("exam", "final") else "assignment",
                    }
                    for a, _ in inside
                ],
            }
        )
        start = end
    return {"weeks": weeks, "currentWeekStart": this_week.isoformat()}


def versions_view(data: StudentData, versions) -> dict[str, Any]:
    return {
        "versions": [
            {
                "version": f"v{v.version_no}",
                "createdAt": iso_required(data, v.created_at),
                "reason": v.reason,
                "current": v.is_current,
            }
            for v in versions
        ]
    }
