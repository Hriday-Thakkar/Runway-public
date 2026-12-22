"""Number guard edge cases (S2 core). The text reader fails closed: one test per accepted form
(pass) and per rejected form (fail)."""

from __future__ import annotations

import json
import time
from decimal import Decimal

import pytest

from app.agents.numberguard import guard_explanation, numbers_from_payload, numbers_in
from app.agents.types import MAX_EXPLANATION_CHARS


def D(*xs):
    return frozenset(Decimal(str(x)) for x in xs)


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("Midterm 2 moved to Dec 11, 2026 at 11:00.", D(2, 11, 2026, 0)),
        ("1,000 hours and 12,345,678", D(1000, 12345678)),
        ("09 and 11.0 and 0.80", D(9, 11, "0.8")),
        ("3rd, 21st, 2nd, 4TH", D(3, 21, 2, 4)),
        ("at 7pm, 11am, 2h, 7:30pm", D(7, 11, 2, 30)),
        ("30% (3) blocks.", D(30, 3)),
        ('"5" blocks!', D(5)),
        ("a 2-hour block", D(2)),
        ("5 0 hours", D(5, 0)),
        ("Dec. 11th", D(11)),
        ("0003 hours", D(3)),
        ("One block, TWELVE blocks, ninety", D(1, 12, 90)),
        ("a hundred, a thousand", D(100, 1000)),
        ("twenty-one", D(20, 1, 21)),
        ("twentyone", D(21)),
        ("two hundred five", D(2, 100, 5, 205)),
        ("one hundred and five", D(1, 100, 5, 105)),
        ("three thousand two hundred", D(3, 1000, 2, 100, 3200)),
        ("between one and two hours", D(1, 2)),
        ("the first block, the second week, the eleventh", D(1, 2, 11)),
        ("twenty-first", D(20, 1, 21)),
        ("1​000", D(1000)),  # zero-width removed first
        ("someone, anyone, often, tone, few, several, once", frozenset()),
        ("", frozenset()),
    ],
)
def test_accepted_forms(text, values):
    assert numbers_in(text) == values


@pytest.mark.parametrize(
    "text",
    [
        # digits touching anything outside the allowed forms
        "3/4 of the time",
        "2^10 hours",
        "1e3 minutes",
        "3.0e1",
        "1'000 hours",
        "1_000 hours",
        "1 1/2 hours",
        "-3 hours",
        "+3 hours",
        "10-12 hours",
        "12/11",
        "3x hours",
        "1.2.3",
        "STAT301",
        "9" * 31,
        # operators next to a number
        "2 x 3 hours",
        "2 * 3 hours",
        "3 times the time",
        "three times the time",
        "two point five hours",
        "2 point 5 hours",
        # scale words after digits
        "2 hundred hours",
        "5 thousand",
        # quantity words that hide a number
        "Moved twice",
        "a couple of sessions moved",
        "a quarter of your study time moved",
        "half an hour",
        "one and a half hours",
        "doubled the time",
        "a pair of sessions",
        "a dozen sessions",
        "dozens of blocks",
        "hundreds of hours",
        "thousands",
        # fractions written with ordinals
        "a third of the time",
        "two thirds",
        "one fifth",
        "3 fifth",
        # non-ASCII numerals and Roman numerals
        "½ hour",
        "x²",
        "Ⅻ",
        "①",
        "五 days",
        "٣ days",
        "１２ hours",
        "XII hours",
    ],
)
def test_rejected_forms(text):
    assert numbers_in(text) is None


def test_combined_word_value_must_be_in_the_pool():
    assert not guard_explanation("two hundred five blocks", D(2, 100, 5)).numbers_checked
    assert guard_explanation("two hundred five blocks", D(2, 100, 5, 205)).numbers_checked
    assert not guard_explanation("twenty-one blocks", D(21)).numbers_checked


REVIEW_POOL = D(0, 1, 2, 3, 4, 10, 11, 12, 2026)


@pytest.mark.parametrize(
    "text",
    [
        "3/4 of the time",
        "2^10 hours",
        "a quarter of your study time moved",
        "twice as much time",
        "1e3 minutes",
    ],
)
def test_reviewer_bypasses_now_fail(text):
    assert not guard_explanation(text, REVIEW_POOL).numbers_checked


def test_numbers_in_is_linear_on_200k_chars():
    for text in (
        "9 " * 100_000,
        "1,000," * 33_000,
        "-" * 200_000,
        "twenty-one " * 18_000,
        "one " * 50_000,
        "a" * 200_000,
        "1" * 200_000,
        ".5" * 100_000,
        "1 00" * 50_000,
        "(" * 200_000,
    ):
        t0 = time.monotonic()
        numbers_in(text)
        assert time.monotonic() - t0 < 1


def test_payload_pool_reads_numbers_and_dates_under_date_keys_only():
    payload = json.loads(
        json.dumps(
            {
                "blocks_total": 3,
                "ok": True,
                "hours": 4.5,
                "token": "sim_" + "7" * 24,
                "version_id": "v15",
                "title": "Quiz 99",
                "assessments": [
                    {
                        "due": "2026-12-11T11:00:00-06:00",
                        "first_block": "2026-12-07",
                        "first_block_shift_days": -2,
                        "id": "as_90",
                    }
                ],
                "notes": "2030-01-05",
            }
        )
    )
    assert numbers_from_payload(payload) == D(3, "4.5", 2026, 12, 11, 0, 7, 2)


def test_payload_pool_ignores_bools_and_bad_dates():
    assert numbers_from_payload({"a": True, "due": "soon", "start": "2026-13-40"}) == frozenset()


POOL = D(3, 2026, 12, 11, 0, "4.5", "0.8", 2)


@pytest.mark.parametrize(
    "text",
    [
        "Midterm 2 moved to Dec 11, so 3 blocks now start earlier.",
        "Three blocks, 4.5 hours, confidence 0.80.",
        "No numbers here.",
    ],
)
def test_guard_passes_when_every_number_is_allowed(text):
    e = guard_explanation(text, POOL)
    assert (e.text, e.state, e.numbers_checked) == (text, "ai", True)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "   ",
        "I moved 4 blocks.",
        "Study at 7pm.",
        "Five blocks.",
        "three dozen blocks",
        "See https://example.com for 3 blocks.",
        "See www.example.com",
        "Mail me at a@b.co",
        "ftp://host",
        "x" * (MAX_EXPLANATION_CHARS + 1),
        "½ of the 3 blocks",
    ],
)
def test_guard_fails(text):
    e = guard_explanation(text, POOL)
    assert (e.text, e.state, e.numbers_checked) == (None, "ai", False)


def test_guard_shows_sanitised_text():
    e = guard_explanation("3​ blocks‮.", POOL)
    assert e.text == "3 blocks." and e.numbers_checked
