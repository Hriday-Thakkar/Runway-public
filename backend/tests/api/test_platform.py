"""Settings, database sessions and the job queue. Needs no MySQL or Redis."""

import socket
import sys
import time
import types

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app import db, workers
from app.config import DEFAULT_DATABASE_URL, DEFAULT_REDIS_URL, Settings
from app.workers import queue

# --- settings ---------------------------------------------------------------


def test_defaults():
    settings = Settings.from_env({})
    assert settings.model_provider == "mock"
    assert settings.queue_mode == "redis"
    assert settings.database_url == DEFAULT_DATABASE_URL
    assert settings.redis_url == DEFAULT_REDIS_URL


def test_blank_means_default_and_case_is_ignored():
    settings = Settings.from_env({"DATABASE_URL": "  ", "RUNWAY_QUEUE": " Inline "})
    assert settings.database_url == DEFAULT_DATABASE_URL
    assert settings.queue_mode == "inline"


@pytest.mark.parametrize("env", [{"RUNWAY_QUEUE": "inlin"}, {"MODEL_PROVIDER": "gpt"}])
def test_typos_are_rejected(env):
    with pytest.raises(ValueError):
        Settings.from_env(env)


def test_urls_are_not_printed():
    # Built at run time so no credential-shaped URL sits in the repo (secret detection).
    fake_password = "not-a-real-pw"
    url = "mysql+pymysql://user:" + fake_password + "@host/runway"
    assert fake_password not in repr(Settings(database_url=url, redis_url=url))


# --- database ---------------------------------------------------------------


@pytest.fixture
def engine():
    engine = db.make_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE parent (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE child (parent_id INTEGER REFERENCES parent(id))"))
    yield engine
    engine.dispose()


def count_parents(engine) -> int:
    with Session(engine) as session:
        return session.scalar(text("SELECT COUNT(*) FROM parent"))


def test_only_committed_rows_are_kept(engine):
    with Session(engine) as session:
        session.execute(text("INSERT INTO parent VALUES (1)"))
    assert count_parents(engine) == 0
    with Session(engine) as session:
        session.execute(text("INSERT INTO parent VALUES (1)"))
        session.commit()
    assert count_parents(engine) == 1


def test_sqlite_enforces_foreign_keys(engine):
    with Session(engine) as session, pytest.raises(IntegrityError):
        session.execute(text("INSERT INTO child VALUES (99)"))


def test_errors_do_not_quote_parameters(engine):
    """An unexpected database error is logged; bound values can be emails or hashes."""
    with Session(engine) as session, pytest.raises(IntegrityError) as failed:
        session.execute(text("INSERT INTO child VALUES (:secret)"), {"secret": 987654321})
    assert "987654321" not in str(failed.value)


def test_get_db_uses_database_url(monkeypatch, tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    sessions = db.get_db()
    session = next(sessions)
    assert session.get_bind() is db.get_engine(url)
    sessions.close()


def test_a_silent_mysql_server_times_out(monkeypatch):
    monkeypatch.setattr(db, "IO_TIMEOUT_S", 1)
    # Accepts the connection (through the backlog) and then never says anything.
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        engine = db.make_engine(f"mysql+pymysql://user:pw@127.0.0.1:{port}/runway")
        started = time.monotonic()
        with pytest.raises(OperationalError):
            engine.connect()
    assert time.monotonic() - started < 5


# --- queue ------------------------------------------------------------------


@pytest.fixture
def ran(monkeypatch) -> list:
    """Stand in for `app/workers/jobs.py` and record what its job was called with."""
    calls = []
    jobs = types.ModuleType(queue.JOBS_MODULE)
    jobs.process_sync = lambda *args: calls.append(args)
    monkeypatch.setitem(sys.modules, queue.JOBS_MODULE, jobs)
    monkeypatch.setattr(workers, "jobs", jobs, raising=False)
    return calls


class FakeQueue:
    sent: list = []

    def __init__(self, name, connection):
        self.name = name

    def enqueue_call(self, **call):
        self.sent.append((self.name, call))


@pytest.fixture
def sent(monkeypatch) -> list:
    monkeypatch.setattr(FakeQueue, "sent", [])
    monkeypatch.setattr(queue, "Queue", FakeQueue)
    return FakeQueue.sent


def test_inline_runs_the_job_at_once(monkeypatch, ran, sent):
    monkeypatch.setenv("RUNWAY_QUEUE", "inline")
    queue.enqueue("process_sync", 7)
    assert ran == [(7,)]
    assert sent == []


def test_redis_mode_sends_the_job_by_name_and_does_not_run_it(monkeypatch, ran, sent):
    monkeypatch.delenv("RUNWAY_QUEUE", raising=False)
    queue.enqueue("process_sync", 7)
    assert ran == []
    assert sent == [
        (
            "runway",
            {
                "func": "app.workers.jobs.process_sync",
                "args": (7,),
                "timeout": queue.JOB_TIMEOUT_S,
            },
        )
    ]


@pytest.mark.parametrize("name", ["os.system", "a b", ""])
def test_job_name_must_be_a_plain_name(monkeypatch, sent, name):
    monkeypatch.setenv("RUNWAY_QUEUE", "redis")
    with pytest.raises(ValueError):
        queue.enqueue(name)
    assert sent == []
