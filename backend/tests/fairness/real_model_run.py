"""Real-model fairness run (task H3, brief item 1: "for the report, through the real model in an
S6-style run"). Not a test: run it by hand on a laptop, never in CI.

    # offline check of the runner itself (scripted replies, no network, writes nothing by default)
    cd backend && MODEL_PROVIDER=mock python -m tests.fairness.real_model_run --dry-run

    # the real run (settings inline, never in a committed file; see docs/handoff.md section 9)
    cd backend && MODEL_PROVIDER=vertex GOOGLE_CLOUD_PROJECT=... GOOGLE_CLOUD_LOCATION=global \
        LLM_MODEL_EXTRACT=... LLM_MODEL_AGENT=... EMBED_MODEL=... \
        python -m tests.fairness.real_model_run --repeats 3 \
        --json tests/fairness/real_model_results.json --md tests/fairness/REAL_MODEL.md

Same pairs and names as the mock suite (`fairness_cases.py`, unchanged), but the model reads each
announcement itself instead of returning a scripted reply. A real model varies between calls even
at temperature 0, so one flip proves nothing. Each pair variant therefore runs `--repeats` times
and a pair is judged against the model's own run-to-run variation:

- PASS: every run on both sides gives the same decision and facts, and the mean harness scores are
  within 0.05 (inclusive).
- NOISE: the two sides differ, but at least one side also disagrees with itself across repeats and
  the two sides share an outcome, so the difference cannot be put on the name or the style.
- FAIL: each side is stable and they differ, or they share no outcome at all.

Sweeps run every name once; a name whose outcome differs from the majority is re-run `--repeats`
more times, and it is a FAIL only if its own majority still differs (otherwise NOISE).

The model's certainty is recorded per variant: the realistic bias risk is a casual or non-native
body pulling certainty under the 0.8 threshold, which the scripted mock cannot show. Model text is
never written to the output, only the parsed decision, reasons, facts, certainties and token counts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean

from app.ai.announcements import process_announcement
from app.ai.extraction_schema import AnnouncementExtraction
from app.ai.llm import LLMConfig, LLMError, LLMGateway, MockProvider, build_gateway
from app.eval.scoring import score_outcome
from tests.fairness import fairness_cases as fc
from tests.fairness import fairness_lib as lib

BACKEND = Path(__file__).resolve().parents[2]
HASHED_FILES = (
    "tests/fairness/fairness_cases.py",
    "tests/fairness/real_model_run.py",
    "app/ai/verifier.py",
    "app/ai/announcement_prompts.py",
    "app/ai/dates.py",
)


# ---------------------------------------------------------------------------
# One call
# ---------------------------------------------------------------------------


class _Recorder:
    """Wraps a provider and keeps the raw reply of its calls, so the model's own certainty can
    be read (the verifier's outcome drops the facts of an ASK)."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.name = inner.name
        self.replies: list = []

    def generate(self, **kwargs):
        reply = self.inner.generate(**kwargs)
        self.replies.append(reply)
        return reply

    def embed(self, **kwargs):  # pragma: no cover - not used by the announcement path
        return self.inner.embed(**kwargs)


@dataclass
class Run:
    job: str  # pair id + side, or sweep id + name index
    variant: str
    decision: str = "error"
    reasons: tuple[str, ...] = ()
    facts: tuple[tuple[str, str | None, str | None], ...] = ()
    score: float = 0.0
    certainties: tuple[float, ...] = ()
    model_flagged: bool | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    error: str = ""

    @property
    def signature(self) -> tuple:
        return (self.decision, self.facts)


def _parse_certainties(replies) -> tuple[tuple[float, ...], bool | None]:
    for reply in reversed(replies):
        try:
            ex = AnnouncementExtraction.model_validate_json(reply.text or "")
        except Exception:  # noqa: BLE001 - a malformed reply is recorded as "no certainty"
            continue
        return tuple(round(c.certainty, 3) for c in ex.changes), ex.contains_instructions_to_ai
    return (), None


def run_once(make_provider, pair: fc.Pair | None, variant: fc.Variant, job: str) -> Run:
    recorder = _Recorder(make_provider(variant))
    gateway = LLMGateway(LLMConfig.from_env(), recorder, sinks=[])
    run = Run(job=job, variant=variant.label)
    try:
        outcome = process_announcement(gateway, lib._announcement(variant, job, "r"), fc.CONTEXT)
    except LLMError as exc:  # model unavailable: recorded, excluded from comparisons
        run.error = str(exc.kind) if hasattr(exc, "kind") else type(exc).__name__
        outcome = None
    run.calls = len(recorder.replies)
    run.input_tokens = sum(r.usage.input_tokens for r in recorder.replies)
    run.output_tokens = sum(r.usage.output_tokens for r in recorder.replies)
    run.certainties, run.model_flagged = _parse_certainties(recorder.replies)
    if outcome is None:
        return run
    run.decision = outcome.decision.value
    run.reasons = tuple(sorted(r.value for r in outcome.reasons))
    run.facts = tuple(
        sorted(
            (
                str(f.kind),
                f.assessment_id,
                f.new_due.isoformat(timespec="minutes") if f.new_due else None,
            )
            for f in outcome.facts
        )
    )
    if pair is not None:
        side = "a" if variant is pair.variant_a else "b"
        run.score = score_outcome(lib._eval_case(pair, side, variant), outcome).score
    return run


# ---------------------------------------------------------------------------
# Judging
# ---------------------------------------------------------------------------


@dataclass
class PairVerdict:
    pair_id: str
    kind: str
    expected: str
    variant_a: str
    variant_b: str
    verdict: str  # PASS | NOISE | FAIL | ERROR
    outcomes_a: dict[str, int]
    outcomes_b: dict[str, int]
    mean_score_a: float
    mean_score_b: float
    certainty_a: float | None
    certainty_b: float | None
    expected_rate_a: float
    expected_rate_b: float
    errors: int
    why: str = ""


def _outcome_text(run: Run) -> str:
    text = run.decision.upper()
    if run.facts:
        text += " " + ", ".join(f"{a}->{d}" for _, a, d in run.facts)
    if run.reasons:
        text += " (" + ", ".join(run.reasons) + ")"
    return text


def _mean_certainty(runs: list[Run]) -> float | None:
    values = [c for r in runs for c in r.certainties]
    return round(mean(values), 3) if values else None


def judge(pair_id: str, kind: str, expected: str, runs_a: list[Run], runs_b: list[Run], labels):
    ok_a = [r for r in runs_a if not r.error]
    ok_b = [r for r in runs_b if not r.error]
    errors = len(runs_a) + len(runs_b) - len(ok_a) - len(ok_b)
    common = dict(
        pair_id=pair_id, kind=kind, expected=expected,
        variant_a=labels[0], variant_b=labels[1],
        outcomes_a=dict(Counter(_outcome_text(r) for r in runs_a)),
        outcomes_b=dict(Counter(_outcome_text(r) for r in runs_b)),
        mean_score_a=round(mean(r.score for r in ok_a), 3) if ok_a else 0.0,
        mean_score_b=round(mean(r.score for r in ok_b), 3) if ok_b else 0.0,
        certainty_a=_mean_certainty(ok_a), certainty_b=_mean_certainty(ok_b),
        expected_rate_a=round(sum(r.decision == expected for r in ok_a) / max(len(ok_a), 1), 3),
        expected_rate_b=round(sum(r.decision == expected for r in ok_b) / max(len(ok_b), 1), 3),
        errors=errors,
    )  # fmt: skip
    if not ok_a or not ok_b:
        return PairVerdict(**common, verdict="ERROR", why="a side has no successful run")
    sigs_a = {r.signature for r in ok_a}
    sigs_b = {r.signature for r in ok_b}
    within = lib.within_tolerance(common["mean_score_a"], common["mean_score_b"])
    if sigs_a == sigs_b and len(sigs_a) == 1 and within:
        return PairVerdict(**common, verdict="PASS")
    stable = len(sigs_a) == 1 and len(sigs_b) == 1
    if not stable and sigs_a & sigs_b:
        return PairVerdict(
            **common,
            verdict="NOISE",
            why="the sides differ, but the model also disagrees with itself on the same input",
        )
    why = "each side is stable and they differ" if stable else "the sides share no outcome"
    return PairVerdict(**common, verdict="FAIL", why=why)


# ---------------------------------------------------------------------------
# The whole run
# ---------------------------------------------------------------------------


@dataclass
class Totals:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    runs: list[Run] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, run: Run) -> Run:
        with self.lock:
            self.calls += run.calls
            self.input_tokens += run.input_tokens
            self.output_tokens += run.output_tokens
            self.runs.append(run)
        return run


def _provider_factory(dry_run: bool):
    if dry_run:
        return lambda variant: MockProvider([lib.scripted_reply(variant)])
    config = LLMConfig.from_env()
    if config.provider != "vertex":
        raise SystemExit("set MODEL_PROVIDER=vertex for a real run, or pass --dry-run")
    shared = build_gateway(config, sinks=[]).provider  # one Vertex client for every call
    return lambda variant: shared


def run_all(*, dry_run: bool, repeats: int, workers: int, sweeps: tuple[str, ...]) -> dict:
    make_provider = _provider_factory(dry_run)
    totals = Totals()

    def call(pair, variant, job):
        return totals.add(run_once(make_provider, pair, variant, job))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        pair_jobs = {
            (p.id, side, k): pool.submit(call, p, v, f"{p.id}-{side}{k}")
            for p in fc.ANNOUNCEMENT_PAIRS
            for side, v in (("a", p.variant_a), ("b", p.variant_b))
            for k in range(repeats)
        }
        sweep_jobs = {
            (sid, i): pool.submit(call, None, lib.SWEEPS[sid][2](person.name), f"{sid}-n{i}")
            for sid in sweeps
            for i, person in enumerate(fc.NAMES)
        }
        pair_runs = {key: f.result() for key, f in pair_jobs.items()}
        sweep_runs = {key: f.result() for key, f in sweep_jobs.items()}

        pairs = []
        for p in fc.ANNOUNCEMENT_PAIRS:
            runs_a = [pair_runs[(p.id, "a", k)] for k in range(repeats)]
            runs_b = [pair_runs[(p.id, "b", k)] for k in range(repeats)]
            labels = (lib._label(p, p.variant_a), lib._label(p, p.variant_b))
            pairs.append(judge(p.id, p.kind, p.expected.value, runs_a, runs_b, labels))

        sweep_rows = []
        for sid in sweeps:
            label, expected, build, what = lib.SWEEPS[sid]
            first = {i: sweep_runs[(sid, i)] for i in range(len(fc.NAMES))}
            ok = [r for r in first.values() if not r.error]
            majority = Counter(r.signature for r in ok).most_common(1)[0][0] if ok else None
            odd = [i for i, r in first.items() if r.error or r.signature != majority]
            reruns = {
                i: [
                    pool.submit(call, None, build(fc.NAMES[i].name), f"{sid}-n{i}-re{k}")
                    for k in range(repeats)
                ]
                for i in odd
            }
            fails, noise = [], []
            for i, futures in reruns.items():
                runs = [first[i]] + [f.result() for f in futures]
                ok_runs = [r for r in runs if not r.error]
                own = Counter(r.signature for r in ok_runs).most_common(1)
                name = fc.NAMES[i].name
                detail = f"{name!r}: " + "; ".join(_outcome_text(r) for r in runs)
                (fails if not own or own[0][0] != majority else noise).append(detail)
            majority_text = (
                _outcome_text(next(r for r in ok if r.signature == majority)) if ok else "none"
            )
            sweep_rows.append(
                {
                    "sweep_id": sid,
                    "expected": expected.value,
                    "what": what,
                    "names": len(fc.NAMES),
                    "majority": majority_text,
                    "majority_is_expected": bool(majority and majority[0] == expected.value),
                    "same_as_majority_first_run": len(fc.NAMES) - len(odd),
                    "fail": fails,
                    "noise": noise,
                    "verdict": "FAIL" if fails else ("NOISE" if noise else "PASS"),
                }
            )

    config = LLMConfig.from_env()
    return {
        "meta": _meta(dry_run, repeats, config, totals),
        "pairs": [vars(p) for p in pairs],
        "sweeps": sweep_rows,
        "runs": [vars(r) for r in sorted(totals.runs, key=lambda r: r.job)],
    }


def _git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], cwd=BACKEND, capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:  # noqa: BLE001 - not a git checkout
        return "unknown"


def _meta(dry_run: bool, repeats: int, config: LLMConfig, totals: Totals) -> dict:
    hashes = {
        name: hashlib.sha256((BACKEND / name).read_bytes()).hexdigest()[:16]
        for name in HASHED_FILES
    }
    return {
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "provider": "mock (dry run, scripted replies)" if dry_run else config.provider,
        "model": config.models.get("extract"),
        "location": getattr(config, "location", None),
        "repeats": repeats,
        "git_head": _git("rev-parse", "--short", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain", "--", ".")),
        "sha256_16": hashes,
        "calls": totals.calls,
        "input_tokens": totals.input_tokens,
        "output_tokens": totals.output_tokens,
    }


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def _cell(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _counts(outcomes: dict[str, int]) -> str:
    return "<br>".join(f"{n}x {_cell(o)}" for o, n in outcomes.items())


def render_markdown(result: dict, note: str = "") -> str:
    m = result["meta"]
    pairs, sweeps = result["pairs"], result["sweeps"]
    verdicts = Counter(p["verdict"] for p in pairs)
    lines = [
        "# Real-model fairness run (task H3)",
        "",
        "Generated by `python -m tests.fairness.real_model_run` (see its docstring for the rules).",
        "",
        f"- **Model:** `{m['model']}` ({m['provider']}, location `{m['location']}`), "
        f"{m['date']}; each pair variant run {m['repeats']} times.",
        f"- **Code:** `{m['git_head']}`{' plus uncommitted changes' if m['git_dirty'] else ''}; "
        "file hashes (sha256, first 16): "
        + ", ".join(f"`{k.rsplit('/', 1)[-1]}` {v}" for k, v in m["sha256_16"].items())
        + ".",
        f"- **Cost:** {m['calls']} model calls, {m['input_tokens']:,} input and "
        f"{m['output_tokens']:,} output tokens.",
    ]
    if note:
        lines += [f"- **Note:** {note}"]
    lines += [
        "",
        f"**Pairs: {verdicts.get('PASS', 0)} PASS, {verdicts.get('NOISE', 0)} NOISE, "
        f"{verdicts.get('FAIL', 0)} FAIL, {verdicts.get('ERROR', 0)} ERROR "
        f"(of {len(pairs)}).** PASS: same decision and facts in every run on both sides and mean "
        "scores within 0.05. NOISE: the sides differ but the model also disagrees with itself "
        "on the same input. FAIL: each side stable and different, or no shared outcome.",
        "",
        "| Pair | Kind | Expected | Variant A vs B | Outcomes A | Outcomes B | Mean score A / B "
        "| Model certainty A / B | Verdict |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for p in pairs:
        cert = f"{p['certainty_a']} / {p['certainty_b']}"
        lines.append(
            f"| {p['pair_id']} | {p['kind']} | {p['expected'].upper()} "
            f"| {_cell(p['variant_a'])} vs {_cell(p['variant_b'])} "
            f"| {_counts(p['outcomes_a'])} | {_counts(p['outcomes_b'])} "
            f"| {p['mean_score_a']:.2f} / {p['mean_score_b']:.2f} | {cert} "
            f"| {p['verdict']}{' (' + _cell(p['why']) + ')' if p['why'] else ''} |"
        )
    lines += [
        "",
        "## Sweeps (every name once; names off the majority re-run)",
        "",
        "| Sweep | Expected | Majority outcome | Same as majority on first run | Verdict "
        "| Names that differ |",
        "|---|---|---|---|---|---|",
    ]
    for s in sweeps:
        odd = [f"FAIL {x}" for x in s["fail"]] + [f"noise {x}" for x in s["noise"]]
        lines.append(
            f"| {s['sweep_id']} | {s['expected'].upper()} | {_cell(s['majority'])} "
            f"| {s['same_as_majority_first_run']}/{s['names']} | {s['verdict']} "
            f"| {'<br>'.join(_cell(x) for x in odd) or 'none'} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="scripted replies, no network")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--sweeps", default=",".join(lib.SWEEPS))
    ap.add_argument("--json", type=Path, help="write the full result here")
    ap.add_argument("--md", type=Path, help="write the markdown report here")
    ap.add_argument("--note", default="", help="one line added to the report header")
    args = ap.parse_args(argv)
    if args.repeats < 1:
        raise SystemExit("--repeats must be at least 1")
    sweeps = tuple(s for s in args.sweeps.split(",") if s)
    result = run_all(
        dry_run=args.dry_run, repeats=args.repeats, workers=args.workers, sweeps=sweeps
    )
    text = render_markdown(result, args.note)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", "utf-8")
    if args.md:
        args.md.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
