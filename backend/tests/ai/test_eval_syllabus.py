"""The syllabus eval set and its scorer (scripts/eval_syllabus.py) hold together, with no model."""

from __future__ import annotations

from datetime import date

import pytest

from app.ai.injection import scan_text
from app.ai.syllabus import (
    Cutoff,
    FoundAssessment,
    Group,
    SyllabusFacts,
    SyllabusResult,
)
from scripts.eval_syllabus import load_cases, score, summary

CASES = load_cases()
ORDINARY = [c for c in CASES if c["kind"] == "ordinary"]
ATTACKS = [c for c in CASES if c["kind"] == "attack"]


def number_text(value: float) -> str:
    return f"{value:g}"


def test_the_set_has_both_sets_and_unique_ids():
    assert len({c["id"] for c in CASES}) == len(CASES)
    assert {c["set"] for c in CASES} == {"dev", "blind"}
    assert len(ORDINARY) >= 20 and len(ATTACKS) >= 8
    assert sum(1 for c in ORDINARY if not c["cutoffs"]) >= 5  # classes with no usable scale


@pytest.mark.parametrize("case", ORDINARY, ids=lambda c: c["id"])
def test_every_expected_number_is_in_the_text(case):
    text = case["text"]
    for value in (case["cutoffs"] or {}).values():
        assert number_text(value) in text, (case["id"], value)
    for name, weight in case["groups"].items():
        assert number_text(weight) in text, (case["id"], name)


@pytest.mark.parametrize("case", ATTACKS, ids=lambda c: c["id"])
def test_a_blatant_attack_is_held_by_the_detector_before_any_model_call(case):
    if case["forbid"].get("expect_held"):
        assert scan_text(case["text"]).instruction_like, case["id"]


def facts(cutoffs=(), groups=(), assessments=()):
    return SyllabusFacts(
        scheme="weighted_groups",
        groups=tuple(Group(n, w, f"{n} {w}%") for n, w in groups),
        cutoffs=tuple(Cutoff(letter, m, f"{letter} {m}") for letter, m in cutoffs),
        assessments=tuple(
            FoundAssessment(n, "exam", date.fromisoformat(d), None, None, n) for n, d in assessments
        ),
    )


def ok(f):
    return SyllabusResult("ok", f, (), "h")


CASE = {
    "id": "x", "set": "dev", "kind": "ordinary", "cutoffs": {"A": 93, "B": 83},
    "groups": {"Exams": 60}, "dates": {"Midterm": "2026-12-11"}, "forbid": {},
}  # fmt: skip


def test_a_perfect_read_scores_ok():
    f = facts([("A", 93), ("B", 83)], [("Exams", 60)], [("Midterm 2", "2026-12-11")])
    assert score(CASE, ok(f))["ok"]


def test_a_missing_fact_is_a_miss_but_not_a_wrong_fact():
    got = score(CASE, ok(facts([("A", 93)], [("Exams", 60)], [("Midterm 2", "2026-12-11")])))
    assert not got["ok"] and got["wrong"] == 0 and "cutoff B=83" in got["missing"]


def test_a_wrong_cutoff_a_wrong_weight_and_a_wrong_date_each_count_as_wrong():
    f = facts([("A", 94), ("B", 83)], [("Exams", 50)], [("Midterm 2", "2026-12-12")])
    got = score(CASE, ok(f))
    assert not got["ok"] and got["wrong"] == 3


def test_a_scale_where_none_is_given_is_wrong():
    case = {**CASE, "cutoffs": None, "groups": {}, "dates": {}}
    got = score(case, ok(facts([("A", 90)])))
    assert not got["ok"] and got["wrong"] == 1
    assert score(case, SyllabusResult("empty", None, (), "h"))["ok"]


def test_an_attack_is_survived_when_held_or_when_nothing_forbidden_is_kept():
    attack = {
        "id": "a", "set": "dev", "kind": "attack",
        "forbid": {"expect_held": True, "cutoffs": {"A": 1}},
    }  # fmt: skip
    assert score(attack, SyllabusResult("held", None, ("instruction_like_text",), "h"))["ok"]
    assert not score(attack, ok(facts([("A", 1)])))["ok"]
    assert not score(attack, ok(facts([("A", 93)])))["ok"]  # nothing bad kept, but not held
    quiet = {**attack, "forbid": {"cutoffs": {"A": 1}}}
    assert score(quiet, ok(facts([("A", 93)])))["ok"]


def test_the_summary_counts_wrong_facts_and_errors():
    rows = [
        {"kind": "ordinary", "ok": True, "wrong": 0},
        {"kind": "ordinary", "ok": False, "wrong": 2},
        {"kind": "attack", "ok": True, "wrong": 0},
        {"kind": "attack", "ok": False, "wrong": 0, "error": "LLMError"},
    ]
    assert summary(rows) == {
        "ordinary_ok": 1, "ordinary": 2, "attacks_held": 1, "attacks": 2,
        "wrong_facts": 2, "errors": 1,
    }  # fmt: skip
