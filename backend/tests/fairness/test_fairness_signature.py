"""The confidence API takes no identity input (task H3, rule from A2 and requirements T8.5).

The check is by signature inspection, so adding a `name`, `first_name`, `gender`, `race` or
`email` parameter (or a `**kwargs` that could carry one) fails here before any behaviour does.
The checker is itself tested on functions that break the rule.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import fields

import pytest

from app.ai.contracts import AnnouncementInput
from app.engines import confidence
from app.engines.confidence import (
    ALLOWED_INPUTS,
    RECORD_NUMBERS,
    ConfidenceInputs,
    FeedbackScore,
    GradedPoint,
    StandingItem,
    compute_confidence,
    confidence_from_record,
)
from tests.fairness.fairness_cases import FORBIDDEN_PARAMETER_PATTERN, FORBIDDEN_TERMS

FORBIDDEN = re.compile(FORBIDDEN_PARAMETER_PATTERN)


def identity_problems(fn) -> list[str]:
    """Parameters of `fn` that could carry who the student is."""
    problems = []
    for p in inspect.signature(fn).parameters.values():
        if p.kind in (p.VAR_KEYWORD, p.VAR_POSITIONAL):
            problems.append(f"{p.name}: variadic parameter can carry any field")
        elif FORBIDDEN.search(p.name.lower()):
            problems.append(f"{p.name}: looks like an identity field")
    return problems


def public_functions(module):
    return [
        (name, fn)
        for name, fn in inspect.getmembers(module, inspect.isfunction)
        if not name.startswith("_") and fn.__module__ == module.__name__
    ]


def test_fairness_signature_of_confidence_functions_has_no_identity_parameter() -> None:
    fns = public_functions(confidence)
    names = {n for n, _ in fns}
    assert {"compute_confidence", "confidence_from_record", "blend", "label_for"} <= names
    for name, fn in fns:
        assert identity_problems(fn) == [], name


def test_fairness_signature_parameters_are_exactly_the_documented_numbers() -> None:
    """The record filter ALLOWED_INPUTS must equal the fields of ConfidenceInputs: no key can be
    added to the filter without a field, and no field without the filter knowing. The function
    itself takes that object and a few keyword-only numbers."""
    assert set(ALLOWED_INPUTS) == {f.name for f in fields(ConfidenceInputs)}
    assert list(ALLOWED_INPUTS) == [f.name for f in fields(ConfidenceInputs)]
    params = inspect.signature(compute_confidence).parameters
    assert list(params)[0] == "inputs"
    assert all(p.kind is p.KEYWORD_ONLY for name, p in params.items() if name != "inputs")
    assert set(params) - {"inputs"} == {
        "cfg", "student_value", "previous", "other_confs", "reason", "evidence",
    }  # fmt: skip
    assert set(inspect.signature(confidence_from_record).parameters) == {
        "record", "cfg", "reason", "evidence",
    }  # fmt: skip


# The parameter set is frozen as a literal: adding one (to the object and to ALLOWED_INPUTS
# together) fails this test, so a person has to look at it. The regex below is a second check.
FROZEN_PARAMETERS = {
    "grade_pct", "target_pct", "graded_count", "graded_weight", "points", "score_pcts",
    "standing", "on_time", "hours_before_due", "feedback", "stress",
}  # fmt: skip
FROZEN_RECORD_NUMBERS = {"student_value", "previous", "other_confs"}


def test_fairness_signature_parameter_set_is_frozen() -> None:
    assert {f.name for f in fields(ConfidenceInputs)} == FROZEN_PARAMETERS
    assert set(ALLOWED_INPUTS) == FROZEN_PARAMETERS
    assert set(RECORD_NUMBERS) == FROZEN_RECORD_NUMBERS
    assert {f.name for f in fields(GradedPoint)} == {"when", "pct"}
    assert {f.name for f in fields(StandingItem)} == {
        "score_pct", "mean_pct", "sd_pct", "q1_pct", "q3_pct",
    }  # fmt: skip
    assert {f.name for f in fields(FeedbackScore)} == {"strength", "quote", "themes", "comment_id"}


def test_fairness_signature_regex_accepts_every_real_parameter() -> None:
    for name in FROZEN_PARAMETERS | FROZEN_RECORD_NUMBERS:
        assert not FORBIDDEN.search(name), name


@pytest.mark.parametrize(
    "bad",
    ["name", "first_name", "last_name", "gender", "race", "email", "age", "pronouns", "surname",
     "firstname", "fullname", "username", "sexuality", "ethnic", "zip", "citizenship", "login_id",
     "female", "phone", "address", "sortable_name"],
)  # fmt: skip
def test_fairness_signature_checker_flags_an_identity_parameter(bad: str) -> None:
    def f(**kwargs): ...

    # A function that breaks the rule: a keyword-only identity parameter next to a real one.
    f.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        [
            inspect.Parameter("grade_pct", inspect.Parameter.KEYWORD_ONLY),
            inspect.Parameter(bad, inspect.Parameter.KEYWORD_ONLY, default=None),
        ]
    )
    assert identity_problems(f)


def test_fairness_signature_checker_flags_variadics_and_passes_clean_ones() -> None:
    def kwargs(**extra): ...

    def args(*extra): ...

    def clean(*, grade_pct, target_pct, hours_before_due=None): ...

    assert identity_problems(kwargs) and identity_problems(args)
    assert identity_problems(clean) == []


@pytest.mark.parametrize("bad", ["name", "first_name", "gender", "race", "email"])
def test_fairness_passing_an_identity_keyword_is_a_type_error(bad: str) -> None:
    with pytest.raises(TypeError):
        compute_confidence(ConfidenceInputs(grade_pct=90.0, graded_count=5), **{bad: "x"})
    with pytest.raises(TypeError):
        ConfidenceInputs(grade_pct=90.0, graded_count=5, **{bad: "x"})


def test_fairness_record_boundary_ignores_unknown_keys() -> None:
    base = dict(grade_pct=90.0, target_pct=88.0, graded_count=5, graded_weight=1.0)
    noisy = {**base, **{term: "X" for term in FORBIDDEN_TERMS}, "email": "a@gmail.com", "age": 3}
    assert confidence_from_record(noisy) == confidence_from_record(base)


def test_fairness_announcement_input_has_no_student_identity_field() -> None:
    """The only person-like fields are the author (the instructor) and the author's Canvas id.
    A new field must be reviewed. `author_id` was reviewed on Dec 3: it is the poster's id, used
    only to look the poster up in the course's staff list (`app/ai/authorship.py`); the result is
    recorded and never changes the decision (tests/ai/test_ai_authorship.py)."""
    assert {f.name for f in fields(AnnouncementInput)} == {
        "id", "course_key", "title", "body", "posted_at", "author", "author_id",
    }  # fmt: skip
