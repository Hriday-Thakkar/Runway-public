"""Users, browser sessions, paired extension devices and pairing codes.

Secrets are stored only as hashes (P3 writes them). `sessions.csrf_token` is the exception:
`GET /api/auth/me` has to return it.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.types import IdMixin, OwnedMixin, UTCDateTime, one_of, utcnow

ROLES = ("student", "supporter", "admin")
AUTONOMY_LEVELS = ("ask_first", "do_and_tell")


class User(IdMixin, Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", *ROLES), one_of("autonomy", *AUTONOMY_LEVELS))

    # Store it lower-cased, so one address cannot register twice.
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))  # None: OAuth only
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(16), default="student")
    timezone: Mapped[str] = mapped_column(String(64), default="America/Chicago")
    year: Mapped[str | None] = mapped_column(String(32))
    major: Mapped[str | None] = mapped_column(String(100))
    autonomy: Mapped[str] = mapped_column(String(16), default="do_and_tell")
    plain_backdrop: Mapped[bool] = mapped_column(default=False)
    # Which Canvas files the extension may download (migration 0007): "syllabus" (only syllabus
    # files) or "course_files" (also the class's other files, for revision sets), and how large.
    canvas_files: Mapped[str] = mapped_column(
        String(16), default="syllabus", server_default="syllabus"
    )
    max_file_mb: Mapped[int] = mapped_column(default=10, server_default="10")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserSession(IdMixin, OwnedMixin, Base):
    """One signed-in browser. Named to avoid a clash with SQLAlchemy's `Session`."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # of the cookie value
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Device(IdMixin, OwnedMixin, Base):
    __tablename__ = "devices"
    __table_args__ = (UniqueConstraint("id", "user_id"),)

    name: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class PairCode(Base):
    __tablename__ = "pair_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
