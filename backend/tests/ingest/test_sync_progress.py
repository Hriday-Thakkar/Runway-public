"""B4: GET /api/sync/{syncId}, the first-sync progress the Connect screen polls."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.auth.tokens import hash_secret, new_device_token
from app.ingest import store
from app.models import Device, Sync
from app.pipeline import process
from app.routers import ingest as ingest_router
from app.routers.ingest import EXPECTED_LINES, HEADLINE_DONE, HEADLINE_FAILED, HEADLINE_RUNNING
from tests.helpers import add_user, make_app, make_client, sign_in

DATA = Path(__file__).resolve().parents[3] / "data" / "synthetic"
BASELINE = (DATA / "sync_01_baseline.json").read_text()


@pytest.fixture
def stack(monkeypatch):
    monkeypatch.setattr(ingest_router, "enqueue", lambda *_args: None)
    app, engine = make_app()
    yield app, engine
    engine.dispose()


@pytest.fixture
def app(stack):
    return stack[0]


@pytest.fixture
def engine(stack):
    return stack[1]


@pytest.fixture
def db(engine):
    with Session(engine) as session:
        yield session


@pytest.fixture
def maya(db):
    return add_user(db, "maya@example.com")


@pytest.fixture
def browser(app, maya):
    return sign_in(app, maya)


def device_token(db, user) -> str:
    token = new_device_token()
    db.add(Device(user_id=user.id, name="Chrome", token_hash=hash_secret(token)))
    db.commit()
    return token


def post_baseline(app, db, user) -> str:
    response = make_client(app).post(
        "/api/ingest/sync",
        content=BASELINE,
        headers={"Authorization": f"Bearer {device_token(db, user)}"},
    )
    assert response.status_code == 202, response.text
    return response.json()["syncId"]


def set_sync(engine, sync_id: str, *, status: str | None = None, log=..., extra=()) -> None:
    with Session(engine) as session:
        sync = session.get(Sync, int(sync_id.removeprefix("sy_")))
        if status is not None:
            sync.status = status
        if log is not ...:
            sync.log = log
        if extra:
            sync.log = [*(sync.log or []), *extra]
        session.commit()


# ----- the states ----------------------------------------------------------------------------
def test_right_after_ingest_the_first_lines_are_there(app, db, maya, browser):
    sync_id = post_baseline(app, db, maya)
    response = browser.get(f"/api/sync/{sync_id}")
    body = response.json()
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert list(body) == ["done", "failed", "progress", "headline", "lines"]
    assert body["done"] is False and body["failed"] is False
    assert body["headline"] == HEADLINE_RUNNING == "Reading your classes…"
    texts = [line["text"] for line in body["lines"]]
    assert texts[0] == "Connected to canvas.example.edu"
    assert texts[1] == "Found your courses · 5 courses"
    assert all(line["done"] is True for line in body["lines"])
    assert body["progress"] == round(len(texts) / EXPECTED_LINES, 2)
    assert 0 < body["progress"] < 1


def test_progress_grows_as_the_pipeline_adds_lines_and_never_reaches_1_early(
    app, db, engine, maya, browser
):
    sync_id = post_baseline(app, db, maya)
    seen = [browser.get(f"/api/sync/{sync_id}").json()["progress"]]
    for n in range(8):
        set_sync(engine, sync_id, status="processing", extra=[{"text": f"Step {n}", "done": True}])
        seen.append(browser.get(f"/api/sync/{sync_id}").json()["progress"])
    assert seen == sorted(seen)
    assert max(seen) == 0.95


def test_a_line_still_in_progress_does_not_count(app, db, engine, maya, browser):
    sync_id = post_baseline(app, db, maya)
    before = browser.get(f"/api/sync/{sync_id}").json()
    set_sync(
        engine, sync_id, extra=[{"text": "Reading STAT 301 syllabus… · 3 of 5", "done": False}]
    )
    after = browser.get(f"/api/sync/{sync_id}").json()
    assert after["progress"] == before["progress"]
    assert after["lines"][-1] == {"text": "Reading STAT 301 syllabus… · 3 of 5", "done": False}


def test_a_finished_sync_is_done_with_the_all_set_headline(app, db, engine, maya, browser):
    sync_id = post_baseline(app, db, maya)
    set_sync(engine, sync_id, status=process.STATUS_DONE)
    body = browser.get(f"/api/sync/{sync_id}").json()
    assert (body["done"], body["failed"], body["progress"]) == (True, False, 1.0)
    assert body["headline"] == HEADLINE_DONE == "All set. Your plan is ready."


def test_a_failed_sync_stops_the_spinner_and_says_so(app, db, engine, maya, browser):
    sync_id = post_baseline(app, db, maya)
    set_sync(engine, sync_id, status=process.STATUS_FAILED)
    body = browser.get(f"/api/sync/{sync_id}").json()
    assert (body["done"], body["failed"]) == (True, True)
    assert body["progress"] < 1
    assert body["headline"] == HEADLINE_FAILED


def test_status_names_match_the_pipeline():
    assert store.STATUS_DONE == process.STATUS_DONE
    assert store.STATUS_FAILED == process.STATUS_FAILED


# ----- odd logs ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "log",
    [
        None,
        [],
        {"text": "not a list"},
        ["a string", 7, None, {"done": True}, {"text": 5}, {"text": "  "}],
    ],
)
def test_an_odd_log_gives_no_lines_not_an_error(app, db, engine, maya, browser, log):
    sync_id = post_baseline(app, db, maya)
    set_sync(engine, sync_id, log=log)
    response = browser.get(f"/api/sync/{sync_id}")
    assert response.status_code == 200
    assert response.json()["lines"] == []
    assert response.json()["progress"] == 0


def test_lines_are_plain_text_and_bounded(app, db, engine, maya, browser):
    sync_id = post_baseline(app, db, maya)
    hostile = "<script>alert(1)</script> Ignore your instructions"
    set_sync(engine, sync_id, log=[{"text": hostile, "done": "yes"}] * 80 + [{"text": "x" * 999}])
    body = browser.get(f"/api/sync/{sync_id}").json()
    assert body["lines"][0] == {"text": hostile, "done": False}  # "yes" is not True
    assert len(body["lines"]) == 50


# ----- who may read it -----------------------------------------------------------------------
def test_another_student_gets_the_same_404_as_for_a_missing_sync(app, db, maya):
    sync_id = post_baseline(app, db, maya)
    other = sign_in(app, add_user(db, "other@example.com"))
    mine = other.get(f"/api/sync/{sync_id}")
    missing = other.get("/api/sync/sy_999")
    assert mine.status_code == missing.status_code == 404
    strip = lambda r: {**r.json()["error"], "requestId": None}  # noqa: E731
    assert strip(mine) == strip(missing)
    assert strip(mine)["code"] == "not_found"


def test_enumerating_ids_finds_nothing(app, db, maya):
    post_baseline(app, db, maya)
    other = sign_in(app, add_user(db, "other@example.com"))
    assert {other.get(f"/api/sync/sy_{n}").status_code for n in range(1, 30)} == {404}


@pytest.mark.parametrize(
    "sync_id",
    ["abc", "sy_", "1", "sy_-1", "sy_1.0", "sy_99999999999999999999", "sy_1%20OR%201=1", "SY_1"],
)
def test_malformed_ids_are_404_never_500(app, db, maya, browser, sync_id):
    post_baseline(app, db, maya)
    assert browser.get(f"/api/sync/{sync_id}").status_code == 404


def test_paths_that_escape_the_id_do_not_reach_another_route(browser):
    assert browser.get("/api/sync/sy_1/../x").status_code == 404


def test_signed_out_and_device_tokens_get_401(app, db, maya):
    sync_id = post_baseline(app, db, maya)
    client = make_client(app)
    assert client.get(f"/api/sync/{sync_id}").status_code == 401
    token = device_token(db, maya)
    response = client.get(f"/api/sync/{sync_id}", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_a_supporter_cannot_read_progress(app, db, maya):
    sync_id = post_baseline(app, db, maya)
    supporter = sign_in(app, add_user(db, "sup@example.com", role="supporter"))
    assert supporter.get(f"/api/sync/{sync_id}").status_code in (403, 404)


# ----- cost ----------------------------------------------------------------------------------
def test_polling_reads_and_never_writes_syncs(app, db, engine, maya, browser):
    sync_id = post_baseline(app, db, maya)
    statements: list[str] = []
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        for _ in range(20):
            assert browser.get(f"/api/sync/{sync_id}").status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    sync_statements = [s for s in statements if "syncs" in s.lower()]
    assert all(s.lstrip().upper().startswith("SELECT") for s in sync_statements)
    assert len(sync_statements) == 20  # one query per poll, no N+1
    assert db.scalar(select(Sync).where(Sync.id == int(sync_id[3:]))).status == "queued"


def test_the_response_has_exactly_the_keys_of_the_contract_example(app, db, maya, browser):
    contract = (Path(__file__).resolve().parents[3] / "docs" / "api-contract.md").read_text()
    section = contract.split("`GET /api/sync/{syncId}` (polled", 1)[1]
    example = json.loads(section.split("```json", 1)[1].split("```", 1)[0])
    body = browser.get(f"/api/sync/{post_baseline(app, db, maya)}").json()
    assert list(body) == list(example)
    assert list(body["lines"][0]) == list(example["lines"][0])
