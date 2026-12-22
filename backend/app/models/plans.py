"""Plan versions, their blocks, decision cards and agent traces."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.types import IdMixin, OwnedMixin, UTCDateTime, one_of, owned_by, utcnow

CARD_KINDS = ("change", "question", "held", "update")
CARD_STATES = ("applied", "undone", "reverted", "open", "answered")
EXPLANATION_STATES = ("ai", "basic")
STEP_KINDS = ("model", "tool", "refused")


class PlanVersion(IdMixin, OwnedMixin, Base):
    """`version_no` 15 is "v15". Being unique per user, two writers cannot both save the next
    version: the second one fails with `IntegrityError`."""

    __tablename__ = "plan_versions"
    __table_args__ = (
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("user_id", "version_no"),
    )

    version_no: Mapped[int]
    reason: Mapped[str] = mapped_column(String(500))
    is_current: Mapped[bool] = mapped_column(default=False)
    # `app.engines.plantypes.Plan.to_dict()`: `replan` and Undo need all of it, not only blocks.
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PlanBlock(IdMixin, OwnedMixin, Base):
    __tablename__ = "plan_blocks"
    __table_args__ = (
        owned_by("plan_version_id", "plan_versions"),
        UniqueConstraint("plan_version_id", "block_key"),
    )

    plan_version_id: Mapped[int]
    block_key: Mapped[str] = mapped_column(String(64))  # the planner's id, stable across versions
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"))
    assessment_id: Mapped[int | None] = mapped_column(
        ForeignKey("assessments.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(255))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    why_text: Mapped[str | None] = mapped_column(Text)
    done: Mapped[bool] = mapped_column(default=False)
    skipped: Mapped[bool] = mapped_column(default=False)


class DecisionCard(IdMixin, OwnedMixin, Base):
    """What Runway noticed, what it did and how to undo it (contract 3.5)."""

    __tablename__ = "decision_cards"
    __table_args__ = (
        one_of("kind", *CARD_KINDS),
        one_of("state", *CARD_STATES),
        one_of("explanation_state", *EXPLANATION_STATES),
    )

    kind: Mapped[str] = mapped_column(String(16))
    state: Mapped[str] = mapped_column(String(16))
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"))
    fact_id: Mapped[int | None] = mapped_column(ForeignKey("facts.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(500))
    explanation_text: Mapped[str | None] = mapped_column(Text)
    explanation_state: Mapped[str] = mapped_column(String(8), default="basic")
    numbers_checked: Mapped[bool] = mapped_column(default=False)
    changed: Mapped[str | None] = mapped_column(Text)
    effects: Mapped[list[Any]] = mapped_column(JSON, default=list)
    quote_text: Mapped[str | None] = mapped_column(Text)
    source_ref: Mapped[str | None] = mapped_column(String(64))
    source_label: Mapped[str | None] = mapped_column(String(255))
    certainty: Mapped[float | None]
    answer: Mapped[str | None] = mapped_column(String(8))
    plan_from: Mapped[int | None]  # a `plan_versions.version_no`
    plan_to: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class AgentRun(IdMixin, OwnedMixin, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (UniqueConstraint("id", "user_id"),)

    trigger: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    result: Mapped[str | None] = mapped_column(String(32))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    latency_ms: Mapped[int] = mapped_column(default=0)
    cost: Mapped[float | None]


class AgentStep(IdMixin, OwnedMixin, Base):
    __tablename__ = "agent_steps"
    __table_args__ = (
        owned_by("run_id", "agent_runs"),
        UniqueConstraint("run_id", "n"),
        one_of("kind", *STEP_KINDS),
    )

    run_id: Mapped[int]
    n: Mapped[int]
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(64))
    input_summary: Mapped[str] = mapped_column(Text, default="")
    output_summary: Mapped[str] = mapped_column(Text, default="")
