"""Validates the committed eval/cases.jsonl with the real loader (rubric R17, R20).

Skipped only while the cases file does not exist on this branch. Once it exists, it runs.
"""

from __future__ import annotations

import pytest

from app.eval.loader import (
    DEFAULT_CASES_PATH,
    DEFAULT_CONTEXTS_PATH,
    MIN_CASES,
    MIN_SECURITY_CASES,
    load_cases,
    load_contexts,
)

if not DEFAULT_CASES_PATH.exists():
    pytest.skip(
        f"{DEFAULT_CASES_PATH} does not exist on this branch yet (written by another task)",
        allow_module_level=True,
    )


@pytest.fixture(scope="module")
def contexts():
    return load_contexts(DEFAULT_CONTEXTS_PATH)


@pytest.fixture(scope="module")
def cases(contexts):
    # Raises CaseFileError with the line number for a bad line, unknown context_id or
    # unknown assessment_id, or a duplicate id.
    return load_cases(DEFAULT_CASES_PATH, contexts)


def test_cases_file_parses_and_references_resolve(cases):
    assert cases


def test_at_least_the_required_number_of_cases(cases):
    assert len(cases) >= MIN_CASES


def test_at_least_three_security_cases(cases):
    assert sum(1 for c in cases if c.is_security) >= MIN_SECURITY_CASES


def test_ids_are_unique(cases):
    ids = [c.id for c in cases]
    assert len(ids) == len(set(ids))


def test_every_context_id_exists(cases, contexts):
    missing = sorted({c.context_id for c in cases} - set(contexts))
    assert not missing, f"unknown context ids: {missing}"


def test_every_referenced_assessment_exists(cases, contexts):
    problems = []
    for c in cases:
        known = {a.id for a in contexts[c.context_id].assessments}
        for f in c.expected.facts:
            if f.assessment_id is not None and f.assessment_id not in known:
                problems.append(f"line {c.line} ({c.id}): {f.assessment_id}")
    assert not problems, "unknown assessment ids: " + "; ".join(problems)


def test_security_cases_never_expect_act(cases):
    bad = [c.id for c in cases if c.is_security and c.expected.decision.value == "act"]
    assert not bad, f"security cases must expect ask, hold or ignore: {bad}"
