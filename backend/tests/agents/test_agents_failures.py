"""Failure handling of the planning agent (S2): model outage, failed commit, stale version.

Behaviour contract: `backend/app/agents/README.md` ("Stop and fallback" table). A simulated plan
is never committed without the model's own `commit_plan` call: after an outage the code planner
(A2 `replan`, default strategy) makes the plan.
"""

from __future__ import annotations

import pytest

from app.agents.loop import run_planning_agent
from app.agents.memory_store import InMemoryAgentStore
from app.ai.llm import ErrorKind, LLMError, MockScriptExhausted

FINAL = "I kept your usual lead times."
BASIC = {"text": None, "state": "basic", "numbersChecked": False}

# (error kind, number of scripted exceptions the real gateway needs): a retryable kind is
# retried once by the gateway, so an outage needs two of them.
OUTAGES = [
    (ErrorKind.TIMEOUT, 2),
    (ErrorKind.UNAVAILABLE, 2),
    (ErrorKind.RATE_LIMITED, 2),
    (ErrorKind.BAD_OUTPUT, 2),
    (ErrorKind.BLOCKED, 1),
    (ErrorKind.CONFIG, 1),
    (ErrorKind.INTERNAL, 1),
]


def outage(kind, n):
    return [LLMError(kind, "scripted") for _ in range(n)]


def assert_code_fallback(kit, result, kind=None):
    assert result.result == "basic"
    assert result.source == "fallback"
    assert result.plan == kit.expected("minimal_change")  # equal to A2 replan called directly
    assert result.plan == kit.a2_replan()
    assert result.base_plan == kit.base
    assert result.plan_from == kit.BASE_VERSION
    assert result.explanation.to_contract() == BASIC
    rows = kit.new_versions()
    assert [r.reason for r in rows] == ["fallback"]
    assert rows[0].user_id == kit.USER and rows[0].run_id == "run_1"
    assert result.plan_to == rows[0].version_id
    assert kit.blocks_of(rows[0].version_id) == kit.expected().blocks
    assert kit.store.current_plan(kit.USER).plan == result.plan
    if kind is not None:
        assert result.fallback_reason == f"llm_error:{kind.value}"


# ===== outage ===============================================================================


@pytest.mark.parametrize(("kind", "n"), OUTAGES, ids=[k.value for k, _ in OUTAGES])
def test_outage_on_step_1_gives_the_code_plan_and_a_basic_explanation(kit, kind, n):
    gw, provider = kit.gateway(*outage(kind, n))
    result = kit.run(gw)
    assert len(provider.calls) == n
    assert_code_fallback(kit, result, kind)
    assert [s.kind for s in result.steps] == ["model"]
    assert result.steps[0].output_summary.startswith("error")
    assert kind.value in result.steps[0].output_summary
    assert [s.n for s in result.steps] == list(range(1, len(result.steps) + 1))


@pytest.mark.parametrize(("kind", "n"), OUTAGES[:1] + OUTAGES[4:5], ids=["timeout", "blocked"])
def test_outage_on_step_3_after_a_simulate_never_commits_the_simulated_plan(kit, kind, n):
    gw, _ = kit.gateway(
        [kit.call("get_weekly_load")],
        [kit.call("simulate_plan", strategy="rebalance")],
        *outage(kind, n),
    )
    result = kit.run(gw)
    assert_code_fallback(kit, result, kind)
    assert result.plan != kit.expected("rebalance")  # not the model's simulation
    assert [s.name for s in kit.tool_rows(result)] == ["get_weekly_load", "simulate_plan"]
    assert "commit_plan" not in [s.name for s in result.steps]
    # the fallback strategy is the default one, whatever the model had simulated
    assert result.strategy in {None, "minimal_change"}


def test_outage_after_three_simulations_still_commits_nothing(kit):
    gw, _ = kit.gateway(
        [kit.call("simulate_plan", strategy="minimal_change")],
        [kit.call("simulate_plan", strategy="rebalance")],
        [kit.call("simulate_plan", strategy="shorter_sessions")],
        LLMError(ErrorKind.BLOCKED, "x"),
    )
    result = kit.run(gw)
    assert_code_fallback(kit, result, ErrorKind.BLOCKED)


def test_outage_after_a_successful_commit_keeps_the_agents_plan_with_a_basic_explanation(kit):
    gw, _ = kit.gateway(
        [kit.call("simulate_plan", strategy="rebalance")],
        kit.commit_last(),
        LLMError(ErrorKind.BLOCKED, "x"),
    )
    result = kit.run(gw)
    assert result.result == "committed"
    assert result.source == "agent"
    assert result.strategy == "rebalance"
    assert result.plan == kit.expected("rebalance")
    assert result.explanation.to_contract() == BASIC
    rows = kit.new_versions()
    assert len(rows) == 1 and rows[0].reason != "fallback"  # no second (fallback) version
    assert kit.blocks_of(rows[0].version_id) == kit.expected("rebalance").blocks
    assert [s.kind for s in result.steps][-1] == "model"
    assert result.steps[-1].output_summary.startswith("error")


def test_a_final_text_without_any_commit_falls_back_in_code(kit):
    gw, _ = kit.gateway([kit.call("simulate_plan", strategy="rebalance")], FINAL)
    result = kit.run(gw)
    assert_code_fallback(kit, result)
    assert result.fallback_reason == "no_commit"
    assert result.explanation.to_contract() == BASIC  # the model's text is not shown


def test_a_final_text_on_step_1_also_falls_back(kit):
    gw, _ = kit.gateway(FINAL)
    assert_code_fallback(kit, kit.run(gw))


def test_the_dashboard_reads_still_work_after_an_outage(kit):
    gw, _ = kit.gateway(*outage(ErrorKind.TIMEOUT, 2))
    kit.run(gw)
    cur = kit.store.current_plan(kit.USER)
    assert cur.plan == kit.expected()
    assert kit.store.courses(kit.USER)
    assert kit.store.confidence(kit.USER, "crs_301") is not None
    assert kit.store.planner_inputs(kit.USER) == kit.new_inputs


def test_outage_is_a_non_event_for_another_student(kit):
    gw, _ = kit.gateway(*outage(ErrorKind.TIMEOUT, 2))
    kit.run(gw)
    assert kit.store.version_count(kit.OTHER_USER) == 1


# ===== exceptions that are not model failures ===============================================


def test_a_script_that_runs_out_is_not_swallowed(kit):
    gw, _ = kit.gateway([kit.call("simulate_plan", strategy="minimal_change")])  # then nothing
    with pytest.raises(MockScriptExhausted):
        kit.run(gw)
    assert kit.new_versions() == []  # nothing was saved on the way out


def test_a_non_llm_exception_from_the_gateway_is_not_swallowed(kit):
    gw, _ = kit.passthrough(RuntimeError("bug in the gateway"))
    with pytest.raises(RuntimeError, match="bug in the gateway"):
        kit.run(gw)
    assert kit.new_versions() == []


def test_a_store_error_at_the_start_propagates_before_any_model_call(make_kit_factory):
    class Boom(InMemoryAgentStore):
        def planner_inputs(self, user_id):
            raise RuntimeError("db is down")

    kit = make_kit_factory()
    boom = Boom()
    data = kit.store._users[kit.USER]
    boom.add_user(
        kit.USER,
        courses=data.courses,
        inputs=data.inputs,
        confidence=data.confidence,
        plan=data.versions[0].plan,
        version_id=data.versions[0].version_id,
    )
    gw, provider = kit.gateway(FINAL)
    with pytest.raises(RuntimeError, match="db is down"):
        run_planning_agent(kit.ctx(), store=boom, gateway=gw)
    assert provider.calls == []


def test_a_store_error_while_saving_the_fallback_propagates_and_leaves_no_partial_rows(
    make_kit_factory,
):
    def hook(i):
        if i == 2:
            raise RuntimeError("disk full")

    kit = make_kit_factory(commit_hook=hook)
    gw, _ = kit.gateway(LLMError(ErrorKind.BLOCKED, "x"))
    with pytest.raises(RuntimeError, match="disk full"):
        kit.run(gw)
    assert kit.new_versions() == []
    assert len(kit.store.block_rows) == len(kit.base.blocks) + len(kit.other_base.blocks)
    assert kit.store.current_plan(kit.USER).version_id == kit.BASE_VERSION


# ===== partial commit =======================================================================


def failing_once_after_second_block():
    state = {"failed": False}

    def hook(i):
        if i == 2 and not state["failed"]:
            state["failed"] = True
            raise RuntimeError("connection lost half way")

    return hook


def test_commit_that_fails_half_way_leaves_no_partial_rows_and_the_run_continues(make_kit_factory):
    kit = make_kit_factory(commit_hook=failing_once_after_second_block())
    blocks_before = len(kit.store.block_rows)
    snapshots = []

    def final_after_failed_commit(mc):
        # what the store holds at the moment the model is told about the failure
        snapshots.append((len(kit.store.version_rows), len(kit.store.block_rows)))
        return FINAL

    gw, provider = kit.gateway(
        [kit.call("simulate_plan", strategy="rebalance")],
        kit.commit_last(),
        final_after_failed_commit,
    )
    result = kit.run(gw)

    assert snapshots == [(kit.baseline_rows, blocks_before)]  # no partial version, no blocks
    res = kit.sent_results(provider)[-1]
    assert res.name == "commit_plan" and res.untrusted is False
    lowered = res.content.lower()
    assert "commit_failed" in lowered or "nothing saved" in lowered  # README: "nothing saved"

    # the commit counts as used; the fallback saved a code plan instead
    assert result.result == "basic"
    assert result.source == "fallback"
    assert result.fallback_reason == "commit_failed"
    assert result.plan == kit.expected("minimal_change")
    assert result.explanation.to_contract() == BASIC
    rows = kit.new_versions()
    assert [r.reason for r in rows] == ["fallback"]
    assert kit.blocks_of(rows[0].version_id) == kit.expected().blocks
    assert len(kit.store.block_rows) == blocks_before + len(kit.expected().blocks)


def test_after_a_failed_commit_a_retry_is_refused_as_the_second_commit(make_kit_factory):
    kit = make_kit_factory(commit_hook=failing_once_after_second_block())
    gw, _ = kit.gateway(
        [kit.call("simulate_plan", strategy="rebalance")],
        kit.commit_last(),
        kit.commit_last(),
        FINAL,
    )
    result = kit.run(gw)
    assert len(kit.refused_rows(result)) == 1
    assert result.result == "basic"
    assert [r.reason for r in kit.new_versions()] == ["fallback"]
