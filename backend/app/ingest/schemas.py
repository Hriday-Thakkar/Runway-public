"""The `POST /api/ingest/sync` body: contract 3.2 plus payload v2 (`docs/canvas-ingest-spec.md`
section 4).

Rules, each covered by `tests/ingest/test_schemas.py`:

- JSON names are camelCase; Python code may use the snake_case names (`populate_by_name`).
- Unknown fields are rejected (`extra="forbid"`): we write the extension, so an unknown field is a
  bug or a version mismatch, not something to ignore silently.
- Every time must carry an offset (`-06:00` or `Z`); a naive time or a bare date is rejected.
- Numbers and ids are strict: `"12.5"` is not a score and `true` is not an id. NaN and infinity are
  rejected. Scores, points, weights and class means must not be negative.
- Lists and texts have limits (below). Going over one is a validation error, never a truncation
  (spec section 4). The request body size cap belongs to the endpoint (C3).
- Cross references are checked here, so C3 only ever sees a consistent payload: every `courseId`
  names a course in the payload, every `groupId` a group of the same course, every submission an
  assignment in the payload, and no Canvas id appears twice in one list.
- Text is untrusted and stored verbatim: no stripping, no HTML cleaning, no Unicode
  normalisation here. C4 normalises only for its content hash.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    Strict,
    StringConstraints,
    model_validator,
)
from pydantic.alias_generators import to_camel

# ----- limits -------------------------------------------------------------------------------
# Lists: a full-time student has about 5 to 8 courses; the survey's largest course had 73
# assignments and 76 announcements in one term (docs/research/canvas-survey.md).
MAX_COURSES = 50
MAX_GROUPS = 1_000
MAX_ASSIGNMENTS = 10_000
MAX_SUBMISSIONS = 10_000
MAX_ANNOUNCEMENTS = 5_000
MAX_FILES = 2_000
MAX_CALENDAR_EVENTS = 5_000
MAX_SOURCE_ERRORS = 1_000
MAX_SMALL_LIST = 200  # tabs, staff, links, documents, attachments, comments, dates per item

# Texts, in characters.
MAX_NAME = 500  # names, titles, labels, ids sent as text
MAX_URL = 2_048
MAX_BODY = 200_000  # announcement bodies, syllabus bodies, comments
MAX_DOCUMENT_TEXT = 1_000_000  # extracted file and document text (files are capped at 10 MB)
MAX_HOST = 253  # a DNS name

# ----- strict scalar types -------------------------------------------------------------------
CanvasId = Annotated[int, Strict(), Field(ge=1)]
TextId = Annotated[str, StringConstraints(min_length=1, max_length=MAX_NAME)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=MAX_NAME)]
OptName = Annotated[str, StringConstraints(max_length=MAX_NAME)] | None
Url = Annotated[str, StringConstraints(min_length=1, max_length=MAX_URL)]
Body = Annotated[str, StringConstraints(max_length=MAX_BODY)]
DocText = Annotated[str, StringConstraints(max_length=MAX_DOCUMENT_TEXT)]
NonNegative = Annotated[float, Strict(), Field(ge=0, allow_inf_nan=False)]
Count = Annotated[int, Strict(), Field(ge=0)]
Flag = Annotated[bool, Strict()]


def _iso_text_only(value: object) -> object:
    if isinstance(value, bool | int | float):
        raise ValueError("a time must be an ISO 8601 string with an offset, not a number")
    return value


# An ISO 8601 time with an offset ("-06:00" or "Z"); naive times, bare dates and numbers fail.
Time = Annotated[AwareDatetime, BeforeValidator(_iso_text_only)]

DocumentStatus = Literal["ok", "empty", "too_large", "unsupported", "blocked", "error"]
PostedAtSource = Literal["posted_at", "delayed_post_at", "created_at"]


class _Model(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        frozen=True,
    )


# ----- courses -------------------------------------------------------------------------------
class VisibleTab(_Model):
    label: Name
    external: Flag = False


class StaffMember(_Model):
    id: TextId  # String(user.id)
    name: OptName = None
    role: Literal["teacher", "ta"]
    role_label: OptName = None  # the custom role name Canvas shows


class ExternalLink(_Model):
    title: OptName = None
    url: Url
    kind: OptName = None  # for example "course_site", "google_doc"


class CourseDocument(_Model):
    id: TextId  # for example "page:77" or "file:55"
    purpose: OptName = None  # for example "syllabus"
    title: OptName = None
    source: OptName = None  # for example "module_page", "syllabus_link"
    text: DocText | None = None  # present only when status is "ok"
    status: DocumentStatus


class Course(_Model):
    id: CanvasId
    name: Name
    code: OptName = None
    term: OptName = None
    time_zone: OptName = None  # IANA name, for example "America/Chicago"
    term_start: date | None = None
    term_end: date | None = None
    term_source: OptName = None  # which source gave the term dates
    apply_assignment_group_weights: Flag | None = None  # None: not reported, treat as True
    canvas_current_score: NonNegative | None = None
    canvas_current_grade: OptName = None
    syllabus_body: Body | None = None
    instructor_name: OptName = None
    visible_tabs: list[VisibleTab] = Field(default_factory=list, max_length=MAX_SMALL_LIST)
    staff: list[StaffMember] = Field(default_factory=list, max_length=MAX_SMALL_LIST)
    external_links: list[ExternalLink] = Field(default_factory=list, max_length=MAX_SMALL_LIST)
    documents: list[CourseDocument] = Field(default_factory=list, max_length=MAX_SMALL_LIST)


# ----- grades --------------------------------------------------------------------------------
class GroupRules(_Model):
    drop_lowest: Count | None = None
    drop_highest: Count | None = None
    never_drop: list[CanvasId] = Field(default_factory=list, max_length=MAX_SMALL_LIST)


class AssignmentGroup(_Model):
    course_id: CanvasId
    id: CanvasId
    name: Name
    weight: NonNegative
    rules: GroupRules | None = None


class OtherDate(_Model):
    """A non-base entry of Canvas `all_dates` (a section or student override)."""

    title: OptName = None
    due_at: Time | None = None
    unlock_at: Time | None = None
    lock_at: Time | None = None


class Assignment(_Model):
    course_id: CanvasId
    id: CanvasId
    name: Name
    due_at: Time | None = None  # None: Canvas has no due date (keep the assignment)
    points_possible: NonNegative | None = None
    group_id: CanvasId | None = None
    unlock_at: Time | None = None
    lock_at: Time | None = None
    other_dates: list[OtherDate] = Field(default_factory=list, max_length=MAX_SMALL_LIST)
    omit_from_final_grade: Flag = False
    submission_types: list[Name] = Field(default_factory=list, max_length=MAX_SMALL_LIST)
    is_quiz: Flag = False
    html_url: Url | None = None


class Comment(_Model):
    author: OptName = None
    text: Body


class Submission(_Model):
    """The student's own submission. Canvas reports scores in points, and so does `class_mean`."""

    assignment_id: CanvasId
    score: NonNegative | None = None  # None: not graded yet; 0 is a real grade
    submitted_at: Time | None = None
    graded_at: Time | None = None
    class_mean: NonNegative | None = None  # in points, like `score`
    comments: list[Comment] = Field(default_factory=list, max_length=MAX_SMALL_LIST)


# ----- announcements, files, calendar ----------------------------------------------------------
class Attachment(_Model):
    id: TextId
    display_name: Name
    content_type: OptName = None


class AnnouncementLink(_Model):
    url: Url
    kind: OptName = None


class Announcement(_Model):
    course_id: CanvasId
    id: CanvasId
    title: Annotated[str, StringConstraints(max_length=MAX_NAME)]
    posted_at: Time  # first present of posted_at, delayed_post_at, created_at
    posted_at_source: PostedAtSource | None = None
    created_at: Time | None = None
    delayed_post_at: Time | None = None
    author_id: OptName = None  # None when Canvas sends `author: {}`
    author_name: OptName = None
    is_section_specific: Flag = False
    attachments: list[Attachment] = Field(default_factory=list, max_length=MAX_SMALL_LIST)
    has_images: Flag = False
    links: list[AnnouncementLink] = Field(default_factory=list, max_length=MAX_SMALL_LIST)
    body: Body


class CourseFile(_Model):
    course_id: CanvasId
    id: CanvasId
    display_name: Name
    url: Url | None = None
    content_type: OptName = None
    size: Count | None = None
    text: DocText | None = None
    status: DocumentStatus | None = None


class CalendarEvent(_Model):
    """A course calendar event (`type=event`). C3 drops ones that repeat an assignment (5.4)."""

    course_id: CanvasId
    id: CanvasId
    title: Annotated[str, StringConstraints(max_length=MAX_NAME)]
    start_at: Time | None = None
    end_at: Time | None = None
    all_day: Flag = False
    location_name: OptName = None


class SourceError(_Model):
    """A failed read. Never contains Canvas text: ids, a source name and an HTTP status only."""

    course_id: CanvasId | None = None
    source: Name
    status: Annotated[int, Strict(), Field(ge=100, le=599)] | None = None
    reason: OptName = None


# ----- the payload ---------------------------------------------------------------------------
class InconsistentPayload(ValueError):
    """Cross-reference errors; `fields` are the camelCase paths, for the 400's `error.fields`."""

    def __init__(self, problems: list[tuple[str, str]]) -> None:
        self.fields = sorted({path for path, _ in problems})
        shown = "; ".join(message for _, message in problems[:20])
        more = f" (and {len(problems) - 20} more)" if len(problems) > 20 else ""
        super().__init__(f"inconsistent payload: {shown}{more}")


class SyncPayload(_Model):
    canvas_host: Annotated[
        str,
        StringConstraints(
            min_length=1,
            max_length=MAX_HOST,
            pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$",
        ),
    ]
    captured_at: Time
    courses: list[Course] = Field(max_length=MAX_COURSES)
    assignment_groups: list[AssignmentGroup] = Field(default_factory=list, max_length=MAX_GROUPS)
    assignments: list[Assignment] = Field(default_factory=list, max_length=MAX_ASSIGNMENTS)
    submissions: list[Submission] = Field(default_factory=list, max_length=MAX_SUBMISSIONS)
    announcements: list[Announcement] = Field(default_factory=list, max_length=MAX_ANNOUNCEMENTS)
    files: list[CourseFile] = Field(default_factory=list, max_length=MAX_FILES)
    calendar_events: list[CalendarEvent] = Field(
        default_factory=list, max_length=MAX_CALENDAR_EVENTS
    )
    source_errors: list[SourceError] = Field(default_factory=list, max_length=MAX_SOURCE_ERRORS)

    @model_validator(mode="after")
    def _check_references(self) -> SyncPayload:
        problems: list[tuple[str, str]] = []  # (field path, message)

        def unique(name: str, key: str, ids: list[object]) -> None:
            seen: set[object] = set()
            for index, item_id in enumerate(ids):
                if item_id in seen:
                    problems.append((f"{name}.{index}.{key}", f"{name}: duplicate id {item_id}"))
                seen.add(item_id)

        unique("courses", "id", [c.id for c in self.courses])
        unique("assignmentGroups", "id", [g.id for g in self.assignment_groups])
        unique("assignments", "id", [a.id for a in self.assignments])
        unique("submissions", "assignmentId", [s.assignment_id for s in self.submissions])
        unique("announcements", "id", [a.id for a in self.announcements])
        unique("files", "id", [f.id for f in self.files])
        unique("calendarEvents", "id", [e.id for e in self.calendar_events])

        course_ids = {c.id for c in self.courses}
        group_course = {g.id: g.course_id for g in self.assignment_groups}
        assignment_ids = {a.id for a in self.assignments}

        def known_course(name: str, items: Iterable[object]) -> None:
            for index, item in enumerate(items):
                course_id = item.course_id
                if course_id is not None and course_id not in course_ids:
                    problems.append(
                        (
                            f"{name}.{index}.courseId",
                            f"{name}: courseId {course_id} is not in courses",
                        )
                    )

        known_course("assignmentGroups", self.assignment_groups)
        known_course("assignments", self.assignments)
        known_course("announcements", self.announcements)
        known_course("files", self.files)
        known_course("calendarEvents", self.calendar_events)
        known_course("sourceErrors", self.source_errors)

        for index, a in enumerate(self.assignments):
            if a.group_id is None:
                continue
            path = f"assignments.{index}.groupId"
            if a.group_id not in group_course:
                problems.append(
                    (path, f"assignments {a.id}: groupId {a.group_id} is not in groups")
                )
            elif group_course[a.group_id] != a.course_id:
                problems.append(
                    (path, f"assignments {a.id}: groupId {a.group_id} is another course's")
                )
        for index, s in enumerate(self.submissions):
            if s.assignment_id not in assignment_ids:
                problems.append(
                    (
                        f"submissions.{index}.assignmentId",
                        f"submissions: assignmentId {s.assignment_id} is not in assignments",
                    )
                )

        if problems:
            raise InconsistentPayload(problems)
        return self
