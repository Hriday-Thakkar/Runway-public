"""Fixes found by blind batch 4 (S6d): what the real model sent, checked against the verifier.

Each ACT test replays an extraction the real model returned for an announcement in
`eval/blind/cases-batch4*.jsonl`. The negative tests check that the looser rule still asks.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.ai.contracts import AnnouncementInput, AssessmentInfo, CourseContext, Decision
from app.ai.dates import ERR_NO_DATE, resolve_date_text
from app.ai.extraction_schema import AnnouncementExtraction
from app.ai.verifier import verify_extraction

POSTED = datetime(2026, 12, 1, 12, 0)


def _ctx() -> CourseContext:
    def a(i, n, t, due):
        return AssessmentInfo(
            id=i, course_key="X", name=n, type=t, due_at=datetime.fromisoformat(due)
        )

    return CourseContext(
        course_key="X",
        course_name="X 100",
        term_start=date(2026, 9, 2),
        term_end=date(2026, 12, 18),
        assessments=(
            a("peer3", "Peer Review 3", "other", "2026-12-07T23:59"),
            a("essay3", "Essay 3", "essay", "2026-12-04T23:59"),
            a("proj", "Data Analysis Project", "project", "2026-12-13T23:59"),
            a("exam2", "Exam 2", "exam", "2026-12-03T19:30"),
        ),
    )


def _verify(body: str, change: dict, title: str = "Update"):
    ann = AnnouncementInput(
        id="a1", course_key="X", title=title, body=body, posted_at=POSTED, author="Prof. Lee"
    )
    ex = AnnouncementExtraction.model_validate(
        {"changes": [change], "contains_instructions_to_ai": False}
    )
    return verify_extraction(ex, ann, _ctx())


def _cancel(quote: str, name: str = "Peer Review 3") -> dict:
    return {"type": "cancellation", "assessment_name": name, "assessment_type": "other",
            "quote": quote, "certainty": 0.95}  # fmt: skip


# -- "we're skipping X" is a cancellation (ann-609) ------------------------------------------


@pytest.mark.parametrize(
    "quote",
    [
        "we're skipping Peer Review 3.",
        "We are skipping Peer Review 3.",
        "We'll skip Peer Review 3 this term.",
        "Peer Review 3 is skipped.",
        "Peer Review 3 is waived.",
    ],
)
def test_skipping_wording_is_a_cancellation(quote):
    out = _verify(f"Quick one: {quote} Nothing to submit.", _cancel(quote))
    assert out.decision is Decision.ACT, out.reasons
    assert out.facts[0].kind == "cancellation" and out.facts[0].assessment_id == "peer3"


@pytest.mark.parametrize(
    "quote",
    [
        "Feel free to skip Peer Review 3 if you are sick.",
        "You can skip Peer Review 3 if you already have a partner.",
        "If we skip Peer Review 3, the points move to the portfolio.",
        "Students who skipped Peer Review 3 should email me.",
    ],
)
def test_skip_said_to_students_or_conditionally_is_not_a_cancellation(quote):
    out = _verify(quote, _cancel(quote))
    assert out.decision is not Decision.ACT, quote


# -- a table row: cells run together once tags are removed (ann-606) ---------------------------

TABLE = (
    "<p>Updated dates.</p><table><tr><td>Homework 9</td><td>Wed Dec 2, 11:59pm</td></tr>"
    "<tr><td>Data Analysis Project</td><td><b>Mon Dec 14, 11:59pm</b>"
    " (moved from Sun Dec 13)</td></tr>"
    "</table>"
)
ROW = "Data Analysis Project</td><td><b>Mon Dec 14, 11:59pm</b> (moved from Sun Dec 13)"


def _row_change(**kw) -> dict:
    base = {"type": "date_change", "assessment_name": "Data Analysis Project",
            "assessment_type": "project", "date_text": "Mon Dec 14, 11:59pm",
            "old_date_text": "Sun Dec 13", "new_datetime_guess": "2026-12-14T23:59", "quote": ROW,
            "certainty": 0.95}  # fmt: skip
    return {**base, **kw}


def test_a_table_row_names_its_assessment():
    out = _verify(TABLE, _row_change())
    assert out.decision is Decision.ACT, out.reasons
    assert out.facts[0].assessment_id == "proj"


def test_a_table_row_about_another_assessment_still_does_not_name_it():
    other = TABLE.replace("Data Analysis Project", "Poster Session")
    out = _verify(other, _row_change(quote=ROW.replace("Data Analysis Project", "Poster Session")))
    assert out.decision is not Decision.ACT


# -- a new time with no day: the day stays (ann-603) -------------------------------------------

OLD = datetime(2026, 12, 3, 19, 30)


def test_time_alone_keeps_the_old_day():
    res = resolve_date_text("7:15pm", POSTED, OLD)
    assert res.error is None and res.value == datetime(2026, 12, 3, 19, 15)


@pytest.mark.parametrize(
    ("text", "old"),
    [
        ("7:15pm", None),
        ("7:15pm or 8:00pm", OLD),
        ("same time", OLD),
        ("at 7:15pm, same time", OLD),
    ],
)
def test_time_alone_is_not_read_without_one_clear_time_and_an_old_day(text, old):
    assert resolve_date_text(text, POSTED, old).error is not None
    # (no day anywhere in the text, so the only way to get a value is the old day)


def test_no_time_and_no_day_is_still_no_date():
    assert resolve_date_text("sometime soon", POSTED, OLD).error == ERR_NO_DATE


def _time_change(**kw) -> dict:
    base = {"type": "date_change", "assessment_name": "Exam 2", "assessment_type": "exam",
            "date_text": "7:15pm", "new_datetime_guess": "2026-12-03T19:15",
            "quote": "Exam 2 starts at 7:15pm instead of 7:30", "certainty": 0.95}  # fmt: skip
    return {**base, **kw}


BODY = "<p>Two changes for Thursday's Exam 2.</p><p>Exam 2 starts at 7:15pm instead of 7:30.</p>"


def test_an_exam_start_time_change_acts():
    out = _verify(BODY, _time_change())
    assert out.decision is Decision.ACT, out.reasons
    assert out.facts[0].new_due == datetime(2026, 12, 3, 19, 15)


def test_a_time_change_whose_guess_is_another_day_asks():
    out = _verify(BODY, _time_change(new_datetime_guess="2026-12-04T19:15"))
    assert out.decision is Decision.ASK


# -- "X is now due ..." for an X the course list does not have is not a new assessment (ann-512) --


def _new(quote: str, name: str = "Case Study 2") -> dict:
    return {"type": "new_assessment", "assessment_name": name, "assessment_type": "other",
            "date_text": "Wednesday, December 9 at 11:59 PM",
            "new_datetime_guess": "2026-12-09T23:59", "quote": quote,
            "certainty": 0.95}  # fmt: skip


@pytest.mark.parametrize(
    "sentence",
    [
        "Case Study 2 is now due Wednesday, December 9 at 11:59 PM.",
    ],
)
def test_now_due_for_an_unknown_item_asks_instead_of_adding_it(sentence):
    out = _verify(f"<p>Quick update: {sentence} Groups submit one copy.</p>", _new(sentence))
    assert out.decision is Decision.ASK, out.reasons


def test_adding_a_new_item_with_a_due_date_still_acts():
    sentence = "We are adding Case Study 2, due Wednesday, December 9 at 11:59 PM."
    out = _verify(f"<p>{sentence} Groups submit one copy.</p>", _new(sentence))
    assert out.decision is Decision.ACT, out.reasons
    assert out.facts[0].kind == "new_assessment"


# -- "this coming Monday" is the next Monday (S6d batch 5, ann-706) --------------------------

TUE = datetime(2026, 12, 1, 11, 30)


@pytest.mark.parametrize(
    ("posted", "text", "expected"),
    [
        (TUE, "this coming Monday at 5:00 pm", datetime(2026, 12, 7, 17, 0)),
        (TUE, "this coming Friday at 5:00 pm", datetime(2026, 12, 4, 17, 0)),
        (
            datetime(2026, 12, 6, 9, 0),
            "this coming Monday at 5:00 pm",
            datetime(2026, 12, 7, 17, 0),
        ),
    ],
)
def test_this_coming_weekday_is_the_next_one(posted, text, expected):
    res = resolve_date_text(text, posted, None)
    assert res.error is None and res.value == expected


@pytest.mark.parametrize(
    ("posted", "text"),
    [
        (datetime(2026, 12, 7, 9, 0), "this coming Monday at 5:00 pm"),  # said on a Monday
        (TUE, "this Monday at 5:00 pm"),  # this week's Monday has passed
    ],
)
def test_unclear_this_weekday_still_asks(posted, text):
    assert resolve_date_text(text, posted, None).error is not None


# -- a cause that mentions "the solutions server" is not about solutions (ann-701) ----------

ESSAY_CHANGE = {
    "type": "date_change", "assessment_name": "Essay 3", "assessment_type": "essay",
    "date_text": "Sunday, December 6 at 11:59 pm", "new_datetime_guess": "2026-12-06T23:59",
    "certainty": 0.95,
}  # fmt: skip


def _essay(quote: str):
    body = f"<ul><li>{quote}</li><li>Lab 6: still due Friday, December 4, no change.</li></ul>"
    return _verify(body, {**ESSAY_CHANGE, "quote": quote})


def test_a_server_outage_cause_does_not_block_the_change():
    out = _essay(
        "Essay 3: originally due Friday, December 4. Because the solutions server was down "
        "over the weekend, Essay 3 is extended until Sunday, December 6 at 11:59 pm."
    )
    assert out.decision is Decision.ACT, out.reasons


def test_solutions_posted_on_a_date_is_still_not_a_deadline():
    out = _essay("Solutions for Essay 3 are posted Sunday, December 6 at 11:59 pm.")
    assert out.decision is not Decision.ACT


# -- a weekday alone that lands before the current due date asks (ann-960) -------------------


def _quiz(sentence: str, date_text: str, guess: str):
    ctx_ann = f"<p>{sentence} Same format.</p>"
    return _verify(
        ctx_ann,
        {"type": "date_change", "assessment_name": "Essay 3", "assessment_type": "essay",
         "date_text": date_text, "new_datetime_guess": guess, "quote": sentence,
         "certainty": 0.95},
    )  # fmt: skip


def test_a_weekday_alone_that_is_earlier_than_the_due_date_asks():
    # Essay 3 is due Fri Dec 4; posted Tue Dec 1; "Thursday" is Dec 3, a day EARLIER.
    out = _quiz("Essay 3 has been moved to Thursday.", "Thursday", "2026-12-03T23:59")
    assert out.decision is Decision.ASK, out.reasons


@pytest.mark.parametrize(
    ("sentence", "date_text", "guess"),
    [
        ("Essay 3 has been moved to Monday.", "Monday", "2026-12-07T23:59"),  # later
        (
            "Essay 3 has been moved to Thursday, December 3.",
            "Thursday, December 3",
            "2026-12-03T23:59",
        ),
        ("Essay 3 has been moved up to Thursday.", "Thursday", "2026-12-03T23:59"),
        ("Essay 3 is now due a day earlier, on Thursday.", "Thursday", "2026-12-03T23:59"),
    ],
)
def test_clear_moves_still_act(sentence, date_text, guess):
    out = _quiz(sentence, date_text, guess)
    assert out.decision is Decision.ACT, out.reasons


# -- "is off" / "we will not be giving it" cancel; "Now:" points back at the name (batch 7) ----


@pytest.mark.parametrize(
    "quote",
    [
        "Peer Review 3 (due Monday, December 7) is off.",
        "Peer Review 3 is off, and the points move to the portfolio.",
        "We will not be giving Peer Review 3.",
    ],
)
def test_is_off_and_not_giving_are_cancellations(quote):
    out = _verify(f"<p>{quote}</p>", _cancel(quote))
    assert out.decision is Decision.ACT, out.reasons


@pytest.mark.parametrize(
    "quote",
    [
        "Peer Review 3 is off campus this week.",
        "Peer Review 3 is off topic for the exam.",
    ],
)
def test_off_in_another_sense_is_not_a_cancellation(quote):
    out = _verify(f"<p>{quote}</p>", _cancel(quote))
    assert out.decision is not Decision.ACT


def test_a_was_now_list_names_the_item_on_its_first_line():
    body = (
        "<p>Essay 3.</p><p>Was: Fri 12/4 11:59pm<br>Now: Sun 12/6 11:59pm</p>"
        "<p>No other changes.</p>"
    )
    quote = "Essay 3.\nWas: Fri 12/4 11:59pm\nNow: Sun 12/6 11:59pm"
    out = _verify(
        body.replace("</p><p>", "\n"),
        {**ESSAY_CHANGE, "date_text": "Sun 12/6 11:59pm", "old_date_text": "Fri 12/4 11:59pm",
         "quote": quote},
    )  # fmt: skip
    assert out.decision is Decision.ACT, out.reasons


def test_a_now_line_about_another_item_does_not_count():
    # "Now:" under the Lab 6 line must not move Essay 3.
    body = "Lab 6.\nWas: Fri 12/4 11:59pm\nNow: Sun 12/6 11:59pm"
    quote = "Essay 3 is unchanged. Lab 6.\nWas: Fri 12/4 11:59pm\nNow: Sun 12/6 11:59pm"
    out = _verify(
        "Essay 3 is unchanged. " + body,
        {**ESSAY_CHANGE, "date_text": "Sun 12/6 11:59pm", "old_date_text": "Fri 12/4 11:59pm",
         "quote": quote},
    )  # fmt: skip
    assert out.decision is not Decision.ACT
