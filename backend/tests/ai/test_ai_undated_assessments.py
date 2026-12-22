"""Assessments with no due date (Canvas: 27 of 73 in one surveyed course) must not break a course.

Before this, one undated assessment crashed the prompt builder (a sort on None) and made the
verifier HOLD every announcement in the course (MALFORMED_EXTRACTION)."""

from dataclasses import replace
from datetime import datetime

from app.ai.announcement_prompts import MAX_ASSESSMENTS, assessments_text, select_assessments
from app.ai.contracts import AssessmentInfo, Decision, ReasonCode
from tests.ai.test_verifier_checks import ASSESSMENTS, BODY, CONTEXT, POSTED, ann, change, ext, run

R = ReasonCode


def undated(id_="x1", name="Reading Response", type_="other"):
    return AssessmentInfo(id_, "STAT", name, type_, None)


def with_undated(*extra):
    return replace(CONTEXT, assessments=ASSESSMENTS + tuple(extra))


def test_an_undated_assessment_does_not_hold_an_unrelated_announcement():
    out = run(ext(change()), context=with_undated(undated()))
    assert out.decision is Decision.ACT
    assert out.facts[0].assessment_id == "mt2"


def test_prompt_builder_lists_undated_assessments_last_and_says_so():
    lines = assessments_text(with_undated(undated()).assessments).splitlines()
    assert lines[-1].endswith("| no due date")
    assert "Reading Response" in lines[-1]
    assert all("no due date" not in line for line in lines[:-1])


def test_undated_assessments_never_push_dated_ones_out_of_the_list():
    many = tuple(undated(f"u{i}", f"Reading {i}") for i in range(MAX_ASSESSMENTS + 5))
    chosen = select_assessments(many + ASSESSMENTS)
    assert len(chosen) == MAX_ASSESSMENTS
    assert {a.id for a in ASSESSMENTS} <= {a.id for a in chosen}


def test_only_undated_assessments_still_works():
    ctx = replace(CONTEXT, assessments=(undated(),))
    assert assessments_text(ctx.assessments).endswith("| no due date")
    assert run(ext(), context=ctx).decision is Decision.IGNORE


def _undated_midterm():
    items = tuple(replace(a, due_at=None) if a.id == "mt2" else a for a in ASSESSMENTS)
    return replace(CONTEXT, assessments=items)


def test_a_dated_statement_gives_an_undated_assessment_its_first_date():
    quote = "Midterm 2 will be held on Friday, December 11 at 11:00 am."
    change_ = change(old_date_text=None, quote=quote, date_text="Friday, December 11 at 11:00 am")
    out = run(ext(change_), ann(f"Hello.\n\n{quote}\n\nProf. Lee"), _undated_midterm())
    assert out.decision is Decision.ACT
    (fact,) = out.facts
    assert fact.old_due is None
    assert fact.new_due == datetime(2026, 12, 11, 11, 0)


def test_same_time_cannot_be_resolved_without_a_date_to_keep_the_time_from():
    quote = "Midterm 2 is moving to Friday, December 11, same time."
    change_ = change(old_date_text=None, quote=quote, date_text="Friday, December 11, same time")
    out = run(ext(change_), ann(quote), _undated_midterm())
    assert out.decision is Decision.ASK
    assert R.DATE_NOT_CORROBORATED in out.reasons


def test_cancelling_an_undated_assessment_works():
    quote = "Midterm 2 is cancelled."
    cancel = {
        "type": "cancellation",
        "assessment_name": "Midterm 2",
        "assessment_type": "exam",
        "date_text": None,
        "old_date_text": None,
        "new_datetime_guess": None,
        "quote": quote,
        "certainty": 0.95,
    }
    out = run(ext(cancel), ann(f"Hello.\n\n{quote}"), _undated_midterm())
    assert out.decision is Decision.ACT
    assert out.facts[0].kind == "cancellation" and out.facts[0].old_due is None


def test_a_generic_name_can_reach_an_undated_exam():
    # "the exam" with only an undated exam on file: still one candidate, so it is not ambiguous
    items = tuple(a for a in ASSESSMENTS if a.type not in ("exam", "final")) + (
        undated("e1", "Midterm 2", "exam"),
    )
    ctx = replace(CONTEXT, assessments=items)
    out = run(ext(change(assessment_name="the exam")), ann(BODY, posted=POSTED), ctx)
    assert out.decision in (Decision.ACT, Decision.ASK)  # never a crash or a MALFORMED hold
    assert R.MALFORMED_EXTRACTION not in out.reasons


def test_a_non_datetime_due_date_is_still_malformed():
    bad = replace(ASSESSMENTS[0], due_at="2026-10-14")  # type: ignore[arg-type]
    out = run(ext(change()), context=replace(CONTEXT, assessments=ASSESSMENTS + (bad,)))
    assert out.decision is Decision.HOLD
    assert out.reasons == (R.MALFORMED_EXTRACTION,)
