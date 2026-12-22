"""Column types and mixins shared by the models. Everything here works on MySQL and SQLite."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

# Plain TEXT stops at 64 KB on MySQL; a syllabus or file can be longer. MEDIUMTEXT there (16 MB),
# ordinary TEXT elsewhere.
LongText = Text().with_variant(mysql.MEDIUMTEXT(), "mysql")


class UTCDateTime(TypeDecorator):
    """A moment in time. Stored as naive UTC, read back as an aware UTC `datetime`.

    Writing a naive `datetime` is an error, so a local time cannot be stored as UTC by mistake.
    Fractions of a second are dropped, as MySQL would drop (round) them.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("datetime must have a timezone")
        return value.astimezone(UTC).replace(tzinfo=None, microsecond=0)

    def process_result_value(self, value, dialect):
        return None if value is None else value.replace(tzinfo=UTC)


def utcnow() -> datetime:
    return datetime.now(UTC)


class IdMixin:
    id: Mapped[int] = mapped_column(primary_key=True)


class OwnedMixin:
    """A student-owned table. Deleting the user deletes the row."""

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


def owned_by(column: str, parent: str) -> ForeignKeyConstraint:
    """A required parent that must belong to the same user as the child row.

    The parent needs `UniqueConstraint("id", "user_id")`. Deleting the parent deletes the child.
    """
    return ForeignKeyConstraint(
        [column, "user_id"], [f"{parent}.id", f"{parent}.user_id"], ondelete="CASCADE"
    )


def one_of(column: str, *values: str) -> CheckConstraint:
    """Reject any value outside the list."""
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)
