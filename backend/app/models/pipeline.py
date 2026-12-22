"""What a sync produced: the sync itself, detected changes, verified facts and confidence."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.types import IdMixin, OwnedMixin, UTCDateTime, one_of, owned_by, utcnow

CHANGE_KINDS = ("grade_posted", "due_moved", "announcement", "new_file")
FACT_STATUSES = ("active", "reverted", "held", "pending_answer")
CONFIDENCE_LABELS = ("Strong", "On track", "Needs attention")


class Sync(IdMixin, OwnedMixin, Base):
    __tablename__ = "syncs"
    __table_args__ = (UniqueConstraint("id", "user_id"),)

    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    payload_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    log: Mapped[list[Any]] = mapped_column(JSON, default=list)


class Change(IdMixin, OwnedMixin, Base):
    __tablename__ = "changes"
    __table_args__ = (
        owned_by("sync_id", "syncs"),
        UniqueConstraint("id", "user_id"),
        one_of("kind", *CHANGE_KINDS),
    )

    sync_id: Mapped[int]
    kind: Mapped[str] = mapped_column(String(32))
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int]
    before: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    after: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))


class Fact(IdMixin, OwnedMixin, Base):
    __tablename__ = "facts"
    __table_args__ = (UniqueConstraint("id", "user_id"), one_of("status", *FACT_STATUSES))

    change_id: Mapped[int | None] = mapped_column(ForeignKey("changes.id", ondelete="SET NULL"))
    assessment_id: Mapped[int | None] = mapped_column(
        ForeignKey("assessments.id", ondelete="SET NULL")
    )
    # No list of allowed kinds: the spec and `app.ai.contracts.FactKind` name different ones.
    kind: Mapped[str] = mapped_column(String(32))
    value: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    quote: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str | None] = mapped_column(String(32))
    source_id: Mapped[int | None]
    verified: Mapped[bool] = mapped_column(default=False)
    held_reason: Mapped[str | None] = mapped_column(String(255))
    certainty: Mapped[float | None]
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ConfidenceSnapshot(IdMixin, OwnedMixin, Base):
    __tablename__ = "confidence_snapshots"
    __table_args__ = (
        owned_by("course_id", "courses"),
        one_of("label", *CONFIDENCE_LABELS),
    )

    course_id: Mapped[int]
    value: Mapped[float]  # the planning confidence: the blend the UI shows
    label: Mapped[str] = mapped_column(String(32))
    runway_value: Mapped[float]  # Runway's own value (the spec's `ai_confidence`)
    student_value: Mapped[float | None]
    reasons: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # Migration 0005 (docs/confidence-spec.md R16). Snapshots are append-only: a new student value
    # or a new sync adds a row, it never edits one.
    config_version: Mapped[str | None] = mapped_column(String(32))
    sync_id: Mapped[int | None]
    signals: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    evidence: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))

    @property
    def ai_confidence(self) -> float:
        return self.runway_value

    @property
    def planning_confidence(self) -> float:
        return self.value
