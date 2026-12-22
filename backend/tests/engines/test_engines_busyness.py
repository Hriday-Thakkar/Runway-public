"""Tests for app.engines.busyness.

Demo weeks Nov 30, Dec 7 and Dec 14 are rebuilt from design/data/demo-data.json. Nov 16 and
Nov 23 have only scores in the demo data, so their inputs below are synthetic (documented in
README_grades_busyness.md). The demo has no calendar events or planned hours for Dec 7 and
Dec 14, so those weeks are rebuilt from assessments alone.
"""

import json
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from app.engines.busyness import (
    TYPE_WEIGHTS,
    Assessment,
    AssessmentType,
    CalendarEvent,
    OverlapWord,
    band,
    day_overlap,
    event_hours,
    overlap_word,
    week_busyness,
    week_score,
)

DEMO = json.loads(
    (Path(__file__).resolve().parents[3] / "design" / "data" / "demo-data.json").read_text()
)
DEMO_ASSESSMENTS = [
    Assessment(datetime.fromisoformat(a["due"]), a["type"]) for a in DEMO["assessments"]
]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
NOV30 = date(2026, 11, 30)


def demo_events():
    out = []
    for e in DEMO["thisWeek"]["calendar"]:
        day = datetime.combine(NOV30 + timedelta(days=DAYS.index(e["day"])), time.min)
        out.append(
            CalendarEvent(day + timedelta(hours=e["start"]), day + timedelta(hours=e["end"]))
        )
    return out


def test_demo_week_nov30_is_59():
    planned = DEMO["thisWeek"]["totalHours"]
    assert event_hours(demo_events(), NOV30) == 15.0
    assert week_score(NOV30, DEMO_ASSESSMENTS, demo_events(), planned) == 59


def test_demo_week_dec7_is_65():
    assert week_score(date(2026, 12, 7), DEMO_ASSESSMENTS, [], 0) == 65


def test_demo_week_dec14_is_100():
    assert week_score(date(2026, 12, 14), DEMO_ASSESSMENTS, [], 0) == 100


def test_demo_weeks_match_demo_bands():
    for row in DEMO["busyness"][2:]:
        start = date.fromisoformat(row["week"])
        events = demo_events() if start == NOV30 else []
        planned = DEMO["thisWeek"]["totalHours"] if start == NOV30 else 0
        summary = week_busyness(start, DEMO_ASSESSMENTS, events, planned)
        assert summary.score == row["score"]
        assert summary.band == row["band"]
        assert summary.exams == row["exams"]


def at(d, hour, length):
    start = datetime.combine(d, time.min) + timedelta(hours=hour)
    return CalendarEvent(start, start + timedelta(hours=length))


def test_synthetic_nov16_is_46():
    wk = date(2026, 11, 16)
    assessments = [Assessment(date(2026, 11, 18), "quiz"), Assessment(date(2026, 11, 20), "essay")]
    events = [at(date(2026, 11, 17), 17, 6), at(date(2026, 11, 19), 17, 6)]  # 12 h
    assert week_score(wk, assessments, events, 20) == 46
    assert band(46) == "Normal"


def test_synthetic_nov23_is_22():
    wk = date(2026, 11, 23)
    assessments = [Assessment(date(2026, 11, 24), "quiz")]
    events = [at(date(2026, 11, 25), 10, 5)]  # 5 h
    assert week_score(wk, assessments, events, 12) == 22
    assert band(22) == "Light"


@pytest.mark.parametrize(
    ("score", "name"),
    [
        (0, "Light"),
        (34, "Light"),
        (35, "Normal"),
        (59, "Normal"),
        (60, "Heavy"),
        (79, "Heavy"),
        (80, "Crunch"),
        (100, "Crunch"),
        (101, "Crunch"),
        (10_000, "Crunch"),
        (-5, "Light"),
        (float("inf"), "Crunch"),
    ],
)
def test_band_edges(score, name):
    assert band(score) == name


def test_band_rejects_nan():
    with pytest.raises(ValueError):
        band(float("nan"))


@pytest.mark.parametrize(
    ("count", "word"),
    [
        (0, OverlapWord.CALM),
        (2, OverlapWord.CALM),
        (3, OverlapWord.BUSY),
        (4, OverlapWord.BUSY),
        (5, OverlapWord.OVERLAP),
        (9, OverlapWord.OVERLAP),
    ],
)
def test_overlap_words(count, word):
    assert overlap_word(count) == word


def test_overlap_rejects_negative():
    with pytest.raises(ValueError):
        overlap_word(-1)


def test_day_overlap_counts_assessments_events_and_blocks():
    d = date(2026, 12, 8)
    assessments = [Assessment(d, "project"), Assessment(date(2026, 12, 9), "quiz")]
    events = [at(d, 9, 1), at(d, 13, 2)]
    assert day_overlap(date(2026, 12, 20), assessments, events) == OverlapWord.CALM  # 0 items
    assert day_overlap(date(2026, 12, 9), assessments, events) == OverlapWord.CALM  # 1 item
    assert day_overlap(d, assessments, events) == OverlapWord.BUSY  # 1 due + 2 events = 3
    assert day_overlap(d, assessments, events, planned_blocks=1) == OverlapWord.BUSY  # 4
    assert day_overlap(d, assessments, events, planned_blocks=2) == OverlapWord.OVERLAP  # 5


def test_event_crossing_midnight_counts_on_both_days():
    d = date(2026, 12, 8)
    overnight = [at(d, 22, 4)]
    assert day_overlap(d, [], overnight * 3) == OverlapWord.BUSY
    assert day_overlap(d + timedelta(days=1), [], overnight * 5) == OverlapWord.OVERLAP


def test_event_hours_clipped_to_week_and_ignores_reversed():
    wk = date(2026, 12, 7)
    before = CalendarEvent(datetime(2026, 12, 6, 22), datetime(2026, 12, 7, 2))  # 2 h inside
    after = CalendarEvent(datetime(2026, 12, 13, 23), datetime(2026, 12, 14, 3))  # 1 h inside
    reversed_ = CalendarEvent(datetime(2026, 12, 8, 12), datetime(2026, 12, 8, 10))
    assert event_hours([before, after, reversed_], wk) == 3.0


def test_assessment_week_window_is_half_open():
    wk = date(2026, 12, 7)
    inside = Assessment(date(2026, 12, 13), "quiz")
    outside = Assessment(date(2026, 12, 14), "quiz")
    assert week_score(wk, [inside], [], 0) == 6
    assert week_score(wk, [outside], [], 0) == 0


def test_unknown_type_and_bad_hours_raise():
    wk = date(2026, 12, 7)
    with pytest.raises(ValueError):
        week_score(wk, [Assessment(wk, "homework")], [], 0)
    for bad in (-1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            week_score(wk, [], [], bad)


def test_type_weights_strictly_increase():
    order = ["quiz", "essay", "project", "exam", "final"]
    weights = [TYPE_WEIGHTS[AssessmentType(t)] for t in order]
    assert weights == sorted(set(weights)) and weights[0] > 0
    wk = date(2026, 12, 7)
    scores = [week_score(wk, [Assessment(wk, t)], [], 0) for t in order]
    assert scores == sorted(scores) and scores[0] < scores[-1]


def test_tz_aware_events_are_read_as_local_wall_clock():
    from datetime import UTC

    wk = date(2026, 12, 7)
    aware = CalendarEvent(
        datetime(2026, 12, 8, 9, tzinfo=UTC), datetime(2026, 12, 8, 11, tzinfo=UTC)
    )
    assert event_hours([aware], wk) == 2.0


KINDS = [t.value for t in AssessmentType]


def random_inputs(rng):
    wk = date(2026, 12, 7)
    assessments = [
        Assessment(wk + timedelta(days=rng.randint(-3, 10)), rng.choice(KINDS))
        for _ in range(rng.randint(0, 12))
    ]
    events = []
    for _ in range(rng.randint(0, 10)):
        start = datetime.combine(wk, time.min) + timedelta(hours=rng.uniform(-24, 180))
        events.append(CalendarEvent(start, start + timedelta(hours=rng.uniform(0, 8))))
    return wk, assessments, events, rng.uniform(0, 80)


def test_random_inputs_are_bounded_deterministic_and_monotonic():
    rng = random.Random(639)
    for _ in range(300):
        wk, assessments, events, planned = random_inputs(rng)
        score = week_score(wk, assessments, events, planned)
        assert 0 <= score <= 100
        assert score == week_score(wk, list(assessments), list(events), planned)
        assert band(score) in {"Light", "Normal", "Heavy", "Crunch"}

        extra = Assessment(wk + timedelta(days=rng.randint(0, 6)), rng.choice(KINDS))
        assert week_score(wk, [*assessments, extra], events, planned) >= score

        more_planned = planned + rng.uniform(0, 10)
        assert week_score(wk, assessments, events, more_planned) >= score

        start = datetime.combine(wk, time.min) + timedelta(hours=rng.uniform(0, 150))
        longer = CalendarEvent(start, start + timedelta(hours=rng.uniform(0, 8)))
        assert week_score(wk, assessments, [*events, longer], planned) >= score


def test_heavier_type_never_scores_lower_in_random_weeks():
    rng = random.Random(7)
    order = ["quiz", "essay", "project", "exam", "final"]
    for _ in range(200):
        wk, assessments, events, planned = random_inputs(rng)
        day = wk + timedelta(days=rng.randint(0, 6))
        scores = [
            week_score(wk, [*assessments, Assessment(day, t)], events, planned) for t in order
        ]
        assert scores == sorted(scores)


WK = date(2026, 12, 7)


def mk(*kinds):
    return [Assessment(WK, k) for k in kinds]


@pytest.mark.parametrize(
    ("kinds", "planned", "raw", "expected"),
    [
        ((), 0.625, 0.5, 1),  # banker rounding would give 0
        (("exam", "essay"), 0.625, 34.5, 35),  # banker rounding would give 34
        (("final", "exam"), 5.625, 58.5, 59),  # banker rounding would give 58
        (("final", "exam", "project"), 9.375, 78.5, 79),  # banker rounding would give 78
        (("final", "exam", "project"), 10.5, 79.4, 79),
        (("final", "exam", "project"), 10.625, 79.5, 80),
        (("final", "exam", "project"), 10.75, 79.6, 80),
        (("final", "exam", "project"), 11.25, 80.0, 80),
        (("final", "exam", "project"), 11.75, 80.4, 80),
        (("final", "exam", "project"), 13.0, 81.4, 81),
        (("final", "final", "final", "final"), 0.625, 120.5, 100),
    ],
)
def test_half_up_rounding_and_crunch_cutoff(kinds, planned, raw, expected):
    score = week_score(WK, mk(*kinds), [], planned)
    assert score == expected, f"raw {raw}"
    assert (band(score) == "Crunch") == (score >= 80)


def test_crunch_starts_exactly_at_80_and_heavy_below():
    on_edge = week_score(WK, mk("final", "exam", "project"), [], 11.25)  # raw 80.0
    below = week_score(WK, mk("final", "exam", "project"), [], 10.5)  # raw 79.4
    assert (on_edge, band(on_edge)) == (80, "Crunch")
    assert (below, band(below)) == (79, "Heavy")


def test_band_rounds_half_up_not_to_even():
    assert band(34.5) == "Normal"  # 34.5 -> 35
    assert band(34.4) == "Light"
    assert band(59.5) == "Heavy"
    assert band(59.4) == "Normal"
    assert band(79.5) == "Crunch"
    assert band(79.4) == "Heavy"


def test_pin_each_weight_and_constant():
    from app.engines import busyness as b

    assert {k.value: v for k, v in TYPE_WEIGHTS.items()} == {
        "quiz": 6.0,
        "essay": 10.0,
        "project": 17.0,
        "exam": 24.0,
        "final": 30.0,
    }
    assert b.EVENT_POINTS_PER_HOUR == 1.2
    assert b.PLANNED_POINTS_PER_HOUR == 0.8
    for kind, weight in [("quiz", 6), ("essay", 10), ("project", 17), ("exam", 24), ("final", 30)]:
        assert week_score(WK, mk(kind), [], 0) == weight
    assert week_score(WK, [], [at(WK, 9, 10)], 0) == 12  # 10 h of events
    assert week_score(WK, [], [], 10) == 8  # 10 planned hours
    assert week_score(WK, [], [at(WK, 9, 5)], 0) == 6


def test_dec7_is_65_only_without_planned_hours_or_events():
    dec7 = date(2026, 12, 7)
    assert week_score(dec7, DEMO_ASSESSMENTS, [], 0) == 65
    assert week_score(dec7, DEMO_ASSESSMENTS, [], 10) == 73  # planned hours add 0.8 each
    assert week_score(dec7, DEMO_ASSESSMENTS, [at(dec7, 9, 5)], 0) == 71  # events add 1.2 each


@pytest.mark.parametrize("bad", [2.5, True, False, -1, "3", None, float("nan")])
def test_planned_blocks_must_be_non_negative_int(bad):
    with pytest.raises(ValueError):
        day_overlap(WK, [], [], planned_blocks=bad)


@pytest.mark.parametrize("bad", [True, False, "3", None, -2.5, float("inf"), float("nan")])
def test_planned_hours_validation(bad):
    with pytest.raises(ValueError):
        week_score(WK, [], [], bad)


def test_bad_dates_and_types_raise_value_error():
    with pytest.raises(ValueError):
        week_score("2026-12-07", [], [], 0)
    with pytest.raises(ValueError):
        week_score(WK, [Assessment("2026-12-08", "quiz")], [], 0)
    with pytest.raises(ValueError):
        week_score(WK, [Assessment(WK, True)], [], 0)
    with pytest.raises(ValueError):
        week_score(WK, [], [CalendarEvent("2026-12-08T09:00", "2026-12-08T10:00")], 0)
    with pytest.raises(ValueError):
        day_overlap("2026-12-08", [], [])


@pytest.mark.parametrize("bad", [True, "3", None, 2.5, -1])
def test_overlap_word_rejects_non_int(bad):
    with pytest.raises(ValueError):
        overlap_word(bad)
