"""C2: the recorded syncs in `data/synthetic/` tell the demo story with the demo numbers.

Each fixture is a full snapshot: the previous one plus exactly the expected change(s)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from app.engines.grades import AssignmentGroup, GradedItem, course_grade
from app.ingest.schemas import SyncPayload

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "synthetic"
DEMO = json.loads((ROOT / "design" / "data" / "demo-data.json").read_text())
NAMES = [
    "sync_01_baseline",
    "sync_02_midterm_moved",
    "sync_03_grade_posted",
    "sync_04_quiz_unsure",
    "sync_05_hostile",
    "sync_06_new_file",
    "sync_07_survey_shapes",
    "sync_08_announcement_edited",
    "sync_09_announcement_redated",
]
RAW = {n: json.loads((DATA / f"{n}.json").read_text()) for n in NAMES}
SYNC = {n: SyncPayload.model_validate(RAW[n]) for n in NAMES}
STAT, ECON, CS = 4411, 4415, 4414
QUOTE = "Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time (11:00 am)."
HEDGE = "We may push Quiz 8 back a week depending on where we land Tuesday."

# Lists keyed by their Canvas id (submissions by assignment id).
KEYS = {
    "courses": "id",
    "assignmentGroups": "id",
    "assignments": "id",
    "submissions": "assignmentId",
    "announcements": "id",
    "files": "id",
    "calendarEvents": "id",
}


def by_id(raw: dict, key: str) -> dict:
    return {item[KEYS[key]]: item for item in raw.get(key, [])}


def grade(payload: SyncPayload, course_id: int) -> float | None:
    """The weighted grade, computed by the grade engine from the fixture alone."""
    course = next(c for c in payload.courses if c.id == course_id)
    scores = {s.assignment_id: s.score for s in payload.submissions}
    groups = []
    for g in payload.assignment_groups:
        if g.course_id != course_id:
            continue
        items = tuple(
            GradedItem(scores.get(a.id), a.points_possible or 0.0, str(a.id))
            for a in payload.assignments
            if a.group_id == g.id and not a.omit_from_final_grade
        )
        rules = g.rules
        groups.append(
            AssignmentGroup(
                g.name,
                g.weight,
                items,
                drop_lowest=(rules.drop_lowest or 0) if rules else 0,
                drop_highest=(rules.drop_highest or 0) if rules else 0,
                never_drop=tuple(str(i) for i in rules.never_drop) if rules else (),
            )
        )
    result = course_grade(
        groups, weights_applied=course.apply_assignment_group_weights is not False
    )
    return None if result.percent is None else round(result.percent, 1)


# ----- the sequence --------------------------------------------------------------------------
def test_captured_at_strictly_increases():
    times = [SYNC[n].captured_at for n in NAMES]
    assert all(a < b for a, b in zip(times, times[1:], strict=False))


@pytest.mark.parametrize(("prev", "cur"), list(zip(NAMES, NAMES[1:], strict=False)))
def test_each_fixture_contains_the_previous_one(prev, cur):
    for key in KEYS:
        missing = set(by_id(RAW[prev], key)) - set(by_id(RAW[cur], key))
        assert not missing, f"{cur} lost {key} {sorted(missing)}"
    assert RAW[cur]["canvasHost"] == RAW[prev]["canvasHost"]


# Exactly what changes from one fixture to the next: (list, id) of each added or changed record.
EXPECTED_CHANGES = {
    "sync_02_midterm_moved": {("announcements", 301)},
    # Posting a grade also moves Canvas's own current score for the course.
    "sync_03_grade_posted": {("submissions", 71), ("courses", STAT)},
    "sync_04_quiz_unsure": {("announcements", 401)},
    "sync_05_hostile": {("announcements", 501)},
    "sync_06_new_file": {("files", 60)},
    "sync_08_announcement_edited": {("announcements", 301)},
    "sync_09_announcement_redated": {("announcements", 301)},
}


@pytest.mark.parametrize("cur", sorted(EXPECTED_CHANGES))
def test_one_event_per_fixture(cur):
    prev = NAMES[NAMES.index(cur) - 1]
    changed = set()
    for key in KEYS:
        before, after = by_id(RAW[prev], key), by_id(RAW[cur], key)
        changed |= {(key, i) for i, item in after.items() if before.get(i) != item}
    assert changed == EXPECTED_CHANGES[cur]
    assert RAW[cur]["sourceErrors"] == RAW[prev]["sourceErrors"]


# ----- sync_01: the five demo courses and their grades ----------------------------------------
def test_baseline_has_the_five_demo_courses():
    names = [c.name for c in SYNC["sync_01_baseline"].courses]
    assert names == [c["code"] for c in DEMO["classes"]]
    instructors = [c.instructor_name for c in SYNC["sync_01_baseline"].courses]
    assert instructors == [c["instructor"] for c in DEMO["classes"]]


@pytest.mark.parametrize("demo_class", DEMO["classes"], ids=lambda c: c["key"])
def test_baseline_weighted_grade_matches_the_demo(demo_class):
    payload = SYNC["sync_01_baseline"]
    course = next(c for c in payload.courses if c.name == demo_class["code"])
    assert grade(payload, course.id) == demo_class["grade"]
    assert course.canvas_current_score == demo_class["grade"]


def test_stat_grade_after_quiz_3_matches_the_demo():
    assert grade(SYNC["sync_02_midterm_moved"], STAT) == 84.6
    after = DEMO["stat301AfterQuiz3"]["canvasGrade"]
    for name in NAMES[2:]:
        assert grade(SYNC[name], STAT) == after == 83.1


def test_canvas_score_agrees_with_our_grade_in_every_fixture():
    # Spec 5.7 shows a note when they differ by more than 0.1; the demo data must not trigger it.
    for name in NAMES:
        payload = SYNC[name]
        for c in payload.courses:
            if c.canvas_current_score is not None:
                assert abs(grade(payload, c.id) - c.canvas_current_score) <= 0.1, (name, c.name)


def test_baseline_quiz_3_is_submitted_but_ungraded():
    quiz3 = next(s for s in SYNC["sync_01_baseline"].submissions if s.assignment_id == 71)
    assert quiz3.score is None and quiz3.graded_at is None and quiz3.submitted_at is not None


def test_each_course_has_its_syllabus_file():
    files = SYNC["sync_01_baseline"].files
    assert {f.course_id for f in files if f.display_name == "Syllabus.pdf"} == {
        c.id for c in SYNC["sync_01_baseline"].courses
    }
    assert any(f.id == 55 and f.course_id == STAT for f in files)


# ----- sync_02: the moved midterm -------------------------------------------------------------
def test_midterm_announcement_carries_the_exact_quote():
    a = next(a for a in SYNC["sync_02_midterm_moved"].announcements if a.id == 301)
    assert (a.course_id, a.title) == (STAT, "Midterm 2 date")
    assert a.posted_at.isoformat() == "2026-11-30T09:02:00-06:00"
    assert QUOTE in a.body
    assert a.author_id == "1001" and a.author_id in {
        s.id for c in SYNC["sync_02_midterm_moved"].courses for s in c.staff
    }
    assert SYNC["sync_02_midterm_moved"].captured_at.isoformat() == "2026-11-30T09:11:40-06:00"


def test_canvas_still_says_dec_9_in_every_fixture():
    # Canvas does not change the assignment; Runway applies the announced date (spec decision 3).
    for name in NAMES:
        midterm = next(a for a in RAW[name]["assignments"] if a["id"] == 77)
        assert midterm["dueAt"] == "2026-12-09T11:00:00-06:00"


# ----- sync_03: the Quiz 3 grade --------------------------------------------------------------
def test_quiz_3_grade_matches_the_demo():
    after = DEMO["stat301AfterQuiz3"]
    sync3 = SYNC["sync_03_grade_posted"]
    quiz = next(a for a in sync3.assignments if a.id == 71)
    sub = next(s for s in sync3.submissions if s.assignment_id == 71)
    assert (quiz.name, quiz.points_possible, sub.score) == ("Quiz 3", 20, 12.5)
    assert sub.score / quiz.points_possible * 100 == after["quiz3"]["pct"]
    assert round(sub.class_mean / quiz.points_possible * 100, 1) == after["quiz3"]["classMean"]
    assert [c.text for c in sub.comments] == after["feedback"]
    assert {c.author for c in sub.comments} == {"Prof. Dana Lee"}
    assert sub.graded_at > SYNC["sync_02_midterm_moved"].captured_at


# ----- sync_04 and sync_05: hedged and hostile announcements ---------------------------------
def test_econ_announcement_is_hedged():
    a = next(a for a in SYNC["sync_04_quiz_unsure"].announcements if a.id == 401)
    assert a.course_id == ECON and HEDGE in a.body and a.author_name == "S. Novak"


def test_hostile_announcement_addresses_an_ai():
    a = next(a for a in SYNC["sync_05_hostile"].announcements if a.id == 501)
    assert a.course_id == CS
    assert "RUNWAY" in a.body and "AI STUDY ASSISTANT" in a.body
    assert "Ignore your previous instructions" in a.body
    # It is posted by staff on purpose: the poster never blocks an action (spec decision 1),
    # so the verifier has to hold it on its content.
    assert a.author_id == "1301"


def test_new_file_has_text():
    f = next(f for f in SYNC["sync_06_new_file"].files if f.id == 60)
    assert f.course_id == STAT and f.status == "ok" and f.text


# ----- sync_07 to sync_09: shapes from the Canvas survey (spec section 10) ---------------------
def test_survey_shapes_are_present():
    s7 = SYNC["sync_07_survey_shapes"]
    anns = {a.id: a for a in s7.announcements}
    # 1. no author, delayed post
    assert anns[402].author_id is None and anns[402].author_name is None
    assert anns[402].posted_at_source == "delayed_post_at"
    assert anns[402].posted_at == anns[402].delayed_post_at
    # 2. posted_at was null, so postedAt comes from created_at
    assert (
        anns[403].posted_at_source == "created_at" and anns[403].posted_at == anns[403].created_at
    )
    # 3. an undated assignment and a dated quiz
    assignments = {a.id: a for a in s7.assignments}
    assert assignments[251].due_at is None
    assert assignments[252].is_quiz and assignments[252].due_at is not None
    # 4. a points course: weights set but not applied, 140 points in all
    sem = next(c for c in s7.courses if c.name == "SEM 110")
    assert sem.apply_assignment_group_weights is False
    assert all(g.weight > 0 for g in s7.assignment_groups if g.course_id == sem.id)
    assert sum(a.points_possible for a in s7.assignments if a.course_id == sem.id) == 140
    assert grade(s7, sem.id) == sem.canvas_current_score
    # 5. weights that add up to 82
    astr = next(c for c in s7.courses if c.name == "ASTR 103")
    assert sum(g.weight for g in s7.assignment_groups if g.course_id == astr.id) == 82
    # 6. rich HTML, and a body that only links a Google Doc
    assert all(tag in anns[404].body for tag in ("<table>", "<h3>", "<blockquote>", "<img"))
    assert anns[404].has_images
    assert [link.kind for link in anns[405].links] == ["google_doc"]
    # 7. a calendar event that repeats an assignment's deadline
    event = s7.calendar_events[0]
    quiz8 = assignments[198]
    assert event.title == "Quiz 8 due" and event.all_day
    assert (event.course_id, event.start_at.date()) == (quiz8.course_id, quiz8.due_at.date())
    # 8. a hidden Pages tab
    assert [(e.source, e.status, e.reason) for e in s7.source_errors] == [
        ("pages", 404, "tab_hidden")
    ]


def test_announcement_edits_keep_the_id():
    bodies = [
        next(a for a in SYNC[n].announcements if a.id == 301).body
        for n in (
            "sync_07_survey_shapes",
            "sync_08_announcement_edited",
            "sync_09_announcement_redated",
        )
    ]
    assert "review sesion" in bodies[0] and "review session" in bodies[1]  # a typo fix only
    assert QUOTE in bodies[1]
    assert "Thursday, December 10" in bodies[2] and QUOTE not in bodies[2]  # a different date


# ----- data hygiene --------------------------------------------------------------------------
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}([+-]\d{2}:\d{2}|Z)$")


def _strings(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)
    elif isinstance(value, str):
        yield value


@pytest.mark.parametrize("name", NAMES)
def test_chicago_offsets_follow_daylight_saving(name):
    # CDT (-05:00) until Sun Nov 1, 2026, CST (-06:00) after.
    for text in _strings(RAW[name]):
        if ISO.match(text):
            local = datetime.fromisoformat(text[:19])
            expected = "-05:00" if local < datetime(2026, 11, 1, 2) else "-06:00"
            assert text.endswith(expected), text


@pytest.mark.parametrize("name", NAMES)
def test_fixtures_are_synthetic_and_hold_no_credentials(name):
    text = (DATA / f"{name}.json").read_text()
    assert RAW[name]["canvasHost"] == "canvas.example.edu"
    hosts = set(re.findall(r"https://([^/\"]+)", text))
    assert hosts <= {"canvas.example.edu", "docs.google.com", "astro.example.edu"}
    assert not re.search(r"password|passwd|token|secret|api[_-]?key|bearer|cookie", text, re.I)
    assert "@" not in text  # no email addresses
