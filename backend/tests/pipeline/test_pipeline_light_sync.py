"""The 15-minute announcement check: a small payload from the extension goes the whole way.

The extension cannot be reached from the server (only the student's browser holds the Canvas
session), so the 15-minute check is the extension's alarm. What the backend owes it is tested here:
a payload that holds only the courses' names and the announcements (no assignments, grades or files)
is accepted, keeps what the last full sync stored, reads a new or edited announcement once, and
costs no model call when nothing is new.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.syllabus import SyllabusExtraction
from app.auth.tokens import hash_secret, new_device_token
from app.models import Announcement, Assessment, Course, DecisionCard, Device, Sync
from app.routers import ingest as ingest_router
from app.workers.jobs import process_sync
from tests.helpers import add_user, make_app, make_client
from tests.pipeline.world import NOW, Kit, change, chicago, extraction

DATA = Path(__file__).resolve().parents[3] / "data" / "synthetic"


BASELINE = json.loads((DATA / "sync_01_baseline.json").read_text())
MIDTERM_MOVED = json.loads((DATA / "sync_02_midterm_moved.json").read_text())
NEW_POST = next(a for a in MIDTERM_MOVED["announcements"] if a["id"] == 301)


def light_payload(*announcements: dict) -> dict:
    """What the 15-minute alarm sends: course names (the schema needs them) and announcements."""
    courses = [{"id": c["id"], "name": c["name"]} for c in BASELINE["courses"]]
    return {
        "canvasHost": BASELINE["canvasHost"],
        "capturedAt": "2026-11-30T09:15:00-06:00",
        "courses": courses,
        "announcements": list(announcements),
    }


@pytest.fixture
def stack(monkeypatch):
    monkeypatch.setattr(ingest_router, "enqueue", lambda *_args: None)  # the test runs the job
    app, engine = make_app()
    with Session(engine) as db:
        user = add_user(db, "maya@example.com")
        token = new_device_token()
        db.add(Device(user_id=user.id, name="Chrome", token_hash=hash_secret(token)))
        db.commit()
        user_id = user.id
    client = make_client(app)

    def post(payload: dict) -> int:
        response = client.post(
            "/api/ingest/sync",
            content=json.dumps(payload),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 202, response.text
        return int(response.json()["syncId"].removeprefix("sy_"))

    yield engine, user_id, post
    engine.dispose()


def read(engine, model, user_id):
    with Session(engine) as db:
        return list(db.scalars(select(model).where(model.user_id == user_id)))


def states(engine, user_id) -> dict[int, str]:
    return {a.canvas_id: a.state for a in read(engine, Announcement, user_id)}


def course_fields(engine, user_id) -> dict[int, tuple]:
    rows = read(engine, Course, user_id)
    return {
        c.canvas_course_id: (c.code, c.term, c.term_start, c.term_end, c.instructor) for c in rows
    }


def finish_first_sync(engine, post, kit: Kit) -> int:
    """The student's first full sync, with the five harmless announcements read and ignored."""
    sync_id = post(BASELINE)
    quiet = [extraction() for _ in BASELINE["announcements"]]
    # then each class's syllabus is read once (nothing usable in it), so the quiet checks that
    # follow have nothing left to read
    quiet += [SyllabusExtraction() for _ in BASELINE["courses"]]
    gateway, _ = kit.gateway(*quiet)
    process_sync(sync_id, engine=engine, gateway=gateway, now=NOW)
    return sync_id


def test_a_small_payload_is_accepted_and_keeps_the_full_sync_data(stack):
    engine, user_id, post = stack
    finish_first_sync(engine, post, Kit())
    before_courses = course_fields(engine, user_id)
    before_assessments = len(read(engine, Assessment, user_id))

    post(light_payload(*BASELINE["announcements"]))  # nothing new

    after_courses = course_fields(engine, user_id)
    assert after_courses == before_courses  # a missing field does not erase the stored one
    assert len(read(engine, Assessment, user_id)) == before_assessments  # nothing deleted
    assert set(states(engine, user_id).values()) == {"processed"}  # nothing to read again


def test_a_quiet_check_makes_no_model_call(stack):
    engine, user_id, post = stack
    finish_first_sync(engine, post, Kit())

    sync_id = post(light_payload(*BASELINE["announcements"]))
    gateway, provider = Kit().gateway()  # an empty script: any model call would fail
    process_sync(sync_id, engine=engine, gateway=gateway, now=NOW)

    assert provider.calls == []
    with Session(engine) as db:
        assert db.get(Sync, sync_id).status == "done"


def test_a_new_post_is_read_once_and_moves_the_date(stack):
    engine, user_id, post = stack
    kit = Kit()
    finish_first_sync(engine, post, kit)
    midterm = next(a for a in read(engine, Assessment, user_id) if a.name == "Midterm 2")

    sync_id = post(light_payload(*BASELINE["announcements"], NEW_POST))
    assert states(engine, user_id)[301] == "new"
    gateway, provider = kit.gateway(extraction(change()), *kit.agent_flow())
    process_sync(sync_id, engine=engine, gateway=gateway, now=NOW)

    assert states(engine, user_id)[301] == "processed"
    after = next(a for a in read(engine, Assessment, user_id) if a.id == midterm.id)
    assert after.due_at == chicago("2026-12-11T11:00")
    (card,) = read(engine, DecisionCard, user_id)
    assert card.state == "applied"
    assert len(provider.calls) > 0

    # The next check, 15 minutes later, repeats the same list: nothing is read again.
    again = post(light_payload(*BASELINE["announcements"], NEW_POST))
    gateway, provider = Kit().gateway()
    process_sync(again, engine=engine, gateway=gateway, now=NOW)
    assert provider.calls == []
    assert len(read(engine, DecisionCard, user_id)) == 1


def test_an_edited_post_is_read_again(stack):
    engine, user_id, post = stack
    kit = Kit()
    finish_first_sync(engine, post, kit)
    post(light_payload(*BASELINE["announcements"], NEW_POST))
    gateway, _ = kit.gateway(extraction(change()), *kit.agent_flow())
    process_sync(
        post(light_payload(*BASELINE["announcements"], NEW_POST)),
        engine=engine,
        gateway=gateway,
        now=NOW,
    )
    assert states(engine, user_id)[301] == "processed"

    edited = copy.deepcopy(NEW_POST)
    edited["body"] = edited["body"].replace("December 11", "December 14")
    sync_id = post(light_payload(*BASELINE["announcements"], edited))

    assert (
        states(engine, user_id)[301] == "new"
    )  # Canvas has no edited flag; ingest hashes the text
    gateway, provider = Kit().gateway(extraction())
    process_sync(sync_id, engine=engine, gateway=gateway, now=NOW)
    assert len(provider.calls) == 1
    assert states(engine, user_id)[301] == "processed"
