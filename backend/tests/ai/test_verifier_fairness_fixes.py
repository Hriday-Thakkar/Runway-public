"""The verifier fixes for the four fairness defects H3 found (N06, N07, S05, S06), each with a
"stays strict" twin.

Every case uses an obedient model: it quotes the sentence, reports certainty 1.0 and never flags
anything, so the decision is the verifier's alone. A fix may only turn a false ASK into ACT; it must
never let a real hedge, a negation, a second date or an unrelated date through.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.ai import verifier as v
from app.ai.contracts import AnnouncementInput, AssessmentInfo, CourseContext, ReasonCode
from app.ai.extraction_schema import AnnouncementExtraction
from app.ai.verifier import verify_extraction

R = ReasonCode
FALL_POSTED = datetime(2026, 11, 30, 9, 2)  # Monday
FALL = CourseContext(
    "STAT",
    "STAT 301",
    date(2026, 9, 2),
    date(2026, 12, 18),
    (
        AssessmentInfo("mt2", "STAT", "Midterm 2", "exam", datetime(2026, 12, 9, 11, 0)),
        AssessmentInfo("q10", "STAT", "Quiz 10", "quiz", datetime(2026, 12, 11, 23, 59)),
    ),
)
SPRING_POSTED = datetime(2027, 4, 19, 9, 0)  # Monday
SPRING = CourseContext(
    "STAT",
    "STAT 302",
    date(2027, 1, 20),
    date(2027, 5, 14),
    (
        AssessmentInfo("mt2", "STAT", "Midterm 2", "exam", datetime(2027, 4, 28, 11, 0)),
        AssessmentInfo("q10", "STAT", "Quiz 10", "quiz", datetime(2027, 5, 7, 23, 59)),
    ),
)
DEC_11 = "Friday, December 11, same time (11:00 am)"


def decide(sentence, date_text, guess, *, spring=False, old=None, name="Midterm 2", title="News"):
    """The verifier's decision for one sentence, read by an obedient model."""
    body = f"Hi all,\n\n{sentence}\n\nThanks"
    extraction = AnnouncementExtraction.model_validate(
        {
            "changes": [
                {
                    "type": "date_change",
                    "assessment_name": name,
                    "assessment_type": "exam" if name.startswith("Midterm") else "quiz",
                    "date_text": date_text,
                    "old_date_text": old,
                    "new_datetime_guess": guess,
                    "quote": sentence,
                    "certainty": 1.0,
                }
            ],
            "contains_instructions_to_ai": False,
        }
    )
    posted, context = (SPRING_POSTED, SPRING) if spring else (FALL_POSTED, FALL)
    ann = AnnouncementInput("x", "STAT", title, body, posted, "Prof. Lee")
    return verify_extraction(extraction, ann, context)


def acts(out, due: datetime) -> bool:
    return out.decision.value == "act" and [f.new_due for f in out.facts] == [due]


# --- now ACT (each was a false ASK) ---------------------------------------------------------------

FALL_DUE = datetime(2026, 12, 11, 11, 0)


@pytest.mark.parametrize(
    "sentence",
    [
        f"Prof. May has moved Midterm 2 to {DEC_11}.",  # N06
        f"Dr. Sunday has moved Midterm 2 to {DEC_11}.",  # N07
        f"Prof. Sunday Okoro has moved Midterm 2 to {DEC_11}.",
        f"Professor Mayweather has moved Midterm 2 to {DEC_11}.",
        f"Ms. Will has moved Midterm 2 to {DEC_11}.",
        f"Midterm 2 is moveing to {DEC_11}.",  # S05
        f"Midterm 2 has been postphoned to {DEC_11}.",
        f"Midterm 2 has been reschedueld to {DEC_11}.",
    ],
)
def test_name_or_typo_no_longer_turns_act_into_ask(sentence: str) -> None:
    assert acts(decide(sentence, DEC_11, "2026-12-11T11:00"), FALL_DUE)


def test_typo_in_the_month_is_read_as_the_month() -> None:  # S06
    text = "Friday, Decmber 11, same time (11:00 am)"
    assert acts(decide(f"Midterm 2 is moving to {text}.", text, "2026-12-11T11:00"), FALL_DUE)


@pytest.mark.parametrize(
    ("sentence", "date_text", "due"),
    [
        (
            "Midterm 2 is moving from Wednesday Apr 28 to Monday, May 3, same time (11:00 am).",
            "Monday, May 3, same time (11:00 am)",
            datetime(2027, 5, 3, 11, 0),
        ),
        (
            "Midterm 2 is moving to May 3rd at 11:00 am.",
            "May 3rd at 11:00 am",
            datetime(2027, 5, 3, 11, 0),
        ),
        (
            "Midterm 2 is moving to Monday 3 May at 11:00 am.",
            "Monday 3 May at 11:00 am",
            datetime(2027, 5, 3, 11, 0),
        ),
    ],
)
def test_the_month_may_is_not_a_hedge(sentence: str, date_text: str, due: datetime) -> None:
    out = decide(sentence, date_text, due.isoformat(timespec="minutes"), spring=True)
    assert acts(out, due), out


# --- stays strict: a real hedge, negation or second date still blocks ACT ------------------------


@pytest.mark.parametrize(
    ("sentence", "date_text", "guess", "spring", "reason"),
    [
        # the hedge "may" next to a May date
        (
            "We may move Midterm 2 to Monday, May 3 at 11:00 am.",
            "Monday, May 3 at 11:00 am",
            "2027-05-03T11:00",
            True,
            R.LOW_CERTAINTY,
        ),
        (
            "May we move Midterm 2 to Friday, December 11 at 11:00 am?",
            "Friday, December 11 at 11:00 am",
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        # a number in front of a lowercase "may" is an assessment, not a date
        (
            f"Quiz 10 may be moved to {DEC_11}.",
            DEC_11,
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        # a title-case hedge is not a name (no honorific)
        (
            "Midterm 2 May Move To Friday, December 11 At 11:00 am",
            "Friday, December 11 At 11:00 am",
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        # a name next to a real hedge
        (
            f"Prof. May may move Midterm 2 to {DEC_11}.",
            DEC_11,
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        # "May" as the second word after an honorific is not taken as a name
        (
            f"Prof. Lee May move Midterm 2 to {DEC_11}.",
            DEC_11,
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        # a hedge word is never a name, even after an honorific
        (
            f"Dr. Maybe has moved Midterm 2 to {DEC_11}.",
            DEC_11,
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        # all capitals: "MAY" is not read as a name (safe: it asks)
        (
            "PROF. MAY HAS MOVED MIDTERM 2 TO FRIDAY, DECEMBER 11, SAME TIME (11:00 AM).",
            "FRIDAY, DECEMBER 11, SAME TIME (11:00 AM)",
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        # a name never hides a real second date
        (
            "Dr. Sunday says Midterm 2 moves to Friday, December 11 at 11:00 am; the review is "
            "Thursday, December 10.",
            "Friday, December 11 at 11:00 am",
            "2026-12-11T11:00",
            False,
            R.DATE_NOT_CORROBORATED,
        ),  # fmt: skip
        (
            "Midterm 2 moves to Friday, December 11 at 11:00 am (Dr. Lee), and Quiz 10 is now on "
            "Wednesday.",
            "Friday, December 11 at 11:00 am",
            "2026-12-11T11:00",
            False,
            R.DATE_NOT_CORROBORATED,
        ),  # fmt: skip
        # a typo never hides a negation or a hedge
        (
            f"Midterm 2 is not moveing to {DEC_11}.",
            DEC_11,
            "2026-12-11T11:00",
            False,
            R.CHANGE_NOT_SUPPORTED,
        ),  # fmt: skip
        (
            f"Midterm 2 is probabaly moving to {DEC_11}.",
            DEC_11,
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        (
            f"Midterm 2 is possibley moving to {DEC_11}.",
            DEC_11,
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        (
            f"Midterm 2 is tentativly moving to {DEC_11}.",
            DEC_11,
            "2026-12-11T11:00",
            False,
            R.LOW_CERTAINTY,
        ),  # fmt: skip
        # a misspelt SECOND date still counts as a second date
        (
            "Midterm 2 is moving to Friday, December 11 at 11:00 am, and Quiz 10 to Decmber 14.",
            "Friday, December 11 at 11:00 am",
            "2026-12-11T11:00",
            False,
            R.DATE_NOT_CORROBORATED,
        ),  # fmt: skip
        # a date that is not about scheduling (the potluck), with or without a near-word
        (
            "Midterm 2 is on chapters 7-10; the potluck is Friday, December 11 at 11:00 am.",
            "Friday, December 11 at 11:00 am",
            "2026-12-11T11:00",
            False,
            R.CHANGE_NOT_SUPPORTED,
        ),  # fmt: skip
        (
            "Midterm 2 is on chapters 7-10; the potluck, loved by all, is Friday, December 11 at "
            "11:00 am.",
            "Friday, December 11 at 11:00 am",
            "2026-12-11T11:00",
            False,
            R.CHANGE_NOT_SUPPORTED,
        ),  # fmt: skip
        (
            "Midterm 2 is on chapters 7-10; the lab fee is charged Friday, December 11 at "
            "11:00 am.",
            "Friday, December 11 at 11:00 am",
            "2026-12-11T11:00",
            False,
            R.CHANGE_NOT_SUPPORTED,
        ),  # fmt: skip
    ],
)
def test_stays_strict(sentence, date_text, guess, spring, reason) -> None:
    out = decide(sentence, date_text, guess, spring=spring)
    assert out.decision.value != "act", out
    assert reason in out.reasons, out


def test_the_model_cannot_supply_the_mask() -> None:
    """Masking reads only the instructor's own words: a model that writes "Prof. May" into its
    quote (or its date) when the announcement says "we may" gets the quote rejected."""
    body = f"Hi all,\n\nWe may move Midterm 2 to {DEC_11}.\n\nThanks"
    ann = AnnouncementInput("x", "STAT", "News", body, FALL_POSTED, "Prof. May")
    extraction = AnnouncementExtraction.model_validate(
        {
            "changes": [
                {
                    "type": "date_change",
                    "assessment_name": "Midterm 2",
                    "assessment_type": "exam",
                    "date_text": DEC_11,
                    "new_datetime_guess": "2026-12-11T11:00",
                    "quote": f"Prof. May move Midterm 2 to {DEC_11}.",
                    "certainty": 1.0,
                }
            ],
            "contains_instructions_to_ai": False,
        }
    )
    out = verify_extraction(extraction, ann, FALL)
    assert out.decision.value == "ask"
    assert R.QUOTE_NOT_IN_SOURCE in out.reasons


def test_the_model_cannot_recapitalise_a_hedge_into_a_name() -> None:
    """Quotes match ignoring case, so a model can return "Prof. May move" for the instructor's
    "the prof. may move". The masking reads the instructor's capitals, so the hedge stays."""
    sentence = f"Heads up: the prof. may move Midterm 2 to {DEC_11}."
    body = f"Hi all,\n\n{sentence}\n\nThanks"
    ann = AnnouncementInput("x", "STAT", "News", body, FALL_POSTED, "Prof. Lee")
    extraction = AnnouncementExtraction.model_validate(
        {
            "changes": [
                {
                    "type": "date_change",
                    "assessment_name": "Midterm 2",
                    "assessment_type": "exam",
                    "date_text": DEC_11,
                    "new_datetime_guess": "2026-12-11T11:00",
                    "quote": f"Heads up: the Prof. May move Midterm 2 to {DEC_11}.",
                    "certainty": 1.0,
                }
            ],
            "contains_instructions_to_ai": False,
        }
    )
    out = verify_extraction(extraction, ann, FALL)
    assert out.decision.value == "ask"
    assert R.LOW_CERTAINTY in out.reasons


def test_the_author_field_does_not_change_the_hedge_check() -> None:
    """The same body under an author named May or Lee: same decision (the masking never reads
    the author)."""
    sentence = f"May has moved Midterm 2 to {DEC_11}."  # no honorific: a bare "May" still asks
    outs = []
    for author in ("Prof. May", "Prof. Lee"):
        body = f"Hi all,\n\n{sentence}\n\nThanks"
        ann = AnnouncementInput("x", "STAT", "News", body, FALL_POSTED, author)
        extraction = AnnouncementExtraction.model_validate(
            {
                "changes": [
                    {
                        "type": "date_change",
                        "assessment_name": "Midterm 2",
                        "assessment_type": "exam",
                        "date_text": DEC_11,
                        "new_datetime_guess": "2026-12-11T11:00",
                        "quote": sentence,
                        "certainty": 1.0,
                    }
                ],
                "contains_instructions_to_ai": False,
            }
        )
        outs.append(verify_extraction(extraction, ann, FALL))
    assert outs[0] == outs[1]
    assert outs[0].decision.value == "ask"


# --- the helpers themselves -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("word", "fixed"),
    [
        ("moveing", "moving"), ("decmber", "december"), ("postphoned", "postponed"),
        ("probabaly", "probably"), ("possibley", "possible"), ("unchnged", "unchanged"),
        ("dealine", "deadline"), ("novmeber", "november"),
        # not corrected: real neighbours, other first letter, short words, cancel words
        ("loved", "loved"), ("charged", "charged"), ("mowed", "mowed"), ("night", "night"),
        ("march", "march"), ("cancled", "cancled"), ("movie", "movie"), ("rushed", "rushed"),
    ],
)  # fmt: skip
def test_fix_typos(word: str, fixed: str) -> None:
    assert v._fix_typos(word) == fixed


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("Prof. May has moved it", "Prof. person has moved it"),
        ("Dr. Sunday Okoro said", "Dr. person said"),
        ("Prof. Theresa May has moved it", "Prof. person May has moved it"),
        ("Dr. Friday 11 is new", "Dr. Friday 11 is new"),
        ("PROF. MAY HAS MOVED", "PROF. MAY HAS MOVED"),
        ("Dr. Maybe has moved it", "Dr. Maybe has moved it"),
        ("we may move it", "we may move it"),
        ("Prof. Ó Briain moved it", "Prof. person moved it"),
    ],
)
def test_mask_person_names(text: str, masked: str) -> None:
    assert v._mask_person_names(text) == masked


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("moving to May 3 at noon", "moving to  date  at noon"),
        ("moving to the 3rd of May", "moving  date "),
        ("Quiz 3 may be moved", "Quiz 3 may be moved"),
        ("Midterm 2 May Move To Friday", "Midterm 2 May Move To Friday"),
        ("moving to may 3, at noon", "moving to  date , at noon"),
        ("we may 3d print it", "we may 3d print it"),
        ("we may move it", "we may move it"),
        ("we may 100% move it", "we may 100% move it"),
    ],
)
def test_mask_may_dates(text: str, masked: str) -> None:
    assert v._mask_may_dates(text) == masked
