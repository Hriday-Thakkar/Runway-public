"""The date resolver recomputes due dates from the announcement's own words."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.ai import dates
from app.ai.dates import (
    ERR_AMBIGUOUS_RELATIVE,
    ERR_AMBIGUOUS_TIME,
    ERR_EMPTY,
    ERR_INVALID,
    ERR_MACHINE_FORMAT,
    ERR_MULTIPLE_DATES,
    ERR_MULTIPLE_TIMES,
    ERR_NEEDS_OLD_DUE,
    ERR_NO_DATE,
    ERR_NO_TIME,
    ERR_TOO_LONG,
    ERR_WEEKDAY_MISMATCH,
    parse_guess,
    resolve_date_text,
)

MON = datetime(2026, 11, 30, 9, 0)  # Monday Nov 30 2026
WED = datetime(2026, 12, 2, 14, 0)
THU = datetime(2026, 12, 3, 9, 0)
SAT = datetime(2026, 12, 5, 9, 0)
OLD = datetime(2026, 12, 9, 11, 0)  # an assessment due Wed Dec 9 at 11:00


def D(*args: int) -> datetime:
    return datetime(*args)


OK_CASES = [
    # explicit dates, every format the eval uses
    ("Friday, December 11, same time (11:00 am)", MON, OLD, D(2026, 12, 11, 11, 0)),
    ("December 11 at 11:00 am", MON, None, D(2026, 12, 11, 11, 0)),
    ("Dec. 11th at 7:15 pm", MON, None, D(2026, 12, 11, 19, 15)),
    ("11 December at noon", MON, None, D(2026, 12, 11, 12, 0)),
    ("15 December at 23:59", MON, None, D(2026, 12, 15, 23, 59)),
    ("15th of December 2026, 5pm", MON, None, D(2026, 12, 15, 17, 0)),
    ("12/11 at 11:59pm", MON, None, D(2026, 12, 11, 23, 59)),
    ("12/11/26 at 11:59 p.m.", MON, None, D(2026, 12, 11, 23, 59)),
    ("12/11/2026 at 9 AM", MON, None, D(2026, 12, 11, 9, 0)),
    ("Fri 12-11 by 11:59 PM", MON, None, D(2026, 12, 11, 23, 59)),
    ("Mon 12-7 by 11:59 PM", D(2026, 12, 1, 9, 30), None, D(2026, 12, 7, 23, 59)),
    ("2026-12-11 at 5:00 pm", MON, None, D(2026, 12, 11, 17, 0)),
    ("2026-12-11 17:00", MON, None, D(2026, 12, 11, 17, 0)),
    ("FRIDAY,   DECEMBER   11  AT  11:00  AM", MON, None, D(2026, 12, 11, 11, 0)),
    ("friday, december 11 at 11:00 am", MON, None, D(2026, 12, 11, 11, 0)),
    ("Friday,&nbsp;December&nbsp;11</em> at <b>7:30&nbsp;pm", MON, None, D(2026, 12, 11, 19, 30)),
    ("Friday, December 11 at 12:00 am", MON, None, D(2026, 12, 11, 0, 0)),
    ("Friday, December 11 at 12 pm", MON, None, D(2026, 12, 11, 12, 0)),
    ("Friday, December 11 at 07:45", MON, None, D(2026, 12, 11, 7, 45)),
    ("December 11, 2025 at 11:00 am", MON, None, D(2025, 12, 11, 11, 0)),
    ("Friday, January 8, 2027 at 5:00 pm", MON, None, D(2027, 1, 8, 17, 0)),
    # same time / no time on a date change keeps the old time of day
    ("Friday, December 11, same time", MON, OLD, D(2026, 12, 11, 11, 0)),
    ("Friday, December 11", MON, OLD, D(2026, 12, 11, 11, 0)),
    ("12/4 ,  same time (11:59pm)", MON, D(2026, 12, 3, 23, 59), D(2026, 12, 4, 23, 59)),
    ("Friday, December 11 at the usual time", MON, OLD, D(2026, 12, 11, 11, 0)),
    # the short "11:59p" / "9:30a" (S6 blind ann-301)
    ("this Friday at 11:59p", MON, None, D(2026, 12, 4, 23, 59)),
    ("Friday, December 11 at 9:30a", MON, None, D(2026, 12, 11, 9, 30)),
    # old-date phrases are ignored
    ("Wednesday, December 9, now at 1:20 pm instead of 11:00 am", MON, OLD, D(2026, 12, 9, 13, 20)),
    ("Sunday, December 13 at 11:59 pm instead of Friday", MON, None, D(2026, 12, 13, 23, 59)),
    ("from Wednesday Dec 9 to Friday, December 11", MON, OLD, D(2026, 12, 11, 11, 0)),
    ("Thursday, December 3 at 11:59 pm (was Wednesday)", MON, None, D(2026, 12, 3, 23, 59)),
    ("15 December at 23:59 (was 13 December)", MON, None, D(2026, 12, 15, 23, 59)),
    ("Thursday instead of Friday this week, still at 5:00 pm", MON, None, D(2026, 12, 3, 17, 0)),
    # relative dates
    ("this Friday", MON, D(2026, 12, 3, 23, 59), D(2026, 12, 4, 23, 59)),
    ("this Monday at 9 am", MON, None, D(2026, 11, 30, 9, 0)),
    ("next Wednesday at noon", THU, None, D(2026, 12, 9, 12, 0)),
    ("next Monday at 5 pm", SAT, None, D(2026, 12, 7, 17, 0)),
    ("Wednesday of next week at noon", MON, None, D(2026, 12, 9, 12, 0)),
    ("next week Wednesday at noon", MON, None, D(2026, 12, 9, 12, 0)),
    ("Thursday this week at 5 pm", MON, None, D(2026, 12, 3, 17, 0)),
    ("Thursday at 5 pm", MON, None, D(2026, 12, 3, 17, 0)),
    ("tomorrow at 7:15 pm", MON, None, D(2026, 12, 1, 19, 15)),
    ("today at 11:59 pm", MON, None, D(2026, 11, 30, 23, 59)),
    ("tonight at 11:59 pm", MON, None, D(2026, 11, 30, 23, 59)),
    ("the day after tomorrow at noon", MON, None, D(2026, 12, 2, 12, 0)),
    ("one week from today, at the usual 11:59 pm", WED, None, D(2026, 12, 9, 23, 59)),
    ("a week from Monday at 9 am", WED, None, D(2026, 12, 14, 9, 0)),
    ("two weeks from tomorrow at noon", MON, None, D(2026, 12, 15, 12, 0)),
    ("in 3 days at noon", MON, None, D(2026, 12, 3, 12, 0)),
    ("5 days from now at noon", MON, None, D(2026, 12, 5, 12, 0)),
    # shifts of the old due date
    ("extended by 24 hours", WED, D(2026, 12, 4, 23, 59), D(2026, 12, 5, 23, 59)),
    ("extended by 48 hours", MON, D(2026, 12, 8, 22, 0), D(2026, 12, 10, 22, 0)),
    ("pushed back a week", MON, OLD, D(2026, 12, 16, 11, 0)),
    ("moved back by 2 days", MON, OLD, D(2026, 12, 11, 11, 0)),
    ("a day later", MON, OLD, D(2026, 12, 10, 11, 0)),
    ("one week earlier", MON, OLD, D(2026, 12, 2, 11, 0)),
    # leap day and year boundary
    ("February 29 at noon", D(2028, 2, 20, 9, 0), None, D(2028, 2, 29, 12, 0)),
    ("January 4 at noon", D(2026, 12, 30, 9, 0), None, D(2027, 1, 4, 12, 0)),
    ("Friday, January 1 at noon", D(2026, 12, 28, 9, 0), None, D(2027, 1, 1, 12, 0)),
    ("next Monday at noon", D(2026, 12, 31, 9, 0), None, D(2027, 1, 4, 12, 0)),
    ("tomorrow at noon", D(2026, 12, 31, 9, 0), None, D(2027, 1, 1, 12, 0)),
    ("December 30 at noon", D(2027, 1, 2, 9, 0), None, D(2026, 12, 30, 12, 0)),
]


@pytest.mark.parametrize(("text", "posted", "old", "expected"), OK_CASES)
def test_resolves(text, posted, old, expected):
    result = resolve_date_text(text, posted, old)
    assert result.error is None, result.error
    assert result.value == expected
    assert result.ok


ERROR_CASES = [
    ("", MON, None, ERR_EMPTY),
    ("   ", MON, None, ERR_EMPTY),
    ("x" * 301, MON, None, ERR_TOO_LONG),
    ("soon", MON, OLD, ERR_NO_DATE),
    ("after the break", MON, OLD, ERR_NO_DATE),
    ("end of day", MON, OLD, ERR_NO_DATE),
    ("week 14", MON, OLD, ERR_NO_DATE),
    ("next Wednesday", MON, OLD, ERR_AMBIGUOUS_RELATIVE),  # this week or next? (eval ann-006)
    ("Monday", MON, OLD, ERR_AMBIGUOUS_RELATIVE),  # today or in a week?
    ("this Monday", SAT, OLD, ERR_AMBIGUOUS_RELATIVE),  # already past this week
    ("Thursday this week", SAT, OLD, ERR_AMBIGUOUS_RELATIVE),
    ("Friday, December 10, same time", MON, OLD, ERR_WEEKDAY_MISMATCH),  # Dec 10 is a Thursday
    ("Fri 12-10", MON, OLD, ERR_WEEKDAY_MISMATCH),
    ("Monday, Dec 7 and is due Tuesday, Dec 8", MON, OLD, ERR_MULTIPLE_DATES),
    ("Thursday or Friday", MON, OLD, ERR_MULTIPLE_DATES),
    ("Friday, December 11 at 1 pm or 3 pm", MON, None, ERR_MULTIPLE_TIMES),
    ("Friday, December 11, same time (2:00 pm)", MON, OLD, ERR_MULTIPLE_TIMES),
    ("Friday, December 11 at 5", MON, None, ERR_AMBIGUOUS_TIME),
    ("Friday, December 11 at 11:59", MON, None, ERR_AMBIGUOUS_TIME),
    ("Friday, December 11 at 5p", MON, None, ERR_AMBIGUOUS_TIME),  # short form needs minutes
    ("Friday, December 11 at midnight", MON, None, ERR_AMBIGUOUS_TIME),  # 00:00 or 23:59
    ("Thursday, December 10 at Midnight", MON, None, ERR_AMBIGUOUS_TIME),
    ("midnight on Friday, December 11", MON, None, ERR_AMBIGUOUS_TIME),
    ("Friday, December 11 at 12 midnight", MON, None, ERR_AMBIGUOUS_TIME),
    ("Friday, December 11", MON, None, ERR_NO_TIME),  # new assessment: no old time to keep
    ("extended by 24 hours", MON, None, ERR_NEEDS_OLD_DUE),
    ("February 30 at noon", MON, None, ERR_INVALID),
    ("February 29, 2027 at noon", MON, None, ERR_INVALID),
    ("February 29 at noon", D(2027, 2, 20, 9, 0), None, ERR_INVALID),
    ("Friday, December 11 at 13:75", MON, None, ERR_INVALID),
    ("2026-12-01T08:00", MON, None, ERR_MACHINE_FORMAT),
    ("2026-13-01 at noon", MON, None, ERR_INVALID),
]


@pytest.mark.parametrize(("text", "posted", "old", "code"), ERROR_CASES)
def test_refuses(text, posted, old, code):
    result = resolve_date_text(text, posted, old)
    assert result.error == code
    assert not result.ok


def test_weekday_mismatch_still_reports_the_day():
    result = resolve_date_text("Friday, December 10", MON, OLD)
    assert result.day is not None and result.day.isoformat() == "2026-12-10"
    assert result.value is None


def test_same_time_records_its_source():
    assert resolve_date_text("Friday, December 11", MON, OLD).time_from_old
    assert not resolve_date_text("Friday, December 11 at 2 pm", MON, OLD).time_from_old


@pytest.mark.parametrize("bad", [None, 12, b"Friday", ["Friday"], 3.5])
def test_non_text_never_raises(bad):
    assert resolve_date_text(bad, MON, OLD).error == ERR_EMPTY


def test_bad_posted_at_and_old_due_never_raise():
    assert resolve_date_text("Friday", "2026-11-30", OLD).error is not None  # type: ignore[arg-type]
    result = resolve_date_text("Friday, December 11", MON, "yesterday")  # type: ignore[arg-type]
    assert result.error == ERR_NO_TIME


def test_overflow_is_an_error_not_a_crash():
    end = datetime(9999, 12, 31, 12, 0)
    assert resolve_date_text("tomorrow at noon", end).error is not None
    assert resolve_date_text("extended by 400 days", MON, end).error is not None


def test_internal_errors_are_contained(monkeypatch):
    def boom(*_a, **_k):
        raise ValueError("secret announcement text")

    monkeypatch.setattr(dates, "_resolve", boom)
    assert resolve_date_text("Friday", MON).error == dates.ERR_INTERNAL


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-11T11:00", D(2026, 12, 11, 11, 0)),
        ("2026-12-11 11:00", D(2026, 12, 11, 11, 0)),
        ("2026-12-11T11:00:00", D(2026, 12, 11, 11, 0)),
        (" 2026-12-11T11:00 ", D(2026, 12, 11, 11, 0)),
        ("2026-12-11T11:00:30", None),
        ("2026-12-11", None),
        ("2026-02-30T11:00", None),
        ("2026-12-11T25:00", None),
        ("Friday", None),
        ("", None),
        (None, None),
        (20261211, None),
        ("2026-12-11T11:00" + " " * 50, None),
    ],
)
def test_parse_guess(text, expected):
    assert parse_guess(text) == expected
