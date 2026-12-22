"""POST /api/ingest/files (A6): the bytes of a syllabus file from the extension become text on the
class, owned by the device's student, within limits."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest import filetext
from app.models import Course, CourseDocument
from tests.ingest import test_ingest_router as router
from tests.ingest.file_fixtures import (
    GRADING_LINES,
    make_docx,
    make_pdf,
    make_scanned_pdf,
)
from tests.ingest.test_ingest_router import RAW, bearer, pair, post

env = router.env
queued = router.queued

SURVEY = RAW["sync_07_survey_shapes"]
ASTRO = 4417  # a course in the fixture
PDF = make_pdf([GRADING_LINES])


@pytest.fixture
def reads(env, monkeypatch):
    """The queue, recording `read_syllabus(user_id, course_id)` calls."""
    calls: list[tuple] = []

    def record(*args):
        if args[0] == "read_syllabus":  # the sync that creates the course also queues a job
            calls.append(args)

    monkeypatch.setattr("app.routers.ingest.enqueue", record)
    return calls


def setup(env):
    _, engine, client, maya, other, _ = env
    token = pair(engine, maya.id)
    assert post(client, token, SURVEY).status_code == 202
    return engine, client, maya, other, token


def upload(
    client,
    token,
    data,
    *,
    course=ASTRO,
    file_id=55,
    name="ECON 480 - Syllabus.pdf",
    ctype="application/pdf",
):
    return client.post(
        f"/api/ingest/files?courseId={course}&fileId={file_id}&name={name}",
        content=data,
        headers={**bearer(token), "Content-Type": ctype},
    )


def doc(engine, key="file:55") -> CourseDocument | None:
    with Session(engine) as db:
        row = db.scalar(select(CourseDocument).where(CourseDocument.canvas_key == key))
        if row is not None:
            db.expunge(row)
        return row


def test_a_pdf_becomes_text_on_the_class_and_a_read_is_queued(env, reads):
    engine, client, maya, _, token = setup(env)
    response = upload(client, token, PDF)
    assert response.status_code == 202
    assert response.json() == {"status": "queued", "fileStatus": "ok"}
    row = doc(engine)
    assert (row.purpose, row.source, row.status) == ("syllabus", "file_download", "ok")
    assert row.title == "ECON 480 - Syllabus.pdf" and "Problem sets 25%" in row.text
    with Session(engine) as db:
        course = db.scalar(select(Course).where(Course.canvas_course_id == ASTRO))
        assert reads == [("read_syllabus", maya.id, course.id)]


def test_the_bytes_are_not_kept_only_the_text(env, reads):
    engine, client, _, _, token = setup(env)
    upload(client, token, PDF)
    row = doc(engine)
    assert (
        row.text
        and b"%PDF" not in row.text.encode()
        and row.content_hash
        and len(row.content_hash) == 64
    )


def test_the_same_file_again_changes_nothing_and_queues_nothing(env, reads):
    engine, client, _, _, token = setup(env)
    upload(client, token, PDF)
    again = upload(client, token, PDF)
    assert again.json() == {"status": "unchanged", "fileStatus": "ok"}
    assert len(reads) == 1


def test_a_changed_file_replaces_the_text_and_is_read_again(env, reads):
    engine, client, _, _, token = setup(env)
    upload(client, token, PDF)
    newer = make_pdf([[*GRADING_LINES, "Office hours are on Tuesdays at noon."]])
    assert upload(client, token, newer).json()["status"] == "queued"
    assert "Office hours" in doc(engine).text and len(reads) == 2
    with Session(engine) as db:
        assert (
            len(
                list(
                    db.scalars(select(CourseDocument).where(CourseDocument.canvas_key == "file:55"))
                )
            )
            == 1
        )


def test_a_word_file_is_read_too(env, reads):
    engine, client, _, _, token = setup(env)
    docx = make_docx(GRADING_LINES)
    r = upload(
        client, token, docx, name="ECON 480 - Syllabus.docx", ctype="application/octet-stream"
    )
    assert r.json() == {"status": "queued", "fileStatus": "ok"}
    assert "Midterm 30%" in doc(engine).text


def test_a_scanned_pdf_is_kept_as_a_status_without_text(env, reads):
    engine, client, _, _, token = setup(env)
    r = upload(client, token, make_scanned_pdf())
    assert r.status_code == 202 and r.json()["fileStatus"] == "unsupported"
    row = doc(engine)
    assert (row.status, row.text, row.content_hash) == ("unsupported", None, None)


def test_a_course_that_is_not_this_students_is_not_found(env, reads):
    engine, client, maya, other, token = setup(env)
    other_token = pair(engine, other.id)  # the other student has no courses
    assert upload(client, other_token, PDF).status_code == 404
    assert upload(client, token, PDF, course=999_999).status_code == 404
    assert doc(engine) is None and reads == []


def test_without_a_device_token_nothing_is_taken(env, reads):
    engine, client, _, _, token = setup(env)
    assert (
        client.post(f"/api/ingest/files?courseId={ASTRO}&fileId=1", content=PDF).status_code == 401
    )
    bad = {"Authorization": "Bearer rwd_not_a_real_token"}
    assert (
        client.post(
            f"/api/ingest/files?courseId={ASTRO}&fileId=1", content=PDF, headers=bad
        ).status_code
        == 401
    )
    assert doc(engine, "file:1") is None


def test_a_file_over_ten_megabytes_is_refused_before_it_is_read(env, reads):
    engine, client, _, _, token = setup(env)
    big = b"%PDF-1.4" + b"0" * (filetext.MAX_FILE_BYTES + 1)
    r = upload(client, token, big)
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation_failed"
    assert doc(engine) is None


def test_a_class_keeps_at_most_six_downloaded_files(env, reads):
    engine, client, _, _, token = setup(env)
    for i in range(6):
        assert (
            upload(
                client,
                token,
                make_pdf([[f"File {i} of the syllabus, grading 20%."]]),
                file_id=100 + i,
            ).status_code
            == 202
        )
    assert upload(client, token, PDF, file_id=200).status_code == 409
    assert (
        upload(
            client, token, make_pdf([["File 0 of the syllabus, grading 25% now."]]), file_id=100
        ).status_code
        == 202
    )


@pytest.mark.parametrize(
    "query", ["courseId=0&fileId=1", "courseId=1&fileId=0", "courseId=x&fileId=1", "fileId=1"]
)
def test_a_bad_query_is_refused(env, reads, query):
    engine, client, _, _, token = setup(env)
    r = client.post(f"/api/ingest/files?{query}", content=PDF, headers=bearer(token))
    assert r.status_code in (400, 422) and doc(engine) is None


def test_a_queue_failure_still_keeps_the_text(env, monkeypatch):
    engine, client, _, _, token = setup(env)

    def boom(*args):
        raise RuntimeError("redis is down")

    monkeypatch.setattr("app.routers.ingest.enqueue", boom)
    r = upload(client, token, PDF)
    assert r.status_code == 202 and r.json() == {"status": "saved", "fileStatus": "ok"}
    assert doc(engine) is not None


def test_a_later_sync_does_not_remove_a_downloaded_file(env, reads):
    engine, client, _, _, token = setup(env)
    upload(client, token, PDF)
    assert post(client, token, SURVEY).status_code == 202  # the next full sync
    assert doc(engine).text and doc(engine).status == "ok"
