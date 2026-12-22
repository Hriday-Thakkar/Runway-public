"""C3: pure normalisation (course keys, colours, assessment types, payload hash)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.ingest.normalize import (
    KNOWN_COLORS,
    assessment_type,
    color_key,
    course_key,
    payload_hash,
    split_course_name,
)
from app.ingest.schemas import SyncPayload

DATA = Path(__file__).resolve().parents[3] / "data" / "synthetic"


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("STAT 301", "STAT"),
        ("ENGL 201", "ENGL"),
        ("MATH 340", "MATH"),
        ("COMP SCI 400", "CS"),
        ("ECON 101", "ECON"),
        ("COMP SCI 400: Programming III", "CS"),
        ("Statistics 301", "STAT"),
        ("SEM 110", "SEM"),
        ("L I S 201", "LIS"),
        ("Orientation", "ORIENTATION"),
        ("", "COURSE"),
    ],
)
def test_course_key(name, key):
    assert course_key(name) == key


def test_a_taken_key_gets_the_course_number():
    assert course_key("STAT 340", {"STAT"}) == "STAT340"
    assert course_key("STAT 340", {"STAT", "STAT340"}) == "STAT340-2"
    assert course_key("Orientation", {"ORIENTATION"}) == "ORIENTATION-2"


def test_keys_fit_the_column():
    assert len(course_key("A" * 100 + " 101")) <= 32
    assert len(course_key("A" * 100 + " 101", {"A" * 32})) <= 32


def test_demo_courses_get_their_own_colours():
    assert [color_key(k) for k in ("STAT", "ENGL", "MATH", "CS", "ECON")] == list(KNOWN_COLORS)


def test_other_courses_take_a_free_colour_then_repeat():
    assert color_key("SEM", ["class-stat"]) == "class-engl"
    assert color_key("ASTR", list(KNOWN_COLORS)) == KNOWN_COLORS[0]


def test_split_course_name():
    assert split_course_name("STAT 301: Intro to Statistical Methods") == (
        "STAT 301",
        "Intro to Statistical Methods",
    )
    assert split_course_name("STAT 301") == ("STAT 301", "STAT 301")


@pytest.mark.parametrize(
    ("name", "group", "is_quiz", "kind"),
    [
        ("Final Exam", "Final Exam", False, "final"),
        ("Final Portfolio", "Final Portfolio", False, "final"),
        ("Final", None, False, "final"),
        ("COMPSCI639 Final Exam", "Exams", False, "final"),
        # A "final" piece of work is that work, not the final exam (C3e follow-up).
        ("Final Project — Full-Stack Smart Application", "Projects", False, "project"),
        ("Final Project Proposal", "Final Project", False, "project"),
        ("Final Project Submissions to Gradescope", None, False, "project"),
        ("Final Paper", "Papers", False, "essay"),
        ("Final Report", "Assignments", False, "other"),
        ("Midterm 2", "Midterms", False, "exam"),
        ("Midterm", "Midterm", False, "exam"),
        ("Quiz 3", "Quizzes", True, "quiz"),
        ("Quiz 8", "Quizzes", False, "quiz"),
        ("Essay 3", "Essays", False, "essay"),
        ("Reflection Paper 2", "Reflection Papers", False, "essay"),
        ("Project P5", "Projects", False, "project"),
        ("Data Analysis Project", "Project", False, "project"),
        ("Homework 9", "Homework", False, "other"),
        ("Lab 6", "Labs", False, "other"),
        ("Weekly check", "Quizzes", False, "quiz"),
        ("Online check", None, True, "quiz"),
        ("Participation", "Participation", False, "other"),
    ],
)
def test_assessment_type(name, group, is_quiz, kind):
    assert assessment_type(name, group, is_quiz=is_quiz) == kind


def test_payload_hash_ignores_key_order_but_not_content():
    raw = json.loads((DATA / "sync_02_midterm_moved.json").read_text())
    a = SyncPayload.model_validate(raw)
    b = SyncPayload.model_validate(dict(reversed(list(raw.items()))))
    assert payload_hash(a) == payload_hash(b)
    raw["announcements"][0]["body"] += " "
    assert payload_hash(SyncPayload.model_validate(raw)) != payload_hash(a)
    assert len(payload_hash(a)) == 64
