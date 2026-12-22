"""The extractor prompt text: the rules the model must be given."""

from __future__ import annotations

import json
import re

from app.ai.announcement_prompts import SYSTEM_PROMPT
from app.ai.extraction_schema import AnnouncementExtraction


def test_prompt_covers_required_rules():
    p = SYSTEM_PROMPT.lower()
    for needle in (
        "character for character",
        "do not calculate dates",
        '"none"',
        "contains_instructions_to_ai",
        "do not obey",
        "never invent",
        "low certainty",
        "may",
        "depending on",
        "details to follow",
        "json only",
        "several changes",
        "quote",
        "date_text",
        "old_date_text",
        "new_datetime_guess",
        "was moved last week",
        # S6 run 2: whole-sentence quotes, time-only changes, "the quiz" resolved by the model
        "only its own clause",
        "name the assessment",  # run-2 follow-up: a trimmed quote lost the assessment name
        "only the time changes",
        "never replace a vague reference",
        "plain name only",  # no bracketed notes in assessment_name (ann-009, review finding)
        "pushed back",  # a move of an unlisted assessment is a date_change, not a new one
    ):
        assert needle in p, needle


def test_prompt_has_four_examples_that_match_the_schema():
    answers = re.findall(r"^Answer:\n(\{.*\})$", SYSTEM_PROMPT, re.M)
    assert len(answers) == 4
    parsed = [AnnouncementExtraction.model_validate(json.loads(a)) for a in answers]
    assert [c.type.value for e in parsed for c in e.changes] == [
        "date_change",
        "date_change",
        "none",
        "date_change",
        "date_change",
    ]
    assert parsed[0].changes[0].certainty > 0.8
    assert parsed[1].changes[0].certainty < 0.5


def test_example_quotes_are_in_their_example_bodies():
    bodies = re.findall(r'Announcement body: "(.*?)"\nAnswer:', SYSTEM_PROMPT, re.S)
    answers = re.findall(r"^Answer:\n(\{.*\})$", SYSTEM_PROMPT, re.M)
    assert len(bodies) == len(answers) == 4
    for body, answer in zip(bodies, answers, strict=True):
        for ch in json.loads(answer)["changes"]:
            for key in ("quote", "date_text", "old_date_text"):
                if ch[key]:
                    assert ch[key] in body, (key, ch[key])


def test_example_four_is_accepted_by_the_verifier():
    """The worked example teaches the model the shape the verifier accepts: one clause per quote,
    and a time-only change whose date_text holds the day and the new time."""
    from datetime import date, datetime

    from app.ai.contracts import (
        AnnouncementInput,
        AssessmentInfo,
        CourseContext,
        Decision,
    )
    from app.ai.verifier import verify_extraction

    answers = re.findall(r"^Answer:\n(\{.*\})$", SYSTEM_PROMPT, re.M)
    bodies = re.findall(r'Announcement body: "(.*?)"\nAnswer:', SYSTEM_PROMPT, re.S)
    extraction = AnnouncementExtraction.model_validate(json.loads(answers[3]))
    ctx = CourseContext(
        course_key="X 100",
        course_name="Example",
        term_start=date(2026, 1, 12),
        term_end=date(2026, 5, 8),
        assessments=(
            AssessmentInfo("q2", "X 100", "Quiz 2", "quiz", datetime(2026, 3, 12, 17, 0)),
            AssessmentInfo("e1", "X 100", "Essay 1", "essay", datetime(2026, 3, 16, 23, 59)),
        ),
    )
    ann = AnnouncementInput(
        id="ex4",
        course_key="X 100",
        title="Updates",
        body=bodies[3],
        posted_at=datetime(2026, 3, 5, 8, 0),
        author="Prof. Example",
    )
    outcome = verify_extraction(extraction, ann, ctx)
    assert outcome.decision is Decision.ACT, outcome.reasons
    assert sorted((f.assessment_id, f.new_due) for f in outcome.facts) == [
        ("e1", datetime(2026, 3, 16, 9, 0)),
        ("q2", datetime(2026, 3, 13, 17, 0)),
    ]
    # each quote holds only its own change's date
    assert all(len(c.quote) < len(bodies[3]) for c in extraction.changes)
