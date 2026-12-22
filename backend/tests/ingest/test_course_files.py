"""Course files a student allowed in Settings (`canvasFiles`, `maxFileMb`).

The extension asks what it may download (`GET /api/ingest/file-settings`), and
`POST /api/ingest/files?purpose=course` keeps the text on the listed file only when the student
allowed it, within their size limit."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CourseDocument, CourseFile, User
from tests.ingest import test_ingest_router as router
from tests.ingest.file_fixtures import GRADING_LINES, make_pdf
from tests.ingest.test_ingest_router import RAW, bearer, pair, post

env = router.env
queued = router.queued  # `env` depends on it

SURVEY = RAW["sync_07_survey_shapes"]
STAT = 4411  # course 4411 lists file 55 in the fixture
PDF = make_pdf([GRADING_LINES])


def setup(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    assert post(client, token, SURVEY).status_code == 202
    return engine, client, maya, token


def allow(engine, user_id: int, mb: int = 10) -> None:
    with Session(engine) as db:
        user = db.get(User, user_id)
        user.canvas_files, user.max_file_mb = "course_files", mb
        db.commit()


def send(client, token, data, *, file_id=55, course=STAT):
    return client.post(
        f"/api/ingest/files?courseId={course}&fileId={file_id}"
        "&name=Week 12 notes.pdf&purpose=course",
        content=data,
        headers={**bearer(token), "Content-Type": "application/pdf"},
    )


def file_text(engine, canvas_id=55) -> str | None:
    with Session(engine) as db:
        return db.scalar(select(CourseFile.text).where(CourseFile.canvas_id == canvas_id))


def test_settings_default_to_syllabus_only(env):
    _, client, _, token = setup(env)
    response = client.get("/api/ingest/file-settings", headers=bearer(token))
    assert response.status_code == 200
    assert response.json() == {"canvasFiles": "syllabus", "maxFileBytes": 10 * 1024 * 1024}


def test_settings_follow_the_students_choice(env):
    engine, client, maya, token = setup(env)
    allow(engine, maya.id, mb=2)
    body = client.get("/api/ingest/file-settings", headers=bearer(token)).json()
    assert body == {"canvasFiles": "course_files", "maxFileBytes": 2 * 1024 * 1024}


def test_without_a_device_token_settings_are_not_shown(env):
    _, client, _, _ = setup(env)
    assert client.get("/api/ingest/file-settings").status_code == 401


def test_a_course_file_is_refused_until_the_student_allows_it(env):
    engine, client, _, token = setup(env)
    response = send(client, token, PDF)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "files_not_allowed"
    assert file_text(engine) is None


def test_an_allowed_course_file_keeps_its_text_on_the_file_not_the_syllabus(env):
    engine, client, maya, token = setup(env)
    allow(engine, maya.id)
    response = send(client, token, PDF)
    assert response.status_code == 202
    assert response.json() == {"status": "saved", "fileStatus": "ok"}
    assert "Problem sets 25%" in (file_text(engine) or "")
    with Session(engine) as db:  # not read as a syllabus
        keys = db.scalars(select(CourseDocument.canvas_key)).all()
        assert "file:55" not in keys
    assert send(client, token, PDF).json()["status"] == "unchanged"


def test_a_file_over_the_students_limit_is_refused(env):
    engine, client, maya, token = setup(env)
    allow(engine, maya.id, mb=2)
    big = PDF + b" " * (2 * 1024 * 1024)
    assert send(client, token, big).status_code == 400
    assert file_text(engine) is None


def test_a_file_the_sync_did_not_list_is_not_found(env):
    engine, client, maya, token = setup(env)
    allow(engine, maya.id)
    assert send(client, token, PDF, file_id=987654).status_code == 404
