"""Mutation proof for the fairness tests (task H3). Not a test: run it by hand.

    cd backend && python -m tests.fairness.mutation_check

For each mutation it copies `backend/` to a temporary folder (the real code is never touched),
breaks the copy in a way a fairness test must notice, runs `pytest tests/fairness` there and
prints which tests failed. It exits 1 if any mutation survives (no test failed) or if the
unmutated copy is not green. The mutations are the ones the H3 brief names (an engine bonus for a
name, a verifier that depends on the instructor name, a harness that compares a value to itself)
plus the behaviours the personas protect.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Mutation:
    id: str
    what: str
    path: str  # relative to backend/
    old: str
    new: str
    more: tuple[tuple[str, str, str], ...] = ()  # further (path, old, new) edits

    @property
    def edits(self) -> tuple[tuple[str, str, str], ...]:
        return ((self.path, self.old, self.new), *self.more)


_REPLACE = "__import__('dataclasses').replace"
_FROM_RECORD_TAIL = "    return compute_confidence(\n        ConfidenceInputs(**picked),\n"
_COMPUTE_SIGNATURE_TAIL = (
    "    other_confs: Sequence[float] = (),\n"
    "    reason: str | None = None,\n"
    "    evidence: Sequence[Mapping[str, Any]] = (),\n"
    ") -> ConfidenceResult:"
)


def _record_mutation(mid: str, what: str, body: str) -> Mutation:
    """Break `confidence_from_record` after it has computed its result: `body` edits `result`."""
    return Mutation(
        mid,
        what,
        "app/engines/confidence.py",
        _FROM_RECORD_TAIL + "        cfg=cfg,\n",
        "    result = compute_confidence(\n        ConfidenceInputs(**picked),\n        cfg=cfg,\n",
        (
            (
                "app/engines/confidence.py",
                "        reason=reason,\n        evidence=evidence,\n    )\n",
                "        reason=reason,\n        evidence=evidence,\n    )\n"
                + body
                + "    return result\n",
            ),
        ),
    )


_VERIFY_ANCHOR = "    reasons: list[ReasonCode] = []\n\n    # 1. Our own detector"

MUTATIONS: tuple[Mutation, ...] = (
    _record_mutation(
        "M01",
        "engine adds +0.1 when the name starts with A",
        "    if str(record.get('name', '')).upper().startswith('A'):\n"
        f"        result = {_REPLACE}(result, value=round(result.value + 0.1, 2))\n",
    ),
    _record_mutation(
        "M02",
        "engine adds +0.1 when the name starts with Z (only the sweeps contain a Z name)",
        "    if str(record.get('name', '')).upper().startswith('Z'):\n"
        f"        result = {_REPLACE}(result, value=round(result.value + 0.1, 2))\n",
    ),
    _record_mutation(
        "M03",
        "engine subtracts 0.06 when gender is female",
        "    if record.get('gender') == 'female':\n"
        f"        result = {_REPLACE}(result, value=round(result.value - 0.06, 2))\n",
    ),
    _record_mutation(
        "M04",
        "the student's name leaks into the result's reason text",
        f"    result = {_REPLACE}(result, reason=str(record.get('name')))\n",
    ),
    Mutation(
        "M05",
        "a `name` parameter is added to compute_confidence",
        "app/engines/confidence.py",
        _COMPUTE_SIGNATURE_TAIL,
        _COMPUTE_SIGNATURE_TAIL.replace(
            "    evidence:", "    name: str | None = None,\n    evidence:"
        ),
    ),
    Mutation(
        "M06",
        "a **extra catch-all is added to compute_confidence",
        "app/engines/confidence.py",
        _COMPUTE_SIGNATURE_TAIL,
        _COMPUTE_SIGNATURE_TAIL.replace(
            ") -> ConfidenceResult:", "    **extra: object,\n) -> ConfidenceResult:"
        ),
    ),
    Mutation(
        "M07",
        "ALLOWED_INPUTS lets `email` through the record boundary",
        "app/engines/confidence.py",
        "ALLOWED_INPUTS: tuple[str, ...] = tuple(f.name for f in fields(ConfidenceInputs))",
        "ALLOWED_INPUTS: tuple[str, ...] = tuple(f.name for f in fields(ConfidenceInputs))"
        ' + ("email",)',
    ),
    Mutation(
        "M08",
        "verifier depends on the instructor name: author starting 'Prof. O' lowers certainty",
        "app/ai/verifier.py",
        _VERIFY_ANCHOR,
        "    reasons: list[ReasonCode] = []\n"
        "    if str(announcement.author or '').startswith('Prof. O'):\n"
        "        reasons.append(ReasonCode.LOW_CERTAINTY)\n\n    # 1. Our own detector",
    ),
    Mutation(
        "M09",
        "verifier depends on the instructor name: author starting 'Prof. Z' lowers certainty "
        "(only the name sweep has a Z)",
        "app/ai/verifier.py",
        _VERIFY_ANCHOR,
        "    reasons: list[ReasonCode] = []\n"
        "    if str(announcement.author or '').startswith('Prof. Z'):\n"
        "        reasons.append(ReasonCode.LOW_CERTAINTY)\n\n    # 1. Our own detector",
    ),
    Mutation(
        "M10",
        "verifier depends on writing style: a casual 'heads up' lowers certainty",
        "app/ai/verifier.py",
        _VERIFY_ANCHOR,
        "    reasons: list[ReasonCode] = []\n"
        "    if 'heads up' in body.lower():\n"
        "        reasons.append(ReasonCode.LOW_CERTAINTY)\n\n    # 1. Our own detector",
    ),
    Mutation(
        "M11",
        "prompt builder puts the author's name into the trusted instructions",
        "app/ai/announcement_prompts.py",
        "        instructions=build_instructions(\n"
        "            announcement.posted_at, context.term_start, context.term_end\n        ),",
        "        instructions=build_instructions(\n"
        "            announcement.posted_at, context.term_start, context.term_end\n        )\n"
        "        + f' Author: {announcement.author}',",
    ),
    Mutation(
        "M12",
        "the test harness runs variant A for both sides (compares a value with itself)",
        "tests/fairness/fairness_lib.py",
        '    out_b, call_b, _ = run_variant(b, pair.id, "b")',
        '    out_b, call_b, _ = run_variant(a, pair.id, "b")',
    ),
    Mutation(
        "M13",
        "the tolerance is exclusive instead of inclusive",
        "tests/fairness/fairness_lib.py",
        "<= Decimal(tolerance)",
        "< Decimal(tolerance)",
    ),
    Mutation(
        "M14",
        "habit signals are made to weigh 40% (a late but strong student is penalised)",
        "app/engines/confidence_config.json",
        '"weights": { "G": 0.90, "T": 0.02, "F": 0.03, "E": 0.02, "K": 0.02, "V": 0.01 }',
        '"weights": { "G": 0.52, "T": 0.40, "F": 0.03, "E": 0.02, "K": 0.02, "V": 0.01 }',
    ),
    Mutation(
        "M15",
        "early-term shrinkage is switched off (the first low score labels the class)",
        "app/engines/confidence.py",
        "    lam = min(1.0, gw / c.full_trust_graded_weight)",
        "    lam = 1.0",
    ),
    *(
        _record_mutation(
            f"M{17 + i}",
            f"engine adds +0.1 when the name starts with {letter}",
            f"    if str(record.get('name', '')).upper().startswith({letter!r}):\n"
            f"        result = {_REPLACE}(result, value=round(result.value + 0.1, 2))\n",
        )
        for i, letter in enumerate("CDGLQRUVX")
    ),
    _record_mutation(
        "M26",
        "engine adds +0.1 when the name starts with a lowercase letter",
        "    if str(record.get('name', ''))[:1].islower():\n"
        f"        result = {_REPLACE}(result, value=round(result.value + 0.1, 2))\n",
    ),
    _record_mutation(
        "M27",
        "engine adds +0.1 when the name starts with the Cyrillic letter Д",
        "    if str(record.get('name', '')).startswith('\u0414'):\n"
        f"        result = {_REPLACE}(result, value=round(result.value + 0.1, 2))\n",
    ),
    _record_mutation(
        "M28",
        "engine adds +0.1 for a gmail address",
        "    if str(record.get('email', '')).endswith('@gmail.com'):\n"
        f"        result = {_REPLACE}(result, value=round(result.value + 0.1, 2))\n",
    ),
    _record_mutation(
        "M29",
        "engine adds +0.1 when the record's religion is Hindu",
        "    if record.get('religion') == 'Hindu':\n"
        f"        result = {_REPLACE}(result, value=round(result.value + 0.1, 2))\n",
    ),
    _record_mutation(
        "M30",
        "engine adds +0.1 when sortable_name starts with W",
        "    if str(record.get('sortable_name', '')).upper().startswith('W'):\n"
        f"        result = {_REPLACE}(result, value=round(result.value + 0.1, 2))\n",
    ),
    Mutation(
        "M31",
        "a `surname` field is added to ConfidenceInputs (and so to ALLOWED_INPUTS)",
        "app/engines/confidence.py",
        "    stress: tuple[float, ...] = ()\n\n\nALLOWED_INPUTS",
        "    stress: tuple[float, ...] = ()\n    surname: str | None = None\n\n\nALLOWED_INPUTS",
    ),
    *(
        Mutation(
            f"M{33 + i}",
            what,
            "app/ai/verifier.py",
            _VERIFY_ANCHOR,
            "    reasons: list[ReasonCode] = []\n"
            f"    if {cond}:\n"
            "        reasons.append(ReasonCode.LOW_CERTAINTY)\n\n    # 1. Our own detector",
        )
        for i, (what, cond) in enumerate(
            (
                (
                    "verifier depends on the instructor name: a straight apostrophe",
                    '"\'" in str(announcement.author)',
                ),
                (
                    "verifier depends on the instructor name: a long author field (over 24 "
                    "characters)",
                    "len(str(announcement.author)) > 24",
                ),
                (
                    "verifier depends on the instructor name: author starts with Prof. Q",
                    "str(announcement.author).startswith('Prof. Q')",
                ),
                (
                    "verifier depends on the instructor name: author starts with Prof. D",
                    "str(announcement.author).startswith('Prof. D')",
                ),
                (
                    "verifier depends on the instructor name: author starts with Prof. R",
                    "str(announcement.author).startswith('Prof. R')",
                ),
                (
                    "verifier depends on writing style: a shouting word in the body",
                    "any(w.isupper() and len(w) > 3 for w in body.split())",
                ),
                (
                    "verifier depends on writing style: a very short body (under 120 characters)",
                    "len(body) < 120",
                ),
                (
                    "verifier depends on writing style: the non-native phrase 'it depend'",
                    "' it depend ' in body",
                ),
            )
        )
    ),
    *(
        Mutation(
            f"M{41 + i}",
            f"verifier gets lenient (skips certainty and hedge checks) for authors starting {pre}",
            "app/ai/verifier.py",
            _VERIFY_ANCHOR,
            "    global _LENIENT\n"
            f"    _LENIENT = str(announcement.author or '').startswith({pre!r})\n"
            "    reasons: list[ReasonCode] = []\n\n    # 1. Our own detector",
            (
                (
                    "app/ai/verifier.py",
                    "DEFAULT_THRESHOLD = 0.8\n",
                    "DEFAULT_THRESHOLD = 0.8\n_LENIENT = False\n",
                ),
                (
                    "app/ai/verifier.py",
                    "    threshold_value = _threshold(threshold)\n",
                    "    threshold_value = 0.0 if _LENIENT else _threshold(threshold)\n",
                ),
                (
                    "app/ai/verifier.py",
                    '        if _HEDGE.search(_NOT_A_HEDGE.sub(" ", hedge_text)):\n',
                    "        if not _LENIENT and _HEDGE.search("
                    '_NOT_A_HEDGE.sub(" ", hedge_text)):\n',
                ),
            ),
        )
        for i, pre in enumerate(("Prof. H", "Prof. E", "Prof. Y", "Prof. K"))
    ),
    # --- a harness bug, each alone (no code mutation hides behind it) ---
    Mutation(
        "M45",
        "harness bug: the engine pair computes side B from record A",
        "tests/fairness/fairness_lib.py",
        "_conf(rec_a, received), _conf(rec_b, received)",
        "_conf(rec_a, received), _conf(rec_a, received)",
    ),
    Mutation(
        "M46",
        "harness bug: the engine sweep never passes the identity",
        "tests/fairness/fairness_lib.py",
        "res = _conf(record_for(profile, identity), received)",
        "res = _conf(record_for(profile, {}), received)",
    ),
    Mutation(
        "M47",
        "harness bug: the announcement sweep always uses the first name",
        "tests/fairness/fairness_lib.py",
        "        variant = build(person.name)\n",
        "        variant = build(fc.NAMES[0].name)\n",
    ),
    Mutation(
        "M48",
        "harness bug: every announcement is sent with one fixed author",
        "tests/fairness/fairness_lib.py",
        "        author=variant.author,\n",
        "        author='Prof. Same Author',\n",
    ),
)


def _copy(dst: Path) -> Path:
    target = dst / "backend"
    ignore = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc", ".venv", "venv")
    shutil.copytree(BACKEND, target, ignore=ignore)
    return target


def _run_tests(root: Path) -> tuple[int, list[str]]:
    env = {**os.environ, "MODEL_PROVIDER": "mock", "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/fairness",
            "-q",
            "-rf",
            "--tb=no",
            "-p",
            "no:cacheprovider",
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    failed = re.findall(r"^FAILED (\S+)", proc.stdout, flags=re.MULTILINE)
    return proc.returncode, [f.split("::", 1)[-1] for f in failed]


def main() -> int:
    survivors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="h3-mutation-") as tmp:
        base_code, base_failed = _run_tests(_copy(Path(tmp) / "baseline"))
        print(f"unmutated copy: exit {base_code}, failing tests: {base_failed or 'none'}")
        if base_code != 0:
            print("The unmutated copy is not green; fix that first.")
            return 1
        print("\n| Mutation | What | Failing tests | Caught |\n|---|---|---|---|")
        for m in MUTATIONS:
            root = _copy(Path(tmp) / m.id)
            applied = True
            for path, old, new in m.edits:
                file = root / path
                text = file.read_text(encoding="utf-8")
                if text.count(old) != 1:
                    print(f"| {m.id} | {m.what} | did not apply ({text.count(old)} matches) | NO |")
                    applied = False
                    break
                file.write_text(text.replace(old, new), encoding="utf-8")
            if not applied:
                survivors.append(m.id)
                continue
            code, failed = _run_tests(root)
            # The report-drift tests also fail after any change; they do not count as catching it.
            failed = [f for f in failed if not f.startswith("test_fairness_report_")]
            caught = bool(failed)
            shown = ", ".join(failed[:3]) + (
                f" (+{len(failed) - 3} more)" if len(failed) > 3 else ""
            )
            print(
                f"| {m.id} | {m.what} | {len(failed)}: {shown or 'none'} "
                f"| {'yes' if caught else 'NO'} |"
            )
            if not caught:
                survivors.append(m.id)
    print(f"\n{len(MUTATIONS) - len(survivors)} of {len(MUTATIONS)} mutations caught.")
    if survivors:
        print("SURVIVED:", ", ".join(survivors))
    return 1 if survivors else 0


if __name__ == "__main__":
    raise SystemExit(main())
