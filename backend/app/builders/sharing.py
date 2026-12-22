"""Sharing and the supporter's view (docs/api-contract.md 3.7 and 3.8).

What a supporter gets is built from the share's scopes, so a field outside them is **absent**:

- `status`: class labels and the busy band of the next three weeks (the base scope, always on)
- `schedule`: adds exam and due-date detail (dates and counts) to the brief
- `grades`: adds the grade on each class; without it no grade field exists anywhere

Never shared, whatever the scopes: Study Buddy chats, instructor feedback, emails. Nothing here
reads them.

The brief is a fixed template filled from the engines' numbers, not model text, so every date and
count in it comes from code (`numbersChecked` holds by construction).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.builders.classes import grades_of
from app.builders.common import initials
from app.builders.home import COMING_WEEKS, DAY_COUNT, summary_of
from app.builders.plan import busy_inputs, month_day, week_band
from app.builders.student import StudentData, load_student, monday_of
from app.models import Share, User, repo
from app.pipeline.timeutil import to_local, zone_for

NEVER_SHAREABLE = ["Study Buddy chats", "instructor feedback", "emails"]
INVITE_DAYS = 7  # an invite code works for a week, then the student makes a new one
SCOPE_ORDER = ("status", "schedule", "grades")
NOTE_MAX = 500
BUSY_BANDS = ("Heavy", "Crunch")


def ordered(scopes: list[str]) -> list[str]:
    return [s for s in SCOPE_ORDER if s in scopes]


# --- ids ---------------------------------------------------------------------------------------


def supporter_id(share: Share) -> str:
    return f"sp_{share.id}"


def invite_id(share: Share) -> str:
    return f"inv_{share.id}"


def student_ref(user: User) -> str:
    return f"st_{user.id}"


def parse_id(value: str, *prefixes: str) -> int | None:
    """ "sp_12" -> 12 when the prefix is allowed; anything else (including "sp_-1") is `None`."""
    for prefix in prefixes:
        head, found, tail = value.partition("_")
        if found and head == prefix.rstrip("_") and tail.isascii() and tail.isdigit():
            return int(tail)
    return None


# --- the student's page ------------------------------------------------------------------------


def _names(db: Session, ids: set[int]) -> dict[int, User]:
    if not ids:
        return {}
    return {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))}


def _log_text(event: str, name: str) -> str:
    if event == "accepted":
        return f"{name} accepted your invite"
    if event == "revoked":
        return f"You stopped sharing with {name}"
    return f"{name} viewed your summary"


def sharing_view(student: User, db: Session) -> dict[str, Any]:
    zone = zone_for(student.timezone)

    def when(moment) -> str:
        return to_local(moment, zone).isoformat(timespec="seconds")

    shares = repo.list_shares(student.id, db)
    people = _names(db, {s.supporter_id for s in shares if s.supporter_id is not None})
    log = repo.list_view_log(student.id, db)
    last_viewed: dict[int, Any] = {}
    for entry in log:  # newest first, so the first "viewed" seen is the latest
        if entry.event == "viewed":
            last_viewed.setdefault(entry.share_id, entry.at)
    by_share = {s.id: s for s in shares}

    supporters = []
    pending = []
    for share in shares:
        if share.status == "active" and share.supporter_id in people:
            person = people[share.supporter_id]
            viewed = last_viewed.get(share.id)
            supporters.append(
                {
                    "id": supporter_id(share),
                    "name": person.name,
                    "initials": initials(person.name),
                    "relationship": share.relationship,
                    "scopes": ordered(share.scopes),
                    "lastViewedAt": None if viewed is None else when(viewed),
                }
            )
        elif share.status == "pending":
            pending.append(
                {
                    "id": invite_id(share),
                    "email": share.invite_email,
                    "relationship": share.relationship,
                    "scopes": ordered(share.scopes),
                    "sentAt": when(share.created_at),
                    "expiresAt": when(share.created_at + timedelta(days=INVITE_DAYS)),
                }
            )

    lines = []
    for entry in log:
        share = by_share[entry.share_id]
        person = people.get(share.supporter_id) if share.supporter_id is not None else None
        if person is not None:
            lines.append({"at": when(entry.at), "text": _log_text(entry.event, person.name)})
    return {
        "supporters": supporters,
        "pendingInvites": pending,
        "viewLog": lines,
        "neverShareable": NEVER_SHAREABLE,
    }


def invite_view(share: Share, link: str, code: str, timezone: str | None) -> dict[str, Any]:
    until = share.created_at + timedelta(days=INVITE_DAYS)
    return {
        "invite": {
            "id": invite_id(share),
            "email": share.invite_email,
            "relationship": share.relationship,
            "scopes": ordered(share.scopes),
            "code": code,
            "link": link,
            "expiresAt": to_local(until, zone_for(timezone)).isoformat(timespec="seconds"),
        }
    }


# --- the supporter's pages ---------------------------------------------------------------------


def _first_name(user: User) -> str:
    return user.name.split()[0] if user.name.split() else user.name


def _meta(user: User) -> str:
    return " · ".join(part for part in (user.year, user.major) if part)


def _labels(data: StudentData) -> list[tuple[Any, str]]:
    return [(cd, cd.latest.label) for cd in data.courses if cd.latest is not None]


def _weeks(data: StudentData) -> list[dict[str, Any]]:
    """The next three weeks from this one, with their band from the busyness engine."""
    busy = busy_inputs(data)
    this_week = monday_of(data.today)
    out = []
    for n in range(COMING_WEEKS):
        start = this_week + timedelta(weeks=n)
        result = week_band(data, start, busy)
        out.append({"start": start, "band": result.band, "score": result.score})
    return out


def _due_counts(data: StudentData, start: date) -> dict[str, int]:
    end = start + timedelta(days=DAY_COUNT)
    counts: dict[str, int] = {}
    for item in busy_inputs(data):
        if start <= item.due_date < end:
            kind = str(item.kind)
            counts[kind] = counts.get(kind, 0) + 1
    return counts


def _public_weeks(weeks: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{"start": w["start"].isoformat(), "load": w["band"]} for w in weeks]


def _updated_at(student: User, db: Session, fallback) -> str:
    sync = repo.latest_sync(student.id, db)
    moment = sync.received_at if sync is not None else fallback
    return to_local(moment, zone_for(student.timezone)).isoformat(timespec="seconds")


def roster_view(supporter: User, db: Session, today: date | None) -> dict[str, Any]:
    students = []
    for share in repo.list_supporter_shares(supporter.id, db):
        student = db.get(User, share.student_id)
        if student is None:
            continue
        data = load_student(student, db, today)
        counts: dict[str, int] = {}
        for _, label in _labels(data):
            counts[label] = counts.get(label, 0) + 1
        students.append(
            {
                "id": student_ref(student),
                "name": student.name,
                "meta": _meta(student),
                "shares": ordered(share.scopes),
                "labelCounts": counts,
                "weeks": _public_weeks(_weeks(data)),
                "updatedAt": _updated_at(student, db, share.created_at),
            }
        )
    return {
        "supporter": {
            "name": supporter.name,
            "initials": initials(supporter.name),
            "role": "Academic advisor",
        },
        "students": students,
    }


def _week_name(index: int, start: date, with_dates: bool) -> str:
    if with_dates:
        return "this week" if index == 0 else month_day(start)
    return ("this week", "next week", "in two weeks")[index]


def brief_view(student: User, data: StudentData, scopes: list[str]) -> dict[str, Any] | None:
    """The fixed-template brief; `None` when there is nothing to say yet (no classes)."""
    labelled = _labels(data)
    if not labelled:
        return None
    first = _first_name(student)
    dates = "schedule" in scopes
    weeks = _weeks(data)

    chips, phrases = [], []
    lead = ("now", "next", "after that")
    for i, week in enumerate(weeks):
        name = _week_name(i, week["start"], dates)
        parts = [week["band"]]
        if dates:
            summary = summary_of(_due_counts(data, week["start"]))
            if summary:
                parts.append(summary)
        parts.append(name)
        chips.append(" · ".join(parts))
        phrases.append(f"a {week['band'].lower()} week {lead[i]} {{{i}}}")
    paragraph = f"{first} has {phrases[0]}, {phrases[1]}, and {phrases[2]}."

    busiest_index = max(range(len(weeks)), key=lambda i: (weeks[i]["score"], -i))
    busiest = weeks[busiest_index]
    busiest_name = _week_name(busiest_index, busiest["start"], dates)
    if busiest["band"] in BUSY_BANDS:
        where = f"The week of {month_day(busiest['start'])}" if dates else busiest_name.capitalize()
        if busiest_index == 0 and dates:
            where = "This week"
        headline = f"{where} is {first}'s busiest stretch"
    else:
        headline = f"The next three weeks look manageable for {first}"

    suggestions = []
    if busiest["band"] in BUSY_BANDS:
        if dates:
            suggestions.append(f"Keep the week of {month_day(busiest['start'])} quiet if you can.")
        else:
            suggestions.append("Expect less time to talk in the busiest week.")
    if any(label == "Needs attention" for _, label in labelled):
        suggestions.append("A friendly check-in about the harder classes would be well timed.")
    if "grades" not in scopes:
        suggestions.append(f"No need to ask about grades. They aren't part of what {first} shares.")
    return {
        "headline": headline,
        "paragraph": paragraph,
        "dataChips": chips,
        "suggestions": suggestions,
        "footnote": (
            f"Written by Runway from what {first} shares. "
            "Every week above is checked against their plan."
        ),
    }


def summary_view(student: User, share: Share, db: Session, today: date | None) -> dict[str, Any]:
    data = load_student(student, db, today)
    scopes = ordered(share.scopes)
    classes = []
    for cd, label in _labels(data):
        row: dict[str, Any] = {"key": cd.course.key, "code": cd.course.code, "label": label}
        if "grades" in scopes:
            grade = grades_of(data, cd)[0]
            if grade is not None:
                row["grade"] = grade
        classes.append(row)
    return {
        "student": {
            "id": student_ref(student),
            "name": student.name,
            "firstName": _first_name(student),
        },
        "shares": scopes,
        "updatedAt": _updated_at(student, db, share.created_at),
        "brief": brief_view(student, data, scopes),
        "classes": classes,
        "weeks": _public_weeks(_weeks(data)),
    }


def note_card_title(supporter: User) -> str:
    return f"{supporter.name} left you a note"
