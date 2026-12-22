"""Reading each class's syllabus after a sync (plan task A5; spec `docs/canvas-ingest-spec.md` 9).

Three steps, so no database transaction is open while the model works (the pipeline's rule):

1. `plan_reads` finds, per class, the syllabus text the extension stored (the Syllabus tab, and any
   course page or file whose purpose is `syllabus` or `schedule`) and skips a class whose text has
   not changed since the last read (its hash is on the course);
2. the caller asks the model (`app.ai.syllabus.extract_syllabus`);
3. `store_result` keeps what survived verification on the course: the class's own letter-grade
   boundaries (`grading_scale`) and the rest as context (`syllabus_context`).

Canvas structured data wins (spec rule 2): nothing here changes a due date, a weight or an
assessment. A syllabus date that disagrees with Canvas is recorded as a conflict and reported in
one `update` card, so the student sees it; no assessment is added or moved. An instruction-like
syllabus is held: a `held` card says so and nothing from it is stored. No syllabus text or
model text is logged or put in a card; cards use fixed sentences and the course code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.ai.syllabus import SyllabusFacts, SyllabusResult, SyllabusSource, content_hash
from app.models import Course, CourseDocument, DecisionCard, repo
from app.models.types import utcnow

PURPOSES = ("syllabus", "schedule")
# Where the extension found a document besides the Syllabus tab: a class's front page and a page
# its Pages search turned up for "syllabus" or "grading". Their titles ("Home", "Grading Policy") do
# not say "syllabus", so they are read by where they were found.
DISCOVERED = ("front_page", "pages_search")
MAX_SOURCES = 8
MAX_FILE_SOURCES = 2
_FILE_RANK = {"pdf": 0, "docx": 1, "html": 2, "htm": 2, "txt": 2}  # PDF > Word > the rest
RETRY_AFTER = timedelta(hours=6)  # after a read that could not finish, wait before trying again
PASTE_KEY = "student_paste"  # the document a student pastes in; a Canvas sync never overwrites it
MAX_PASTE_CHARS = 60_000


@dataclass(frozen=True)
class SyllabusWork:
    course_id: int
    code: str
    term_start: Any
    term_end: Any
    sources: tuple[SyllabusSource, ...]
    digest: str


def syllabus_sources(user_id: int, db: Session, course: Course) -> list[SyllabusSource]:
    """The class's syllabus text. Only text the extension really read.

    A syllabus the student pasted in **replaces** everything else: it is their own correction, so it
    cannot be outvoted by a Canvas page, and it cannot be crowded out by the source limit. Without
    one: the Syllabus tab first, then pages whose title says syllabus, then the front page and
    pages found by search, then schedules."""
    docs = [
        d
        for d in repo.list_course_documents(user_id, db, course.id)
        if d.status in (None, "ok") and (d.text or "").strip()
    ]
    paste = next((d for d in docs if d.canvas_key == PASTE_KEY), None)
    if paste is not None:
        return [SyllabusSource(PASTE_KEY, paste.title or "Pasted syllabus", paste.text or "")]
    files = sorted(
        (d for d in docs if d.source == "file_download"),
        key=lambda d: (_FILE_RANK.get(d.title.lower().rsplit(".", 1)[-1], 3), d.canvas_key),
    )
    if files:
        # "One syllabus per class, PDF over Word over a page": a file the student's own Canvas
        # opened is the syllabus itself, so it is read alone and cannot disagree with a page.
        return [
            SyllabusSource(d.canvas_key, d.title, d.text or "") for d in files[:MAX_FILE_SOURCES]
        ]
    out: list[SyllabusSource] = []
    if course.syllabus_text and course.syllabus_text.strip():
        out.append(SyllabusSource("syllabus_body", f"{course.code} Syllabus", course.syllabus_text))

    def rank(d) -> int:
        if d.purpose == "syllabus":
            return 0
        return 1 if d.source in DISCOVERED else 2

    wanted = [
        d
        for d in docs
        # the Syllabus tab is the course's own `syllabus_text`; its document copy is the same text
        if d.canvas_key != "syllabus_body" and (d.purpose in PURPOSES or d.source in DISCOVERED)
    ]
    for d in sorted(wanted, key=rank):
        out.append(SyllabusSource(d.canvas_key, d.title or d.canvas_key, d.text or ""))
    return out[:MAX_SOURCES]


def save_pasted(user_id: int, db: Session, course: Course, text: str, now: datetime) -> None:
    """Keep the syllabus a student pasted (for a class whose file or page Runway cannot read).

    It is a document like any other, read the same way and held to the same checks. Pasting again
    replaces the earlier paste; the class is read again at once because its hash is cleared."""
    row = next(
        (
            d
            for d in repo.list_course_documents(user_id, db, course.id)
            if d.canvas_key == PASTE_KEY
        ),
        None,
    )
    if row is None:
        row = CourseDocument(user_id=user_id, course_id=course.id, canvas_key=PASTE_KEY, title="")
        db.add(row)
    row.title = "Syllabus pasted by you"
    new_hash = content_hash([SyllabusSource(PASTE_KEY, row.title, text)])
    unchanged = row.content_hash == new_hash and row.status == "ok"
    row.purpose, row.source, row.status = "syllabus", "student", "ok"
    row.text, row.fetched_at = text, now
    row.content_hash = new_hash
    if not unchanged:
        course.syllabus_hash = None  # new text: read it. The same text again costs no model call.
        if isinstance(course.syllabus_context, dict):  # a new paste ends any wait after a failure
            course.syllabus_context = {
                k: v
                for k, v in course.syllabus_context.items()
                if k not in ("triedDigest", "triedAt")
            }


def _tried_recently(course: Course, digest: str, now: datetime) -> bool:
    """A read of this very text could not finish a little while ago (the model was down, or a later
    part failed): wait before spending model calls on it again. A student's paste starts afresh."""
    ctx = course.syllabus_context
    if not isinstance(ctx, dict) or ctx.get("triedDigest") != digest:
        return False
    tried = ctx.get("triedAt")
    try:
        when = datetime.fromisoformat(tried) if isinstance(tried, str) else None
    except ValueError:
        return False
    if when is None:
        return False
    if when.tzinfo is None and now.tzinfo is not None:
        when = when.replace(tzinfo=now.tzinfo)
    return now - when < RETRY_AFTER


def mark_tried(user_id: int, db: Session, course_id: int, digest: str, now: datetime) -> None:
    """Remember that a read of this text did not finish, without losing an earlier good result."""
    course = repo.get_owned(user_id, db, Course, course_id)
    if course is None:
        return
    ctx = course.syllabus_context if isinstance(course.syllabus_context, dict) else {}
    course.syllabus_context = {
        **(ctx or {"status": "pending"}),
        "triedDigest": digest,
        "triedAt": now.isoformat(),
    }


def plan_reads(
    user_id: int, db: Session, course_id: int | None = None, now: datetime | None = None
) -> list[SyllabusWork]:
    """The classes whose syllabus text is new or changed (only `course_id`, when one is given)."""
    now = now or utcnow()
    work: list[SyllabusWork] = []
    for course in repo.list_courses(user_id, db):
        if course_id is not None and course.id != course_id:
            continue
        sources = syllabus_sources(user_id, db, course)
        if not sources:
            continue
        digest = content_hash(sources)
        if digest == course.syllabus_hash or _tried_recently(course, digest, now):
            continue
        work.append(
            SyllabusWork(
                course.id, course.code, course.term_start, course.term_end, tuple(sources), digest
            )
        )
    return work


def _facts_json(facts: SyllabusFacts) -> dict[str, Any]:
    return {
        "scheme": facts.scheme,
        "groups": [
            {"name": g.name, "weightPct": g.weight_pct, "quote": g.quote} for g in facts.groups
        ],
        "weightsTotal": facts.weights_total,
        "weightsOk": facts.weights_ok,
        "totalPoints": facts.total_points,
        "assessments": [
            {
                "name": a.name,
                "kind": a.kind,
                "date": None if a.day is None else a.day.isoformat(),
                "weightPct": a.weight_pct,
                "points": a.points,
                "quote": a.quote,
            }
            for a in facts.assessments
        ],
        "policies": [{"topic": p.topic, "quote": p.quote} for p in facts.policies],
    }


_FILLER = frozenset({"exam", "test", "the", "a", "of", "and", "assignment"})


def _tokens(name: str, code: str = "") -> set[str]:
    """The words and numbers of a work's name, without filler and without the course code."""
    skip = set(re.findall(r"[a-z0-9]+", code.casefold()))
    return {t for t in re.findall(r"[a-z0-9]+", name.casefold()) if t not in _FILLER | skip}


def _matches(syllabus_name: str, canvas_name: str, code: str = "") -> bool:
    """The same work: the same words and numbers once filler words and the course code are left out
    ("Quiz 1" is not "Quiz 10", and "Final" is not "Final project proposal")."""
    a, b = _tokens(syllabus_name, code), _tokens(canvas_name, code)
    return bool(a) and a == b


def conflicts_with_canvas(
    user_id: int, db: Session, course: Course, facts: SyllabusFacts, local_date
) -> list[dict[str, Any]]:
    """Dated syllabus assessments whose date differs from the date Canvas gives the same work."""
    canvas = [
        a for a in repo.list_assessments(user_id, db, course.id) if a.canvas_due_at is not None
    ]
    found: list[dict[str, Any]] = []
    for item in facts.assessments:
        if item.day is None:
            continue
        match = next((a for a in canvas if _matches(item.name, a.name, course.code)), None)
        if match is None:
            continue
        canvas_day = local_date(match)
        if canvas_day != item.day:
            found.append(
                {
                    "name": match.name,  # Canvas's own name for the work, never the model's words
                    "syllabusDate": item.day.isoformat(),
                    "canvasDate": canvas_day.isoformat(),
                    "quote": item.quote,
                }
            )
    return found


def store_result(
    user_id: int,
    db: Session,
    work: SyllabusWork,
    result: SyllabusResult,
    now: datetime,
    *,
    local_date,
) -> str | None:
    """Keep what survived on the course; return one sync-log line (no text from the syllabus)."""
    course = repo.get_owned(user_id, db, Course, work.course_id)
    if course is None:
        return None
    if result.complete:
        course.syllabus_hash = work.digest
    base = {
        "status": result.status,
        "extractedAt": now.isoformat(),
        "sources": [{"id": s.id, "title": s.title} for s in work.sources],
        "dropped": dict(result.dropped),
        **({} if result.complete else {"triedDigest": work.digest, "triedAt": now.isoformat()}),
    }
    if result.complete:
        # The scale belongs to the text that was just read. An older syllabus's scale must not
        # outlive it when the new text is held, empty or gives no scale.
        course.grading_scale = None
    if result.status == "held":
        course.syllabus_context = {**base, "reasons": list(result.reasons)}
        db.add(
            DecisionCard(
                user_id=user_id,
                kind="held",
                state="open",
                course_id=course.id,
                title=f"{course.code} syllabus held for review",
                changed="Runway ignored text in this syllabus that was written to instruct an "
                "assistant. Nothing was changed.",
                explanation_state="basic",
                created_at=now,
            )
        )
        return f"The {work.code} syllabus was held for review"
    if result.status != "ok" or result.facts is None:
        course.syllabus_context = {**base, "reasons": list(result.reasons)}
        return f"Could not read grading details from the {work.code} syllabus"

    facts = result.facts
    conflicts = conflicts_with_canvas(user_id, db, course, facts, local_date)
    course.syllabus_context = {**base, **_facts_json(facts), "conflicts": conflicts}
    if facts.cutoffs:
        course.grading_scale = {
            "source": "syllabus",
            "extractedAt": now.isoformat(),
            "sources": [s.id for s in work.sources],
            "cutoffs": [
                {"letter": c.letter, "minPct": c.min_pct, "quote": c.quote} for c in facts.cutoffs
            ],
        }
    if conflicts:
        names = ", ".join(c["name"] for c in conflicts[:4])
        db.add(
            DecisionCard(
                user_id=user_id,
                kind="update",
                state="applied",
                course_id=course.id,
                title=f"{course.code}: the syllabus and Canvas give different dates",
                changed=f"For {names}, Canvas shows a different date than the syllabus. Runway "
                "keeps Canvas's date. Check with your instructor if it matters.",
                explanation_state="basic",
                created_at=now,
            )
        )
    parts = []
    if facts.cutoffs:
        parts.append("grade boundaries")
    if facts.groups:
        parts.append("grading weights")
    if any(a.day for a in facts.assessments):
        parts.append("dates")
    if facts.policies:
        parts.append("policies")
    return f"Read the {work.code} syllabus: found {', '.join(parts) or 'nothing usable'}"
