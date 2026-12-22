"""`GET /api/plan/glance`: the week at a glance (docs/api-contract.md 3.4).

Prep start dates come from the planner's own lead-time policy (`app.engines.planner`), the overlap
words and the week's band from `app.engines.busyness`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

from app.builders.common import iso_required
from app.builders.home import DAY_COUNT
from app.builders.plan import busy_inputs, month_day, week_band
from app.builders.student import (
    CourseData,
    StudentData,
    active_assessments,
    monday_of,
    term_weeks,
)
from app.engines import busyness
from app.engines.busyness import overlap_word
from app.engines.confidence import CONFIG, confidence_for_label
from app.engines.planner import LeadTimePolicy, stagger_leads
from app.engines.plantypes import KINDS
from app.models import Assessment

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
POLICY = LeadTimePolicy()
DEFAULT_LABEL = "On track"
COUNT_WORDS = ("", "a", "two", "three", "four", "five", "six", "seven", "eight", "nine")
TAIL = "Runway staggers the starts so no day carries everything."


def default_week(data: StudentData) -> date:
    """The week the screen opens on: next week, the one a student is planning for."""
    return monday_of(data.today) + timedelta(days=DAY_COUNT)


def _label(cd: CourseData) -> str:
    return cd.latest.label if cd.latest else DEFAULT_LABEL


def _short(cd: CourseData, a: Assessment) -> str:
    if a.type == "exam":
        return f"{cd.course.key} {'midterm' if 'midterm' in a.name.lower() else 'exam'}"
    if a.type == "final":
        return f"{cd.course.key} final"
    return f"{a.name} due"


def _noun(a: Assessment) -> str:
    if a.type == "exam":
        return "midterm" if "midterm" in a.name.lower() else "exam"
    return {"other": "assignment"}.get(a.type, a.type)


def _counted(n: int, word: str) -> str:
    if n == 1:
        return f"{'an' if word[0] in 'aeiou' else 'a'} {word}"
    plural = "quizzes" if word == "quiz" else f"{word}s"
    return f"{COUNT_WORDS[n] if n < len(COUNT_WORDS) else n} {plural}"


def _summary(due: list[tuple[Assessment, date]]) -> str | None:
    """ "Two midterms and a project land Tue–Fri. Runway staggers…", or None with nothing due."""
    if not due:
        return None
    groups: dict[str, int] = {}
    for a, _ in due:
        groups[_noun(a)] = groups.get(_noun(a), 0) + 1
    parts = [_counted(n, w) for w, n in sorted(groups.items(), key=lambda kv: -kv[1])]
    listed = ", ".join(parts[:-1]) + f" and {parts[-1]}" if len(parts) > 1 else parts[0]
    first, last = due[0][1].weekday(), due[-1][1].weekday()
    when = f"on {DAYS[first]}" if first == last else f"{DAYS[first]}–{DAYS[last]}"
    verb = "lands" if len(due) == 1 else "land"
    return f"{listed[0].upper()}{listed[1:]} {verb} {when}. {TAIL}"


def glance_view(
    data: StudentData, start: date, overrides: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """The week at a glance. `overrides` (class key -> label) answers "what if": the lead times
    and chips use those labels as if they were true. Nothing is stored."""
    overrides = overrides or {}
    end = start + timedelta(days=DAY_COUNT - 1)
    # First every open assessment with its lead time from the class's planning confidence (the same
    # number the planner uses, so the dates match the plan; a class with no number yet falls back to
    # its label, as the planner does; a what-if label moves the class to the nearest edge of that
    # label). Then the planner's collision rule, so two classes due close together stagger here as
    # they do in the plan.
    entries: list[tuple[CourseData, Assessment, date, str, int]] = []
    confidence: dict[str, float] = {}
    for cd in data.courses:
        key = cd.course.key
        conf = cd.latest.value if cd.latest else None
        if key in overrides:
            conf = confidence_for_label(
                CONFIG.shrink_default if conf is None else conf, overrides[key]
            )
        if conf is not None:
            confidence[key] = conf
        for a in active_assessments(cd):
            if a.due_at is None or a.status == "Done":
                continue
            sub = data.submissions.get(a.id)
            if sub is not None and (sub.score is not None or sub.submitted_at is not None):
                continue  # handed in or graded: the planner makes no prep for it, so neither do we
            label = overrides.get(key) or _label(cd)
            entries.append(
                (cd, a, data.local(a.due_at).date(), label, POLICY.lead_days(label, a.type, conf))
            )
    # The busy-week pull the planner adds (a heavy or crunch due week starts prep earlier), from the
    # same busyness score over the same planned kinds, so the dates here are the plan's dates.
    planned = [
        busyness.Assessment(data.local(a.due_at), a.type)
        for _, a, _, _, _ in entries
        if a.type in KINDS
    ]
    pull_of: dict[date, int] = {}
    for _, _a, due_day, _, _ in entries:
        week = monday_of(due_day)
        if week not in pull_of:
            pull_of[week] = POLICY.pull_days(busyness.week_score(week, planned, (), 0.0))
    midnight = datetime.combine(data.today, time.min, tzinfo=data.zone)
    staggered = stagger_leads(
        [
            (str(a.id), cd.course.key, data.local(a.due_at), lead, pull_of[monday_of(due_day)])
            for cd, a, due_day, _, lead in entries
            if a.type in KINDS  # the planner makes no prep for other kinds
        ],
        confidence,
        midnight,
    )
    lanes: list[tuple[dict[str, Any], date, date, Assessment]] = []
    for cd, a, due_day, label, own_lead in entries:
        lead = staggered.get(str(a.id), own_lead)
        if a.type in KINDS:
            lead += pull_of[monday_of(due_day)]  # the days before the due date prep starts
        prep = due_day - timedelta(days=lead)
        if prep > end or due_day < start:
            continue
        lanes.append(
            (
                {
                    "assessmentId": f"as_{a.id}",
                    "classKey": cd.course.key,
                    "name": f"{cd.course.code} {a.name}",
                    "short": _short(cd, a),
                    "label": label,
                    "prepStartsOn": prep.isoformat(),
                    "dueAt": iso_required(data, a.due_at),
                    "startedBeforeWeek": prep < start,
                    "endsAfterWeek": due_day > end,
                    "startsAheadDays": lead,
                },
                prep,
                due_day,
                a,
            )
        )
    lanes.sort(key=lambda lane: (lane[0]["dueAt"], lane[0]["assessmentId"]))

    overlap = []
    for n in range(DAY_COUNT):
        day = start + timedelta(days=n)
        count = sum(1 for _, prep, due, _a in lanes if prep <= day <= due)
        overlap.append({"date": day.isoformat(), "count": count, "word": str(overlap_word(count))})
    peak = max(range(DAY_COUNT), key=lambda n: (overlap[n]["count"], -n))
    band = week_band(data, start, busy_inputs(data)).band
    headline = (
        f"{band} week: {overlap[peak]['count']} things overlap on {DAYS[peak]}"
        if overlap[peak]["count"] >= 3
        else f"{band} week: prep is spread out"
    )
    due_in_week = [(a, due) for _, _, due, a in lanes if start <= due <= end]

    bounds = term_weeks(data)
    last = bounds[1] if bounds else monday_of(data.today)
    weeks = []
    cursor = monday_of(data.today)
    while cursor <= max(last, start):
        weeks.append({"weekStart": cursor.isoformat(), "label": month_day(cursor)})
        cursor += timedelta(days=DAY_COUNT)
    return {
        "weekStart": start.isoformat(),
        "weeks": weeks,
        "headline": {"band": band, "text": headline},
        "summary": _summary(due_in_week),
        "confidenceChips": [
            {
                "classKey": cd.course.key,
                "name": re.sub(r"\s*\d+\w*$", "", cd.course.code),
                "label": overrides.get(cd.course.key) or _label(cd),
            }
            for cd in data.courses
        ],
        "lanes": [lane for lane, _, _, _ in lanes],
        "overlap": overlap,
        "calendar": [],
    }
