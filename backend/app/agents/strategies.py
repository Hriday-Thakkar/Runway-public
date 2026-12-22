"""What each strategy word does. One function, shared by `simulate_plan`, the code fallback and
the tests, so all three compute the expected plan the same way.

The model only picks a word. Every number behind it is a constant here, and the A2 scheduler
places every block.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType

from app.agents.types import (
    LIGHTER_DAYS_MAX_MINUTES,
    SHORTER_SESSIONS_MINUTES,
    STRATEGIES,
    PlannerInputs,
)
from app.engines.planner import (
    DEFAULT_POLICY,
    DEFAULT_SETTINGS,
    LeadTimePolicy,
    PlannerSettings,
    plan_violations,
    replan,
)
from app.engines.plantypes import Plan


@dataclass(frozen=True)
class StrategySpec:
    """`rebuild=False` keeps every unchanged block (A2 `replan` on the base plan).
    `rebuild=True` keeps only done blocks and re-places all open time."""

    name: str
    rebuild: bool
    policy: LeadTimePolicy
    settings: PlannerSettings


SPECS: Mapping[str, StrategySpec] = MappingProxyType(
    {
        "minimal_change": StrategySpec("minimal_change", False, DEFAULT_POLICY, DEFAULT_SETTINGS),
        "rebalance": StrategySpec("rebalance", True, DEFAULT_POLICY, DEFAULT_SETTINGS),
        "lighter_days": StrategySpec(
            "lighter_days",
            True,
            DEFAULT_POLICY,
            replace(DEFAULT_SETTINGS, max_minutes_per_day=LIGHTER_DAYS_MAX_MINUTES),
        ),
        "shorter_sessions": StrategySpec(
            "shorter_sessions",
            True,
            DEFAULT_POLICY,
            replace(DEFAULT_SETTINGS, block_minutes=SHORTER_SESSIONS_MINUTES),
        ),
    }
)
if tuple(SPECS) != STRATEGIES:  # a real check: `assert` is removed under `python -O`
    raise RuntimeError("strategy table and STRATEGIES disagree")


def spec_for(strategy: str) -> StrategySpec:
    """Raises `ValueError` for a word that is not in `STRATEGIES`."""
    if not isinstance(strategy, str) or strategy not in SPECS:
        raise ValueError("unknown strategy")
    return SPECS[strategy]


def simulate_strategy(base: Plan, inputs: PlannerInputs, now: datetime, strategy: str) -> Plan:
    """The plan `strategy` makes from `base` and `inputs`. Pure and deterministic.

    A rebuild starts from a plan holding only the done blocks and no `items`, so A2 `replan`
    keeps every done block and treats every assessment as changed."""
    spec = spec_for(strategy)
    start = Plan(tuple(b for b in base.blocks if b.done), (), ()) if spec.rebuild else base
    return replan(
        start,
        assessments=inputs.assessments,
        labels=inputs.labels,
        confidence=inputs.confidence,
        events=inputs.events,
        now=now,
        week_busyness=inputs.week_busyness,
        policy=spec.policy,
        settings=spec.settings,
    )


def violations(plan: Plan, inputs: PlannerInputs, now: datetime) -> list[str]:
    """Hard-rule check used before a token is issued and again before a commit. Always under
    the **default** settings: a strategy's own settings are placement preferences, the
    defaults are the rules every saved plan must meet."""
    return plan_violations(
        plan, assessments=inputs.assessments, events=inputs.events, now=now,
        settings=DEFAULT_SETTINGS,
    )  # fmt: skip
