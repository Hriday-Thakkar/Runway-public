"""Database tables: migration 1 (the 20 slice tables), 3 (sharing) and 4 (Canvas survey columns).

Import models from here, so every table is registered on `Base.metadata`. Scoped reads are in
`app.models.repo`.
"""

from app.models.accounts import Device, PairCode, User, UserSession
from app.models.courses import (
    Announcement,
    Assessment,
    AssignmentGroup,
    Course,
    CourseDocument,
    CourseFile,
    CourseStaff,
    DateConflict,
    ExternalLink,
    FeedbackComment,
    Submission,
)
from app.models.pipeline import Change, ConfidenceSnapshot, Fact, Sync
from app.models.plans import AgentRun, AgentStep, DecisionCard, PlanBlock, PlanVersion
from app.models.sharing import Share, SupporterNote, ViewLogEntry
from app.models.types import UTCDateTime, utcnow

__all__ = [
    "AgentRun",
    "AgentStep",
    "Announcement",
    "Assessment",
    "AssignmentGroup",
    "Change",
    "ConfidenceSnapshot",
    "Course",
    "CourseDocument",
    "CourseFile",
    "CourseStaff",
    "DateConflict",
    "DecisionCard",
    "Device",
    "ExternalLink",
    "Fact",
    "FeedbackComment",
    "PairCode",
    "PlanBlock",
    "PlanVersion",
    "Share",
    "Submission",
    "SupporterNote",
    "Sync",
    "UTCDateTime",
    "User",
    "UserSession",
    "ViewLogEntry",
    "utcnow",
]
