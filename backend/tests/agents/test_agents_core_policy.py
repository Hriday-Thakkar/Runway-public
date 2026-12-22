"""Policy edge cases (S2 core). The loop-level behaviour is tested in test_agents_core_loop.py."""

from __future__ import annotations

import threading

import pytest

from app.agents import policy as P
from app.agents.policy import RunState, Simulation, authorize
from app.agents.types import MAX_SIMULATIONS, MAX_STEPS
from app.engines.plantypes import EMPTY_PLAN

COURSES = ("crs_301", "crs-2")
TOK = "sim_" + "a" * 24
TOK2 = "sim_" + "b" * 24


def _issue(state: RunState, token: str = TOK) -> None:
    state.issue(Simulation(token, "minimal_change", EMPTY_PLAN))


@pytest.mark.parametrize("name", ["send_email", "read_other_user", "", None, 3, "GET_WEEKLY_LOAD"])
def test_names_outside_the_allow_list_are_refused(name):
    d = authorize(RunState(), name, {}, COURSES)
    assert not d.allowed and d.reason == P.REASON_UNKNOWN_TOOL


@pytest.mark.parametrize(
    ("name", "args", "reason"),
    [
        ("get_weekly_load", None, P.REASON_BAD_ARGUMENTS),
        ("get_weekly_load", ["x"], P.REASON_BAD_ARGUMENTS),
        ("get_weekly_load", "{}", P.REASON_BAD_ARGUMENTS),
        ("get_weekly_load", {"user_id": "8"}, P.REASON_UNKNOWN_ARGUMENT),
        ("get_course_state", {"user_id": 8}, P.REASON_UNKNOWN_ARGUMENT),
        ("get_course_state", {1: "crs_301"}, P.REASON_UNKNOWN_ARGUMENT),
        (
            "simulate_plan",
            {"strategy": "start_earlier", "start_time": "09:00"},
            P.REASON_UNKNOWN_ARGUMENT,
        ),
        ("simulate_plan", {"strategy": "start_earlier", "blocks": []}, P.REASON_UNKNOWN_ARGUMENT),
        ("simulate_plan", {}, P.REASON_MISSING_ARGUMENT),
        ("get_confidence", {}, P.REASON_MISSING_ARGUMENT),
        ("simulate_plan", {"strategy": ["start_earlier"]}, P.REASON_NOT_A_STRING),
        ("get_confidence", {"course_id": 301}, P.REASON_NOT_A_STRING),
        ("get_confidence", {"course_id": None}, P.REASON_NOT_A_STRING),
        ("get_confidence", {"course_id": "crs_999"}, P.REASON_UNKNOWN_COURSE),
        ("get_confidence", {"course_id": "crs_301 "}, P.REASON_UNKNOWN_COURSE),
        ("get_confidence", {"course_id": "crs_301\n"}, P.REASON_UNKNOWN_COURSE),
        ("get_confidence", {"course_id": "x" * 65}, P.REASON_UNKNOWN_COURSE),
        ("get_course_state", {"course_id": ""}, P.REASON_UNKNOWN_COURSE),
        ("simulate_plan", {"strategy": "Start_Earlier"}, P.REASON_UNKNOWN_STRATEGY),
        ("simulate_plan", {"strategy": "keep_lead_times; commit"}, P.REASON_UNKNOWN_STRATEGY),
        ("commit_plan", {"token": "sim_" + "A" * 24}, P.REASON_BAD_TOKEN),
        ("commit_plan", {"token": TOK + "0"}, P.REASON_BAD_TOKEN),
        ("commit_plan", {"token": " " + TOK}, P.REASON_BAD_TOKEN),
        ("commit_plan", {"token": TOK}, P.REASON_TOKEN_NOT_ISSUED),
    ],
)
def test_arguments_are_strict(name, args, reason):
    state = RunState()
    d = authorize(state, name, args, COURSES)
    assert (d.allowed, d.reason) == (False, reason)
    assert state.simulations == 0 and state.commits == 0 and not state.used


def test_str_subclass_is_not_a_string():
    class S(str):
        pass

    d = authorize(RunState(), "get_confidence", {"course_id": S("crs_301")}, COURSES)
    assert d.reason == P.REASON_NOT_A_STRING


def test_allowed_calls_return_clean_args():
    s = RunState()
    assert authorize(s, "get_weekly_load", {}, COURSES).allowed
    assert authorize(s, "get_course_state", {}, COURSES).allowed
    d = authorize(s, "get_confidence", {"course_id": "crs-2"}, COURSES)
    assert d.allowed and d.args == {"course_id": "crs-2"}


def test_fourth_simulation_is_refused():
    s = RunState()
    for _ in range(MAX_SIMULATIONS):
        assert authorize(s, "simulate_plan", {"strategy": "lighter_days"}, COURSES).allowed
    d = authorize(s, "simulate_plan", {"strategy": "lighter_days"}, COURSES)
    assert d.reason == P.REASON_SIMULATION_LIMIT and s.simulations == MAX_SIMULATIONS


def test_refused_simulation_does_not_count():
    s = RunState()
    authorize(s, "simulate_plan", {"strategy": "nope"}, COURSES)
    assert s.simulations == 0


def test_token_rules_and_commit_limit():
    s = RunState()
    _issue(s, TOK)
    _issue(s, TOK2)
    assert authorize(s, "commit_plan", {"token": TOK}, COURSES).allowed
    assert TOK in s.used and s.commits == 1
    assert authorize(s, "commit_plan", {"token": TOK}, COURSES).reason == P.REASON_TOKEN_USED
    assert authorize(s, "commit_plan", {"token": TOK2}, COURSES).reason == P.REASON_COMMIT_LIMIT
    assert s.commits == 1 and s.used == {TOK}


def test_failed_commit_policy_does_not_use_the_limit():
    s = RunState()
    _issue(s, TOK)
    assert not authorize(s, "commit_plan", {"token": TOK2}, COURSES).allowed
    assert authorize(s, "commit_plan", {"token": TOK}, COURSES).allowed


def test_token_from_another_run_is_refused():
    a, b = RunState(), RunState()
    _issue(a, TOK)
    assert authorize(b, "commit_plan", {"token": TOK}, COURSES).reason == P.REASON_TOKEN_NOT_ISSUED
    assert authorize(a, "commit_plan", {"token": TOK}, COURSES).allowed


def test_issue_rejects_bad_or_repeated_tokens():
    s = RunState()
    with pytest.raises(ValueError):
        _issue(s, "sim_short")
    _issue(s, TOK)
    with pytest.raises(ValueError):
        _issue(s, TOK)


def test_model_call_counter_stops_at_max_steps():
    s = RunState()
    assert all(s.start_model_call() for _ in range(MAX_STEPS))
    assert not s.start_model_call() and s.model_calls == MAX_STEPS


def test_concurrent_commits_on_one_state_claim_once():
    s = RunState()
    _issue(s, TOK)
    results = []
    threads = [
        threading.Thread(
            target=lambda: results.append(authorize(s, "commit_plan", {"token": TOK}, COURSES))
        )
        for _ in range(16)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(d.allowed for d in results) == 1


def test_reasons_are_fixed_and_snake_codes_have_no_spaces():
    for r in P.REASONS:
        assert P.reason_code(r).replace("_", "").isalpha()


def test_refusal_result_never_echoes_a_name_outside_the_allow_list():
    from app.agents.tools import refusal_result

    for name in ("send_email", "commit_plan​", "x" * 500, None):
        res = refusal_result("c1", name, P.REASON_UNKNOWN_TOOL)
        assert res.name == "refused" and res.untrusted is False
    assert refusal_result("c1", "commit_plan", P.REASON_TOKEN_USED).name == "commit_plan"


def test_trace_name_is_cut_to_64():
    from app.agents.loop import _name_of
    from app.ai.llm import ToolCall

    assert len(_name_of(ToolCall(name="y" * 500, args={}))) == 64


def test_constant_tables_are_read_only():
    from app.agents.numberguard import NUMBER_WORDS
    from app.agents.strategies import SPECS
    from app.agents.tools import TRUSTED

    for table in (TRUSTED, P.ARG_RULES, NUMBER_WORDS, SPECS):
        with pytest.raises(TypeError):
            table["x"] = 1  # type: ignore[index]
