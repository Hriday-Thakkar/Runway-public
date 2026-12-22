"""Database engine and sessions. Works with MySQL (the app) and SQLite (tests, local runs).

Routers take a session with `Depends(get_db)`. Jobs and scripts use
`with Session(get_engine()) as db:`. Nothing commits by itself: the caller calls `db.commit()`,
and closing a session discards whatever was not committed.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, MetaData, create_engine, event, make_url
from sqlalchemy.orm import DeclarativeBase, Session
from sqlalchemy.pool import StaticPool

from app.config import Settings

# Seconds to wait for MySQL, so a request or health check cannot hang on a server that is
# unreachable (connect) or that accepts connections but stops answering (read, write).
CONNECT_TIMEOUT_S = 5
IO_TIMEOUT_S = 10


# Predictable constraint names, so later migrations can drop or change them on any database.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class for every table model."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def make_engine(url: str) -> Engine:
    """Build a new engine. Does not connect until first use.

    Errors never quote bound values (`hide_parameters`): they end up in logs.
    """
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite":
        # pool_pre_ping replaces connections that MySQL closed while they sat idle.
        timeouts = {
            "connect_timeout": CONNECT_TIMEOUT_S,
            "read_timeout": IO_TIMEOUT_S,
            "write_timeout": IO_TIMEOUT_S,
        }
        return create_engine(url, pool_pre_ping=True, connect_args=timeouts, hide_parameters=True)

    options = {"connect_args": {"check_same_thread": False}, "hide_parameters": True}
    if parsed.database in (None, "", ":memory:"):
        # An in-memory database lives inside one connection, so every session must share it.
        options["poolclass"] = StaticPool
    engine = create_engine(url, **options)

    # SQLite ignores foreign keys unless asked; turn them on so tests behave like MySQL.
    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


@lru_cache
def _cached_engine(url: str) -> Engine:
    return make_engine(url)


def get_engine(url: str | None = None) -> Engine:
    """The shared engine for `url` (default: `DATABASE_URL`)."""
    return _cached_engine(url or Settings.from_env().database_url)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with Session(get_engine()) as session:
        yield session
