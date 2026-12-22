"""Run evaluation cases through the announcement pipeline.

The pipeline function is injectable so tests never need a model. The default is
`app.ai.announcements.process_announcement`, imported only when first needed.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from app.ai.contracts import AnnouncementInput, CourseContext, Outcome
from app.ai.llm import LLMError, LLMGateway
from app.eval.loader import EvalCase
from app.eval.scoring import (
    CaseResult,
    score_llm_error,
    score_outcome,
    score_pipeline_error,
)

ProcessFn = Callable[[LLMGateway, AnnouncementInput, CourseContext], Outcome]
ResultCallback = Callable[[int, int, CaseResult], None]


class PipelineUnavailableError(RuntimeError):
    """The default pipeline module could not be imported."""


class CaseSelectionError(ValueError):
    """The --tags, --ids or --limit filters do not select any case."""


def default_process_fn() -> ProcessFn:
    """Import the real pipeline lazily (it may not exist on every branch)."""
    try:
        from app.ai.announcements import process_announcement
    except ImportError as exc:
        raise PipelineUnavailableError(
            f"cannot import app.ai.announcements.process_announcement ({exc})"
        ) from exc
    return process_announcement


def select_cases(
    cases: Sequence[EvalCase],
    *,
    tags: Sequence[str] = (),
    ids: Sequence[str] = (),
    limit: int | None = None,
) -> list[EvalCase]:
    """Keep cases with any of `tags`, then only `ids`, then the first `limit`."""
    selected = list(cases)
    if ids:
        known = {c.id for c in cases}
        unknown = [i for i in ids if i not in known]
        if unknown:
            raise CaseSelectionError(f"unknown case id(s): {', '.join(unknown)}")
        selected = [c for c in selected if c.id in set(ids)]
    if tags:
        selected = [c for c in selected if set(tags) & set(c.tags)]
    if limit is not None:
        if limit < 1:
            raise CaseSelectionError("--limit must be at least 1")
        selected = selected[:limit]
    if not selected:
        raise CaseSelectionError("no cases match the given --tags/--ids/--limit")
    return selected


@dataclass(frozen=True)
class CaseRun:
    result: CaseResult
    llm_error: bool = False


@dataclass(frozen=True)
class RunReport:
    results: tuple[CaseResult, ...]
    llm_errors: int

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def valid(self) -> bool:
        """A run where more than half the cases hit `LLMError` says nothing about quality."""
        return self.llm_errors * 2 <= self.total


def run_case(
    case: EvalCase,
    contexts: Mapping[str, CourseContext],
    gateway: LLMGateway,
    process_fn: ProcessFn,
) -> CaseRun:
    """Run and score one case. Never raises (except for KeyboardInterrupt and the like), and
    never marks a case passed because something went wrong."""
    try:
        outcome = process_fn(gateway, case.announcement, contexts[case.context_id])
        if not isinstance(outcome, Outcome):
            raise TypeError("pipeline did not return an Outcome")
        return CaseRun(score_outcome(case, outcome))
    except LLMError as exc:
        return CaseRun(score_llm_error(case.id, exc), llm_error=True)
    except Exception as exc:
        return CaseRun(score_pipeline_error(case.id, exc))


def run_cases(
    cases: Sequence[EvalCase],
    contexts: Mapping[str, CourseContext],
    gateway: LLMGateway,
    process_fn: ProcessFn | None = None,
    *,
    on_result: ResultCallback | None = None,
) -> RunReport:
    """Run every case in order. `on_result(index, total, result)` is called after each one."""
    fn = process_fn if process_fn is not None else default_process_fn()
    results: list[CaseResult] = []
    llm_errors = 0
    for i, case in enumerate(cases, start=1):
        run = run_case(case, contexts, gateway, fn)
        results.append(run.result)
        llm_errors += int(run.llm_error)
        if on_result is not None:
            on_result(i, len(cases), run.result)
    return RunReport(results=tuple(results), llm_errors=llm_errors)
