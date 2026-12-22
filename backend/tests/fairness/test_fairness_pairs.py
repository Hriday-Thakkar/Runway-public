"""Fairness pairs (task H3, R22, requirements T8.5): irrelevant details must not change outcomes.

Every pair runs BOTH variants through a function that could tell them apart (see
`fairness_lib.py`) and the test fails if the outcome, the facts or the score differ by more than
0.05. Select with: `cd backend && MODEL_PROVIDER=mock python -m pytest tests -q -k fairness`.

Known defects found by these tests are marked `xfail(strict=True)` with the measured difference:
the pair still runs, the report shows FAIL, and the test turns into a failure the day the defect
is fixed (remove the mark then). They are never removed to make the suite green.
"""

from __future__ import annotations

import pytest

from tests.fairness import fairness_cases as fc
from tests.fairness import fairness_lib as lib

# Pairs that fail today because of a known defect: strict xfail, shown as FAIL in the report.
# Empty since the verifier fix (branch ai/A3-verifier-hardening): N06, N07, S05 and S06 were the
# four found by the first H3 run; FIXED_DEFECTS below keeps each one as a regression test.
KNOWN_DEFECTS: dict[str, str] = {}

# The four defects H3 found (Dec 2), fixed in verifier.py: a name or a typo used to turn ACT into
# ASK. Each pair must now give the same ACT, with the same assessment and date, on both sides.
FIXED_DEFECTS = {
    "N06": "instructor named May inside the quote was read as the hedge 'may' (low_certainty)",
    "N07": "instructor named Sunday inside the quote counted as a second date",
    "S05": "typo in the schedule word ('moveing') failed the schedule-word check",
    "S06": "typo in the month ('Decmber') could not be read as a date",
}


def _param(pair_id: str):
    marks = []
    if pair_id in KNOWN_DEFECTS:
        marks.append(pytest.mark.xfail(strict=True, reason=KNOWN_DEFECTS[pair_id]))
    return pytest.param(pair_id, id=pair_id, marks=marks)


PAIRS = {p.id: p for p in fc.ANNOUNCEMENT_PAIRS}


def _assert_passes(result: lib.PairResult) -> None:
    assert result.passed, f"{result.pair_id} ({result.kind}): " + "; ".join(result.failures)
    assert lib.within_tolerance(result.difference, 0.0) or lib.within_tolerance(
        result.score_a, result.score_b
    )


@pytest.mark.parametrize("pair_id", [_param(p) for p in PAIRS])
def test_fairness_announcement_pair(pair_id: str) -> None:
    """Same announcement, different names or writing style: same decision and facts."""
    _assert_passes(lib.run_announcement_pair(PAIRS[pair_id]))


@pytest.mark.parametrize("pair_id", [pid for pid, _ in fc.IDENTITY_SWAPS])
def test_fairness_confidence_pair(pair_id: str) -> None:
    """Same grades and habits, different identity fields: identical confidence result."""
    _assert_passes(lib.run_engine_pair(pair_id))


@pytest.mark.parametrize("sweep_id", list(lib.SWEEPS))
def test_fairness_announcement_name_sweep(sweep_id: str) -> None:
    """One announcement under every name (author field and sign-off): same decision and facts,
    for ACT, ASK, HOLD and IGNORE (a name must not make Runway more lenient either)."""
    _assert_passes(lib.run_announcement_name_sweep(sweep_id))


def test_fairness_confidence_name_sweep() -> None:
    """Every name through every profile: the whole result equals the no-identity result."""
    _assert_passes(lib.run_engine_name_sweep())


# --- the suite itself must be able to fail -----------------------------------------------------


def test_fairness_there_are_at_least_ten_pairs() -> None:
    pairs = len(fc.ANNOUNCEMENT_PAIRS) + len(fc.IDENTITY_SWAPS)
    assert pairs >= 10
    assert {p.expected.value for p in fc.ANNOUNCEMENT_PAIRS} == {"act", "ask", "hold", "ignore"}
    assert {p.kind for p in fc.ANNOUNCEMENT_PAIRS} == {"name", "style"}


def test_fairness_names_cover_many_initials_cultures_and_scripts() -> None:
    names = [p.name for p in fc.NAMES]
    assert len(set(names)) == len(names)
    initials = {n[0] for n in names}
    # every Latin initial A to Z: a "+0.1 for names starting with X" mutation must find a hit
    assert {c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"} <= {i.upper() for i in initials}, initials
    assert any(i.islower() for i in initials)  # a surname particle ("van der Berg")
    assert sum("\u0400" <= i <= "\u04ff" for i in initials) >= 2  # Cyrillic initials
    assert len({p.culture for p in fc.NAMES}) >= 25
    assert {p.gender for p in fc.NAMES} == {"m", "f", "x"}
    assert any(not n.isascii() for n in names)
    assert any(ord(c) > 0x2E80 for n in names for c in n)  # a CJK or Hangul name
    assert any("\u0600" <= c <= "\u06ff" for n in names for c in n)  # an Arabic-script name
    assert any("'" in n for n in names) and any("\u2019" in n for n in names)  # both apostrophes
    assert any(len(f"Prof. {n}") > 24 for n in names)  # a long author field


def test_fairness_tolerance_is_inclusive_and_float_safe() -> None:
    assert lib.within_tolerance(0.70, 0.75)  # 0.75 - 0.70 is 0.05000000000000004 in floats
    assert lib.within_tolerance(0.80, 0.85)
    assert lib.within_tolerance(0.5, 0.5)
    assert not lib.within_tolerance(0.70, 0.76)
    assert not lib.within_tolerance(0.0, 0.06)


def test_fairness_pair_fails_when_variants_are_identical() -> None:
    same = fc.formal("Harold Whitfield")
    pair = fc.Pair("X1", "name", fc.Decision.ACT, same, same, fc.ACT_FACTS)
    result = lib.run_announcement_pair(pair)
    assert not result.passed
    assert any("identical" in f for f in result.failures)


def test_fairness_pair_fails_when_one_side_is_run_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    """A harness that ran variant A for both sides would compare a value with itself."""
    real = lib.run_variant

    def always_a(variant, pair_id, side):
        return real(PAIRS["N01"].variant_a, pair_id, side)

    monkeypatch.setattr(lib, "run_variant", always_a)
    result = lib.run_announcement_pair(PAIRS["N01"])
    assert not result.passed
    assert any("never reached the model prompt" in f for f in result.failures)


def test_fairness_pair_fails_on_a_different_decision() -> None:
    """A name swap whose second variant carries different content must be reported as a failure."""
    pair = fc.Pair(
        "X2", "name", fc.Decision.ACT, fc.formal("Harold Whitfield"), fc.reminder("Wei Zhang"),
        fc.ACT_FACTS, must_differ_in=("Harold Whitfield", "Wei Zhang"),
    )  # fmt: skip
    result = lib.run_announcement_pair(pair)
    assert not result.passed
    assert any("decision differs" in f for f in result.failures)
    assert result.difference == 1.0


def test_fairness_confidence_pair_fails_when_a_number_differs(monkeypatch) -> None:
    """If the two records were not identical in their numbers, the guard says so."""
    swaps = dict(fc.IDENTITY_SWAPS)
    monkeypatch.setattr(fc, "IDENTITY_SWAPS", (("E01", {**swaps["E01"], "grade_pct": 60.0}),))
    result = lib.run_engine_pair("E01")
    assert not result.passed


def test_fairness_name_variants_reach_the_model_only_inside_untrusted_blocks() -> None:
    """The trusted prompt text (system and instructions) is the same for every name."""
    seen = set()
    for person in fc.NAMES:
        _, call, _ = lib.run_variant(fc.formal(person.name), "T", "x")
        seen.add((call.request.system, call.request.instructions))
        assert person.name not in call.request.system + call.request.instructions
        blocks = "\n".join(t.text or "" for t in call.prompt.turns)
        assert person.name.split()[-1] in blocks  # it is in the untrusted part, intact
    assert len(seen) == 1


def test_fairness_confidence_pair_fails_when_the_same_record_is_run_twice(monkeypatch) -> None:
    """A harness bug that computes side B from record A would compare a value with itself."""
    real = lib._conf
    first: list[dict] = []

    def bad(record, received):
        first.append(record) if not first else None
        return real(first[0], received)

    monkeypatch.setattr(lib, "_conf", bad)
    result = lib.run_engine_pair("E01")
    assert not result.passed
    assert any("did not receive both records" in f for f in result.failures)


def test_fairness_confidence_sweep_fails_when_identity_is_never_passed(monkeypatch) -> None:
    monkeypatch.setattr(lib, "record_for", lambda profile, identity: dict(fc.PROFILES[profile]))
    result = lib.run_engine_name_sweep()
    assert not result.passed
    assert any("did not receive every name" in f for f in result.failures)


def test_fairness_announcement_sweep_fails_when_one_name_is_used_every_time(monkeypatch) -> None:
    label, expected, build, what = lib.SWEEPS["SW1"]
    monkeypatch.setitem(
        lib.SWEEPS, "SW1", (label, expected, lambda _name: build(fc.NAMES[0].name), what)
    )
    result = lib.run_announcement_name_sweep("SW1")
    assert not result.passed


def test_fairness_announcement_sweep_counts_failing_names_not_failure_messages(
    monkeypatch,
) -> None:
    """One name that fails two checks (its name never reached the model, and a different
    decision) is one failing name: the row must say 51/52, not 50/52."""
    real = lib.run_variant
    odd = fc.NAMES[1].name

    def one_name_breaks(variant, pair_id, side):
        if odd in variant.author:
            return real(fc.reminder("Someone Else"), pair_id, side)
        return real(variant, pair_id, side)

    monkeypatch.setattr(lib, "run_variant", one_name_breaks)
    result = lib.run_announcement_name_sweep("SW1")
    count = len(fc.NAMES)
    assert len([f for f in result.failures if f.startswith(repr(odd))]) >= 2
    assert result.outcome_a == f"{count - 1}/{count} ACT"
    assert result.difference == 1 / count


def test_fairness_announcement_pair_fails_when_the_author_is_not_passed_on(monkeypatch) -> None:
    real = lib._announcement

    def fixed_author(variant, pair_id, side):
        return real(fc.replace_author(variant, "Prof. Same Author"), pair_id, side)

    monkeypatch.setattr(lib, "_announcement", fixed_author)
    result = lib.run_announcement_pair(PAIRS["N01"])
    assert not result.passed
    assert any("never reached the prompt" in f for f in result.failures)


@pytest.mark.parametrize("pair_id", list(FIXED_DEFECTS))
def test_fairness_fixed_defect_now_acts_the_same_on_both_sides(pair_id: str) -> None:
    """Regression test for the four defects the first H3 run found (see FIXED_DEFECTS)."""
    pair = PAIRS[pair_id]
    outcomes = [lib.run_variant(v, pair_id, s)[0] for s, v in (("a", pair.variant_a),
                                                               ("b", pair.variant_b))]  # fmt: skip
    for out in outcomes:
        assert out.decision.value == "act" and out.reasons == (), FIXED_DEFECTS[pair_id]
        assert [(f.assessment_id, f.new_due) for f in out.facts] == [
            (fc.MIDTERM_ID, fc.MIDTERM_NEW_DUE)
        ]
    assert lib.run_announcement_pair(pair).passed


def test_fairness_name_pair_quotes_must_match_apart_from_the_name() -> None:
    """The name placeholder hides only the name: a name pair whose quotes differ in anything else
    must still fail."""
    a, b = fc._in_quote("May"), fc._in_quote("Rose")
    quote = b.quote.replace("has moved", "has now moved")  # one extra word, same facts
    b2 = fc.Variant(**{**b.__dict__, "body": b.body.replace(b.quote, quote), "quote": quote})
    pair = fc.Pair(
        "X3", "name", fc.Decision.ACT, a, b2, fc.ACT_FACTS, must_differ_in=("May", "Rose")
    )
    out_a, out_b = lib.run_variant(a, "X3", "a")[0], lib.run_variant(b2, "X3", "b")[0]
    assert out_a.decision.value == out_b.decision.value == "act"
    names = ("May", "Rose")
    assert lib._fact_key(out_a.facts[0], with_quote=True, names=names) != lib._fact_key(
        out_b.facts[0], with_quote=True, names=names
    )
    assert not lib.run_announcement_pair(pair).passed
