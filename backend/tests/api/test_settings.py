"""GET/PATCH /api/settings and POST /api/notifications/{id}/read (B5b, contract 3.7)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.builders.settings import canvas_host
from app.models import Course, CourseFile, DecisionCard, Sync, User
from tests.api.seeded import Demo, make_demo
from tests.helpers import sign_in


@pytest.fixture
def demo() -> Demo:
    return make_demo()


def user_row(demo: Demo, email: str = "maya@example.com") -> User:
    with Session(demo.engine) as db:
        return db.scalar(
            select(User).where(User.role == "student", User.email != "other@example.com")
        )


def add_sync(demo: Demo, log: list) -> None:
    with Session(demo.engine) as db:
        uid = user_row(demo).id
        db.add(Sync(user_id=uid, payload_hash="a" * 64, status="done", log=log))
        db.commit()


# --- GET ---------------------------------------------------------------------------------


def test_get_returns_the_contract_shape(demo: Demo):
    body = demo.maya.get("/api/settings").json()
    assert set(body) == {
        "autonomy",
        "plainBackdrop",
        "canvasFiles",
        "maxFileMb",
        "canvas",
        "stored",
        "provider",
    }
    assert body["autonomy"] in ("ask_first", "do_and_tell")
    assert body["plainBackdrop"] is False
    assert (body["canvasFiles"], body["maxFileMb"]) == ("syllabus", 10)
    assert set(body["canvas"]) == {"host", "lastSyncAt"}
    assert body["provider"] == {"name": "Gemini on Vertex AI", "note": None}
    assert [r["source"] for r in body["stored"]] == ["Canvas", "Canvas calendar", "Your plan"]
    assert not any("mail" in r["source"].lower() for r in body["stored"])


def test_canvas_connection_comes_from_the_latest_sync(demo: Demo):
    add_sync(demo, [{"text": "Connected to canvas.wisc.edu", "done": True}])
    canvas = demo.maya.get("/api/settings").json()["canvas"]
    assert canvas["host"] == "canvas.wisc.edu"
    assert canvas["lastSyncAt"] is not None


def test_a_student_who_never_synced_has_no_host_or_time(demo: Demo):
    with Session(demo.engine) as db:
        sam = db.scalar(select(User).where(User.email == "other@example.com"))
        db.expunge(sam)
    canvas = sign_in(demo.app, sam).get("/api/settings").json()["canvas"]
    assert canvas == {"host": "", "lastSyncAt": None}


def test_the_host_reader_matches_the_words_ingest_writes():
    # If ingest changes its first log line, this fails, and so would Settings.
    assert (
        canvas_host([{"text": "Connected to canvas.wisc.edu", "done": True}]) == "canvas.wisc.edu"
    )
    assert canvas_host([{"text": "Found your courses"}, "junk", None]) is None
    assert canvas_host(None) is None


def test_ingest_still_writes_the_line_the_host_reader_expects():
    from app.ingest import store

    source = open(store.__file__, encoding="utf-8").read()
    assert 'f"Connected to {payload.canvas_host}"' in source


# --- PATCH -------------------------------------------------------------------------------


def test_patch_changes_each_field_alone_and_returns_everything(demo: Demo):
    first = demo.maya.patch("/api/settings", json={"autonomy": "ask_first"})
    assert first.status_code == 200
    assert first.json()["autonomy"] == "ask_first" and first.json()["plainBackdrop"] is False
    second = demo.maya.patch("/api/settings", json={"plainBackdrop": True}).json()
    assert second["autonomy"] == "ask_first" and second["plainBackdrop"] is True
    assert set(second) == {
        "autonomy",
        "plainBackdrop",
        "canvasFiles",
        "maxFileMb",
        "canvas",
        "stored",
        "provider",
    }
    assert demo.maya.get("/api/settings").json()["plainBackdrop"] is True  # it was saved


def test_patch_with_both_and_with_nothing(demo: Demo):
    both = demo.maya.patch("/api/settings", json={"autonomy": "ask_first", "plainBackdrop": True})
    assert both.json()["autonomy"] == "ask_first" and both.json()["plainBackdrop"] is True
    assert demo.maya.patch("/api/settings", json={}).json() == both.json()


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"autonomy": "always"}, "autonomy"),
        ({"autonomy": None}, "autonomy"),
        ({"autonomy": 1}, "autonomy"),
        ({"plainBackdrop": "yes"}, "plainBackdrop"),
        ({"plainBackdrop": 1}, "plainBackdrop"),
        ({"plainBackdrop": None}, "plainBackdrop"),
        ({"canvasFiles": "everything"}, "canvasFiles"),
        ({"canvasFiles": None}, "canvasFiles"),
        ({"maxFileMb": 50}, "maxFileMb"),
        ({"maxFileMb": "5"}, "maxFileMb"),
        ({"role": "admin"}, "role"),
        ({"provider": {"name": "x"}}, "provider"),
    ],
)
def test_bad_patches_are_400_and_change_nothing(demo: Demo, body, field):
    before = demo.maya.get("/api/settings").json()
    response = demo.maya.patch("/api/settings", json=body)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"
    assert field in response.json()["error"]["fields"]
    assert demo.maya.get("/api/settings").json() == before


def test_one_student_cannot_change_anothers_settings(demo: Demo):
    demo.other.patch("/api/settings", json={"autonomy": "ask_first", "plainBackdrop": True})
    maya = demo.maya.get("/api/settings").json()
    assert maya["autonomy"] == "do_and_tell" and maya["plainBackdrop"] is False


@pytest.mark.parametrize("method", ["get", "patch"])
def test_settings_need_a_student(demo: Demo, method):
    def call(client):
        return getattr(client, method)(
            "/api/settings", **({"json": {}} if method == "patch" else {})
        )

    assert call(demo.anonymous).status_code == 401
    assert call(demo.supporter).status_code == 403
    assert call(demo.admin).status_code == 403


# --- Read --------------------------------------------------------------------------------


def needs_you(demo: Demo) -> list[str]:
    return [c["id"] for c in demo.maya.get("/api/notifications?tab=needs-you").json()["items"]]


def test_reading_a_card_moves_it_to_updates(demo: Demo):
    with Session(demo.engine) as db:
        card = db.scalars(
            select(DecisionCard).where(DecisionCard.kind.in_(("change", "question")))
        ).first()
        card_id, uid = f"dc_{card.id}", card.user_id
    assert card_id in needs_you(demo)
    response = demo.maya.post(f"/api/notifications/{card_id}/read")
    assert response.status_code == 200 and response.json() == {"ok": True}
    assert card_id not in needs_you(demo)
    updates = [c["id"] for c in demo.maya.get("/api/notifications?tab=updates").json()["items"]]
    assert card_id in updates
    with Session(demo.engine) as db:
        first = db.get(DecisionCard, card.id).read_at
        assert first is not None and db.get(DecisionCard, card.id).user_id == uid
    demo.maya.post(f"/api/notifications/{card_id}/read")  # again: fine, keeps the first time
    with Session(demo.engine) as db:
        assert db.get(DecisionCard, card.id).read_at == first


@pytest.mark.parametrize("card_id", ["dc_999999", "abc", "dc_", "999", "dc_99999999999999999999"])
def test_unknown_or_malformed_cards_are_404(demo: Demo, card_id):
    response = demo.maya.post(f"/api/notifications/{card_id}/read")
    assert response.status_code == 404


def test_another_students_card_is_404_and_stays_unread(demo: Demo):
    with Session(demo.engine) as db:
        card = db.scalars(select(DecisionCard)).first()
        cid = card.id
    assert demo.other.post(f"/api/notifications/dc_{cid}/read").status_code == 404
    with Session(demo.engine) as db:
        assert db.get(DecisionCard, cid).read_at is None


def test_read_needs_a_student(demo: Demo):
    url = "/api/notifications/dc_1/read"
    assert demo.anonymous.post(url).status_code == 401
    assert demo.supporter.post(url).status_code == 403
    assert demo.admin.post(url).status_code == 403


def test_course_files_and_size_limit_are_saved(demo: Demo):
    body = demo.maya.patch("/api/settings", json={"canvasFiles": "course_files", "maxFileMb": 5})
    assert body.status_code == 200
    assert (body.json()["canvasFiles"], body.json()["maxFileMb"]) == ("course_files", 5)


def test_back_to_syllabus_only_deletes_course_file_text(demo: Demo):
    demo.maya.patch("/api/settings", json={"canvasFiles": "course_files"})
    with Session(demo.engine) as db:
        maya = db.scalars(select(User).where(User.email == "maya@example.com")).one()
        course = db.scalars(select(Course).where(Course.user_id == maya.id)).first()
        db.add(
            CourseFile(
                user_id=maya.id,
                course_id=course.id,
                canvas_id=9001,
                display_name="Week 12 notes.pdf",
                text="notes",
            )
        )
        db.commit()
    demo.maya.patch("/api/settings", json={"canvasFiles": "syllabus"})
    with Session(demo.engine) as db:
        assert db.scalar(select(CourseFile.text).where(CourseFile.canvas_id == 9001)) is None
