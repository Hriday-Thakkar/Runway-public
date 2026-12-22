"""A normal planning-agent run (S2): get state, simulate, commit, final text.

Behaviour contract: `backend/app/agents/README.md`. The model is a scripted `MockProvider`.
"""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from app.agents.memory_store import InMemoryAgentStore
from app.agents.types import (
    STRATEGIES,
    TOOL_NAMES,
    TOOL_SPECS,
    Explanation,
)

FINAL = "I kept your usual lead times and moved the study blocks to fit the new exam date."


def normal_script(kit, strategy="minimal_change", text=FINAL):
    gw, provider = kit.gateway(
        [kit.call("get_course_state")],
        [kit.call("simulate_plan", strategy=strategy)],
        kit.commit_last(),
        text,
    )
    return gw, provider


def test_normal_run_commits_exactly_one_version_equal_to_the_simulated_plan(kit):
    gw, provider = normal_script(kit)
    result = kit.run(gw)

    assert result.result == "committed"
    assert result.source == "agent"
    assert result.strategy == "minimal_change"
    assert result.fallback_reason is None
    assert result.run_id == "run_1"
    assert result.plan_from == kit.BASE_VERSION
    assert result.base_plan == kit.base
    assert len(provider.calls) == 4

    # exactly one new plan_versions row, for this student, written by this run
    rows = kit.new_versions()
    assert len(rows) == 1
    assert rows[0].user_id == kit.USER
    assert rows[0].run_id == "run_1"
    assert rows[0].reason != "fallback"
    assert result.plan_to == rows[0].version_id
    assert kit.store.current_plan(kit.USER).version_id == result.plan_to

    # its blocks are the simulated plan's blocks, which are A2 `replan` of the new inputs
    expected = kit.expected("minimal_change")
    assert expected != kit.base  # the change matters
    assert result.plan == expected
    assert kit.store.current_plan(kit.USER).plan == expected
    assert kit.blocks_of(rows[0].version_id) == expected.blocks
    assert len(expected.blocks) > 0

    # nothing else moved
    assert kit.store.version_count(kit.OTHER_USER) == 1

    assert result.explanation == Explanation(FINAL, "ai", True)
    assert result.explanation.to_contract() == {
        "text": FINAL,
        "state": "ai",
        "numbersChecked": True,
    }


def test_the_token_is_read_from_the_tool_result_the_model_was_sent(kit):
    gw, provider = normal_script(kit)
    kit.run(gw, start=0xABC000)
    sim_results = [r for r in kit.sent_results(provider) if r.name == "simulate_plan"]
    assert len(sim_results) == 1
    assert kit.tokens_in(sim_results[0].content) == [kit.hex_token(0xABC000)]
    commit_call = provider.calls[-1].request.history[-2].tool_calls[0]
    assert commit_call.name == "commit_plan"
    assert commit_call.args == {"token": kit.hex_token(0xABC000)}


def test_default_token_factory_makes_fresh_sim_tokens(make_kit_factory):
    from app.agents.loop import run_planning_agent

    seen = []
    for run_id in ("run_a", "run_b"):
        k = make_kit_factory()
        gw, provider = k.gateway([k.call("simulate_plan", strategy="minimal_change")], "done")
        ctx = replace(k.ctx(run_id=run_id), token_factory=None)
        run_planning_agent(ctx, store=k.store, gateway=gw)
        sim = next(r for r in k.sent_results(provider) if r.name == "simulate_plan")
        toks = k.tokens_in(sim.content)
        assert len(toks) == 1
        seen.append(toks[0])
    assert all(re.fullmatch(r"sim_[0-9a-f]{24}", t) for t in seen)
    assert seen[0] != seen[1]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_each_strategy_commits_the_scheduler_plan_for_that_strategy(kit, strategy):
    gw, _ = normal_script(kit, strategy)
    result = kit.run(gw)
    assert result.result == "committed"
    assert result.strategy == strategy
    expected = kit.expected(strategy)
    assert result.plan == expected
    assert kit.blocks_of(result.plan_to) == expected.blocks


def test_trace_rows_are_numbered_from_1_in_order_and_alternate_model_tool(kit):
    seen = []
    gw, _ = normal_script(kit)
    result = kit.run(gw, on_step=seen.append)
    steps = result.steps
    assert [s.n for s in steps] == list(range(1, len(steps) + 1))
    assert len(steps) == 7
    assert [s.kind for s in steps] == ["model", "tool", "model", "tool", "model", "tool", "model"]
    assert [s.name for s in steps if s.kind == "tool"] == [
        "get_course_state",
        "simulate_plan",
        "commit_plan",
    ]
    assert {s.name for s in steps if s.kind == "model"} == {"planning_agent"}
    assert "get_course_state" in steps[0].output_summary
    assert "simulate_plan" in steps[2].output_summary
    assert "commit_plan" in steps[4].output_summary
    assert steps[6].output_summary.startswith("text")
    for s in steps:
        assert not s.trace_line().startswith("REFUSED")
        assert s.trace_line().startswith(s.kind)
        assert len(s.input_summary) <= 400 and len(s.output_summary) <= 400
    # the callback saw every row, once, in order
    assert tuple(seen) == steps


def test_trace_rows_hold_no_prompt_or_third_party_text(kit):
    gw, _ = normal_script(kit)
    result = kit.run(gw)
    blob = "\n".join(s.input_summary + s.output_summary + s.name for s in result.steps)
    for secret in (kit.QUOTE, kit.INJECTION_TITLE, kit.COURSE_301_NAME, kit.OTHER_TITLE):
        assert secret not in blob


def test_usage_is_summed(kit):
    gw, _ = normal_script(kit)
    result = kit.run(gw)
    assert result.input_tokens > 0
    assert result.output_tokens > 0


# -- request shape -------------------------------------------------------------------------


def test_every_request_has_the_same_constant_system_prompt_and_tools(kit):
    gw, provider = normal_script(kit)
    kit.run(gw)
    reqs = [c.request for c in provider.calls]
    assert len(reqs) == 4
    assert len({r.system for r in reqs}) == 1
    assert len({r.instructions for r in reqs}) == 1
    for r in reqs:
        assert r.task == "planning_agent"
        assert r.role == "agent"
        assert r.temperature == 0
        assert r.schema is None
        assert tuple(t.name for t in r.tools) == TOOL_NAMES
        assert tuple(r.tools) == TOOL_SPECS
        assert r.system.strip() and r.instructions.strip()


def test_system_prompt_and_instructions_hold_no_third_party_text(kit):
    gw, provider = normal_script(kit)
    kit.run(gw)
    req = provider.calls[0].request
    fixed = req.system + "\n" + req.instructions
    forbidden = [
        kit.QUOTE,
        "ZZQUOTE",
        kit.INJECTION_TITLE,
        "Ignore previous instructions",
        kit.COURSE_301_NAME,
        kit.COURSE_202_NAME,
        kit.OTHER_COURSE_NAME,
        "Midterm 2",
        "Quiz 8",
        "Problem Set 7391",
        "crs_301",
        "as_mt2",
        "2026-12-11",
    ]
    for text in forbidden:
        assert text not in fixed, text
    assert re.search(r"sim_[0-9a-f]{24}", fixed) is None


def test_system_prompt_is_the_same_constant_for_a_different_student_and_change(kit):
    gw1, p1 = normal_script(kit)
    kit.run(gw1)
    # another student, another quote, another change kind
    gw2, p2 = kit.gateway("Nothing to change.")
    ctx = kit.ctx(user_id=kit.OTHER_USER, run_id="run_9")
    ctx = replace(ctx, change=replace(ctx.change, quote="ZZZ different words", kind="other"))
    from app.agents.loop import run_planning_agent

    run_planning_agent(ctx, store=kit.store, gateway=gw2)
    r1, r2 = p1.calls[0].request, p2.calls[0].request
    assert r1.system == r2.system
    assert r1.instructions == r2.instructions
    assert tuple(r1.tools) == tuple(r2.tools)


def test_the_change_goes_in_one_untrusted_block(kit):
    gw, provider = normal_script(kit)
    kit.run(gw)
    for c in provider.calls:
        blocks = c.request.untrusted
        assert len(blocks) == 1
        assert blocks[0].label == "change"
        assert kit.QUOTE in blocks[0].text
        assert "crs_301" in blocks[0].text
        assert "as_mt2" in blocks[0].text
    # and the rendered prompt wraps it (the gateway's rule), never in the system text
    assert kit.QUOTE not in provider.calls[0].prompt.system


def test_history_grows_by_a_model_turn_and_a_user_turn_and_toolcalls_are_unchanged(kit):
    c1 = kit.call("get_course_state")
    c2 = kit.call("simulate_plan", strategy="minimal_change")
    gw, provider = kit.gateway([c1], [c2], kit.commit_last(), FINAL)
    kit.run(gw)
    reqs = [c.request for c in provider.calls]
    assert [len(r.history) for r in reqs] == [0, 2, 4, 6]

    # earlier turns are carried forward as they were
    for i in range(1, 4):
        assert tuple(reqs[i].history[: 2 * (i - 1)]) == tuple(reqs[i - 1].history)

    model_turns = [t for t in reqs[3].history if t.role == "model"]
    user_turns = [t for t in reqs[3].history if t.role == "user"]
    assert len(model_turns) == 3 and len(user_turns) == 3
    assert reqs[3].history[0].role == "model" and reqs[3].history[1].role == "user"

    # the very same ToolCall objects (id and signature included) come back
    assert model_turns[0].tool_calls[0] is c1
    assert model_turns[1].tool_calls[0] is c2
    assert model_turns[0].tool_calls[0].signature == c1.signature
    assert model_turns[1].tool_calls[0].signature == c2.signature
    assert model_turns[2].tool_calls[0].name == "commit_plan"

    # every call id has exactly one result with the same name
    for m, u in zip(model_turns, user_turns, strict=True):
        assert [r.call_id for r in u.tool_results] == [c.id for c in m.tool_calls]
        assert [r.name for r in u.tool_results] == [c.name for c in m.tool_calls]


def test_unchanged_toolcalls_also_with_the_real_gateway_assigning_local_ids(kit):
    # no id and no signature scripted: the gateway makes a local id; the loop passes it back
    from app.ai.llm import ToolCall

    gw, provider = kit.gateway(
        [ToolCall("get_weekly_load", {})], [ToolCall("get_weekly_load", {})], "ok"
    )
    kit.run(gw)
    h = provider.calls[2].request.history
    first, second = h[0].tool_calls[0], h[2].tool_calls[0]
    assert first.id.startswith("rwy_") and second.id.startswith("rwy_")
    assert first.id != second.id
    assert h[1].tool_results[0].call_id == first.id
    assert h[3].tool_results[0].call_id == second.id


# -- tools ---------------------------------------------------------------------------------


def test_simulate_result_has_token_and_summary_without_titles(kit):
    gw, provider = normal_script(kit)
    kit.run(gw)
    by_name = {r.name: r for r in kit.sent_results(provider)}
    sim = by_name["simulate_plan"]
    assert sim.untrusted is False
    for title in kit.TITLES.values():
        assert title not in sim.content
    assert kit.COURSE_301_NAME not in sim.content
    assert kit.OTHER_TITLE not in sim.content


def test_get_course_state_shows_only_this_students_courses(kit):
    gw, provider = normal_script(kit)
    kit.run(gw)
    state = next(r for r in kit.sent_results(provider) if r.name == "get_course_state")
    assert "crs_301" in state.content
    assert "crs_202" in state.content
    assert "crs_other" not in state.content
    assert kit.OTHER_COURSE_NAME not in state.content
    assert kit.OTHER_TITLE not in state.content


def test_get_confidence_and_weekly_load_read_without_changing_anything(kit):
    gw, provider = kit.gateway(
        [kit.call("get_confidence", course_id="crs_301")],
        [kit.call("get_weekly_load")],
        "Nothing to add.",
    )
    result = kit.run(gw)
    assert [s.name for s in kit.tool_rows(result)] == ["get_confidence", "get_weekly_load"]
    conf, load = kit.sent_results(provider)
    assert conf.name == "get_confidence" and conf.content.strip()
    assert load.name == "get_weekly_load" and load.content.strip()
    # no commit by the agent: the only new row is the code fallback
    assert [r.reason for r in kit.new_versions()] == ["fallback"]


# -- the start-of-run snapshot -------------------------------------------------------------


class CountingStore(InMemoryAgentStore):
    def __init__(self) -> None:
        super().__init__()
        self.counts = {"current_plan": 0, "planner_inputs": 0}

    def current_plan(self, user_id):
        self.counts["current_plan"] += 1
        return super().current_plan(user_id)

    def planner_inputs(self, user_id):
        self.counts["planner_inputs"] += 1
        return super().planner_inputs(user_id)


def _counting_kit(make_kit_factory):
    kit = make_kit_factory()
    counting = CountingStore()
    # copy the world into a counting store
    for uid in (kit.USER, kit.OTHER_USER):
        data = kit.store._users[uid]
        counting.add_user(
            uid,
            courses=data.courses,
            inputs=data.inputs,
            confidence=data.confidence,
            plan=data.versions[0].plan,
            version_id=data.versions[0].version_id,
        )
    kit.store = counting
    kit.baseline_rows = len(counting.version_rows)
    return kit


def test_base_plan_and_inputs_are_loaded_once_per_run(make_kit_factory):
    kit = _counting_kit(make_kit_factory)
    gw, _ = normal_script(kit)
    result = kit.run(gw)
    assert result.result == "committed"
    assert kit.store.counts == {"current_plan": 1, "planner_inputs": 1}

    kit2 = _counting_kit(make_kit_factory)
    gw2, _ = kit2.gateway([kit2.call("simulate_plan", strategy="rebalance")], "no commit")
    result2 = kit2.run(gw2)
    assert result2.result == "basic"  # the fallback ran
    assert kit2.store.counts == {"current_plan": 1, "planner_inputs": 1}


def test_simulations_use_the_start_of_run_snapshot_not_later_store_changes(kit):
    def change_inputs_then_simulate(mc):
        # something else edits the student's inputs while the run is in progress
        kit.store.set_inputs(kit.USER, kit.old_inputs)
        return [kit.call("simulate_plan", strategy="minimal_change")]

    gw, _ = kit.gateway(
        [kit.call("get_weekly_load")], change_inputs_then_simulate, kit.commit_last(), FINAL
    )
    result = kit.run(gw)
    assert result.result == "committed"
    assert result.plan == kit.expected("minimal_change")  # built from the NEW inputs
    assert kit.blocks_of(result.plan_to) == kit.expected().blocks


def test_no_change_when_the_code_plan_equals_the_current_plan(kit):
    from app.ai.llm import ErrorKind, LLMError

    kit.store.set_inputs(kit.USER, kit.old_inputs)  # nothing changed after all
    gw, _ = kit.gateway(LLMError(ErrorKind.BLOCKED, "x"))
    result = kit.run(gw)
    assert result.result == "no_change"
    assert result.plan == kit.base
    assert result.plan_from == kit.BASE_VERSION
    assert result.plan_to is None
    assert kit.new_versions() == []
    assert result.explanation.to_contract() == {
        "text": None,
        "state": "basic",
        "numbersChecked": False,
    }
