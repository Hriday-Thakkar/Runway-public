"""C4: change detection on the recorded syncs, on hand-built states, and the `changes` rows."""

from __future__ import annotations

import json
import random
import time
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.db import Base, make_engine
from app.ingest.changes import (
    EMPTY,
    AnnouncementState,
    AssessmentState,
    FileState,
    SubmissionState,
    SyncState,
    content_hash,
    detect_changes,
    load_state,
    save_changes,
    state_from_payload,
)
from app.ingest.schemas import SyncPayload
from app.models import (
    Announcement,
    Assessment,
    Course,
    CourseFile,
    Submission,
    Sync,
    User,
    repo,
)

DATA = Path(__file__).resolve().parents[3] / "data" / "synthetic"
NAMES = sorted(p.stem for p in DATA.glob("sync_*.json"))
RAW = {n: json.loads((DATA / f"{n}.json").read_text()) for n in NAMES}
PAYLOAD = {n: SyncPayload.model_validate(RAW[n]) for n in NAMES}
STATE = {n: state_from_payload(PAYLOAD[n]) for n in NAMES}
STAT, ECON, CS = 4411, 4415, 4414


def changes(prev: str, cur: str):
    return detect_changes(STATE[prev], STATE[cur])


def summary(found) -> list[tuple[str, int, int]]:
    return [(c.kind, c.course_id, c.canvas_id) for c in found]


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


# ----- the recorded story --------------------------------------------------------------------
def test_identical_syncs_have_no_changes():
    for name in NAMES:
        assert detect_changes(STATE[name], STATE[name]) == []


def test_midterm_announcement_is_exactly_one_change():
    found = changes("sync_01_baseline", "sync_02_midterm_moved")
    assert summary(found) == [("announcement", STAT, 301)]
    assert found[0].entity_type == "announcement"
    assert found[0].before is None and found[0].after["reason"] == "new"


def test_quiz_3_grade_is_exactly_one_change():
    found = changes("sync_02_midterm_moved", "sync_03_grade_posted")
    assert summary(found) == [("grade_posted", STAT, 71)]
    assert (found[0].entity_type, found[0].before, found[0].after) == (
        "submission",
        {"score": None},
        {"score": 12.5},
    )


@pytest.mark.parametrize(
    ("prev", "cur", "expected"),
    [
        ("sync_03_grade_posted", "sync_04_quiz_unsure", [("announcement", ECON, 401)]),
        ("sync_04_quiz_unsure", "sync_05_hostile", [("announcement", CS, 501)]),
        ("sync_05_hostile", "sync_06_new_file", [("new_file", STAT, 60)]),
        ("sync_07_survey_shapes", "sync_08_announcement_edited", [("announcement", STAT, 301)]),
        (
            "sync_08_announcement_edited",
            "sync_09_announcement_redated",
            [("announcement", STAT, 301)],
        ),
    ],
)
def test_each_step_is_exactly_its_event(prev, cur, expected):
    assert summary(changes(prev, cur)) == expected


def test_survey_shapes_step_reports_only_new_things():
    found = changes("sync_06_new_file", "sync_07_survey_shapes")
    kinds = {c.kind for c in found}
    assert kinds == {"announcement", "grade_posted"}  # no due_moved, no false edits
    assert sorted(c.canvas_id for c in found if c.kind == "announcement") == [402, 403, 404, 405]
    assert sorted(c.canvas_id for c in found if c.kind == "grade_posted") == [231, 232]


def test_edits_of_announcement_301_are_reported_as_edited():
    for prev, cur in [
        ("sync_07_survey_shapes", "sync_08_announcement_edited"),
        ("sync_08_announcement_edited", "sync_09_announcement_redated"),
    ]:
        (change,) = changes(prev, cur)
        assert change.after["reason"] == "edited"
        assert change.before["contentHash"] != change.after["contentHash"]


def test_canvas_due_date_never_moves_in_the_story():
    for prev, cur in zip(NAMES, NAMES[1:], strict=False):
        assert not [c for c in changes(prev, cur) if c.kind == "due_moved"]


# ----- first sync ----------------------------------------------------------------------------
def test_first_sync_rule_diffs_against_an_empty_state():
    found = detect_changes(EMPTY, STATE["sync_01_baseline"])
    payload = PAYLOAD["sync_01_baseline"]
    graded = {s.assignment_id for s in payload.submissions if s.score is not None}
    by_kind = {k: [c for c in found if c.kind == k] for k in {c.kind for c in found}}
    assert {c.canvas_id for c in by_kind["announcement"]} == {a.id for a in payload.announcements}
    assert {c.canvas_id for c in by_kind["grade_posted"]} == graded
    assert {c.canvas_id for c in by_kind["new_file"]} == {f.id for f in payload.files}
    assert "due_moved" not in by_kind
    assert 71 not in graded  # Quiz 3 is submitted but not graded yet: no change for it


# ----- hand-built states ---------------------------------------------------------------------
def assessments(**due: str | None) -> SyncState:
    return SyncState(
        assessments={
            int(k[1:]): AssessmentState(STAT, f"A{k}", None if v is None else at(v))
            for k, v in due.items()
        }
    )


def test_same_instant_in_another_offset_is_not_a_move():
    before = assessments(a77="2026-12-11T11:00:00-06:00")
    after = assessments(a77="2026-12-11T17:00:00+00:00")
    assert detect_changes(before, after) == []


def test_real_move_reports_both_instants():
    found = detect_changes(
        assessments(a77="2026-12-09T11:00:00-06:00"), assessments(a77="2026-12-11T11:00:00-06:00")
    )
    assert summary(found) == [("due_moved", STAT, 77)]
    assert found[0].entity_type == "assessment"
    assert found[0].before == {"dueAt": "2026-12-09T17:00:00+00:00"}
    assert found[0].after == {"dueAt": "2026-12-11T17:00:00+00:00"}


def test_dates_across_daylight_saving_compare_as_instants():
    # 11:00 CDT on Oct 14 is 16:00 UTC; the same instant written in CST is 10:00 -06:00.
    same = detect_changes(
        assessments(a76="2026-10-14T11:00:00-05:00"), assessments(a76="2026-10-14T10:00:00-06:00")
    )
    assert same == []
    moved = detect_changes(
        assessments(a76="2026-10-14T11:00:00-05:00"), assessments(a76="2026-10-14T11:00:00-06:00")
    )
    assert summary(moved) == [("due_moved", STAT, 76)]


@pytest.mark.parametrize(
    ("old", "new"),
    [(None, "2026-12-11T11:00:00-06:00"), ("2026-12-11T11:00:00-06:00", None)],
)
def test_a_date_appearing_or_disappearing_is_a_move(old, new):
    assert summary(detect_changes(assessments(a77=old), assessments(a77=new))) == [
        ("due_moved", STAT, 77)
    ]


def test_new_assignment_is_not_a_move():
    assert detect_changes(EMPTY, assessments(a77="2026-12-11T11:00:00-06:00")) == []


def scores(**values: float | None) -> SyncState:
    return SyncState(submissions={int(k[1:]): SubmissionState(STAT, v) for k, v in values.items()})


def test_zero_after_null_is_a_grade():
    (change,) = detect_changes(scores(s71=None), scores(s71=0.0))
    assert (change.kind, change.before, change.after) == (
        "grade_posted",
        {"score": None},
        {"score": 0.0},
    )


def test_same_score_written_differently_is_not_a_change():
    assert detect_changes(scores(s71=12.5), scores(s71=float("12.50"))) == []


def test_regrade_is_a_grade_with_the_old_score():
    (change,) = detect_changes(scores(s71=12.5), scores(s71=14.0))
    assert (change.before, change.after) == ({"score": 12.5}, {"score": 14.0})


def test_score_removed_is_not_a_change():
    assert detect_changes(scores(s71=12.5), scores(s71=None)) == []


def test_same_name_in_two_courses_reports_the_right_one():
    before = SyncState(
        assessments={
            77: AssessmentState(STAT, "Midterm 2", at("2026-12-09T11:00:00-06:00")),
            163: AssessmentState(4413, "Midterm 2", at("2026-12-10T19:15:00-06:00")),
        }
    )
    after = SyncState(
        assessments={
            77: AssessmentState(STAT, "Midterm 2", at("2026-12-09T11:00:00-06:00")),
            163: AssessmentState(4413, "Midterm 2", at("2026-12-11T19:15:00-06:00")),
        }
    )
    assert summary(detect_changes(before, after)) == [("due_moved", 4413, 163)]


def announcement(title: str, body: str, course: int = STAT) -> AnnouncementState:
    return AnnouncementState(course, title, content_hash(title, body))


def test_repost_with_only_whitespace_differences_is_not_a_change():
    before = SyncState(announcements={301: announcement("Midterm 2 date", "Moving to Dec 11.")})
    after = SyncState(
        announcements={301: announcement("  Midterm 2 date ", "Moving   to\nDec 11.  ")}
    )
    assert detect_changes(before, after) == []


def test_edited_body_or_title_is_a_change():
    before = SyncState(announcements={301: announcement("Midterm 2 date", "Moving to Dec 11.")})
    for after in (
        announcement("Midterm 2 date", "Moving to Dec 10."),
        announcement("Midterm 2 date (corrected)", "Moving to Dec 11."),
    ):
        (change,) = detect_changes(before, SyncState(announcements={301: after}))
        assert change.after["reason"] == "edited"


def test_nfc_and_nfd_text_hash_the_same():
    assert content_hash("Café", "résumé") == content_hash("Café", "résumé")


def test_disappearing_items_are_not_changes():
    full = STATE["sync_06_new_file"]
    assert detect_changes(full, EMPTY) == []
    raw = json.loads(json.dumps(RAW["sync_06_new_file"]))
    raw["announcements"] = [a for a in raw["announcements"] if a["id"] != 301]
    assert detect_changes(full, state_from_payload(SyncPayload.model_validate(raw))) == []


def test_a_course_left_out_of_the_new_sync_creates_nothing():
    raw = json.loads(json.dumps(RAW["sync_06_new_file"]))
    keep = {a["id"] for a in raw["assignments"] if a["courseId"] != STAT}
    raw["courses"] = [c for c in raw["courses"] if c["id"] != STAT]
    raw["assignmentGroups"] = [g for g in raw["assignmentGroups"] if g["courseId"] != STAT]
    raw["assignments"] = [a for a in raw["assignments"] if a["courseId"] != STAT]
    raw["submissions"] = [s for s in raw["submissions"] if s["assignmentId"] in keep]
    raw["announcements"] = [a for a in raw["announcements"] if a["courseId"] != STAT]
    raw["files"] = [f for f in raw["files"] if f["courseId"] != STAT]
    partial = state_from_payload(SyncPayload.model_validate(raw))
    assert detect_changes(STATE["sync_06_new_file"], partial) == []


def test_list_order_does_not_change_the_output():
    raw = json.loads(json.dumps(RAW["sync_07_survey_shapes"]))
    rng = random.Random(7)
    for key in (
        "courses",
        "assignmentGroups",
        "assignments",
        "submissions",
        "announcements",
        "files",
    ):
        rng.shuffle(raw[key])
    shuffled = state_from_payload(SyncPayload.model_validate(raw))
    assert detect_changes(EMPTY, shuffled) == detect_changes(EMPTY, STATE["sync_07_survey_shapes"])
    assert detect_changes(STATE["sync_01_baseline"], shuffled) == changes(
        "sync_01_baseline", "sync_07_survey_shapes"
    )


def test_output_is_sorted_by_kind_course_and_id():
    found = detect_changes(EMPTY, STATE["sync_07_survey_shapes"])
    assert found == sorted(found, key=lambda c: (c.kind, c.course_id, c.canvas_id))


def _states(n: int) -> tuple[SyncState, SyncState]:
    """A sync of `n` items of each kind, and the next sync where every one of them changed."""
    prev = SyncState(
        assessments={
            i: AssessmentState(1, f"A{i}", at("2026-12-01T10:00:00-06:00")) for i in range(n)
        },
        submissions={i: SubmissionState(1, None) for i in range(n)},
        announcements={i: announcement(f"T{i}", "body", 1) for i in range(n)},
        files={i: FileState(1, f"f{i}") for i in range(n)},
    )
    new = SyncState(
        assessments={
            i: AssessmentState(1, f"A{i}", at("2026-12-02T10:00:00-06:00")) for i in range(n)
        },
        submissions={i: SubmissionState(1, 1.0) for i in range(n)},
        announcements={i: announcement(f"T{i}", "edited", 1) for i in range(2 * n)},
        files={i: FileState(1, f"f{i}") for i in range(2 * n)},
    )
    return prev, new


def _best_time(prev: SyncState, new: SyncState, runs: int = 3) -> float:
    best = float("inf")
    for _ in range(runs):
        start = time.perf_counter()
        detect_changes(prev, new)
        best = min(best, time.perf_counter() - start)
    return best


def test_five_thousand_items_scale_linearly():
    """Change detection is linear in the number of items. Compared against 500 items rather than
    a fixed time limit, so a slow or busy CI runner cannot fail it (a 1-second limit did, at
    2.2 s, on a shared runner; locally it takes 0.09 s). Linear growth is about 10x for 10x the
    items; quadratic growth would be about 100x. Best of 3 runs each, to smooth out noise."""
    small, large = _states(500), _states(5_000)
    n = 5_000
    assert len(detect_changes(*large)) == n + n + 2 * n + n
    ratio = _best_time(*large) / _best_time(*small)
    assert ratio < 30, f"10x the items took {ratio:.1f}x as long: change detection is not linear"


# ----- the database side ---------------------------------------------------------------------
@pytest.fixture
def db():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def store(db: Session, user_id: int, payload: SyncPayload) -> None:
    """A stand-in for C3's upsert: just enough rows for load_state and save_changes."""
    courses = {}
    for c in payload.courses:
        row = Course(
            user_id=user_id,
            canvas_course_id=c.id,
            key=c.name.split()[0],
            code=c.name,
            name=c.name,
            color_key="blue",
        )
        db.add(row)
        db.flush()
        courses[c.id] = row
    assessments = {}
    for a in payload.assignments:
        row = Assessment(
            user_id=user_id,
            course_id=courses[a.course_id].id,
            canvas_id=a.id,
            name=a.name,
            due_at=a.due_at,
            canvas_due_at=a.due_at,
            points_possible=a.points_possible,
        )
        db.add(row)
        db.flush()
        assessments[a.id] = row
    for s in payload.submissions:
        db.add(
            Submission(
                user_id=user_id, assessment_id=assessments[s.assignment_id].id, score=s.score
            )
        )
    for a in payload.announcements:
        db.add(
            Announcement(
                user_id=user_id,
                course_id=courses[a.course_id].id,
                canvas_id=a.id,
                title=a.title,
                body=a.body,
                posted_at=a.posted_at,
            )
        )
    for f in payload.files:
        db.add(
            CourseFile(
                user_id=user_id,
                course_id=courses[f.course_id].id,
                canvas_id=f.id,
                display_name=f.display_name,
            )
        )
    db.flush()


def new_user(db: Session, email: str) -> int:
    user = User(email=email, name="Test Student")
    db.add(user)
    db.flush()
    return user.id


def new_sync(db: Session, user_id: int) -> int:
    sync = Sync(user_id=user_id, payload_hash="0" * 64)
    db.add(sync)
    db.flush()
    return sync.id


def test_load_state_matches_the_payload_it_was_stored_from(db):
    user = new_user(db, "a@example.com")
    store(db, user, PAYLOAD["sync_07_survey_shapes"])
    assert load_state(user, db) == STATE["sync_07_survey_shapes"]
    assert detect_changes(load_state(user, db), STATE["sync_07_survey_shapes"]) == []


def test_load_state_uses_what_canvas_reported_not_the_applied_date(db):
    user = new_user(db, "a@example.com")
    store(db, user, PAYLOAD["sync_02_midterm_moved"])
    midterm = db.query(Assessment).filter_by(user_id=user, canvas_id=77).one()
    midterm.due_at = at("2026-12-11T11:00:00-06:00")  # Runway applied the announcement
    db.flush()
    # Canvas still says Dec 9, so the next sync is not a move (and does not undo the applied date).
    assert not [
        c
        for c in detect_changes(load_state(user, db), STATE["sync_03_grade_posted"])
        if c.kind == "due_moved"
    ]


def test_saved_rows_point_at_the_right_entities(db):
    user = new_user(db, "a@example.com")
    store(db, user, PAYLOAD["sync_01_baseline"])
    previous = load_state(user, db)
    sync_id = new_sync(db, user)
    # C3's order: read the previous state, upsert the new payload, then save.
    s7 = PAYLOAD["sync_07_survey_shapes"]
    for model in (Announcement, CourseFile, Submission, Assessment, Course):
        db.query(model).filter_by(user_id=user).delete()
    store(db, user, s7)
    found = detect_changes(previous, state_from_payload(s7))
    rows = save_changes(user, db, sync_id, found)
    assert [(r.kind, r.after["canvasId"]) for r in rows] == [(c.kind, c.canvas_id) for c in found]
    for row in rows:
        assert (row.user_id, row.sync_id) == (user, sync_id)
        model = {
            "announcement": Announcement,
            "course_file": CourseFile,
            "assessment": Assessment,
        }.get(row.entity_type)
        if model is not None:
            assert db.get(model, row.entity_id).canvas_id == row.after["canvasId"]
        else:
            sub = db.get(Submission, row.entity_id)
            assert db.get(Assessment, sub.assessment_id).canvas_id == row.after["canvasId"]


def test_saving_is_idempotent_and_empty_writes_nothing(db):
    user = new_user(db, "a@example.com")
    store(db, user, PAYLOAD["sync_02_midterm_moved"])
    sync_id = new_sync(db, user)
    found = changes("sync_01_baseline", "sync_02_midterm_moved")
    first = save_changes(user, db, sync_id, found)
    again = save_changes(user, db, sync_id, found)
    assert [r.id for r in again] == [r.id for r in first] and len(first) == 1
    empty_sync = new_sync(db, user)
    assert save_changes(user, db, empty_sync, []) == []
    assert repo.list_changes(user, db, empty_sync) == []


def test_rows_are_scoped_to_their_user(db):
    a = new_user(db, "a@example.com")
    b = new_user(db, "b@example.com")
    # Same Canvas ids for both students, as in one shared Canvas course.
    store(db, a, PAYLOAD["sync_02_midterm_moved"])
    store(db, b, PAYLOAD["sync_02_midterm_moved"])
    sync_a = new_sync(db, a)
    found = changes("sync_01_baseline", "sync_02_midterm_moved")
    (row,) = save_changes(a, db, sync_a, found)
    assert db.get(Announcement, row.entity_id).user_id == a
    assert repo.list_changes(b, db, sync_a) == []
    assert [r.id for r in repo.list_changes(a, db, sync_a)] == [row.id]
    with pytest.raises(LookupError):
        save_changes(b, db, sync_a, found)  # B cannot write into A's sync


def test_saving_before_the_upsert_fails_loudly(db):
    user = new_user(db, "a@example.com")
    store(db, user, PAYLOAD["sync_01_baseline"])  # announcement 301 is not stored yet
    sync_id = new_sync(db, user)
    with pytest.raises(LookupError):
        save_changes(user, db, sync_id, changes("sync_01_baseline", "sync_02_midterm_moved"))
