"""Sharing with a supporter: the share (and its invite), what was viewed, and notes left.

A `shares` row is created when the student invites someone (`status` "pending", no supporter yet),
becomes "active" when the supporter accepts, and "revoked" when the student stops sharing. Rows are
kept after a revoke so the view log still reads "You stopped sharing with Mom".

These tables are not `OwnedMixin`: a share belongs to two people. Reads go through
`app.models.repo` (`list_shares`, `get_share`, `shares_for_supporter`), which always filter by the
signed-in student or supporter.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.types import IdMixin, UTCDateTime, one_of, utcnow

RELATIONSHIPS = ("Parent", "Advisor", "Tutor")
SCOPES = ("status", "schedule", "grades")
SHARE_STATUSES = ("pending", "active", "revoked")
VIEW_EVENTS = ("viewed", "accepted", "revoked")


class Share(IdMixin, Base):
    __tablename__ = "shares"
    __table_args__ = (one_of("status", *SHARE_STATUSES), one_of("relationship", *RELATIONSHIPS))

    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # Empty until the supporter accepts.
    supporter_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    invite_email: Mapped[str | None] = mapped_column(String(254))
    relationship: Mapped[str] = mapped_column(String(16))
    scopes: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    # SHA-256 of the invite token; the token itself is shown once, in the invite link.
    invite_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ViewLogEntry(IdMixin, Base):
    __tablename__ = "view_log"
    __table_args__ = (one_of("event", *VIEW_EVENTS),)

    share_id: Mapped[int] = mapped_column(ForeignKey("shares.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SupporterNote(IdMixin, Base):
    __tablename__ = "supporter_notes"

    share_id: Mapped[int] = mapped_column(ForeignKey("shares.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
