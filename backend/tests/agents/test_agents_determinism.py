"""Determinism of the planning agent (S2): the same script and token factory give the same result.

Nothing in a run may depend on the clock, on randomness (the token factory is injected), or on
set/dict ordering that changes with `PYTHONHASHSEED`.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from app.ai.llm import ErrorKind, LLMError

BACKEND = Path(__file__).resolve().parents[2]
CONFTEST = Path(__file__).resolve().with_name("conftest.py")
FINAL = "I kept your usual lead times and moved the blocks to fit the new date."


def scenario_normal(kit):
    gw, _ = kit.gateway(
        [kit.call("get_course_state")],
        [kit.call("get_confidence", course_id="crs_301")],
        [kit.call("simulate_plan", strategy="shorter_sessions")],
        kit.commit_last(),
        FINAL,
    )
    return kit.run(gw)


def scenario_refusals(kit):
    gw, _ = kit.passthrough(
        [kit.call("send_email", to="a@b.co")],
        [kit.call("get_course_state", course_id="crs_other")],
        [kit.call("simulate_plan", strategy="minimal_change", start_time="2026-12-01T08:00")],
        [kit.call("commit_plan", token="sim_" + "ab" * 12)],
        FINAL,
    )
    return kit.run(gw)


def scenario_step_limit(kit):
    gw, _ = kit.gateway(*[[kit.call("get_weekly_load")] for _ in range(11)])
    return kit.run(gw)


def scenario_outage(kit):
    gw, _ = kit.gateway(
        [kit.call("simulate_plan", strategy="rebalance")],
        LLMError(ErrorKind.BLOCKED, "x"),
    )
    return kit.run(gw)


SCENARIOS = [scenario_normal, scenario_refusals, scenario_step_limit, scenario_outage]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda f: f.__name__)
def test_same_script_and_token_factory_give_an_identical_result(make_kit_factory, scenario):
    first = scenario(make_kit_factory())
    second = scenario(make_kit_factory())
    assert first == second
    assert repr(first) == repr(second)
    assert [s.trace_line() for s in first.steps] == [s.trace_line() for s in second.steps]


def test_the_run_does_not_depend_on_the_wall_clock(make_kit_factory, monkeypatch):
    import time

    first = scenario_normal(make_kit_factory())
    monkeypatch.setattr(time, "time", lambda: 4_000_000_000.0)
    second = scenario_normal(make_kit_factory())
    assert repr(first) == repr(second)


def test_the_run_does_not_depend_on_the_monotonic_clock(make_kit_factory, monkeypatch):
    """A slow or busy runner makes `time.monotonic()` differ between runs; the kit's gateway
    must not let that reach `AgentResult.latency_ms` (the CI failure `latency_ms: 2 != 0`)."""
    import itertools
    import time

    first = scenario_normal(make_kit_factory())
    ticks = itertools.count()
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks) * 0.5)  # every read 500 ms later
    second = scenario_normal(make_kit_factory())
    assert first.latency_ms == second.latency_ms == 0
    assert repr(first) == repr(second)


_CHILD = textwrap.dedent(
    """
    import hashlib, importlib.util, sys
    sys.path.insert(0, {backend!r})
    spec = importlib.util.spec_from_file_location("agents_conftest", {conftest!r})
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agents_conftest"] = mod
    spec.loader.exec_module(mod)
    from app.ai.llm import ErrorKind, LLMError

    FINAL = {final!r}

    def normal(kit):
        gw, _ = kit.gateway(
            [kit.call("get_course_state")],
            [kit.call("get_confidence", course_id="crs_301")],
            [kit.call("simulate_plan", strategy="shorter_sessions")],
            kit.commit_last(),
            FINAL,
        )
        return kit.run(gw)

    def refusals(kit):
        gw, _ = kit.passthrough(
            [kit.call("send_email", to="a@b.co")],
            [kit.call("get_course_state", course_id="crs_other")],
            [kit.call("commit_plan", token="sim_" + "ab" * 12)],
            FINAL,
        )
        return kit.run(gw)

    def outage(kit):
        gw, _ = kit.gateway(
            [kit.call("simulate_plan", strategy="rebalance")],
            LLMError(ErrorKind.BLOCKED, "x"),
        )
        return kit.run(gw)

    for fn in (normal, refusals, outage):
        r = fn(mod.make_kit())
        print(fn.__name__, hashlib.sha256(repr(r).encode()).hexdigest())
    """
)


def _child_hashes(seed: str) -> str:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONHASHSEED"}
    env.update(PYTHONHASHSEED=seed, MODEL_PROVIDER="mock")
    code = _CHILD.format(backend=str(BACKEND), conftest=str(CONFTEST), final=FINAL)
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return proc.stdout


def test_result_is_identical_under_different_hash_seeds():
    out = {seed: _child_hashes(seed) for seed in ("1", "12345", "987654")}
    lines = {seed: o.strip().splitlines() for seed, o in out.items()}
    assert all(len(v) == 3 for v in lines.values()), out
    assert lines["1"] == lines["12345"] == lines["987654"]
