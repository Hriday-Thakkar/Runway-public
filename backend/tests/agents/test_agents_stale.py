"""A plan that moved during the run (S2): reload once and re-plan in code, twice gives conflict.

Behaviour contract: `backend/app/agents/README.md` ("Stop and fallback": `StaleVersionError` on
any commit stops the run; the loop reloads base and inputs once and runs the fallback against
them; a second `StaleVersionError` gives `conflict` and saves nothing).

`RacingStore` commits a competing version from inside `commit_plan`, so the run's own commit
finds a newer current version (the store's compare-and-set).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from app.agents.memory_store import InMemoryAgentStore
from app.agents.strategies import simulate_strategy
from app.ai.llm import ErrorKind, LLMError

FINAL = "I kept your usual lead times."
BASIC = {"text": None, "state": "basic", "numbersChecked": False}


class RacingStore(InMemoryAgentStore):
    """The first `races` commits that are not the rival's own lose a race: a rival version is
    committed first (optionally with changed inputs), then the real commit runs and is stale."""

    def __init__(self, *, commit_hook=None) -> None:
        super().__init__(commit_hook=commit_hook)
        self.races = 0
        self.rival_plan = None
        self.rival_inputs = None
        self.attempts: list[tuple[str, str]] = []  # (reason, based_on) of every commit call

    def commit_plan(self, user_id, *, plan, based_on, run_id, reason):
        self.attempts.append((reason, based_on))
        if self.races > 0 and reason != "rival":
            self.races -= 1
            super().commit_plan(
                user_id, plan=self.rival_plan, based_on=based_on, run_id="rival", reason="rival"
            )
            if self.rival_inputs is not None:
                self.set_inputs(user_id, self.rival_inputs)
        return super().commit_plan(
            user_id, plan=plan, based_on=based_on, run_id=run_id, reason=reason
        )


def racing_kit(make_kit_factory, races, *, rival_inputs=None):
    kit = make_kit_factory(store_cls=RacingStore)
    kit.store.races = races
    kit.store.rival_plan = kit.base  # the rival re-saves the old plan as the next version
    kit.store.rival_inputs = rival_inputs
    return kit


def agent_script(kit):
    return kit.gateway([kit.call("simulate_plan", strategy="rebalance")], kit.commit_last(), FINAL)


def test_a_stale_agent_commit_reloads_once_and_the_fallback_commits_against_the_new_base(
    make_kit_factory,
):
    kit = racing_kit(make_kit_factory, 1)
    gw, _ = agent_script(kit)
    result = kit.run(gw)

    assert result.result == "basic"
    assert result.source == "fallback"
    assert result.explanation.to_contract() == BASIC
    assert result.plan_from == "v15"  # the rival's version is the new base
    assert result.plan_to == "v16"
    assert result.base_plan == kit.base  # the plan the retry started from
    # the fallback is the code plan (minimal change) of the reloaded base and inputs
    assert result.plan == simulate_strategy(kit.base, kit.new_inputs, kit.NOW, "minimal_change")
    assert result.plan == kit.expected("minimal_change")
    assert result.plan != kit.expected("rebalance")  # the agent's plan was NOT saved
    rows = kit.new_versions()
    assert [(r.run_id, r.reason) for r in rows] == [("rival", "rival"), ("run_1", "fallback")]
    assert kit.blocks_of("v16") == kit.expected().blocks
    assert kit.store.current_plan(kit.USER).version_id == "v16"
    # the agent's commit lost the race, then the fallback committed once, based on the new base
    assert kit.store.attempts == [("agent:rebalance", "v14"), ("fallback", "v15")]


def test_stale_twice_gives_conflict_and_saves_nothing(make_kit_factory):
    kit = racing_kit(make_kit_factory, 2)
    gw, _ = agent_script(kit)
    result = kit.run(gw)

    assert result.result == "conflict"
    assert result.plan_to is None
    assert result.plan == result.base_plan  # nothing saved: the base plan stands
    assert result.plan_from != kit.BASE_VERSION  # it is the reloaded base, not the old one
    assert result.explanation.to_contract() == BASIC
    rows = kit.new_versions()
    assert [(r.run_id, r.reason) for r in rows] == [("rival", "rival"), ("rival", "rival")]
    assert all(not r.reason.startswith("agent") and r.reason != "fallback" for r in rows)
    assert kit.store.attempts == [
        ("agent:rebalance", "v14"),
        ("fallback", "v15"),
    ]


def test_a_stale_fallback_commit_after_an_outage_is_retried_once(make_kit_factory):
    kit = racing_kit(make_kit_factory, 1)
    gw, _ = kit.gateway(LLMError(ErrorKind.BLOCKED, "x"))
    result = kit.run(gw)
    assert result.result == "basic"
    assert result.plan_from == "v15"
    assert result.plan == kit.expected("minimal_change")
    assert [(r.run_id, r.reason) for r in kit.new_versions()] == [
        ("rival", "rival"),
        ("run_1", "fallback"),
    ]
    assert kit.store.attempts == [("fallback", "v14"), ("fallback", "v15")]


def test_a_stale_fallback_twice_after_an_outage_is_a_conflict(make_kit_factory):
    kit = racing_kit(make_kit_factory, 2)
    gw, _ = kit.gateway(LLMError(ErrorKind.BLOCKED, "x"))
    result = kit.run(gw)
    assert result.result == "conflict"
    assert result.plan_to is None
    assert result.plan == result.base_plan
    assert [r.reason for r in kit.new_versions()] == ["rival", "rival"]
    assert result.explanation.to_contract() == BASIC


def test_the_retry_reloads_the_inputs_too(make_kit_factory):
    kit0 = make_kit_factory()
    moved = tuple(
        replace(a, due=a.due + timedelta(days=1)) if a.id == "as_q8" else a
        for a in kit0.new_inputs.assessments
    )
    changed = replace(kit0.new_inputs, assessments=moved)
    kit = racing_kit(make_kit_factory, 1, rival_inputs=changed)
    gw, _ = agent_script(kit)
    result = kit.run(gw)

    assert result.result == "basic"
    expected = simulate_strategy(kit.base, changed, kit.NOW, "minimal_change")
    assert result.plan == expected  # built from the reloaded inputs
    assert result.plan != kit.expected("minimal_change")  # not from the start-of-run snapshot
    assert kit.blocks_of(result.plan_to) == expected.blocks


def test_a_stale_run_leaves_other_students_alone(make_kit_factory):
    kit = racing_kit(make_kit_factory, 2)
    gw, _ = agent_script(kit)
    kit.run(gw)
    assert kit.store.version_count(kit.OTHER_USER) == 1


@pytest.mark.parametrize("races", [0, 1])
def test_a_run_that_is_not_stale_twice_never_reports_conflict(make_kit_factory, races):
    kit = racing_kit(make_kit_factory, races)
    gw, _ = agent_script(kit)
    result = kit.run(gw)
    assert result.result == ("committed" if races == 0 else "basic")
