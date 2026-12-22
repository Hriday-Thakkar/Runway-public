"""C3b: the replay script against the real app (FastAPI's test client), and its failures."""

from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Change, Device, Sync
from app.routers import ingest as ingest_router
from scripts import replay_sync
from scripts.replay_sync import Reply, run
from tests.helpers import PASSWORD, add_user, make_app, make_client

SCRIPT = Path(replay_sync.__file__)
BASE = "https://testserver"


@pytest.fixture
def stack(monkeypatch):
    """The app, with a stand-in worker that finishes each sync at once with one more line."""
    queued: list[tuple] = []
    app, engine = make_app()

    def enqueue(*args):
        queued.append(args)
        with Session(engine) as session:
            sync = session.get(Sync, args[1])
            sync.status = "done"
            sync.log = [*sync.log, {"text": "Built your first plan", "done": True}]
            session.commit()

    monkeypatch.setattr(ingest_router, "enqueue", enqueue)
    yield app, engine, queued
    engine.dispose()


@pytest.fixture
def db(stack):
    with Session(stack[1]) as session:
        yield session


@pytest.fixture
def maya(db):
    return add_user(db, "maya@example.com")


@pytest.fixture
def transport(stack):
    """Sends the script's requests to the app. The script handles cookies itself."""
    client = make_client(stack[0])
    sent: list[tuple[str, str, dict]] = []

    def send(method, url, body, headers):
        sent.append((method, url, dict(headers)))
        client.cookies.clear()
        response = client.request(method, url, content=body, headers=headers)
        return Reply(response.status_code, dict(response.headers), response.content)

    send.sent = sent
    return send


def replay(transport, *args, env=None, **kwargs) -> int:
    env = {"RUNWAY_PASSWORD": PASSWORD} if env is None else env
    return run([*args, "--base-url", BASE], transport=transport, env=env, **kwargs)


# ----- the story -----------------------------------------------------------------------------
def test_baseline_then_midterm_move(transport, maya, db, stack, capsys):
    assert replay(transport, "01", "02", "--user", maya.email) == 0
    out = capsys.readouterr().out
    assert "202 sync_01_baseline.json -> sy_1 (queued)" in out
    assert "202 sync_02_midterm_moved.json -> sy_2 (queued)" in out
    syncs = db.scalars(select(Sync).order_by(Sync.id)).all()
    assert [s.user_id for s in syncs] == [maya.id, maya.id]
    second = db.scalars(select(Change).where(Change.sync_id == syncs[1].id)).all()
    assert [(c.kind, c.after["canvasId"]) for c in second] == [("announcement", 301)]
    assert [args for args in stack[2]] == [("process_sync", 1), ("process_sync", 2)]
    devices = db.scalars(select(Device)).all()
    assert [(d.user_id, d.name) for d in devices] == [(maya.id, "replay-script")]


def test_story_mode_posts_01_02_05_with_a_pause_before_each(transport, maya, db, capsys):
    prompts: list[str] = []
    assert replay(transport, "--story", "--user", maya.email, pause=prompts.append) == 0
    assert [p.split()[0] for p in prompts] == ["[1/3]", "[2/3]", "[3/3]"]
    assert "sync_05_hostile.json" in prompts[2]
    assert len(db.scalars(select(Sync)).all()) == 3
    assert capsys.readouterr().out.count("202 ") == 3


def test_story_mode_yes_does_not_pause(transport, maya):
    def pause(_prompt):
        raise AssertionError("paused")

    assert replay(transport, "--story", "--yes", "--user", maya.email, pause=pause) == 0


def test_replaying_twice_adds_no_duplicate_rows(transport, maya, db):
    from app.models import Assessment, Course

    assert replay(transport, "01", "--user", maya.email) == 0
    courses = len(db.scalars(select(Course)).all())
    assessments = len(db.scalars(select(Assessment)).all())
    assert replay(transport, "01", "--user", maya.email) == 0
    assert len(db.scalars(select(Course)).all()) == courses == 5
    assert len(db.scalars(select(Assessment)).all()) == assessments


def test_a_device_token_from_the_environment_skips_signing_in(transport, maya, db):
    assert replay(transport, "01", "--user", maya.email) == 0
    pairs = len(db.scalars(select(Device)).all())
    token = _pair_token(transport, maya)
    transport.sent.clear()
    assert replay(transport, "02", env={"RUNWAY_DEVICE_TOKEN": token}) == 0
    assert [url.removeprefix(BASE) for _m, url, _h in transport.sent] == [
        "/api/extension/status",
        "/api/ingest/sync",
    ]
    assert len(db.scalars(select(Device)).all()) == pairs + 1  # only the one paired by hand


def _pair_token(transport, user) -> str:
    api = replay_sync.Api(BASE, transport)
    replay_sync.get_device_token(api, user.email, {"RUNWAY_PASSWORD": PASSWORD})
    return api.token


# ----- what is sent --------------------------------------------------------------------------
def test_the_ingest_post_carries_only_the_device_token(transport, maya):
    assert replay(transport, "01", "--user", maya.email) == 0
    ingest = [h for m, url, h in transport.sent if url.endswith("/api/ingest/sync")]
    assert len(ingest) == 1
    assert ingest[0]["Authorization"].startswith("Bearer rwd_")
    assert "Cookie" not in ingest[0] and "X-CSRF-Token" not in ingest[0]


def test_the_session_is_signed_out_after_pairing(transport, maya):
    assert replay(transport, "01", "--user", maya.email) == 0
    urls = [url.removeprefix(BASE) for _m, url, _h in transport.sent]
    assert urls == [
        "/api/auth/login",
        "/api/auth/me",
        "/api/extension/pair-code",
        "/api/extension/pair",
        "/api/auth/logout",
        "/api/ingest/sync",
    ]


def test_no_password_or_token_is_printed(transport, maya, capsys):
    assert replay(transport, "01", "--user", maya.email, "--wait") == 0
    out, err = capsys.readouterr()
    token = [h for _m, u, h in transport.sent if u.endswith("/ingest/sync")][0]["Authorization"]
    for text in (out, err):
        assert PASSWORD not in text and token.removeprefix("Bearer ") not in text
        assert "rwd_" not in text


def test_wait_prints_the_sync_log_until_done(transport, maya, capsys):
    assert replay(transport, "01", "--user", maya.email, "--wait") == 0
    out = capsys.readouterr().out
    assert "  [x] Connected to canvas.example.edu" in out
    assert "  [x] Found your courses · 5 courses" in out
    assert "  [x] Built your first plan" in out


def test_wait_keeps_the_session_until_the_end_then_signs_out(transport, maya):
    assert replay(transport, "01", "02", "--user", maya.email, "--wait") == 0
    urls = [url.removeprefix(BASE) for _m, url, _h in transport.sent]
    assert urls == [
        "/api/auth/login",
        "/api/auth/me",
        "/api/extension/pair-code",
        "/api/extension/pair",
        "/api/ingest/sync",
        "/api/sync/sy_1",
        "/api/ingest/sync",
        "/api/sync/sy_2",
        "/api/auth/logout",
    ]
    progress = [h for _m, url, h in transport.sent if "/api/sync/" in url]
    assert all("Cookie" in h and "Authorization" not in h for h in progress)


def test_wait_with_only_a_device_token_explains_and_still_succeeds(transport, maya, capsys):
    token = _pair_token(transport, maya)
    assert replay(transport, "01", "--wait", env={"RUNWAY_DEVICE_TOKEN": token}) == 0
    assert "progress needs a signed-in student" in capsys.readouterr().out


def test_wait_reports_a_failed_sync(stack, transport, maya, monkeypatch, capsys):
    def fail(*args):
        with Session(stack[1]) as session:
            session.get(Sync, args[1]).status = "failed"
            session.commit()

    monkeypatch.setattr(ingest_router, "enqueue", fail)
    assert replay(transport, "01", "--user", maya.email, "--wait") == 1
    assert "sy_1 failed: Something went wrong" in capsys.readouterr().err


def test_an_old_api_without_progress_is_skipped(capsys):
    def send(method, url, body, headers):
        return Reply(404, {}, b"{}")

    replay_sync.wait_for(replay_sync.Api(BASE, send), "sy_1", 30, sleep=lambda _s: None)
    assert "progress is not available" in capsys.readouterr().out


def test_wait_prints_progress_lines_until_done(capsys):
    line_1 = {"text": "Connected to canvas.wisc.edu", "done": True}
    line_2 = {"text": "Planned your week", "done": True}
    replies = iter([{"done": False, "lines": [line_1]}, {"done": True, "lines": [line_1, line_2]}])

    def send(method, url, body, headers):
        return Reply(200, {}, json.dumps(next(replies)).encode())

    replay_sync.wait_for(replay_sync.Api(BASE, send), "sy_1", 30, sleep=lambda _s: None)
    out = capsys.readouterr().out
    assert out.splitlines() == ["  [x] Connected to canvas.wisc.edu", "  [x] Planned your week"]


# ----- failures ------------------------------------------------------------------------------
def test_wrong_password_exits_1_with_the_api_message(transport, maya, capsys):
    code = replay(transport, "01", "--user", maya.email, env={"RUNWAY_PASSWORD": "wrong-one"})
    assert code == 1
    err = capsys.readouterr().err
    assert "That email and password don't match." in err and "Traceback" not in err


def test_unknown_user_exits_1(transport, maya, capsys):
    assert replay(transport, "01", "--user", "nobody@example.com") == 1
    assert "Signing in as nobody@example.com failed" in capsys.readouterr().err


def test_a_supporter_cannot_be_replayed_as(transport, db, capsys):
    supporter = add_user(db, "sup@example.com", role="supporter")
    assert replay(transport, "01", "--user", supporter.email) == 1
    assert "not a student account" in capsys.readouterr().err


def test_a_revoked_token_exits_1_with_advice(transport, maya, capsys, stack):
    token = _pair_token(transport, maya)
    with Session(stack[1]) as session:
        from app.models.types import utcnow

        for device in session.scalars(select(Device)):
            device.revoked_at = utcnow()
        session.commit()
    assert replay(transport, "01", env={"RUNWAY_DEVICE_TOKEN": token}) == 1
    assert "revoked or mistyped" in capsys.readouterr().err


def test_missing_password_or_user_is_a_usage_error(transport, maya, capsys):
    assert replay(transport, "01", "--user", maya.email, env={}) == 2
    assert "RUNWAY_PASSWORD" in capsys.readouterr().err
    assert replay(transport, "01") == 2
    assert "--user" in capsys.readouterr().err


@pytest.mark.parametrize(
    "name",
    ["99", "sync_42", "../../etc/passwd", "/etc/passwd", "README.md", "../schemas.py", "nope"],
)
def test_only_recorded_fixtures_can_be_replayed(name, capsys):
    assert run([name, "--dry-run"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("replay_sync: ") and "Traceback" not in err


def test_a_fixture_that_is_not_json_is_refused(tmp_path, capsys):
    bad = tmp_path / "sync_01_bad.json"
    bad.write_text("{not json")
    with pytest.raises(replay_sync.ReplayError, match="not valid JSON"):
        replay_sync.read_fixture(replay_sync.find_fixture(str(bad), folder=tmp_path))


def test_a_fixture_outside_the_folder_is_refused_even_with_the_right_name(tmp_path):
    (tmp_path / "sync_01_copy.json").write_text("{}")
    with pytest.raises(replay_sync.ReplayError, match="not a recorded sync"):
        replay_sync.find_fixture(str(tmp_path / "sync_01_copy.json"))


@pytest.mark.parametrize("name", ["1", "01", "sync_01", "sync_01_baseline.json"])
def test_fixture_names_can_be_short(name):
    assert replay_sync.find_fixture(name).name == "sync_01_baseline.json"


@pytest.mark.parametrize(
    "url", ["http://runway.example.com", "ftp://127.0.0.1", "127.0.0.1:8000", "http://"]
)
def test_plain_http_to_another_machine_is_refused(url, capsys):
    assert run(["01", "--base-url", url, "--user", "a@example.com"], env={}) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_the_api_down_exits_3_quickly(capsys):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # closed again: nothing listens there
    env = {"RUNWAY_PASSWORD": "x"}
    code = run(["01", "--base-url", f"http://127.0.0.1:{port}", "--user", "a@b.co"], env=env)
    assert code == 3
    assert "Could not reach the API" in capsys.readouterr().err


def test_a_silent_api_times_out(capsys):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)  # accepts the connection, never answers
        url = f"http://127.0.0.1:{server.getsockname()[1]}"
        args = ["01", "--base-url", url, "--user", "a@b.co", "--timeout", "0.5"]
        assert run(args, env={"RUNWAY_PASSWORD": "x"}) == 3
    assert "did not answer within 0.5 s" in capsys.readouterr().err


# ----- dry run and the command line ----------------------------------------------------------
def test_dry_run_checks_every_story_fixture_without_a_server(capsys):
    assert run(["--story", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert out.count("matches the payload schema") == 3
    assert "Would POST 3 sync(s)" in out


def test_help_runs_as_a_plain_script():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    assert "fixture" in result.stdout and "--user" in result.stdout
    assert "RUNWAY_PASSWORD" in result.stdout


def test_no_secret_in_the_script():
    text = SCRIPT.read_text()
    assert not re.search(r"password\s*=\s*['\"]|rwd_[A-Za-z0-9]", text)


def test_a_fixture_and_story_together_is_a_usage_error():
    with pytest.raises(SystemExit) as stop:
        run(["01", "--story"])
    assert stop.value.code == 2
