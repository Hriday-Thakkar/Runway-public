"""Everything Runway stores for one student, as plain JSON (docs/api-contract.md 3.7).

The export is built from the database's own table list, so a table added later is included
without anyone remembering to. A new table that is not the student's, or holds only secrets, must
be named in `NOT_EXPORTED`; a test fails until each table is either exported or named there.

Never in the export: password hashes, session and device token hashes, CSRF tokens, pairing-code
hashes and invite-token hashes. They are credentials, not the student's data, and the student
cannot use them.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import Table, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models.types import utcnow

# Credentials: left out of every table.
SECRET_COLUMNS = frozenset(
    {"password_hash", "token_hash", "csrf_token", "code_hash", "invite_token_hash"}
)

# Tables with nothing of the student's to export: a pairing code is a short-lived secret.
NOT_EXPORTED = frozenset({"pair_codes"})

# Tables with no `user_id`: reached through the student's shares.
_BY_SHARE = ("view_log", "supporter_notes")


def _table(name: str) -> Table:
    return Base.metadata.tables[name]


def exported_tables() -> list[Table]:
    return [t for t in Base.metadata.sorted_tables if t.name not in NOT_EXPORTED]


def _json(value: Any) -> Any:
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _rows(table: Table, condition, db: Session) -> list[dict[str, Any]]:
    columns = [c for c in table.columns if c.name not in SECRET_COLUMNS]
    result = db.execute(select(*columns).where(condition).order_by(table.c.id))
    return [{c.name: _json(row[i]) for i, c in enumerate(columns)} for row in result]


def export_student(user_id: int, db: Session) -> dict[str, Any]:
    """Every row that belongs to `user_id`, grouped by table. No other student's row appears."""
    shares = _table("shares")
    share_ids = list(db.scalars(select(shares.c.id).where(shares.c.student_id == user_id)))
    tables: dict[str, list[dict[str, Any]]] = {}
    for table in exported_tables():
        if table.name == "users":
            condition = table.c.id == user_id
        elif table.name == "shares":
            condition = table.c.student_id == user_id
        elif table.name in _BY_SHARE:
            condition = table.c.share_id.in_(share_ids)
        else:
            condition = table.c.user_id == user_id
        tables[table.name] = _rows(table, condition, db)
    return {"exportedAt": _json(utcnow()), "tables": tables}
