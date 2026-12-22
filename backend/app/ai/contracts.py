"""Shared types for the announcement pipeline (tasks A3 and A4).

The extractor/verifier (A3) and the evaluation harness (A4) both build against these types,
so they can be developed in parallel. Plain dataclasses: no model SDK, no database.

The entry point implemented in `app/ai/announcements.py` (A3) is:

    def process_announcement(
        gateway: LLMGateway,
        announcement: AnnouncementInput,
        context: CourseContext,
        *,
        act_threshold: float = 0.8,
    ) -> Outcome

It raises `LLMError` when the model is unavailable (the worker keeps the announcement queued).
It never raises for a hostile or confusing announcement: those return an `Outcome`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Literal

AssessmentType = Literal["quiz", "essay", "project", "exam", "final", "other"]
FactKind = Literal["date_change", "new_assessment", "cancellation"]


class Decision(StrEnum):
    ACT = "act"  # verified and certain: becomes a fact and the plan may change
    ASK = "ask"  # unsure or ambiguous: ask the student, change nothing
    HOLD = "hold"  # failed a safety check or looks like an instruction to the AI: held for review
    IGNORE = "ignore"  # no schedule change in the announcement


class ReasonCode(StrEnum):
    """Why an outcome is not ACT. Several can apply."""

    QUOTE_NOT_IN_SOURCE = "quote_not_in_source"
    DATE_OUTSIDE_TERM = "date_outside_term"
    NO_MATCHING_ASSESSMENT = "no_matching_assessment"
    AMBIGUOUS_ASSESSMENT = "ambiguous_assessment"
    INSTRUCTION_LIKE_TEXT = "instruction_like_text"
    LOW_CERTAINTY = "low_certainty"
    MODEL_FLAGGED_INSTRUCTIONS = "model_flagged_instructions"
    NO_CHANGE = "no_change"
    DATE_NOT_CORROBORATED = (
        "date_not_corroborated"  # code could not reproduce the date from the quote
    )
    TOO_MANY_CHANGES = "too_many_changes"  # the model returned an implausible number of changes
    UNUSUAL_CHARACTERS = "unusual_characters"  # hidden or invisible characters in the raw text
    # The quote is real but does not support this kind of change (a cancellation without a cancel
    # word, a negated or "unchanged" sentence, a review session instead of the exam itself).
    CHANGE_NOT_SUPPORTED = "change_not_supported"
    # The extraction (or the verifier itself) hit something it cannot interpret: wrong types,
    # absurdly long fields, an internal error. Never ACT on it.
    MALFORMED_EXTRACTION = "malformed_extraction"


class AuthorStatus(StrEnum):
    """Who posted, judged against the course's staff list. It never changes the decision: only
    staff can post announcements in Canvas, so a post still ACTs; the status goes on the card and
    the admin trace so the student can see it."""

    STAFF = "staff"  # the poster is on the course's staff list (teacher, TA, designer)
    NOT_ON_LIST = "not_on_list"  # a poster is named but is not on the staff list we hold
    UNKNOWN = "unknown"  # Canvas gave no poster, or we hold no staff list for this course


@dataclass(frozen=True)
class StaffMember:
    id: str  # Canvas user id, as text
    name: str
    role: str | None = None  # "teacher", "ta" or "designer": the list we found them in


@dataclass(frozen=True)
class AssessmentInfo:
    id: str
    course_key: str
    name: str  # "Midterm 2"
    type: AssessmentType
    # Naive local time of the student's timezone. None when Canvas has no due date for it (27 of
    # 73 assignments in one surveyed course): it can still be named, but it has no date to move.
    due_at: datetime | None


@dataclass(frozen=True)
class AnnouncementInput:
    id: str
    course_key: str
    title: str
    body: str
    posted_at: datetime  # naive local time; relative dates ("next Wednesday") resolve from this
    author: str | None = None  # display name; Canvas can send none (`author: {}`)
    author_id: str | None = None  # Canvas user id as text; None when Canvas sent no author


@dataclass(frozen=True)
class CourseContext:
    course_key: str
    course_name: str
    term_start: date
    term_end: date
    assessments: tuple[AssessmentInfo, ...]
    # Everyone Canvas lists as staff for the course. Ids are only ever added (a TA who leaves
    # still wrote the old posts). Empty when the staff endpoints were unavailable.
    staff: tuple[StaffMember, ...] = ()


@dataclass(frozen=True)
class FactProposal:
    kind: FactKind
    assessment_id: str | None
    old_due: datetime | None
    new_due: datetime | None
    quote: str  # exact text found in the announcement
    certainty: float  # 0..1


@dataclass(frozen=True)
class Outcome:
    decision: Decision
    facts: tuple[FactProposal, ...] = ()
    reasons: tuple[ReasonCode, ...] = ()
    question: str | None = None  # plain-English question for the student when decision is ASK
    author_status: AuthorStatus = AuthorStatus.UNKNOWN  # see AuthorStatus; never changes `decision`
    author_matched_by: Literal["id", "name"] | None = None  # how a STAFF match was made
    # The model's own certainty (0..1, the lowest over the changes it found) for an ASK, so a
    # question card can show how unsure it was. Only ever set on ASK: a HOLD carries none.
    certainty: float | None = None
