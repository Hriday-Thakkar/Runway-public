"""`GET /api/sources/{id}`: the source behind a derived number, for the side drawer.

Ids are `src_ann{canvasId}` (what a decision card quotes) and `src_{kind}_{CLASS}` (what a class
page's Why rows point to, see `app.builders.classes.source_id`). Text is plain text, never HTML.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.builders.classes import grades_of
from app.builders.student import CourseData, StudentData, habits_of
from app.models import repo
from app.pipeline.cards import source_label

ANNOUNCEMENT = re.compile(r"^src_ann(\d{1,18})$")
WHY = re.compile(r"^src_(gradebook|trend|latest_item|class_stats|feedback|habits|rule)_(\w{1,32})$")
EARLIEST = datetime.min.replace(tzinfo=UTC)


def _doc(id_: str, kind: str, title: str, meta: str, text: str, highlight: str | None) -> dict:
    return {
        "id": id_,
        "kind": kind,
        "title": title,
        "meta": meta,
        "text": text,
        "highlight": highlight if highlight and highlight in text else None,
    }


def _graded(data: StudentData, cd: CourseData):
    """(assessment, submission) pairs with a score, oldest graded first."""
    rows = []
    for a in cd.assessments:
        sub = data.submissions.get(a.id)
        if sub is not None and sub.score is not None and (a.points_possible or 0) > 0:
            rows.append((a, sub))
    rows.sort(key=lambda r: (r[1].graded_at is None, r[1].graded_at or EARLIEST, r[0].id))
    return rows


def _pct(score: float, points: float) -> str:
    return f"{score / points * 100:.1f}".rstrip("0").rstrip(".")


def _number(value: float) -> str:
    return f"{value:g}"


def _announcement(data: StudentData, db: Session, id_: str, canvas_id: int) -> dict | None:
    rows = [a for a in repo.list_announcements(data.user.id, db) if a.canvas_id == canvas_id]
    if not rows:
        return None
    row = rows[0]
    cd = next((c for c in data.courses if c.course.id == row.course_id), None)
    code = cd.course.code if cd else ""
    quote = next((c.quote_text for c in data.cards if c.source_ref == id_ and c.quote_text), None)
    return _doc(
        id_,
        "announcement",
        row.title,
        source_label(row.author, code),
        row.body,
        quote,
    )


def _why_source(data: StudentData, db: Session, id_: str, key: str, class_key: str) -> dict | None:
    cd = data.course(class_key)
    if cd is None:
        return None
    course = cd.course
    graded = _graded(data, cd)
    if key in ("gradebook", "trend"):
        canvas, _, letter = grades_of(data, cd)
        lines = [f"{a.name}: {_number(s.score)}/{_number(a.points_possible)}" for a, s in graded]
        head = "No grade yet." if canvas is None else f"Current grade: {canvas}% ({letter})."
        if course.goal_pct is not None:
            head += f" Your goal: {course.goal_letter or ''} ({_number(course.goal_pct)}%)."
        text = "\n".join([head, *lines])
        return _doc(
            id_, "gradebook", f"{course.code} gradebook", f"{course.code} · Canvas gradebook",
            text, None if canvas is None else f"{canvas}%",
        )  # fmt: skip
    if key in ("latest_item", "class_stats"):
        if not graded:
            return None
        a, sub = graded[-1]
        points = f"{_number(sub.score)}/{_number(a.points_possible)}"
        mine = f"{points} ({_pct(sub.score, a.points_possible)}%)"
        if key == "latest_item":
            text = f"{a.name}: {mine}."
            return _doc(
                id_, "grade", f"{a.name} grade", f"{course.code} · Canvas gradebook", text, mine
            )
        if sub.class_mean is None:
            return None
        mine = _pct(sub.score, a.points_possible)
        text = f"Class mean: {_number(sub.class_mean)}%. Your score: {mine}%."
        return _doc(
            id_, "stats", f"{a.name} statistics", f"{course.code} · Canvas statistics",
            text, f"Class mean: {_number(sub.class_mean)}%",
        )  # fmt: skip
    if key == "feedback":
        sub_ids = [s.id for a, s in graded]
        comments = repo.list_feedback(data.user.id, db, sub_ids) if sub_ids else []
        if not comments:
            return None
        who = comments[0].author or "Instructor"
        text = " ".join(c.text for c in comments)
        return _doc(
            id_, "feedback", "Instructor feedback", f"{who} · {course.code} · Canvas", text, None
        )
    if key == "habits":
        h = habits_of(data)
        early = f"{h.avg_days_early:g} days early"
        text = f"On time: {h.on_time_pct}% of work this term. Average: {early}."
        return _doc(
            id_, "history", "Your submission history", "Canvas submissions this term",
            text, f"{h.on_time_pct}%",
        )  # fmt: skip
    text = (
        "Runway never rates a class as Needs attention from habits alone, and early in the term "
        "it keeps the rating steady until enough work is graded."
    )
    return _doc(id_, "history", "How Runway rates a class", "Runway's rules", text, None)


def source_view(data: StudentData, db: Session, id_: str) -> dict[str, Any] | None:
    """The source document for `id_`, or None when there is no such source for this student."""
    if (match := ANNOUNCEMENT.match(id_)) is not None:
        return _announcement(data, db, id_, int(match.group(1)))
    if (match := WHY.match(id_)) is not None:
        return _why_source(data, db, id_, match.group(1), match.group(2))
    return None
