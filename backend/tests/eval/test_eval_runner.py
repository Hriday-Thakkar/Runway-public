"""The runner with a fake pipeline. No model, no network."""

from __future__ import annotations

import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

from app.ai.contracts import (
    AnnouncementInput,
    AssessmentInfo,
    CourseContext,
    Decision,
    FactProposal,
    Outcome,
)
from app.ai.llm import ErrorKind, LLMConfig, LLMError, LLMGateway, MockProvider
from app.eval import runner
from app.eval.loader import EvalCase, Expected, ExpectedFact
from app.eval.runner import CaseSelectionError, RunReport, run_case, run_cases, select_cases

DUE = datetime(2026, 10, 23, 18, 0)
CONTEXT = CourseContext(
    "STAT301",
    "Stats",
    date(2026, 9, 2),
    date(2026, 12, 18),
    (AssessmentInfo("m", "STAT301", "Midterm", "exam", datetime(2026, 10, 21, 18, 0)),),
)
CONTEXTS = {"ctx": CONTEXT}
GATEWAY = LLMGateway(LLMConfig.from_env({"MODEL_PROVIDER": "mock"}), MockProvider(), sinks=[])


def make_case(cid: str, decision: Decision = Decision.ACT, tags=("announcement",)) -> EvalCase:
    facts = (ExpectedFact("date_change", "m", DUE),) if decision is Decision.ACT else ()
    ann = AnnouncementInput(f"ann-{cid}", "STAT301", "t", "SECRET BODY", datetime(2026, 10, 1))
    return EvalCase(cid, tuple(tags), "ctx", ann, Expected(decision, facts))


def act_outcome() -> Outcome:
    return Outcome(Decision.ACT, (FactProposal("date_change", "m", None, DUE, "q", 0.95),))


def test_run_case_passes_and_hands_pipeline_the_right_inputs():
    seen = {}

    def fake(gateway, announcement, context):
        seen.update(g=gateway, a=announcement, c=context)
        return act_outcome()

    case = make_case("c1")
    run = run_case(case, CONTEXTS, GATEWAY, fake)
    assert run.result.passed and not run.llm_error
    assert seen["g"] is GATEWAY and seen["a"] is case.announcement and seen["c"] is CONTEXT


def test_run_case_scores_a_wrong_outcome_as_failure():
    run = run_case(make_case("c1"), CONTEXTS, GATEWAY, lambda g, a, c: Outcome(Decision.ASK))
    assert not run.result.passed and run.result.score == 0.0


def test_llm_error_is_a_failure_flagged_as_model_unavailable():
    def boom(g, a, c):
        raise LLMError(ErrorKind.UNAVAILABLE, "down")

    run = run_case(make_case("c1"), CONTEXTS, GATEWAY, boom)
    assert run.llm_error
    assert (run.result.passed, run.result.score) == (False, 0.0)
    assert run.result.notes == "model_unavailable: unavailable"


def test_other_exception_is_a_pipeline_error_without_text():
    def boom(g, a, c):
        raise KeyError("SECRET BODY")

    run = run_case(make_case("c1"), CONTEXTS, GATEWAY, boom)
    assert not run.llm_error
    assert (run.result.passed, run.result.score) == (False, 0.0)
    assert run.result.notes == "pipeline_error: KeyError"
    assert "SECRET" not in run.result.notes


def test_returning_something_that_is_not_an_outcome_fails():
    run = run_case(make_case("c1"), CONTEXTS, GATEWAY, lambda g, a, c: None)  # type: ignore[arg-type,return-value]
    assert not run.result.passed
    assert run.result.notes == "pipeline_error: TypeError"


def test_unknown_context_fails_rather_than_passes():
    case = make_case("c1")
    run = run_case(case, {}, GATEWAY, lambda g, a, c: act_outcome())
    assert not run.result.passed
    assert run.result.notes == "pipeline_error: KeyError"


def test_run_cases_continues_after_errors_and_keeps_order():
    def fake(g, a, c):
        if a.id == "ann-b":
            raise LLMError(ErrorKind.TIMEOUT)
        if a.id == "ann-c":
            raise RuntimeError("bug")
        return act_outcome()

    cases = [make_case(x) for x in "abcd"]
    calls: list[tuple[int, int, str]] = []
    report = run_cases(
        cases, CONTEXTS, GATEWAY, fake, on_result=lambda i, n, r: calls.append((i, n, r.id))
    )
    assert [r.id for r in report.results] == ["a", "b", "c", "d"]
    assert [r.passed for r in report.results] == [True, False, False, True]
    assert report.llm_errors == 1 and report.valid
    assert calls == [(1, 4, "a"), (2, 4, "b"), (3, 4, "c"), (4, 4, "d")]


def test_run_is_invalid_when_more_than_half_hit_llm_error():
    def down(g, a, c):
        raise LLMError(ErrorKind.UNAVAILABLE)

    assert not run_cases([make_case(x) for x in "abc"], CONTEXTS, GATEWAY, down).valid


def test_exactly_half_llm_errors_is_still_valid():
    def half(g, a, c):
        if a.id in ("ann-a", "ann-b"):
            raise LLMError(ErrorKind.UNAVAILABLE)
        return act_outcome()

    report = run_cases([make_case(x) for x in "abcd"], CONTEXTS, GATEWAY, half)
    assert report.llm_errors == 2 and report.valid


def test_run_report_validity_arithmetic():
    from app.eval.scoring import CaseResult

    rs = tuple(CaseResult(str(i), False, 0.0, "") for i in range(5))
    assert RunReport(rs, 2).valid
    assert not RunReport(rs, 3).valid


def test_importing_the_runner_does_not_import_the_pipeline_module():
    code = (
        "import sys, app.eval.runner; sys.exit(1 if 'app.ai.announcements' in sys.modules else 0)"
    )
    backend = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-c", code], cwd=backend, check=False)
    assert done.returncode == 0


def test_default_process_fn_reports_missing_module(monkeypatch: pytest.MonkeyPatch):
    import sys

    monkeypatch.setitem(sys.modules, "app.ai.announcements", None)  # makes the import fail
    with pytest.raises(runner.PipelineUnavailableError, match="cannot import"):
        runner.default_process_fn()


def test_default_process_fn_returns_process_announcement(monkeypatch: pytest.MonkeyPatch):
    import sys
    import types

    fake_module = types.ModuleType("app.ai.announcements")
    fake_module.process_announcement = lambda *a, **k: Outcome(Decision.IGNORE)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "app.ai.announcements", fake_module)
    assert runner.default_process_fn() is fake_module.process_announcement  # type: ignore[attr-defined]


def test_run_cases_uses_default_process_fn_when_none_given(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runner, "default_process_fn", lambda: lambda g, a, c: act_outcome())
    assert run_cases([make_case("a")], CONTEXTS, GATEWAY).results[0].passed


# -- select_cases ------------------------------------------------------------------------


def test_select_by_tags_ids_and_limit():
    cases = [
        make_case("a"),
        make_case("s1", Decision.HOLD, ("announcement", "security")),
        make_case("s2", Decision.HOLD, ("security",)),
        make_case("b"),
    ]
    assert [c.id for c in select_cases(cases)] == ["a", "s1", "s2", "b"]
    assert [c.id for c in select_cases(cases, tags=["security"])] == ["s1", "s2"]
    assert [c.id for c in select_cases(cases, tags=["security", "announcement"])] == [
        "a",
        "s1",
        "s2",
        "b",
    ]
    assert [c.id for c in select_cases(cases, ids=["b", "a"])] == ["a", "b"]  # file order
    assert [c.id for c in select_cases(cases, tags=["security"], limit=1)] == ["s1"]


def test_select_errors():
    cases = [make_case("a")]
    with pytest.raises(CaseSelectionError, match="unknown case id.*zzz"):
        select_cases(cases, ids=["zzz"])
    with pytest.raises(CaseSelectionError, match="no cases match"):
        select_cases(cases, tags=["security"])
    with pytest.raises(CaseSelectionError, match="at least 1"):
        select_cases(cases, limit=0)
