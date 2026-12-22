"""Database rows to the inputs of `process_announcement` (plain code, no model).

Times: the database holds aware UTC; the AI contracts hold naive local time in the student's zone.
Everything from Canvas (titles, bodies, names) is passed through unchanged: it only ever reaches
a model through `process_announcement`, which wraps it as untrusted.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from zoneinfo import ZoneInfo

from app.ai.contracts import AnnouncementInput, AssessmentInfo, CourseContext
from app.models import Announcement, Assessment, Course
from app.pipeline.timeutil import to_naive_local

DONE = "Done"  # `assessments.status` of an item the student said they finished (Study Buddy)
CANCELLED = "Cancelled"  # `assessments.status` of an assessment an announcement cancelled
# Canvas gave no term dates for the course: accept dates this far either side of the post.
NO_TERM_WINDOW = timedelta(days=150)


def course_display_name(course: Course) -> str:
    """ "STAT 301 Intro to Statistical Methods": the verifier reads the leading course code."""
    name = course.name or ""
    return name if name.upper().startswith(course.code.upper()) else f"{course.code} {name}".strip()


def announcement_input(
    announcement: Announcement, course: Course, zone: ZoneInfo
) -> AnnouncementInput:
    return AnnouncementInput(
        id=str(announcement.id),
        course_key=course.key,
        title=announcement.title,
        body=announcement.body,
        posted_at=to_naive_local(announcement.posted_at, zone),
        author=announcement.author,
    )


def assessment_info(assessment: Assessment, course: Course, zone: ZoneInfo) -> AssessmentInfo:
    due = None if assessment.due_at is None else to_naive_local(assessment.due_at, zone)
    return AssessmentInfo(
        id=str(assessment.id),
        course_key=course.key,
        name=assessment.name,
        type=assessment.type,  # type: ignore[arg-type]
        due_at=due,
    )


def course_context(
    course: Course,
    assessments: Sequence[Assessment],
    announcement: AnnouncementInput,
    zone: ZoneInfo,
) -> CourseContext:
    """The course as the verifier sees it. Cancelled assessments are left out (a cancelled exam
    cannot be moved), undated ones are kept."""
    posted = announcement.posted_at.date()
    return CourseContext(
        course_key=course.key,
        course_name=course_display_name(course),
        term_start=course.term_start or posted - NO_TERM_WINDOW,
        term_end=course.term_end or posted + NO_TERM_WINDOW,
        assessments=tuple(
            assessment_info(a, course, zone) for a in assessments if a.status != CANCELLED
        ),
    )
