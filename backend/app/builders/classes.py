"""Class summaries (Home, `GET /api/classes`) and the class page (`GET /api/classes/{key}`)."""

from __future__ import annotations

from typing import Any

from app.builders.common import iso, round1
from app.builders.student import CourseData, StudentData, active_assessments, grade_of
from app.engines.grades import (
    DEFAULT_CUTOFFS,
    NeededStatus,
    grade_needed,
    scale_letter,
    scale_standing,
)
from app.models import Assessment, Course

# What a Why row's source key (`app.engines.confidence.SRC_*`) is called on screen.
SOURCE_LABELS = {
    "gradebook": "Canvas · Gradebook",
    "trend": "Canvas · Gradebook",
    "latest_item": "Canvas · Latest grade",
    "class_stats": "Canvas · Class statistics",
    "feedback": "Canvas · Instructor feedback",
    "habits": "Your submission history",
    "rule": "Runway rule",
}


def source_id(source_key: str, class_key: str) -> str:
    """`src_gradebook_STAT`: the id `GET /api/sources/{id}` is asked for."""
    return f"src_{source_key}_{class_key}"


def scale_of(cd: CourseData) -> tuple[str, list[tuple[str, float]]]:
    """(source, cut-offs best first) for one class: see `course_scale`."""
    return course_scale(cd.course)


def course_scale(course: Course) -> tuple[str, list[tuple[str, float]]]:
    """(source, cut-offs best first) for one class: its own syllabus scale when the syllabus gave a
    consistent one, otherwise the default UW scale. The stored JSON is checked again here, since a
    wrong scale would show a wrong letter."""
    raw = course.grading_scale
    if isinstance(raw, dict):
        items = raw.get("cutoffs")
        try:
            cuts = [(str(c["letter"]), float(c["minPct"])) for c in items or []]
        except (KeyError, TypeError, ValueError):
            cuts = []
        floors = [f for _, f in cuts]
        letters = [letter for letter, _ in cuts]
        ok = (
            len(cuts) >= 3
            and len(set(letters)) == len(letters)
            and all(0 <= f <= 100 for f in floors)
            and all(a > b for a, b in zip(floors, floors[1:], strict=False))
        )
        if ok:
            return "syllabus", cuts
    return "default", list(DEFAULT_CUTOFFS)


def goal_of(cd: CourseData) -> dict[str, Any] | None:
    course = cd.course
    if course.goal_pct is None:
        return None
    cutoffs = scale_of(cd)[1]
    floors = dict(cutoffs)
    if course.goal_letter in floors and scale_of(cd)[0] == "syllabus":
        # the goal letter means what this class's syllabus says it means
        return {"letter": course.goal_letter, "pct": floors[course.goal_letter]}
    letter = course.goal_letter or scale_letter(course.goal_pct, cutoffs)
    return {"letter": letter, "pct": course.goal_pct}


def confidence_of(cd: CourseData) -> dict[str, Any] | None:
    """The class page's `confidence` (contract `ClassConfidence`); None before a first score."""
    snap, before = cd.latest, cd.previous
    if snap is None:
        return None
    return {
        "label": snap.label,
        "value": snap.runway_value,
        "previous": None if before is None else before.runway_value,
        "reason": None,
        "student": snap.student_value,
        "blend": snap.value,
    }


def upcoming(data: StudentData, cd: CourseData) -> list[Assessment]:
    """Work still ahead, soonest first: due today or later and not done."""
    start = data.today
    return [
        a
        for a in active_assessments(cd)
        if a.due_at is not None and a.status != "Done" and data.local(a.due_at).date() >= start
    ]


def grades_of(data: StudentData, cd: CourseData) -> tuple[float | None, float | None, str | None]:
    """(Canvas's grade, the grade confidence uses, the letter). Canvas's own total wins."""
    computed = grade_of(data, cd)
    mine = None if computed.percent is None else round1(computed.percent)
    shown = cd.course.canvas_current_score
    canvas = round1(shown) if shown is not None else mine
    letter = None if canvas is None else scale_letter(canvas, scale_of(cd)[1])
    return canvas, mine, letter


def class_summary(data: StudentData, cd: CourseData) -> dict[str, Any]:
    course = cd.course
    canvas, _, letter = grades_of(data, cd)
    ahead = upcoming(data, cd)
    snap = cd.latest
    source, cutoffs = scale_of(cd)
    return {
        "key": course.key,
        "code": course.code,
        "short": course.short_name or course.name,
        "color": course.color_key,
        "letter": letter,
        "grade": canvas,
        # This class's own letter boundaries (from its syllabus when it gave them) and where the
        # grade sits on them: "B, 3.1 points to AB".
        "scale": {
            "source": source,
            "cutoffs": [{"letter": name, "minPct": floor} for name, floor in cutoffs],
        },
        "standing": None if canvas is None else scale_standing(canvas, cutoffs),
        "goal": goal_of(cd),
        "confidence": None if snap is None else snap.value,
        "label": None if snap is None else snap.label,
        "next": (
            None if not ahead else {"item": ahead[0].name, "dueAt": iso(data, ahead[0].due_at)}
        ),
    }


def _final_needed(data: StudentData, cd: CourseData) -> dict[str, float]:
    """The score needed on the final for the goal letter and the one below it, from the engine.

    Empty when the weights are not known, the final is already graded, or nothing is reachable.
    """
    goal = goal_of(cd)
    finals = [a for a in active_assessments(cd) if a.type == "final"]
    weights = {g.id: g.weight_pct for g in cd.groups}
    total = sum(w or 0.0 for w in weights.values())
    if goal is None or not finals or total <= 0:
        return {}
    final = finals[0]
    weight = weights.get(final.group_id)
    if not weight or any(
        (s := data.submissions.get(f.id)) is not None and s.score is not None for f in finals
    ):
        return {}
    current = grade_of(data, cd).percent
    if current is None:
        return {}
    # The goal letter and the one below it, on this class's own scale (its syllabus's boundaries).
    cutoffs = scale_of(cd)[1]
    names = [letter for letter, _ in cutoffs]
    letters = names[names.index(goal["letter"]) :][:2] if goal["letter"] in names else []
    floors = dict(cutoffs)
    needed: dict[str, float] = {}
    for letter in letters:
        try:
            result = grade_needed(current, weight / total, floors[letter])
        except ValueError:  # a grade the engine will not take (over 150% with extra credit)
            return {}
        if result.status is NeededStatus.REACHABLE and result.needed is not None:
            needed[letter] = round1(result.needed)
    return needed


def _why(cd: CourseData) -> list[dict[str, Any]]:
    snap = cd.latest
    if snap is None:
        return []
    rows = []
    for row in snap.reasons or []:
        key = row.get("source", "rule")
        rows.append(
            {
                "dir": row.get("dir", "flat"),
                "text": row.get("text", ""),
                "source": {
                    "id": source_id(key, cd.course.key),
                    "label": SOURCE_LABELS.get(key, "Canvas"),
                },
            }
        )
    return rows


def _to_study(data: StudentData, cd: CourseData) -> list[dict[str, Any]]:
    """Titles of this class's planned blocks, once each, with the first block's time."""
    seen: dict[str, Any] = {}
    for block in data.blocks:
        if block.course_id == cd.course.id and not block.done and block.title not in seen:
            seen[block.title] = block
    return [
        {
            "topic": title,
            "quote": None,
            "inPlan": {
                "blockId": block.block_key,
                "startsAt": iso(data, block.starts_at),
                "hours": round((block.ends_at - block.starts_at).total_seconds() / 3600, 2),
            },
        }
        for title, block in seen.items()
    ]


def _coming_up(data: StudentData, cd: CourseData) -> list[dict[str, Any]]:
    kinds = {"exam": "exam", "final": "final"}
    return [
        {
            "title": a.name,
            "dueAt": iso(data, a.due_at),
            "sourceNote": "From Canvas",
            "kind": kinds.get(a.type, "assignment"),
        }
        for a in upcoming(data, cd)
    ]


def _dicts(value: Any) -> list[dict[str, Any]]:
    """The dicts in a stored list; anything else (a damaged row) is nothing."""
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def syllabus_view(cd: CourseData, canvas: float | None) -> dict[str, Any]:
    """What Runway read from this class's syllabus, for the class page (A5).

    `status` is `none` (nothing read yet), `ok`, `held` (instruction-like text, nothing kept) or
    `empty` (read, nothing usable). Every fact here passed the checks in `app.ai.syllabus`; the
    quotes are the syllabus's own words."""
    ctx = cd.course.syllabus_context
    source, cutoffs = scale_of(cd)
    out: dict[str, Any] = {
        "status": "none",
        "scale": {"source": source, "cutoffs": [{"letter": k, "minPct": v} for k, v in cutoffs]},
        "standing": None if canvas is None else scale_standing(canvas, cutoffs),
        "groups": [],
        "assessments": [],
        "policies": [],
        "conflicts": [],
        "sources": [],
        "readAt": None,
        # Files Runway downloaded for this class, by name: ok, or why no text came from it
        "files": [{"name": name, "status": status} for name, status in cd.files],
    }
    if not isinstance(ctx, dict):
        return out
    status = ctx.get("status")
    # "pending": a read that could not finish and has not produced anything yet
    out["status"] = (
        status
        if status in ("ok", "held", "empty")
        else ("none" if status == "pending" else "empty")
    )
    out["readAt"] = ctx.get("extractedAt")
    out["sources"] = [str(x.get("title", "")) for x in _dicts(ctx.get("sources"))]
    if out["status"] != "ok":
        return out
    out["groups"] = [
        {"name": g.get("name"), "weightPct": g.get("weightPct")} for g in _dicts(ctx.get("groups"))
    ]
    out["assessments"] = [
        {"name": a.get("name"), "kind": a.get("kind"), "date": a.get("date")}
        for a in _dicts(ctx.get("assessments"))
    ]
    out["policies"] = [
        {"topic": p.get("topic"), "quote": p.get("quote")} for p in _dicts(ctx.get("policies"))
    ]
    out["conflicts"] = _dicts(ctx.get("conflicts"))
    return out


def class_detail(data: StudentData, cd: CourseData) -> dict[str, Any]:
    course = cd.course
    canvas, mine, letter = grades_of(data, cd)
    return {
        "class": {
            "key": course.key,
            "code": course.code,
            "name": course.name,
            "instructor": course.instructor or "",
        },
        "grade": {"canvas": canvas, "forConfidence": mine, "letter": letter},
        "goal": goal_of(cd),
        "confidence": confidence_of(cd),
        "finalNeeded": _final_needed(data, cd),
        "why": _why(cd),
        "standingNote": None,
        "toStudy": _to_study(data, cd),
        "comingUp": _coming_up(data, cd),
        "syllabus": syllabus_view(cd, canvas),
    }
