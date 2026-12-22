"""The migrations build exactly what the models describe, and can be undone (SQLite)."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect

import app.models  # noqa: F401
from app.db import Base

BACKEND = Path(__file__).resolve().parents[2]


def tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def test_upgrade_matches_models_and_round_trips(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path}/migrated.db"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(BACKEND / "alembic.ini")
    engine = create_engine(url)

    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    assert tables(engine) == set(Base.metadata.tables)

    command.downgrade(config, "base")
    assert tables(engine) == set()

    command.upgrade(config, "head")
    assert tables(engine) == set(Base.metadata.tables)
    engine.dispose()
