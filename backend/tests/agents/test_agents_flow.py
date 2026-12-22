"""Flow rules added by the design review (S2): simulate_plan result shape, no_change by digest,
the one-time nudge, `AgentResult.base_plan` / `latency_ms`, and the number guard in a real run.

Behaviour contract: `backend/app/agents/README.md` ("Tools", "Final text without a commit",
"Stop and fallback", "Number guard").
"""

from __future__ import annotations

import json
import re
from datetime import date

import pytest

from app.agents.numberguard import guard_explanation, numbers_from_payload
from app.agents.types import Explanation
from app.engines.plandiff import plan_digest

FINAL = "I kept the other study blocks where they were and moved only what the date change touched."
NUDGE = (
    "No plan was saved. Call simulate_plan, then commit_plan with its token, "
    "or answer DONE if no change is needed."
)
BASIC = {"text": None, "state": "basic", "numbersChecked": False}

SIM_KEYS = {
    "token",
    "strategy",
    "same_as_current",
    "blocks_total",
    "blocks_added",
    "blocks_removed",
    "blocks_moved",
    "study_hours",
    "cut_hours",
    "moved_early_hours",
    "assessments",
}
ASSESSMENT_KEYS = {
    "assessment_id",
    "due",
    "due_before",
    "blocks",
    "hours",
    "blocks_moved",
    "first_block",
    "first_block_before",
    "first_block_shift_days",
}


def sim_result(kit, provider):
    return next(r for r in kit.sent_results(provider) if r.name == "simulate_plan")


def run_sim_commit(kit, strategy="minimal_change", text=FINAL):
    gw, provider = kit.gateway(
        [kit.call("simulate_plan", strategy=strategy)], kit.commit_last(), text
    )
    return kit.run(gw), provider


# ===== simulate_plan result =================================================================


def test_simulate_result_has_the_documented_keys_and_values(kit):
    result, provider = run_sim_commit(kit, "rebalance")
    res = sim_result(kit, provider)
    assert res.untrusted is False
    payload = json.loads(res.content)
    assert set(payload) == SIM_KEYS
    assert list(payload) == sorted(payload)  # keys sorted
    assert re.fullmatch(r"sim_[0-9a-f]{24}", payload["token"])
    assert payload["token"] == kit.hex_token(0xABC000)
    assert payload["strategy"] == "rebalance"
    assert payload["same_as_current"] is False
    expected = kit.expected("rebalance")
    assert payload["blocks_total"] == len(expected.blocks)
    minutes = sum(b.minutes for b in expected.blocks)
    assert payload["study_hours"] == pytest.approx(minutes / 60, abs=0.01)
    for key in ("blocks_added", "blocks_removed", "blocks_moved"):
        assert isinstance(payload[key], int) and payload[key] >= 0
    for key in ("cut_hours", "moved_early_hours"):
        assert isinstance(payload[key], (int, float)) and payload[key] >= 0
    # the change shows up: Midterm 2 moved from Dec 9 to Dec 11
    entries = {a["assessment_id"]: a for a in payload["assessments"]}
    assert "as_mt2" in entries
    assert set(entries) <= set(kit.TITLES)  # only known assessment ids
    mt2 = entries["as_mt2"]
    assert set(mt2) == ASSESSMENT_KEYS
    assert mt2["due"] == kit.NEW_DUE.isoformat()
    assert mt2["due_before"] == kit.OLD_DUE.isoformat()
    shift = (
        date.fromisoformat(mt2["first_block"][:10])
        - date.fromisoformat(mt2["first_block_before"][:10])
    ).days
    assert mt2["first_block_shift_days"] == shift
    assert result.result == "committed"


def test_simulate_result_lists_only_assessments_that_differ_from_the_base(kit):
    _, provider = run_sim_commit(kit, "minimal_change")
    payload = json.loads(sim_result(kit, provider).content)
    ids = {a["assessment_id"] for a in payload["assessments"]}
    # minimal change leaves untouched assessments alone: far fewer than the nine in the fixture
    assert "as_mt2" in ids
    assert len(ids) < len(kit.TITLES)
    for a in payload["assessments"]:
        assert set(a) == ASSESSMENT_KEYS


@pytest.mark.parametrize(
    "strategy", ["minimal_change", "rebalance", "lighter_days", "shorter_sessions"]
)
def test_simulate_result_holds_no_titles_class_names_or_course_names(kit, strategy):
    _, provider = run_sim_commit(kit, strategy)
    content = sim_result(kit, provider).content
    for text in [*kit.TITLES.values(), kit.COURSE_301_NAME, kit.COURSE_202_NAME, "7391"]:
        assert text not in content, text
    for word in ("STAT", "ENGL", "MATH", "ECON", "Midterm", "Quiz", "Portfolio"):
        assert word not in content, word
    assert "why" not in json.loads(content)


def test_simulate_result_same_as_current_when_nothing_would_change(kit):
    kit.store.set_inputs(kit.USER, kit.old_inputs)
    gw, provider = kit.gateway([kit.call("simulate_plan", strategy="minimal_change")], FINAL)
    kit.run(gw)
    payload = json.loads(sim_result(kit, provider).content)
    assert payload["same_as_current"] is True
    assert payload["assessments"] == []
    assert (payload["blocks_added"], payload["blocks_removed"], payload["blocks_moved"]) == (
        0,
        0,
        0,
    )
    assert payload["blocks_total"] == len(kit.base.blocks)


def test_the_commit_result_is_trusted_json_with_no_text(kit):
    _, provider = run_sim_commit(kit)
    commit = next(r for r in kit.sent_results(provider) if r.name == "commit_plan")
    assert commit.untrusted is False
    json.loads(commit.content)  # valid JSON


# ===== no_change by digest ==================================================================


def test_a_committed_token_plan_equal_to_the_base_gives_no_change_and_saves_nothing(kit):
    kit.store.set_inputs(kit.USER, kit.old_inputs)  # the plan already fits the inputs
    seen = []
    gw, provider = kit.gateway(
        [kit.call("simulate_plan", strategy="minimal_change")], kit.commit_last(), FINAL
    )
    result = kit.run(gw, on_step=lambda s: seen.append((s, kit.store.version_count(kit.USER))))

    assert result.result == "no_change"
    assert plan_digest(result.plan) == plan_digest(kit.base)
    assert result.plan_to is None
    assert result.plan_from == kit.BASE_VERSION
    assert kit.new_versions() == []
    assert kit.store.version_count(kit.USER) == 1
    assert all(count == 1 for _, count in seen)
    # the model's text is checked as usual (this is not an outage)
    assert result.explanation == Explanation(FINAL, "ai", True)
    assert result.base_plan == kit.base
    # the commit call was accepted by the policy and executed, not refused
    assert [s.name for s in kit.tool_rows(result)] == ["simulate_plan", "commit_plan"]
    assert kit.refused_rows(result) == []


def test_a_fallback_plan_equal_to_the_base_gives_no_change_with_a_basic_explanation(kit):
    from app.ai.llm import ErrorKind, LLMError

    kit.store.set_inputs(kit.USER, kit.old_inputs)
    gw, _ = kit.gateway(LLMError(ErrorKind.BLOCKED, "x"))
    result = kit.run(gw)
    assert result.result == "no_change"
    assert result.explanation.to_contract() == BASIC
    assert kit.new_versions() == []


# ===== the nudge ============================================================================


def nudge_turns(provider, call_index=-1):
    return [
        t
        for t in provider.calls[call_index].request.history
        if t.role == "user" and t.text == NUDGE
    ]


def test_the_first_text_without_a_commit_gets_one_fixed_trusted_nudge(kit):
    gw, provider = kit.gateway("I think nothing needs to change.", "DONE", tail=False)
    result = kit.run(gw)

    assert len(provider.calls) == 2
    last = provider.calls[1].request.history[-1]
    assert last.role == "user"
    assert last.text == NUDGE
    assert last.untrusted is False
    assert last.tool_results == ()
    assert provider.calls[1].prompt.turns[-1].text == NUDGE  # not wrapped by the gateway
    assert provider.calls[0].request.history == ()
    # the second text without a commit ends the run: the code fallback makes the plan
    assert result.result == "basic"
    assert result.source == "fallback"
    assert result.fallback_reason == "no_commit"
    assert result.plan == kit.expected("minimal_change")
    assert [r.reason for r in kit.new_versions()] == ["fallback"]
    assert result.explanation.to_contract() == BASIC
    assert [(s.kind, s.name) for s in result.steps] == [
        ("model", "planning_agent"),
        ("model", "planning_agent"),
    ]


def test_after_the_nudge_the_model_can_still_simulate_and_commit(kit):
    gw, provider = kit.gateway(
        "Not sure yet.",
        [kit.call("simulate_plan", strategy="minimal_change")],
        kit.commit_last(),
        FINAL,
        tail=False,
    )
    result = kit.run(gw)
    assert result.result == "committed"
    assert result.plan == kit.expected("minimal_change")
    assert len(provider.calls) == 4
    assert len(nudge_turns(provider)) == 1  # sent once, kept in the history
    assert result.explanation == Explanation(FINAL, "ai", True)
    assert [s.kind for s in result.steps] == ["model", "model", "tool", "model", "tool", "model"]


def test_the_nudge_is_sent_only_once(kit):
    gw, provider = kit.gateway(
        "first answer",
        [kit.call("simulate_plan", strategy="minimal_change")],
        "second answer, still no commit",
        tail=False,
    )
    result = kit.run(gw)
    assert len(provider.calls) == 3
    assert len(nudge_turns(provider)) == 1
    assert result.result == "basic"
    assert result.fallback_reason == "no_commit"
    assert [r.reason for r in kit.new_versions()] == ["fallback"]


def test_a_text_after_other_tool_calls_is_nudged_too(kit):
    gw, provider = kit.gateway([kit.call("get_weekly_load")], "answer", "again", tail=False)
    result = kit.run(gw)
    assert len(provider.calls) == 3
    assert provider.calls[2].request.history[-1].text == NUDGE
    assert result.result == "basic"


def test_no_nudge_after_a_commit(kit):
    result, provider = run_sim_commit(kit)
    assert len(provider.calls) == 3
    assert result.result == "committed"
    assert all(nudge_turns(provider, i) == [] for i in range(len(provider.calls)))


def test_no_nudge_when_no_step_remains(kit):
    gw, provider = kit.gateway(*[[kit.call("get_weekly_load")] for _ in range(9)], "answer")
    result = kit.run(gw)
    assert len(provider.calls) == 10  # a text on step 10 ends the run
    assert nudge_turns(provider) == []
    assert result.fallback_reason == "no_commit"
    assert kit.refused_rows(result) == []


def test_the_nudge_uses_a_step_and_the_run_still_stops_at_ten(kit):
    gw, provider = kit.gateway(
        *[[kit.call("get_weekly_load")] for _ in range(8)], "answer", "again", tail=False
    )
    result = kit.run(gw)
    assert len(provider.calls) == 10  # 8 tool steps, the text on step 9, the nudged reply on 10
    assert provider.calls[9].request.history[-1].text == NUDGE
    assert result.fallback_reason == "no_commit"


def test_the_nudge_is_a_constant_nothing_from_the_run_is_in_it(kit):
    gw1, p1 = kit.gateway("a", "b", tail=False)
    kit.run(gw1)
    gw2, p2 = kit.gateway("c", "d", tail=False)
    kit.run(gw2, run_id="run_2", user_id=kit.OTHER_USER)
    assert p1.calls[1].request.history[-1] == p2.calls[1].request.history[-1]


# ===== AgentResult fields ===================================================================


def test_base_plan_and_latency_are_set_on_a_committed_result(kit):
    committed, _ = run_sim_commit(kit)
    assert committed.base_plan == kit.base
    assert isinstance(committed.latency_ms, int) and committed.latency_ms >= 0


def test_base_plan_is_the_start_of_run_plan_for_basic_and_no_change(make_kit_factory):
    from app.ai.llm import ErrorKind, LLMError

    kit = make_kit_factory()
    gw, _ = kit.gateway(LLMError(ErrorKind.BLOCKED, "x"))
    basic = kit.run(gw)
    assert basic.result == "basic"
    assert basic.base_plan == kit.base
    assert basic.plan != basic.base_plan
    assert isinstance(basic.latency_ms, int) and basic.latency_ms >= 0

    kit2 = make_kit_factory()
    kit2.store.set_inputs(kit2.USER, kit2.old_inputs)
    gw2, _ = kit2.gateway(LLMError(ErrorKind.BLOCKED, "x"))
    same = kit2.run(gw2)
    assert same.result == "no_change"
    assert same.base_plan == kit2.base and same.plan == same.base_plan


def test_latency_is_the_sum_of_the_model_call_latencies(kit):
    gw, provider = kit.gateway([kit.call("get_weekly_load")], [kit.call("get_weekly_load")], FINAL)
    # a recording sink on the real gateway sees every call's latency
    records = []
    gw.add_sink(records.append)
    result = kit.run(gw)
    assert len(records) == len(provider.calls) >= 3
    assert result.latency_ms == sum(r.latency_ms for r in records)


# ===== the number guard in a real run =======================================================


def read_json(provider, name, kit):
    res = next(r for r in kit.sent_results(provider) if r.name == name)
    return json.loads(res.content)


def committed_run_with_text(kit, text):
    gw, provider = kit.gateway(
        [kit.call("get_course_state")],
        [kit.call("simulate_plan", strategy="minimal_change")],
        kit.commit_last(),
        text,
    )
    result = kit.run(gw)
    assert result.result == "committed"
    return result, provider


@pytest.mark.parametrize(
    "text",
    [
        "Your problem set 7391 bonus is on track.",  # 7391 exists only inside a title
        "The STAT 301 midterm moved, so I left the rest alone.",  # 301 only in a course name
        "I moved 4242 minutes of study time.",  # appears nowhere
    ],
)
def test_a_number_only_inside_a_title_or_name_does_not_pass_the_guard(kit, text):
    result, provider = committed_run_with_text(kit, text)
    # the number really was shown to the model, inside third-party text
    seen = " ".join(r.content for r in kit.sent_results(provider))
    if "7391" in text:
        assert "7391" in seen
    assert result.explanation.text is None
    assert result.explanation.numbers_checked is False
    assert result.explanation.state == "ai"
    assert result.result == "committed"  # the plan is kept, only the text is dropped
    assert result.plan == kit.expected("minimal_change")


def test_a_number_from_a_code_result_is_still_blanked(kit):
    """The block count is a real value in the simulation result, so the old guard let it through.
    The card shows the count from code; the sentence may not carry one."""

    def text_from_sim(mc):
        sim = next(
            r for t in mc.request.history for r in t.tool_results if r.name == "simulate_plan"
        )
        n = json.loads(sim.content)["blocks_total"]
        return f"The plan now has {n} study blocks."

    gw, provider = kit.gateway(
        [kit.call("simulate_plan", strategy="minimal_change")], kit.commit_last(), text_from_sim
    )
    result = kit.run(gw)
    assert result.result == "committed"
    assert result.explanation == Explanation(None, "ai", False)


def test_a_date_claim_the_old_guard_passed_is_now_blanked(kit):
    """From the real model (S2 follow-up F2, Dec 6): "moved to Thu Dec 9" when the new date is
    Dec 11. Dec 9 is the OLD due date, which is in the tool results, so a guard that only checks
    that each number exists let a wrong sentence through with `numbersChecked: true`."""
    text = "Your STAT exam moved to Thu Dec 9."
    result, provider = committed_run_with_text(kit, text)
    allowed = frozenset()
    for r in kit.sent_results(provider):
        allowed |= numbers_from_payload(json.loads(r.content))
    assert guard_explanation(text, allowed).numbers_checked is True  # what the old rule did
    assert result.explanation == Explanation(None, "ai", False)


def test_a_sentence_with_words_only_passes(kit):
    text = "Your STAT exam moved, so Runway shifted only the study time it touched."
    result, _ = committed_run_with_text(kit, text)
    assert result.explanation == Explanation(text, "ai", True)


def test_the_instructions_tell_the_model_to_write_no_numbers():
    """The prompt and the guard go together: the model is told to leave every number to the card,
    because the guard blanks a sentence that holds one."""
    from app.agents.loop import INSTRUCTIONS, SYSTEM_PROMPT

    for text in (SYSTEM_PROMPT, INSTRUCTIONS):
        assert "no digits" in text and "no dates" in text and "number words" in text
