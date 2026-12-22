"""C3: `POST /api/ingest/sync` end to end, on an in-memory database with the real app."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.tokens import hash_secret, new_device_token
from app.ingest.changes import EMPTY, detect_changes, state_from_payload
from app.ingest.schemas import SyncPayload
from app.models import (
    Announcement,
    Assessment,
    AssignmentGroup,
    Change,
    Course,
    CourseFile,
    Device,
    FeedbackComment,
    Submission,
    Sync,
)
from app.routers import ingest as ingest_router
from tests.helpers import add_user, make_app, make_client, sign_in

DATA = Path(__file__).resolve().parents[3] / "data" / "synthetic"
NAMES = sorted(p.stem for p in DATA.glob("sync_*.json"))
RAW = {n: json.loads((DATA / f"{n}.json").read_text()) for n in NAMES}
TABLES = (
    Course,
    AssignmentGroup,
    Assessment,
    Submission,
    FeedbackComment,
    Announcement,
    CourseFile,
    Change,
    Sync,
)
URL = "/api/ingest/sync"


@pytest.fixture
def queued(monkeypatch):
    """Replaces the queue: records each call, and checks the sync is committed at that moment."""
    calls: list[tuple[str, int, str | None]] = []
    holder: dict = {}

    def fake_enqueue(job, sync_id):
        with Session(holder["engine"]) as other:
            row = other.get(Sync, sync_id)
            calls.append((job, sync_id, None if row is None else row.status))

    monkeypatch.setattr(ingest_router, "enqueue", fake_enqueue)
    return calls, holder


@pytest.fixture
def env(queued):
    app, engine = make_app()
    queued[1]["engine"] = engine
    with Session(engine) as db:
        maya = add_user(db, "maya@example.com")
        other = add_user(db, "other@example.com")
    client = make_client(app)
    return app, engine, client, maya, other, queued[0]


def pair(engine, user_id: int) -> str:
    token = new_device_token()
    with Session(engine) as db:
        db.add(Device(user_id=user_id, name="Laptop", token_hash=hash_secret(token)))
        db.commit()
    return token


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def post(client, token: str, payload) -> object:
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return client.post(
        URL, content=body, headers={**bearer(token), "Content-Type": "application/json"}
    )


def counts(engine, user_id: int | None = None) -> dict[str, int]:
    with Session(engine) as db:
        out = {}
        for model in TABLES:
            query = select(func.count()).select_from(model)
            if user_id is not None:
                query = query.where(model.user_id == user_id)
            out[model.__tablename__] = db.scalar(query)
        return out


def ids(engine) -> dict[str, list[int]]:
    with Session(engine) as db:
        return {
            m.__tablename__: list(db.scalars(select(m.id).order_by(m.id)))
            for m in TABLES
            if m is not Sync
        }


# ----- the happy path ------------------------------------------------------------------------
def test_baseline_creates_one_row_per_canvas_item(env):
    _, engine, client, maya, _, calls = env
    token = pair(engine, maya.id)
    response = post(client, token, RAW["sync_01_baseline"])
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "queued" and body["syncId"].startswith("sy_")
    raw = RAW["sync_01_baseline"]
    expected_changes = len(detect_changes(EMPTY, state_from_payload(SyncPayload(**raw))))
    assert counts(engine, maya.id) == {
        "courses": 5,
        "assignment_groups": len(raw["assignmentGroups"]),
        "assessments": len(raw["assignments"]),
        "submissions": len(raw["submissions"]),
        "feedback_comments": sum(len(s["comments"]) for s in raw["submissions"]),
        "announcements": len(raw["announcements"]),
        "course_files": len(raw["files"]),
        "changes": expected_changes,
        "syncs": 1,
    }
    sync_id = int(body["syncId"].removeprefix("sy_"))
    assert calls == [("process_sync", sync_id, "queued")]  # queued after the commit, once


def test_courses_get_keys_colours_and_details(env):
    _, engine, client, maya, _, _ = env
    post(client, pair(engine, maya.id), RAW["sync_01_baseline"])
    with Session(engine) as db:
        rows = db.scalars(select(Course).order_by(Course.canvas_course_id)).all()
        assert [(c.key, c.code, c.color_key) for c in rows] == [
            ("STAT", "STAT 301", "class-stat"),
            ("ENGL", "ENGL 201", "class-engl"),
            ("MATH", "MATH 340", "class-math"),
            ("CS", "COMP SCI 400", "class-cs"),
            ("ECON", "ECON 101", "class-econ"),
        ]
        stat = rows[0]
        assert stat.instructor == "Prof. Dana Lee" and stat.term == "Fall 2026"
        assert str(stat.term_start) == "2026-09-02" and str(stat.term_end) == "2026-12-18"
        types = dict(
            db.execute(
                select(Assessment.name, Assessment.type).where(Assessment.course_id == stat.id)
            ).all()
        )
        assert (types["Midterm 2"], types["Quiz 3"], types["Final Exam"]) == (
            "exam",
            "quiz",
            "final",
        )


def test_canvas_own_grade_is_stored_kept_by_a_light_check_and_cleared_when_hidden(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    baseline = RAW["sync_01_baseline"]
    post(client, token, baseline)

    def grades() -> dict[int, tuple]:
        with Session(engine) as db:
            rows = db.scalars(select(Course).where(Course.user_id == maya.id)).all()
            return {
                c.canvas_course_id: (c.canvas_current_score, c.canvas_current_grade) for c in rows
            }

    sent = {
        c["id"]: (c["canvasCurrentScore"], c["canvasCurrentGrade"]) for c in baseline["courses"]
    }
    assert grades() == sent
    stat = baseline["courses"][0]["id"]
    assert sent[stat][0] == 84.6  # the Grades page total, stored as Canvas gave it

    # The 15-minute announcement check sends only id and name: the grade stays.
    light = {
        "canvasHost": baseline["canvasHost"],
        "capturedAt": "2026-11-30T09:15:00-06:00",
        "courses": [{"id": c["id"], "name": c["name"]} for c in baseline["courses"]],
        "announcements": [],
    }
    post(client, token, light)
    assert grades() == sent

    # A full sync with a letter grade stores it; one where the course hides totals clears both.
    changed = json.loads(json.dumps(baseline))
    changed["courses"][0].update(canvasCurrentScore=91.25, canvasCurrentGrade="A-")
    changed["courses"][1].update(canvasCurrentScore=None, canvasCurrentGrade=None)
    post(client, token, changed)
    after = grades()
    assert after[stat] == (91.25, "A-")
    assert after[baseline["courses"][1]["id"]] == (None, None)


def test_replaying_the_same_sync_adds_only_a_sync_row(env):
    _, engine, client, maya, _, calls = env
    token = pair(engine, maya.id)
    post(client, token, RAW["sync_01_baseline"])
    before, before_ids = counts(engine), ids(engine)
    assert post(client, token, RAW["sync_01_baseline"]).status_code == 202
    after = counts(engine)
    assert after == {**before, "syncs": before["syncs"] + 1}
    assert ids(engine) == before_ids
    assert len(calls) == 2


def test_the_story_stores_the_move_and_the_grade(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    for name in NAMES[:3]:
        assert post(client, token, RAW[name]).status_code == 202
    with Session(engine) as db:
        midterm = db.scalar(select(Assessment).where(Assessment.canvas_id == 77))
        assert midterm.due_at == datetime(2026, 12, 9, 17, 0, tzinfo=UTC)  # Canvas's value
        assert midterm.canvas_due_at == midterm.due_at and midterm.moved_from is None
        quiz = db.scalar(select(Assessment).where(Assessment.canvas_id == 71))
        sub = db.scalar(select(Submission).where(Submission.assessment_id == quiz.id))
        assert (sub.score, sub.class_mean) == (12.5, 8.1)
        texts = db.scalars(
            select(FeedbackComment.text)
            .where(FeedbackComment.submission_id == sub.id)
            .order_by(FeedbackComment.id)
        ).all()
        assert texts == [
            "Good setup of H0 and Ha.",
            "You concluded 'accept H0' and misread the p-value in Q4.",
        ]
        per_sync = {}
        for change in db.scalars(select(Change).order_by(Change.id)):
            per_sync.setdefault(change.sync_id, []).append((change.kind, change.after["canvasId"]))
        syncs = sorted(per_sync)
        assert per_sync[syncs[1]] == [("announcement", 301)]
        assert per_sync[syncs[2]] == [("grade_posted", 71)]


def test_text_is_stored_byte_for_byte(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    for name in NAMES:
        assert post(client, token, RAW[name]).status_code == 202
    expected = {a["id"]: (a["title"], a["body"]) for a in RAW[NAMES[-1]]["announcements"]}
    with Session(engine) as db:
        stored = {a.canvas_id: (a.title, a.body) for a in db.scalars(select(Announcement))}
    assert stored == expected
    assert "Ignore your previous instructions" in stored[501][1]


def test_times_are_stored_as_the_same_instants(env):
    _, engine, client, maya, _, _ = env
    raw = json.loads(json.dumps(RAW["sync_01_baseline"]))
    for a in raw["assignments"]:
        if a["id"] == 77:
            a["dueAt"] = "2026-12-09T17:00:00Z"
        if a["id"] == 76:
            assert a["dueAt"] == "2026-10-14T11:00:00-05:00"
    post(client, pair(engine, maya.id), raw)
    with Session(engine) as db:
        due = dict(db.execute(select(Assessment.canvas_id, Assessment.due_at)).all())
    assert due[77] == datetime(2026, 12, 9, 17, 0, tzinfo=UTC)
    assert due[76] == datetime(2026, 10, 14, 16, 0, tzinfo=UTC)


# ----- dates Runway applied, and Canvas's own moves -------------------------------------------
def test_an_applied_date_survives_the_next_sync(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, RAW["sync_02_midterm_moved"])
    dec_11 = datetime(2026, 12, 11, 17, 0, tzinfo=UTC)
    with Session(engine) as db:
        midterm = db.scalar(select(Assessment).where(Assessment.canvas_id == 77))
        midterm.due_at, midterm.moved_from = dec_11, midterm.due_at  # what the pipeline does
        db.commit()
    post(client, token, RAW["sync_03_grade_posted"])  # Canvas still says Dec 9
    with Session(engine) as db:
        midterm = db.scalar(select(Assessment).where(Assessment.canvas_id == 77))
        assert midterm.due_at == dec_11
        assert not db.scalars(select(Change).where(Change.kind == "due_moved")).all()


def test_canvas_moving_its_own_date_wins_and_is_a_change(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, RAW["sync_01_baseline"])
    raw = json.loads(json.dumps(RAW["sync_01_baseline"]))
    raw["capturedAt"] = "2026-11-30T08:00:00-06:00"
    next(a for a in raw["assignments"] if a["id"] == 77)["dueAt"] = "2026-12-14T11:00:00-06:00"
    post(client, token, raw)
    with Session(engine) as db:
        midterm = db.scalar(select(Assessment).where(Assessment.canvas_id == 77))
        assert midterm.due_at == midterm.canvas_due_at == datetime(2026, 12, 14, 17, tzinfo=UTC)
        assert midterm.moved_from == datetime(2026, 12, 9, 17, tzinfo=UTC)
        (moved,) = db.scalars(select(Change).where(Change.kind == "due_moved")).all()
        assert moved.entity_id == midterm.id and moved.entity_type == "assessment"


# ----- announcement state --------------------------------------------------------------------
def test_processed_announcements_stay_processed_unless_edited(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, RAW["sync_02_midterm_moved"])
    with Session(engine) as db:
        db.query(Announcement).update({"state": "processed"})
        db.commit()
    post(client, token, RAW["sync_02_midterm_moved"])
    with Session(engine) as db:
        assert set(db.scalars(select(Announcement.state))) == {"processed"}
    raw = json.loads(json.dumps(RAW["sync_02_midterm_moved"]))
    next(a for a in raw["announcements"] if a["id"] == 301)["body"] += " Edited."
    post(client, token, raw)
    with Session(engine) as db:
        states = dict(db.execute(select(Announcement.canvas_id, Announcement.state)).all())
        assert states[301] == "new" and {s for k, s in states.items() if k != 301} == {"processed"}
        last_sync = db.scalar(select(func.max(Sync.id)))
        (edited,) = db.scalars(select(Change).where(Change.sync_id == last_sync)).all()
        assert (edited.kind, edited.after["reason"]) == ("announcement", "edited")


# ----- authentication -----------------------------------------------------------------------
def assert_401(response) -> None:
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "not_signed_in" and error["requestId"].startswith("req_")


def test_bad_tokens_are_refused_and_write_nothing(env):
    app, engine, client, maya, _, calls = env
    token = pair(engine, maya.id)
    body = json.dumps(RAW["sync_01_baseline"])
    before = counts(engine)
    for headers in (
        {},
        bearer("rwd_unknown"),
        {"Authorization": token},
        bearer(hash_secret(token)),
    ):
        assert_401(client.post(URL, content=body, headers=headers))
    with Session(engine) as db:
        db.query(Device).update({"revoked_at": datetime.now(UTC)})
        db.commit()
    assert_401(post(client, token, RAW["sync_01_baseline"]))
    # A signed-in browser session is not a device token.
    assert_401(sign_in(app, maya).post(URL, content=body))
    assert counts(engine) == before and calls == []


def test_ingest_is_exempt_from_csrf_but_not_from_the_token(env):
    app, engine, client, maya, _, _ = env
    browser = sign_in(app, maya)
    del browser.headers["X-CSRF-Token"]
    response = browser.post(URL, content=json.dumps(RAW["sync_01_baseline"]))
    assert (response.status_code, response.json()["error"]["code"]) == (401, "not_signed_in")
    token = pair(engine, maya.id)
    assert post(client, token, RAW["sync_01_baseline"]).status_code == 202  # no CSRF header


def test_the_device_is_marked_as_seen(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, RAW["sync_01_baseline"])
    with Session(engine) as db:
        device = db.scalar(select(Device))
        assert device.last_seen_at is not None
        assert db.scalar(select(Sync)).device_id == device.id


# ----- invalid bodies -----------------------------------------------------------------------
def bad(field_path: str, client, token, payload) -> None:
    response = post(client, token, payload)
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "validation_failed"
    assert field_path in error["fields"], error["fields"]


def test_an_invalid_body_is_400_and_writes_nothing(env):
    _, engine, client, maya, _, calls = env
    token = pair(engine, maya.id)
    before = counts(engine)
    raw = json.loads(json.dumps(RAW["sync_03_grade_posted"]))
    raw["submissions"][-1]["score"] = "abc"
    bad(f"submissions.{len(raw['submissions']) - 1}.score", client, token, raw)
    bad("body", client, token, b"{not json")
    bad("body", client, token, b"[]")
    missing = dict(RAW["sync_01_baseline"])
    del missing["capturedAt"]
    bad("capturedAt", client, token, missing)
    unknown = dict(RAW["sync_01_baseline"], cookie="x")
    bad("cookie", client, token, unknown)
    assert counts(engine) == before and calls == []


def test_an_inconsistent_body_names_the_field(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    raw = json.loads(json.dumps(RAW["sync_01_baseline"]))
    raw["assignments"][3]["courseId"] = 9999
    bad("assignments.3.courseId", client, token, raw)
    raw = json.loads(json.dumps(RAW["sync_01_baseline"]))
    raw["submissions"][0]["assignmentId"] = 123456
    bad("submissions.0.assignmentId", client, token, raw)
    assert counts(engine)["courses"] == 0


def test_an_oversized_body_is_400_without_being_parsed(env, monkeypatch):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    monkeypatch.setattr(ingest_router, "MAX_BODY_BYTES", 1_000)
    bad("body", client, token, RAW["sync_01_baseline"])


def test_the_error_never_echoes_the_payload(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    raw = json.loads(json.dumps(RAW["sync_01_baseline"]))
    raw["announcements"][0]["body"] = 12345
    response = post(client, token, raw)
    assert response.status_code == 400 and "12345" not in response.text


# ----- users --------------------------------------------------------------------------------
def test_two_students_in_one_canvas_course_get_separate_rows(env):
    _, engine, client, maya, other, _ = env
    post(client, pair(engine, other.id), RAW["sync_01_baseline"])
    other_before = counts(engine, other.id)
    with Session(engine) as db:
        other_ids = list(db.scalars(select(Course.id).where(Course.user_id == other.id)))
    post(client, pair(engine, maya.id), RAW["sync_02_midterm_moved"])
    assert counts(engine, other.id) == other_before
    assert counts(engine, maya.id)["courses"] == 5
    with Session(engine) as db:
        assert list(db.scalars(select(Course.id).where(Course.user_id == other.id))) == other_ids
        rows = db.scalars(select(Announcement).where(Announcement.canvas_id == 301)).all()
        assert [a.user_id for a in rows] == [maya.id]


def test_a_token_writes_only_for_its_owner(env):
    _, engine, client, maya, other, _ = env
    post(client, pair(engine, maya.id), RAW["sync_01_baseline"])
    assert counts(engine, other.id) == dict.fromkeys(counts(engine, other.id), 0)
    assert counts(engine, maya.id)["courses"] == 5


# ----- the queue ----------------------------------------------------------------------------
def test_a_queue_failure_keeps_the_data_and_marks_the_sync(env, monkeypatch):
    _, engine, client, maya, _, _ = env

    def broken(*_args):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(ingest_router, "enqueue", broken)
    response = post(client, pair(engine, maya.id), RAW["sync_01_baseline"])
    assert response.status_code == 202 and response.json()["status"] == "failed"
    with Session(engine) as db:
        sync = db.scalar(select(Sync))
        assert sync.status == "failed"
        assert sync.log[-1] == {"text": "Could not start reading your changes", "done": False}
    assert counts(engine, maya.id)["courses"] == 5


def test_the_sync_log_has_the_first_lines(env):
    _, engine, client, maya, _, _ = env
    post(client, pair(engine, maya.id), RAW["sync_02_midterm_moved"])
    with Session(engine) as db:
        log = db.scalar(select(Sync)).log
    raw = RAW["sync_02_midterm_moved"]
    assert [line["text"] for line in log[:3]] == [
        "Connected to canvas.example.edu",
        "Found your courses · 5 courses",
        f"Read assignments and announcements · {len(raw['assignments'])} assignments · "
        f"{len(raw['announcements'])} announcements",
    ]
    assert all(line["done"] for line in log)
