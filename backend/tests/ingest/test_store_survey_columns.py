"""C3 for migration 0004: ingest stores the survey fields the extension already sends.

Staff (only grows), documents (by key), external links (by URL), drop rules, time zones, the
assignment extras, and the announcement poster id, edit hashes and attachments.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.changes import content_hash
from app.models import (
    Announcement,
    Assessment,
    AssignmentGroup,
    Course,
    CourseDocument,
    CourseStaff,
    ExternalLink,
)
from tests.ingest import test_ingest_router as router
from tests.ingest.test_ingest_router import RAW, pair, post

# The router tests' fixtures: an in-memory app with two students, and a recorded queue.
env = router.env
queued = router.queued

SURVEY = RAW["sync_07_survey_shapes"]
ASTRO = 4417  # the fixture course with a document and an external link


def copy(raw: dict) -> dict:
    return json.loads(json.dumps(raw))


def light(raw: dict, captured_at: str = "2026-11-30T09:15:00-06:00") -> dict:
    """What the 15-minute announcement check sends: courses as id and name only."""
    return {
        "canvasHost": raw["canvasHost"],
        "capturedAt": captured_at,
        "courses": [{"id": c["id"], "name": c["name"]} for c in raw["courses"]],
        "announcements": raw["announcements"],
    }


def course_of(db: Session, canvas_id: int) -> Course:
    return db.scalar(select(Course).where(Course.canvas_course_id == canvas_id))


def staff_of(db: Session, canvas_id: int) -> dict[int, tuple]:
    rows = db.scalars(
        select(CourseStaff).where(CourseStaff.course_id == course_of(db, canvas_id).id)
    )
    return {r.canvas_user_id: (r.name, r.role, r.role_label) for r in rows}


def test_course_details_staff_documents_and_links_are_stored(env):
    _, engine, client, maya, _, _ = env
    assert post(client, pair(engine, maya.id), SURVEY).status_code == 202
    with Session(engine) as db:
        points = course_of(db, 4416)
        assert (points.time_zone, points.term_source) == ("America/Chicago", "term")
        assert points.apply_assignment_group_weights is False
        assert course_of(db, 4411).apply_assignment_group_weights is True
        assert staff_of(db, 4411) == {
            1001: ("Dana Lee", "teacher", "Principal Instructor"),
            1002: ("Sam Ortiz", "ta", "TaEnrollment"),
        }
        total = sum(len(c["staff"]) for c in SURVEY["courses"])
        assert len(db.scalars(select(CourseStaff)).all()) == total

        astro = course_of(db, ASTRO)
        docs = {
            d.canvas_key: d
            for d in db.scalars(select(CourseDocument).where(CourseDocument.course_id == astro.id))
        }
        assert set(docs) == {"page:88", "syllabus_body"}
        page = docs["page:88"]
        assert (page.purpose, page.title, page.source, page.status, page.text) == (
            "syllabus",
            "Syllabus",
            "module_page",
            "blocked",
            None,
        )
        syllabus = next(c for c in SURVEY["courses"] if c["id"] == ASTRO)["syllabusBody"]
        assert docs["syllabus_body"].text == syllabus and docs["syllabus_body"].status == "ok"
        (link,) = db.scalars(select(ExternalLink)).all()
        assert (link.course_id, link.title, link.url, link.kind) == (
            astro.id,
            "Course website",
            "https://astro.example.edu/astr103",
            "course_site",
        )


def test_staff_only_grows_and_a_light_check_keeps_the_course_extras(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, SURVEY)

    post(client, token, light(SURVEY))
    with Session(engine) as db:
        assert course_of(db, 4416).apply_assignment_group_weights is False
        assert course_of(db, 4411).time_zone == "America/Chicago"
        assert len(db.scalars(select(CourseDocument)).all()) == 8  # 7 syllabus bodies + page:88
        assert len(db.scalars(select(ExternalLink)).all()) == 1

    # The TA leaves the course and the link moves: the TA's row stays, nothing is duplicated.
    raw = copy(SURVEY)
    raw["capturedAt"] = "2026-11-30T10:00:00-06:00"
    stat = next(c for c in raw["courses"] if c["id"] == 4411)
    stat["staff"] = [s for s in stat["staff"] if s["id"] != "1002"]
    stat["staff"][0]["roleLabel"] = "Instructor"
    post(client, token, raw)
    post(client, token, raw)
    with Session(engine) as db:
        assert staff_of(db, 4411) == {
            1001: ("Dana Lee", "teacher", "Instructor"),
            1002: ("Sam Ortiz", "ta", "TaEnrollment"),
        }
        assert len(db.scalars(select(ExternalLink)).all()) == 1


def test_documents_keep_text_across_a_failed_read_and_drop_it_when_empty(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    raw = copy(SURVEY)
    astro = next(c for c in raw["courses"] if c["id"] == ASTRO)
    astro["documents"] = [
        {
            "id": "page:88",
            "purpose": "syllabus",
            "title": "Syllabus",
            "source": "module_page",
            "text": "Final exam Dec 15.",
            "status": "ok",
        },
        {"id": "file:55", "status": "too_large"},
    ]

    def page() -> CourseDocument:
        with Session(engine) as db:
            return db.scalar(select(CourseDocument).where(CourseDocument.canvas_key == "page:88"))

    post(client, token, raw)
    first = page()
    assert (first.text, first.status) == ("Final exam Dec 15.", "ok")
    assert first.fetched_at == datetime(2026, 12, 1, 3, tzinfo=UTC)  # the sync's capturedAt
    assert first.content_hash is not None and len(first.content_hash) == 64
    with Session(engine) as db:
        untitled = db.scalar(select(CourseDocument).where(CourseDocument.canvas_key == "file:55"))
        assert (untitled.title, untitled.status, untitled.text) == ("file:55", "too_large", None)

    astro["documents"][0] = {"id": "page:88", "status": "error"}
    post(client, token, raw)
    kept = page()
    assert (kept.text, kept.status, kept.content_hash) == (
        "Final exam Dec 15.",
        "error",
        first.content_hash,
    )
    assert kept.purpose == "syllabus" and kept.title == "page:88"

    astro["documents"][0] = {"id": "page:88", "status": "empty"}
    post(client, token, raw)
    emptied = page()
    assert (emptied.text, emptied.content_hash, emptied.status) == (None, None, "empty")


def test_a_sync_never_replaces_the_syllabus_a_student_pasted(env):
    """A payload document may not use the id of the student's paste (found by the A5 review)."""
    from app.pipeline import syllabus_step

    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    raw = copy(SURVEY)
    post(client, token, raw)  # the courses exist now
    with Session(engine) as db, db.begin():
        astro = course_of(db, ASTRO)
        syllabus_step.save_pasted(
            maya.id, db, astro, "My own syllabus: A 93-100.", datetime(2026, 12, 1, tzinfo=UTC)
        )
    astro_raw = next(c for c in raw["courses"] if c["id"] == ASTRO)
    astro_raw["documents"] = [
        {
            "id": "student_paste",
            "purpose": "syllabus",
            "title": "Overwritten",
            "source": "module_page",
            "text": "A page that tries to replace the paste.",
            "status": "ok",
        }
    ]
    post(client, token, raw)
    with Session(engine) as db:
        row = db.scalar(select(CourseDocument).where(CourseDocument.canvas_key == "student_paste"))
        assert (row.text, row.title, row.source) == (
            "My own syllabus: A 93-100.",
            "Syllabus pasted by you",
            "student",
        )


def test_drop_rules_and_assignment_extras_are_stored(env):
    _, engine, client, maya, _, _ = env
    raw = copy(SURVEY)
    group = raw["assignmentGroups"][0]
    group["rules"] = {"dropLowest": 1, "neverDrop": [68]}
    assignment = next(a for a in raw["assignments"] if a["id"] == 68)
    assignment.update(
        unlockAt="2026-09-01T08:00:00-05:00",
        lockAt="2026-09-20T23:59:00-05:00",
        omitFromFinalGrade=True,
    )
    post(client, pair(engine, maya.id), raw)
    with Session(engine) as db:
        rows = {g.canvas_id: g.rules for g in db.scalars(select(AssignmentGroup))}
        assert rows[group["id"]] == {"drop_lowest": 1, "drop_highest": None, "never_drop": [68]}
        assert rows[raw["assignmentGroups"][1]["id"]] is None
        quiz = db.scalar(select(Assessment).where(Assessment.canvas_id == 68))
        assert quiz.unlock_at == datetime(2026, 9, 1, 13, tzinfo=UTC)
        assert quiz.lock_at == datetime(2026, 9, 21, 4, 59, tzinfo=UTC)
        assert quiz.omit_from_final_grade is True
        assert quiz.submission_types == ["online_quiz"]
        assert quiz.due_source == "canvas"


def test_canvas_moving_a_date_sets_the_source_back_to_canvas(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, SURVEY)
    with Session(engine) as db:
        db.query(Assessment).filter(Assessment.canvas_id == 77).update(
            {"due_source": "announcement", "due_at": datetime(2026, 12, 11, 17, tzinfo=UTC)}
        )
        db.commit()
    post(client, token, SURVEY)  # Canvas reports the same date: Runway's choice stays
    with Session(engine) as db:
        assert db.scalar(select(Assessment.due_source).where(Assessment.canvas_id == 77)) == (
            "announcement"
        )
    raw = copy(SURVEY)
    raw["capturedAt"] = "2026-11-30T10:00:00-06:00"
    next(a for a in raw["assignments"] if a["id"] == 77)["dueAt"] = "2026-12-16T11:00:00-06:00"
    post(client, token, raw)
    with Session(engine) as db:
        midterm = db.scalar(select(Assessment).where(Assessment.canvas_id == 77))
        assert midterm.due_source == "canvas"
        assert midterm.due_at == datetime(2026, 12, 16, 17, tzinfo=UTC)


def test_announcements_keep_the_poster_id_and_the_edit_hashes(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    raw = copy(SURVEY)
    first = next(a for a in raw["announcements"] if a["id"] == 301)
    first.update(
        isSectionSpecific=True,
        hasImages=True,
        attachments=[{"id": "9", "displayName": "slides.pdf", "contentType": "application/pdf"}],
        links=[{"url": "https://example.edu/notes", "kind": "external"}],
    )
    post(client, token, raw)

    def row() -> Announcement:
        with Session(engine) as db:
            return db.scalar(select(Announcement).where(Announcement.canvas_id == 301))

    stored = row()
    original = content_hash(first["title"], first["body"])
    assert (stored.author_canvas_id, stored.posted_at_source) == ("1001", "posted_at")
    assert (stored.content_hash, stored.previous_hash) == (original, None)
    assert stored.is_section_specific is True and stored.has_images is True
    assert stored.attachments == [
        {"id": "9", "displayName": "slides.pdf", "contentType": "application/pdf"}
    ]
    assert stored.links == [{"url": "https://example.edu/notes", "kind": "external"}]

    # The light check sends the same announcement: nothing about the hashes moves.
    post(client, token, light(raw))
    assert (row().content_hash, row().previous_hash) == (original, None)

    first["body"] += " Edited: the room changed."
    post(client, token, light(raw, "2026-11-30T09:30:00-06:00"))
    edited = row()
    assert edited.previous_hash == original
    assert edited.content_hash == content_hash(first["title"], first["body"]) != original
    assert edited.state == "new"


def test_rows_from_before_the_migration_get_a_hash_without_a_false_edit(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, SURVEY)
    with Session(engine) as db:
        db.query(Announcement).update({"content_hash": None, "state": "processed"})
        db.commit()
    post(client, token, SURVEY)
    with Session(engine) as db:
        rows = db.scalars(select(Announcement)).all()
        assert {r.state for r in rows} == {"processed"}
        assert all(r.content_hash == content_hash(r.title, r.body) for r in rows)
        assert {r.previous_hash for r in rows} == {None}
