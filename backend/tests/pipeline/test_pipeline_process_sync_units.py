"""Plain-function tests: time zones, card wording and the database-to-AI context."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.ai.contracts import ReasonCode
from app.engines.plandiff import diff
from app.engines.planner import build_plan
from app.engines.plantypes import Assessment as PlanAssessment
from app.models import Announcement, Assessment, Course
from app.pipeline import cards
from app.pipeline.context import (
    NO_TERM_WINDOW,
    announcement_input,
    course_context,
    course_display_name,
)
from app.pipeline.timeutil import (
    DEFAULT_ZONE,
    from_naive_local,
    to_local,
    to_naive_local,
    zone_for,
)

CHI = ZoneInfo("America/Chicago")
LA = ZoneInfo("America/Los_Angeles")


# --- time zones -------------------------------------------------------------------------------


def test_a_december_time_in_chicago_is_six_hours_behind_utc():
    assert from_naive_local(datetime(2026, 12, 11, 11, 0), CHI) == datetime(
        2026, 12, 11, 17, 0, tzinfo=UTC
    )
    assert to_naive_local(datetime(2026, 12, 11, 17, 0, tzinfo=UTC), CHI) == datetime(
        2026, 12, 11, 11, 0
    )


def test_a_september_time_in_chicago_is_five_hours_behind_utc():
    """Daylight time: 11:59 pm is 04:59 UTC the next day (the survey's `T04:59:00Z`)."""
    assert from_naive_local(datetime(2026, 9, 14, 23, 59), CHI) == datetime(
        2026, 9, 15, 4, 59, tzinfo=UTC
    )


def test_the_day_daylight_time_ends_is_read_correctly_on_both_sides():
    # Sun Nov 1 2026: clocks go back at 2:00 am (CDT to CST).
    assert from_naive_local(datetime(2026, 11, 1, 0, 30), CHI) == datetime(
        2026, 11, 1, 5, 30, tzinfo=UTC
    )
    assert from_naive_local(datetime(2026, 11, 1, 3, 0), CHI) == datetime(
        2026, 11, 1, 9, 0, tzinfo=UTC
    )
    # 1:30 am happens twice; the first one (CDT, UTC-5) is used
    assert from_naive_local(datetime(2026, 11, 1, 1, 30), CHI) == datetime(
        2026, 11, 1, 6, 30, tzinfo=UTC
    )


def test_a_time_that_does_not_exist_is_read_as_the_instant_after_the_gap():
    # Sun Mar 8 2026: 2:00 am jumps to 3:00 am; 2:30 am never happens.
    got = from_naive_local(datetime(2026, 3, 8, 2, 30), CHI)
    assert got == datetime(2026, 3, 8, 8, 30, tzinfo=UTC)  # 3:30 am CDT
    assert to_naive_local(got, CHI) == datetime(2026, 3, 8, 3, 30)


@pytest.mark.parametrize("zone", [CHI, LA, ZoneInfo("Asia/Kolkata"), ZoneInfo("Pacific/Auckland")])
@pytest.mark.parametrize("day", [datetime(2026, 1, 15, 9, 0), datetime(2026, 7, 15, 18, 45)])
def test_local_to_utc_and_back_round_trips_outside_the_gaps(zone, day):
    assert to_naive_local(from_naive_local(day, zone), zone) == day


def test_the_conversion_only_accepts_the_right_kind_of_datetime():
    with pytest.raises(ValueError):
        from_naive_local(datetime(2026, 12, 11, 11, 0, tzinfo=UTC), CHI)
    # a naive value from the database is read as UTC
    assert to_local(datetime(2026, 12, 11, 17, 0), CHI) == datetime(2026, 12, 11, 11, 0, tzinfo=CHI)


@pytest.mark.parametrize(
    "name", [None, "", "Mars/Olympus", "../../etc/passwd", "x" * 400, "UTC+25"]
)
def test_a_bad_zone_name_falls_back_to_the_default(name):
    assert zone_for(name).key == DEFAULT_ZONE


def test_a_real_zone_name_is_used():
    assert zone_for("America/Los_Angeles").key == "America/Los_Angeles"


# --- card wording -------------------------------------------------------------------------------


def test_titles_and_effects_for_a_moved_date():
    old, new = datetime(2026, 12, 9, 11, 0), datetime(2026, 12, 11, 11, 0)
    assert cards.move_title("Midterm 2", old, new) == "Midterm 2 moved: Wed Dec 9 → Fri Dec 11"
    assert cards.date_effects("exam", old, new) == ["Exam date: Dec 9 → Dec 11"]
    assert cards.date_effects("quiz", old, new) == ["Quiz date: Dec 9 → Dec 11"]
    assert cards.date_effects("essay", old, new) == ["Due date: Dec 9 → Dec 11"]


def test_effects_when_only_the_time_or_both_change_or_there_was_no_date():
    assert cards.date_effects("exam", datetime(2026, 12, 9, 11), datetime(2026, 12, 9, 14, 30)) == [
        "Exam date: 11:00 am → 2:30 pm"
    ]
    assert cards.date_effects(
        "exam", datetime(2026, 12, 9, 11), datetime(2026, 12, 11, 14, 30)
    ) == [
        "Exam date: Dec 9 → Dec 11",
        "Time: 11:00 am → 2:30 pm",
    ]
    assert (
        cards.move_title("Midterm 2", None, datetime(2026, 12, 11, 11))
        == "Midterm 2 set for Fri Dec 11"
    )
    assert cards.date_effects("exam", None, datetime(2026, 12, 11, 0, 5)) == [
        "Exam date: Dec 11, 12:05 am"
    ]


def test_cancellation_wording():
    assert cards.cancel_title("Midterm 2") == "Midterm 2 cancelled"
    assert cards.cancel_effects("exam", datetime(2026, 12, 9, 11)) == [
        "Exam date: cancelled (was Dec 9)"
    ]
    assert cards.cancel_effects("exam", None) == ["Exam date: cancelled"]


def test_clock_words():
    assert cards.clock(datetime(2026, 1, 1, 0, 0)) == "12:00 am"
    assert cards.clock(datetime(2026, 1, 1, 12, 0)) == "12:00 pm"
    assert cards.clock(datetime(2026, 1, 1, 23, 59)) == "11:59 pm"


def test_plan_effect_and_labels():
    assert cards.plan_effect(14, 15) == "Plan: v14 → v15"
    assert cards.plan_effect(14, None) == "Plan: unchanged"
    assert cards.plan_effect(None, 1) == "Plan: unchanged"
    assert (
        cards.question_title("Quiz 8", datetime(2026, 12, 10, 23, 59))
        == "Is Quiz 8 moving to Thu Dec 10?"
    )
    assert (
        cards.source_label("Prof. Dana Lee", "STAT 301")
        == "Prof. Dana Lee · STAT 301 · Canvas announcement"
    )
    assert cards.source_label(None, "STAT 301") == "STAT 301 · Canvas announcement"
    assert cards.source_label("", "STAT 301") == "STAT 301 · Canvas announcement"
    assert cards.source_ref(301) == "src_ann301"
    assert cards.held_title("COMP SCI 400") == "COMP SCI 400 announcement held for review"


def test_held_text_depends_on_why_it_was_held():
    R = ReasonCode
    assert cards.held_text((R.INSTRUCTION_LIKE_TEXT,)) == cards.HELD_INSTRUCTIONS
    assert cards.held_text((R.MODEL_FLAGGED_INSTRUCTIONS, R.NO_CHANGE)) == cards.HELD_INSTRUCTIONS
    assert cards.held_text((R.UNUSUAL_CHARACTERS,)) == cards.HELD_CHARACTERS
    assert cards.held_text((R.MALFORMED_EXTRACTION,)) == cards.HELD_UNREADABLE
    assert cards.held_text(()) == cards.HELD_UNREADABLE
    assert cards.held_reason((R.INSTRUCTION_LIKE_TEXT, R.MODEL_FLAGGED_INSTRUCTIONS)) == (
        "instruction_like_text,model_flagged_instructions"
    )
    assert len(cards.held_reason(tuple(R)) * 5) > 255 and len(cards.held_reason(tuple(R))) <= 255


def _plan(label="On track", due_days=5):
    now = datetime(2026, 11, 30, 9, 12, tzinfo=CHI)
    items = [
        PlanAssessment(
            id="1",
            class_key="STAT",
            title="Midterm 2",
            kind="exam",
            due=now + timedelta(days=due_days),
        ),
        PlanAssessment(
            id="2", class_key="ECON", title="Quiz 8", kind="quiz", due=now + timedelta(days=3)
        ),
    ]
    return build_plan(assessments=items, labels={"STAT": label}, now=now)


def test_the_changed_sentence_counts_blocks_per_class_and_never_names_text():
    same = diff(_plan(), _plan())
    assert same.is_empty and cards.plan_changed_text(same) == cards.NO_PLAN_CHANGE
    moved = diff(_plan(due_days=5), _plan(due_days=7))
    text = cards.plan_changed_text(moved)
    assert text.endswith(".") and "STAT" in text and "ECON" not in text
    assert "study block" in text
    bigger = diff(_plan("Strong"), _plan("Needs attention"))
    assert cards.plan_changed_text(bigger)  # something moved or was added


# --- the context the verifier sees --------------------------------------------------------------


def _course(**kw):
    base = dict(
        id=1,
        user_id=1,
        canvas_course_id=1,
        key="STAT",
        code="STAT 301",
        name="Intro to Statistical Methods",
        color_key="class-stat",
        term_start=date(2026, 9, 2),
        term_end=date(2026, 12, 18),
    )
    base.update(kw)
    return Course(**base)


def _assessment(
    id_, name="Midterm 2", due=datetime(2026, 12, 9, 17, 0, tzinfo=UTC), status="Not started"
):
    return Assessment(
        id=id_,
        user_id=1,
        course_id=1,
        canvas_id=id_,
        name=name,
        type="exam",
        due_at=due,
        status=status,
    )


def _announcement(**kw):
    base = dict(
        id=5,
        user_id=1,
        course_id=1,
        canvas_id=305,
        title="T",
        body="B",
        author="Prof. Dana Lee",
        posted_at=datetime(2026, 11, 30, 15, 2, tzinfo=UTC),
    )
    base.update(kw)
    return Announcement(**base)


def test_the_announcement_is_given_in_local_time():
    data = announcement_input(_announcement(), _course(), CHI)
    assert data.posted_at == datetime(2026, 11, 30, 9, 2)
    assert data.posted_at.tzinfo is None
    assert (data.id, data.course_key, data.author, data.title, data.body) == (
        "5",
        "STAT",
        "Prof. Dana Lee",
        "T",
        "B",
    )


def test_the_course_name_starts_with_its_code_once():
    assert course_display_name(_course()) == "STAT 301 Intro to Statistical Methods"
    assert course_display_name(_course(name="STAT 301 Intro")) == "STAT 301 Intro"
    assert course_display_name(_course(name="stat 301 intro")) == "stat 301 intro"
    assert course_display_name(_course(name="")) == "STAT 301"


def test_the_context_keeps_undated_assessments_and_drops_cancelled_ones():
    data = announcement_input(_announcement(), _course(), CHI)
    items = [
        _assessment(1),
        _assessment(2, "Reading", due=None),
        _assessment(3, "Quiz 9", status="Cancelled"),
    ]
    ctx = course_context(_course(), items, data, CHI)
    assert [(a.id, a.name, a.due_at) for a in ctx.assessments] == [
        ("1", "Midterm 2", datetime(2026, 12, 9, 11, 0)),
        ("2", "Reading", None),
    ]
    assert ctx.course_name == "STAT 301 Intro to Statistical Methods"
    assert (ctx.term_start, ctx.term_end) == (date(2026, 9, 2), date(2026, 12, 18))


def test_a_course_without_term_dates_accepts_a_window_around_the_post():
    data = announcement_input(_announcement(), _course(term_start=None, term_end=None), CHI)
    ctx = course_context(_course(term_start=None, term_end=None), [], data, CHI)
    assert ctx.term_start == date(2026, 11, 30) - NO_TERM_WINDOW
    assert ctx.term_end == date(2026, 11, 30) + NO_TERM_WINDOW


def test_the_students_zone_decides_the_local_date_of_a_post_near_midnight():
    late = _announcement(
        posted_at=datetime(2026, 12, 1, 4, 30, tzinfo=UTC)
    )  # 10:30 pm Nov 30 in Chicago
    assert announcement_input(late, _course(), CHI).posted_at == datetime(2026, 11, 30, 22, 30)
    assert announcement_input(late, _course(), ZoneInfo("Asia/Tokyo")).posted_at == datetime(
        2026, 12, 1, 13, 30
    )
