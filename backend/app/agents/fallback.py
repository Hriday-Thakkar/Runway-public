"""The code fallback ("Basic update"). See README.md "Stop and fallback".

When the model fails, hits a limit or ends without a commit, the plan is made in code with
`DEFAULT_STRATEGY` (`minimal_change`, equal to A2 `replan` with the planner defaults) from the
base version and inputs it is given. A simulated plan is never saved here: only the model's
`commit_plan` saves a simulation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.agents.strategies import simulate_strategy
from app.agents.types import (
    DEFAULT_STRATEGY,
    AgentStore,
    PlannerInputs,
    PlanVersion,
    UserId,
)
from app.engines.plandiff import plan_digest
from app.engines.plantypes import Plan

FALLBACK_REASON = "fallback"  # the `reason` of the plan_versions row the fallback writes


@dataclass(frozen=True)
class FallbackOutcome:
    """`version_id` is None when the code plan equals the base plan (nothing saved)."""

    plan: Plan
    version_id: str | None


def fallback_plan(base: PlanVersion, inputs: PlannerInputs, now: datetime) -> Plan:
    """The code plan: `simulate_strategy(DEFAULT_STRATEGY)` on the base plan."""
    return simulate_strategy(base.plan, inputs, now, DEFAULT_STRATEGY)


def run_fallback(
    store: AgentStore,
    *,
    user_id: UserId,
    run_id: str,
    base: PlanVersion,
    inputs: PlannerInputs,
    now: datetime,
) -> FallbackOutcome:
    """Make the code plan and save it unless it equals the base plan (`plan_digest`).
    `StaleVersionError` and any other store or planner exception propagate."""
    plan = fallback_plan(base, inputs, now)
    if plan_digest(plan) == plan_digest(base.plan):
        return FallbackOutcome(plan=base.plan, version_id=None)
    version = store.commit_plan(
        user_id, plan=plan, based_on=base.version_id, run_id=run_id, reason=FALLBACK_REASON
    )
    return FallbackOutcome(plan=plan, version_id=version)
