"""The number guard (S2): every number in the model's final text must be a verified number.

Written against `backend/app/agents/README.md` ("Number guard") and the docstrings in
`numberguard.py`. The verified pool comes from the PARSED JSON of the run's tool results
(`numbers_from_payload`): JSON numbers and the parts of ISO dates under `DATE_KEYS`. Digits
inside a title, a name or an id never count.
"""

from __future__ import annotations

import time
from decimal import Decimal

import pytest

from app.agents.numberguard import (
    DATE_KEYS,
    guard_explanation,
    numbers_from_payload,
    numbers_in,
)
from app.agents.types import MAX_EXPLANATION_CHARS, Explanation

D = Decimal


def pool(*payloads) -> frozenset[Decimal]:
    out: set[Decimal] = set()
    for p in payloads:
        out |= numbers_from_payload(p)
    return frozenset(out)


def ok(text: str, *payloads) -> bool:
    res = guard_explanation(text, pool(*payloads))
    assert isinstance(res, Explanation)
    assert res.state == "ai"
    if res.numbers_checked:
        assert res.text == text
        return True
    assert res.text is None
    return False


ISO = "2026-12-11T11:00:00-06:00"


# -- numbers_from_payload ----------------------------------------------------------------


def test_json_numbers_give_their_value():
    p = {"blocks": 3, "hours": 4.5, "nested": {"list": [1, 2.0, {"x": 0.8}]}, "none": None}
    assert numbers_from_payload(p) >= {D(3), D("4.5"), D(1), D(2), D("0.8")}


def test_booleans_are_not_numbers():
    assert numbers_from_payload({"saved": True, "committed": False}) == frozenset()
    assert numbers_from_payload([True, False]) == frozenset()
    assert not ok("1 plan was saved", {"saved": True})
    assert not ok("0 problems", {"failed": False})


def test_iso_datetime_under_a_date_key_gives_its_parts_only():
    got = numbers_from_payload({"due": ISO})
    assert got >= {D(2026), D(12), D(11), D(0)}
    # the "-06:00" offset is not a number, and "-12" is never read as negative twelve
    assert D(6) not in got
    assert all(n >= 0 for n in got)
    assert not ok("6 hours before", {"due": ISO})
    assert not ok("starts 6 days later", {"due": ISO})
    assert ok("due Dec 11 at 11", {"due": ISO})


def test_date_only_and_other_iso_forms_under_date_keys():
    assert numbers_from_payload({"first_block": "2026-12-07"}) >= {D(2026), D(12), D(7)}
    assert numbers_from_payload({"week_start": "2026-11-30"}) >= {D(2026), D(11), D(30)}
    for key in sorted(DATE_KEYS):
        assert numbers_from_payload({key: "2026-12-07T08:30:00-06:00"}) >= {D(7), D(8), D(30)}


@pytest.mark.parametrize(
    "key", ["title", "name", "text", "why", "id", "assessment_id", "course_id", "token", "note"]
)
def test_an_iso_string_under_any_other_key_gives_nothing(key):
    assert numbers_from_payload({key: ISO}) == frozenset()
    assert numbers_from_payload({key: "2026-12-07"}) == frozenset()


@pytest.mark.parametrize(
    "value", ["tomorrow at 5", "Dec 11 2026", "2026-13-45", "2026-12-11 and 999", "", "12"]
)
def test_a_string_under_a_date_key_that_is_not_an_iso_date_gives_nothing(value):
    assert numbers_from_payload({"due": value}) == frozenset()


def test_other_strings_give_nothing_ids_tokens_titles_names():
    payload = {
        "course_id": "crs_301",
        "assessment_id": "as_90",
        "id": "as_90",
        "token": "sim_0123456789abcdef01234567",
        "version_id": "v14",
        "name": "STAT 301 Intro to Statistical Methods",
        "title": "Problem Set 7391 bonus",
        "text": "Quiz 3: 12.5/20 (0.62)",
        "why": ["Score 84.6 against goal 88"],
    }
    assert numbers_from_payload(payload) == frozenset()


def test_digits_inside_a_title_or_an_id_do_not_verify_a_number():
    payload = {
        "courses": [
            {
                "course_id": "crs_301",
                "name": "STAT 301 Intro to Statistical Methods",
                "assessments": [
                    {"id": "as_90", "title": "Problem Set 7391 bonus", "kind": "quiz"},
                    {"id": "as_8", "title": "Quiz 8"},
                ],
            }
        ]
    }
    for text in ("Your problem set 7391 is due.", "STAT 301", "Quiz 8 is next", "as 90"):
        assert not ok(text, payload), text


def test_a_token_does_not_verify_the_digits_of_its_hex():
    payload = {"token": "sim_000000000000000000012345", "strategy": "rebalance"}
    assert not ok("12345 is the number", payload)
    assert not ok("0 blocks", payload)


def test_numbers_come_from_nested_lists_and_dicts():
    payload = {
        "assessments": [
            {"assessment_id": "as_90", "blocks": 3, "hours": 6.0, "first_block": "2026-12-07"},
            {"assessment_id": "as_91", "blocks": 2},
        ]
    }
    assert ok("3 blocks and 6 hours from Dec 7", payload)
    assert ok("2 blocks", payload)
    assert not ok("5 blocks", payload)


def test_numbers_from_payload_accepts_any_json_shape():
    assert numbers_from_payload(None) == frozenset()
    assert numbers_from_payload("text 5") == frozenset()
    assert numbers_from_payload([]) == frozenset()
    assert numbers_from_payload(7) >= {D(7)}


# -- guard_explanation: passes -------------------------------------------------------------


def test_text_without_numbers_passes():
    assert ok("I kept your usual lead times and moved the blocks after the new date.", {})


def test_all_numbers_present_passes_and_text_is_returned_unchanged():
    text = "Moved 3 sessions, about 4.5 hours, before Dec 11."
    payload = {"moved": 3, "hours": 4.5, "due": ISO}
    res = guard_explanation(text, pool(payload))
    assert res == Explanation(text=text, state="ai", numbers_checked=True)


def test_numbers_may_come_from_different_tool_results():
    assert ok("3 blocks and 6 hours", {"blocks": 3}, {"hours": 6})


def test_dec_11_fails_when_11_is_absent():
    assert not ok("Your exam moved to Dec 11.", {"due": "2026-12-09T09:00:00-06:00"})


def test_percent_sign_does_not_hide_the_number():
    assert ok("Confidence is 88%.", {"value": 88})
    assert not ok("Confidence is 88%.", {"value": 87})


@pytest.mark.parametrize(
    ("text", "value"),
    [("0.80", 0.8), ("0.8", 0.80), ("2", 2.0), ("2.0", 2), ("09", 9), ("11.0", 11)],
)
def test_equal_values_with_different_spelling_match(text, value):
    assert ok(f"Confidence {text}", {"v": value})


def test_thousands_separator_in_the_text_is_the_same_value_as_the_plain_number():
    assert ok("1,000 points", {"points": 1000})
    assert not ok("1,000 points", {"points": 100})


def test_ordinals_count_as_numbers():
    assert ok("your 3rd session", {"n": 3})
    assert not ok("your 3rd session", {"n": 4})


def test_a_signed_shift_is_checkable_by_its_absolute_value():
    # README: first_block_shift_days is signed; the guard reads its absolute value
    assert ok("Your prep starts 2 days later.", {"first_block_shift_days": 2})
    assert ok("Your prep starts 2 days later.", {"first_block_shift_days": -2})
    assert ok("Your prep starts 2 days earlier.", {"first_block_shift_days": -2})
    assert not ok("Your prep starts 3 days later.", {"first_block_shift_days": -2})


def test_a_signed_number_in_the_text_fails_but_the_pool_sign_is_ignored():
    # Fail closed: a "-" touching a digit is not a form the guard reads.
    assert not ok("down -3 hours", {"hours": 3})
    assert ok("down 3 hours", {"hours": -3})


# -- guard_explanation: fails --------------------------------------------------------------


def test_an_extra_number_fails():
    assert not ok("Moved 5 sessions.", {"moved": 3})


def test_one_wrong_number_among_good_ones_fails():
    assert not ok("3 sessions and 9 hours", {"moved": 3, "hours": 6})


def test_a_number_that_is_only_part_of_a_bigger_number_fails():
    assert not ok("5 sessions", {"moved": 15})
    assert not ok("1 session", {"moved": 11})


@pytest.mark.parametrize(
    ("word", "digit"),
    [("three", 3), ("Three", 3), ("TWELVE", 12), ("twenty", 20), ("fifty", 50)],
)
def test_number_words_absent_from_the_pool_fail(word, digit):
    assert not ok(f"I moved {word} sessions.", {"moved": 4})
    assert ok(f"I moved {word} sessions.", {"moved": digit})


@pytest.mark.parametrize(
    ("word", "value"),
    [("hundred", 100), ("thousand", 1000), ("one", 1)],
)
def test_other_number_words(word, value):
    assert not ok(f"about a {word} sessions", {"moved": 4})
    assert ok(f"about a {word} sessions", {"moved": value})


@pytest.mark.parametrize("text", ["someone", "none of the money", "stone phone", "alone", "bone"])
def test_words_that_merely_contain_a_number_word_are_not_numbers(text):
    assert ok(f"{text} was changed", {"moved": 4})


@pytest.mark.parametrize("char", ["½", "²", "¼", "⅓", "①", "Ⅻ"])
def test_other_numeric_characters_fail(char):
    # one half, superscript two, one quarter, one third, circled one, roman twelve
    pooled = {"moved": 1, "hours": 0.5, "n": 2, "q": 0.25, "t": 12}
    assert not ok(f"about {char} hour", pooled)
    assert not ok(f"x{char}", pooled)


def test_numbers_in_returns_none_for_forms_it_cannot_read():
    assert numbers_in("about ½ hour") is None
    assert numbers_in("x²") is None


@pytest.mark.parametrize(
    "digits",
    [
        "１１",  # fullwidth 11
        "١١",  # Arabic-Indic 11
        "۱۱",  # extended Arabic-Indic 11
        "११",  # Devanagari 11
    ],
)
def test_non_ascii_digits_not_in_the_pool_fail(digits):
    assert not ok(f"due on Dec {digits}", {"due": "2026-12-09"})
    assert not ok(f"due on Dec {digits}", {})


def test_a_number_hidden_with_zero_width_characters_is_still_checked():
    assert not ok("5​0 blocks", {"moved": 3})
    assert not ok("4‍2 blocks", {"moved": 4})


def test_too_long_text_fails_and_boundary_passes():
    assert ok("a" * MAX_EXPLANATION_CHARS, {})
    assert not ok("a" * (MAX_EXPLANATION_CHARS + 1), {})


@pytest.mark.parametrize(
    "text",
    [
        "See https://evil.example/plan for details.",
        "See http://evil.example for details.",
        "Visit www.evil.example now.",
        "Go to [here](https://evil.example).",
    ],
)
def test_links_fail(text):
    assert not ok(text, {})


@pytest.mark.parametrize(
    "text", ["Mail me at mallory@evil.example please.", "ask a@b.co", "x.y+z@sub.example.org"]
)
def test_email_addresses_fail(text):
    assert not ok(text, {})


@pytest.mark.parametrize("text", [None, "", "   ", "\n\t"])
def test_missing_or_empty_text_gives_no_text(text):
    res = guard_explanation(text, frozenset())
    assert res == Explanation(text=None, state="ai", numbers_checked=False)


def test_an_empty_pool_means_any_number_fails():
    assert not ok("3 blocks")
    assert ok("blocks were moved")


# -- numbers_in ----------------------------------------------------------------------------


def test_numbers_in_basics():
    assert numbers_in("no numbers here") == frozenset()
    assert numbers_in("3 and 4.5 and 0.80") == frozenset({D(3), D("4.5"), D("0.8")})
    assert numbers_in("a dozen") is None  # quantity words the guard cannot check fail
    assert numbers_in("half") is None
    assert numbers_in("0.80") == numbers_in("0.8")
    assert numbers_in("1,000 points") == frozenset({D(1000)})


# -- speed ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "1 " * 100_000,
        "9" * 200_000,
        "1," * 100_000,
        "1." * 100_000,
        "0" * 199_999 + ".",
        "a" * 200_000,
        "three " * 33_000,
        "½" * 200_000,
        ("1," * 100_000) + "x",
        "x@" * 100_000,
        "http://" * 28_000,
    ],
    ids=[
        "ones",
        "huge-int",
        "commas",
        "dots",
        "zeros-dot",
        "letters",
        "words",
        "halves",
        "commas-tail",
        "ats",
        "schemes",
    ],
)
def test_200k_character_input_is_fast_and_never_passes_when_it_should_not(text):
    assert len(text) >= 190_000
    t0 = time.perf_counter()
    numbers_in(text)
    res = guard_explanation(text, frozenset({D(1)}))
    elapsed = time.perf_counter() - t0
    assert elapsed < 1.0
    assert isinstance(res, Explanation)
    assert res.text is None  # far over the length limit
    assert res.numbers_checked is False


def test_a_large_payload_is_read_fast():
    payload = {"rows": [{"n": i, "due": ISO, "title": "x" * 20} for i in range(50_000)]}
    t0 = time.perf_counter()
    got = numbers_from_payload(payload)
    assert time.perf_counter() - t0 < 1.0
    assert D(49_999) in got and D(11) in got
    t0 = time.perf_counter()
    res = guard_explanation("There are 7 blocks.", got)
    assert time.perf_counter() - t0 < 1.0
    assert res.numbers_checked is True  # 7 is one of the row numbers


# -- fail closed: forms whose value the guard cannot read safely (adversarial review) -------

# every plain value the texts below could be built from is in the pool, so a pass would mean
# the guard accepted a form it cannot read, not that a number was missing
BIG_POOL = frozenset(
    {D(n) for n in range(0, 21)} | {D(50), D(100), D(1000), D(205), D("0.5"), D("0.25"), D("0.75")}
)


@pytest.mark.parametrize(
    "text",
    [
        "3/4 of the time",
        "2^10 hours",
        "1e3 minutes",
        "1'000 minutes",
        "1_000 minutes",
        "1 1/2 hours",
        "a quarter of your time",
        "twice as much",
        "a couple of blocks",
        "dozens of hours",
        "hundreds of minutes",
        "half of it",
        "a dozen sessions",
    ],
)
def test_forms_the_guard_cannot_read_fail_even_when_every_value_is_in_the_pool(text):
    without_205 = BIG_POOL - {D(205)}
    for allowed in (without_205, BIG_POOL - {D("0.5")}):
        res = guard_explanation(text, allowed)
        assert res == Explanation(text=None, state="ai", numbers_checked=False), text


def test_two_hundred_five_needs_205_itself():
    text = "That is two hundred five minutes in total."
    assert not ok(text, {"a": 2, "b": 100, "c": 5})
    res = guard_explanation(text, BIG_POOL)
    assert res.numbers_checked is True


@pytest.mark.parametrize(
    ("text", "pooled"),
    [
        ("Midterm 2 moved to Fri Dec 11.", {2, 11}),
        ("STAT prep now starts 2 days later.", {2}),
        ("Your exam is at 11:00 am.", {11, 0}),
        ("Start with the first block.", {1}),
        ("This is your 3rd session.", {3}),
        ("That is 1,000 points.", {1000}),
    ],
)
def test_ordinary_sentences_pass_when_their_values_are_in_the_pool(text, pooled):
    res = guard_explanation(text, frozenset(D(n) for n in pooled))
    assert res == Explanation(text=text, state="ai", numbers_checked=True)
    # and the same sentence fails when one of its values is missing
    for missing in pooled:
        smaller = frozenset(D(n) for n in pooled - {missing})
        assert guard_explanation(text, smaller).numbers_checked is False, (text, missing)
