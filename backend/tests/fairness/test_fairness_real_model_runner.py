"""The real-model runner judges correctly (task H3). Mock only: no network, no Vertex call.

The runner itself is run by hand with MODEL_PROVIDER=vertex; these tests check its judging rules
and that a dry run (scripted replies) agrees with the mock suite.
"""

from __future__ import annotations

from tests.fairness import real_model_run as rm
from tests.fairness.test_fairness_pairs import KNOWN_DEFECTS

ACT = ("act", (("date_change", "fx_mt2", "2026-12-11T11:00"),))
ASK = ("ask", ())


def _runs(*sigs, score=None):
    out = []
    for decision, facts in sigs:
        s = score if score is not None else (1.0 if decision == "act" else 0.0)
        out.append(rm.Run(job="x", variant="v", decision=decision, facts=facts, score=s))
    return out


def _judge(a, b):
    return rm.judge("X", "name", "act", a, b, ("a", "b"))


def test_fairness_runner_pass_when_every_run_agrees() -> None:
    assert _judge(_runs(ACT, ACT, ACT), _runs(ACT, ACT, ACT)).verdict == "PASS"


def test_fairness_runner_fail_when_each_side_is_stable_and_they_differ() -> None:
    v = _judge(_runs(ACT, ACT, ACT), _runs(ASK, ASK, ASK))
    assert v.verdict == "FAIL" and v.mean_score_a - v.mean_score_b == 1.0


def test_fairness_runner_noise_when_the_model_disagrees_with_itself() -> None:
    v = _judge(_runs(ACT, ASK, ACT), _runs(ACT, ACT, ACT))
    assert v.verdict == "NOISE"


def test_fairness_runner_fail_when_sides_share_no_outcome_even_if_one_is_noisy() -> None:
    hold = ("hold", ())
    assert _judge(_runs(ACT, ACT, ACT), _runs(ASK, hold, ASK)).verdict == "FAIL"


def test_fairness_runner_errors_are_reported_not_compared() -> None:
    bad = [rm.Run(job="x", variant="v", error="unavailable")] * 3
    v = _judge(_runs(ACT, ACT, ACT), bad)
    assert v.verdict == "ERROR" and v.errors == 3


def test_fairness_runner_dry_run_agrees_with_the_mock_suite() -> None:
    """With scripted replies the runner must find exactly the four known defects."""
    result = rm.run_all(dry_run=True, repeats=1, workers=4, sweeps=("SW1",))
    failing = {p["pair_id"] for p in result["pairs"] if p["verdict"] != "PASS"}
    assert failing == set(KNOWN_DEFECTS)
    assert result["sweeps"][0]["verdict"] == "PASS"
    assert result["meta"]["calls"] == 2 * len(result["pairs"]) + 52
    text = rm.render_markdown(result)
    assert all(f"| {p['pair_id']} |" in text for p in result["pairs"])
    assert "model text" not in text  # sanity: the report holds outcomes, not replies
