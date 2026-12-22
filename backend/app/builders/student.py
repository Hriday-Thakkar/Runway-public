"""Everything the read APIs need about one student, loaded once, plus the numbers derived from it.

`load_student` runs a fixed number of scoped queries (not one per row) and the builders then work
on plain objects, so they can be tested without a database.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.engines.grades import CourseGrade
from app.models import (
    Assessment,
    AssignmentGroup,
    ConfidenceSnapshot,
    Course,
    DecisionCard,
    PlanBlock,
    PlanVersion,
    Submission,
    User,
    repo,
)
from app.models.pipeline import Fact
from app.pipeline.context import CANCELLED
from app.pipeline.grade_inputs import grade_for
from app.pipeline.timeutil import to_local, zone_for


@dataclass
class CourseData:
    course: Course
    groups: list[AssignmentGroup]
    assessments: list[Assessment]
    confidence: list[ConfidenceSnapshot]  # newest first, at most two
    # Syllabus files the extension downloaded: (file name, status). Never their text.
    files: list[tuple[str, str]] = field(default_factory=list)

    @property
    def latest(self) -> ConfidenceSnapshot | None:
        return self.confidence[0] if self.confidence else None

    @property
    def previous(self) -> ConfidenceSnapshot | None:
        return self.confidence[1] if len(self.confidence) > 1 else None


@dataclass
class StudentData:
    user: User
    zone: ZoneInfo
    today: date
    courses: list[CourseData]
    submissions: dict[int, Submission]  # by assessment id
    plan: PlanVersion | None
    blocks: list[PlanBlock]  # of the current plan version
    cards: list[DecisionCard]  # newest first
    facts: dict[int, Fact] = field(default_factory=dict)  # by fact id

    def course(self, key: str) -> CourseData | None:
        return next((c for c in self.courses if c.course.key == key), None)

    def local(self, moment: datetime) -> datetime:
        return to_local(moment, self.zone)

    @property
    def course_keys(self) -> dict[int, str]:
        return {c.course.id: c.course.key for c in self.courses}


def load_student(user: User, db: Session, today: date | None = None) -> StudentData:
    """Rows for `user` only. `today` is the pinned date from the settings, or the real one."""
    uid = user.id
    zone = zone_for(user.timezone)
    courses = repo.list_courses(uid, db)
    assessments = repo.list_assessments(uid, db)
    subs = {s.assessment_id: s for s in repo.list_submissions(uid, db, [a.id for a in assessments])}
    plan = repo.current_plan_version(uid, db)
    cards = repo.list_cards(uid, db)
    fact_ids = [c.fact_id for c in cards if c.fact_id is not None]
    facts = {f.id: f for f in (repo.get_owned(uid, db, Fact, i) for i in fact_ids) if f is not None}
    return StudentData(
        user=user,
        zone=zone,
        today=today or datetime.now(UTC).astimezone(zone).date(),
        courses=[
            CourseData(
                course=c,
                groups=repo.list_assignment_groups(uid, db, c.id),
                assessments=[a for a in assessments if a.course_id == c.id],
                confidence=repo.list_confidence(uid, db, c.id, limit=2),
                files=[
                    (d.title, d.status or "")
                    for d in repo.list_course_documents(uid, db, c.id)
                    if d.source == "file_download"
                ],
            )
            for c in courses
        ],
        submissions=subs,
        plan=plan,
        blocks=[] if plan is None else repo.list_plan_blocks(uid, db, plan.id),
        cards=cards,
        facts=facts,
    )


# --- Numbers from code ---------------------------------------------------------------------


def grade_of(data: StudentData, cd: CourseData) -> CourseGrade:
    """The course grade from the stored scores (`app.engines.grades`), cancelled work left out.

    Canvas's drop rules, its points-course flag and its "omit from final grade" flag apply
    (`app.pipeline.grade_inputs`).
    """

    def score_of(a: Assessment) -> float | None:
        sub = data.submissions.get(a.id)
        score = None if sub is None else sub.score
        if score is not None and not (math.isfinite(score) and score >= 0):
            return None  # the engine refuses it; one bad stored row must not break every screen
        return score

    return grade_for(cd.course, cd.groups, active_assessments(cd), score_of)


@dataclass(frozen=True)
class Habits:
    on_time_pct: int
    avg_days_early: float


def habits_of(data: StudentData) -> Habits:
    """Share of submissions on time and the mean days early, over all of the student's work."""
    due_by_id = {a.id: (a.canvas_due_at or a.due_at) for cd in data.courses for a in cd.assessments}
    on_time: list[bool] = []
    early: list[float] = []
    for assessment_id, sub in data.submissions.items():
        due = due_by_id.get(assessment_id)
        if sub.submitted_at is None or due is None:
            continue
        on_time.append(sub.submitted_at <= due)
        early.append((due - sub.submitted_at).total_seconds() / 86400.0)
    if not on_time:
        return Habits(0, 0.0)
    pct = math.floor(sum(on_time) / len(on_time) * 100 + 0.5)
    return Habits(pct, round(sum(early) / len(early), 1))


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def active_assessments(cd: CourseData) -> list[Assessment]:
    return [a for a in cd.assessments if a.status != CANCELLED]


MAX_WEEKS_EACH_WAY = 52  # a term never needs more than a year around today
SANE_YEARS = range(2000, 2101)


def term_weeks(data: StudentData) -> tuple[date, date] | None:
    """The first and last Monday of the term, or None without term dates.

    Term dates come from Canvas, so dates outside 2000 to 2100 are ignored and the range is held
    to a year either side of this week, so one bad course cannot make a screen huge or slow."""
    starts = [c.course.term_start for c in data.courses if c.course.term_start]
    ends = [c.course.term_end for c in data.courses if c.course.term_end]
    starts = [d for d in starts if d.year in SANE_YEARS]
    ends = [d for d in ends if d.year in SANE_YEARS]
    if not starts or not ends:
        return None
    this_week = monday_of(data.today)
    span = timedelta(weeks=MAX_WEEKS_EACH_WAY)
    first = max(monday_of(min(starts)), this_week - span)
    last = min(monday_of(max(ends)), this_week + span)
    return first, last
