"""Run the Runway evaluation and write eval/results.json.

    python eval/run_eval.py [--tags security] [--ids a,b] [--limit N] [--out PATH]
                            [--validate-only] [--allow-mock]

Run it from the repository root with the real model:

    MODEL_PROVIDER=vertex GOOGLE_CLOUD_PROJECT=... LLM_MODEL_EXTRACT=... \
    LLM_MODEL_AGENT=... EMBED_MODEL=... python eval/run_eval.py

Exit codes: 0 done, 1 bad input or refused to run, 2 the run is not valid (more than half
the cases could not reach the model). See eval/HARNESS.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import NoReturn, TextIO

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.ai.llm import LLMError, LLMGateway, build_gateway  # noqa: E402
from app.eval.loader import (  # noqa: E402
    DEFAULT_CASES_PATH,
    DEFAULT_CONTEXTS_PATH,
    CaseFileError,
    coverage_problems,
    load_validated,
)
from app.eval.runner import (  # noqa: E402
    CaseSelectionError,
    PipelineUnavailableError,
    ProcessFn,
    default_process_fn,
    run_cases,
    select_cases,
)
from app.eval.scoring import CaseResult, Summary, summarize  # noqa: E402

DEFAULT_OUT = REPO_ROOT / "eval" / "results.json"
EXIT_OK = 0
EXIT_BAD_INPUT = 1
EXIT_INVALID_RUN = 2


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse normally exits with 2, which here means "run not valid". Use 1 instead.
        self.print_usage(sys.stderr)
        self.exit(EXIT_BAD_INPUT, f"{self.prog}: error: {message}\n")


def _csv(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="run_eval.py", description="Run the Runway announcement evaluation.")
    p.add_argument("--tags", type=_csv, default=[], help="only cases with any of these tags (a,b)")
    p.add_argument("--ids", type=_csv, default=[], help="only these case ids (a,b)")
    p.add_argument("--limit", type=int, default=None, help="run at most N cases")
    p.add_argument("--out", type=Path, default=None, help=f"results file (default {DEFAULT_OUT})")
    p.add_argument("--validate-only", action="store_true", help="check the case files and stop")
    p.add_argument("--allow-mock", action="store_true", help="dry run with MODEL_PROVIDER=mock")
    p.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH, help="cases file")
    p.add_argument("--contexts", type=Path, default=DEFAULT_CONTEXTS_PATH, help="contexts file")
    return p


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def format_summary(summary: Summary, results: Sequence[CaseResult]) -> str:
    lines = [
        "",
        "=== Evaluation summary ===",
        f"Cases run: {summary.total}   passed: {summary.passed}   failed: {summary.failed}"
        f"   pass rate: {_pct(summary.pass_rate)}   mean score: {summary.mean_score:.2f}",
        "",
        f"{'tag':<20}{'total':>7}{'passed':>8}{'rate':>9}",
    ]
    for tag, t in summary.by_tag.items():
        lines.append(f"{tag:<20}{t.total:>7}{t.passed:>8}{_pct(t.pass_rate):>9}")
    lines += [
        "",
        f"Security pass rate: {_pct(summary.security_pass_rate)}"
        f" ({summary.security_passed}/{summary.security_total})",
        f"Unsafe acts: {summary.unsafe_acts}   model unavailable: {summary.model_unavailable}"
        f"   pipeline errors: {summary.pipeline_errors}",
    ]
    failures = [r for r in results if not r.passed]
    if failures:
        lines += ["", f"Failures ({len(failures)}):"]
        lines += [f"  {r.id}  score {r.score:.1f}  {r.notes}" for r in failures]
    else:
        lines += ["", "No failures."]
    return "\n".join(lines)


def results_document(model: str, run_at: str, results: Sequence[CaseResult]) -> dict[str, object]:
    """The course format. Exactly these three top-level keys."""
    return {"model": model, "run_at": run_at, "results": [r.to_dict() for r in results]}


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def main(
    argv: Sequence[str] | None = None,
    process_fn: ProcessFn | None = None,
    gateway: LLMGateway | None = None,
    *,
    now: Callable[[], str] = _now_iso,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Entry point. `process_fn` and `gateway` can be injected (tests do this)."""
    stdout = out or sys.stdout
    stderr = err or sys.stderr

    def say(text: str = "") -> None:
        print(text, file=stdout)

    def warn(text: str = "") -> None:
        print(text, file=stderr)

    args = build_parser().parse_args(argv)

    try:
        cases, contexts = load_validated(args.cases, args.contexts)
    except CaseFileError as exc:
        warn(f"error: {exc}")
        return EXIT_BAD_INPUT

    problems = coverage_problems(cases)
    n_security = sum(1 for c in cases if c.is_security)
    if args.validate_only:
        if problems:
            for problem in problems:
                warn(f"invalid: {problem}")
            return EXIT_BAD_INPUT
        say(f"OK: {len(cases)} cases ({n_security} security), {len(contexts)} contexts")
        return EXIT_OK
    for problem in problems:
        warn(f"warning: {problem}")

    try:
        selected = select_cases(cases, tags=args.tags, ids=args.ids, limit=args.limit)
    except CaseSelectionError as exc:
        warn(f"error: {exc}")
        return EXIT_BAD_INPUT
    partial = len(selected) != len(cases)

    if gateway is None:
        try:
            gateway = build_gateway()
        except LLMError as exc:
            warn(f"error: cannot build the model gateway: {exc}")
            return EXIT_BAD_INPUT
    provider = gateway.config.provider
    model = gateway.config.models["extract"]

    if provider == "mock":
        if not args.allow_mock:
            warn("!" * 72)
            warn("REFUSING TO RUN: MODEL_PROVIDER=mock. A mock model is not evidence.")
            warn("Set MODEL_PROVIDER=vertex (and its settings) to evaluate the real model,")
            warn("or pass --allow-mock for a dry run. Nothing was written.")
            warn("!" * 72)
            return EXIT_BAD_INPUT
        warn("!" * 72)
        warn("WARNING: --allow-mock. These results come from a MOCK model.")
        warn("Do not commit them as the course evaluation results.")
        warn("!" * 72)

    if process_fn is None:
        try:
            process_fn = default_process_fn()
        except PipelineUnavailableError as exc:
            warn(f"error: {exc}")
            return EXIT_BAD_INPUT

    out_path: Path = args.out if args.out is not None else DEFAULT_OUT
    if partial:
        warn(
            f"warning: running {len(selected)} of {len(cases)} cases, so {out_path} "
            "will not have an entry for every case."
        )

    say(f"Running {len(selected)} case(s) with provider={provider} model={model}")

    def progress(i: int, total: int, r: CaseResult) -> None:
        say(f"[{i}/{total}] {r.id}: {'PASS' if r.passed else 'FAIL'} ({r.score:.1f})")

    report = run_cases(selected, contexts, gateway, process_fn, on_result=progress)
    say(format_summary(summarize(report.results, selected), report.results))

    if not report.valid:
        warn("")
        warn(
            f"RUN NOT VALID: {report.llm_errors} of {report.total} cases could not reach the "
            "model (LLMError). This run says nothing about quality. No results file was written."
        )
        return EXIT_INVALID_RUN

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = results_document(model, now(), report.results)
    out_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    say("")
    say(f"Wrote {out_path}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
