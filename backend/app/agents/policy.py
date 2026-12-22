"""Policy checks the agent loop runs before every tool call (task S2). See README.md "Policy".

The model's tool name and arguments are untrusted. `authorize` checks them against a fixed
allow-list and strict per-tool argument rules, then applies the per-run limits and token rules.
A refusal carries one of the fixed `REASON_*` strings below; no model text is ever echoed.

All mutable state lives in a `RunState` made fresh for each run (nothing at module level), so two
runs, even in two threads, never share counters or tokens. `authorize` checks and claims in one
step under the run's lock: an allowed `simulate_plan` counts as executed and an allowed
`commit_plan` marks its token used, before the tool runs.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from app.agents.types import (
    COMMIT_PLAN,
    GET_CONFIDENCE,
    GET_COURSE_STATE,
    GET_WEEKLY_LOAD,
    MAX_COMMITS,
    MAX_SIMULATIONS,
    MAX_STEPS,
    SIMULATE_PLAN,
    STRATEGIES,
    TOKEN_HEX_CHARS,
    TOKEN_PREFIX,
    TOOL_NAMES,
)
from app.engines.plantypes import Plan

# --------------------------------------------------------------------------------------
# Refusal reasons (fixed text; the trace row's output starts with one of these)
# --------------------------------------------------------------------------------------

REASON_UNKNOWN_TOOL = "unknown tool"
REASON_BAD_ARGUMENTS = "arguments must be an object"
REASON_UNKNOWN_ARGUMENT = "unknown argument"
REASON_MISSING_ARGUMENT = "missing argument"
REASON_NOT_A_STRING = "argument must be a string"
REASON_UNKNOWN_COURSE = "unknown course"
REASON_UNKNOWN_STRATEGY = "unknown strategy"
REASON_SIMULATION_LIMIT = "simulation limit reached"
REASON_COMMIT_LIMIT = "commit limit reached"
REASON_BAD_TOKEN = "invalid token"
REASON_TOKEN_NOT_ISSUED = "token not issued in this run"
REASON_TOKEN_USED = "token already used"
REASON_ONE_CALL_PER_STEP = "one tool call per step"
REASON_STEP_LIMIT = "step limit reached"

REASONS: tuple[str, ...] = (
    REASON_UNKNOWN_TOOL,
    REASON_BAD_ARGUMENTS,
    REASON_UNKNOWN_ARGUMENT,
    REASON_MISSING_ARGUMENT,
    REASON_NOT_A_STRING,
    REASON_UNKNOWN_COURSE,
    REASON_UNKNOWN_STRATEGY,
    REASON_SIMULATION_LIMIT,
    REASON_COMMIT_LIMIT,
    REASON_BAD_TOKEN,
    REASON_TOKEN_NOT_ISSUED,
    REASON_TOKEN_USED,
    REASON_ONE_CALL_PER_STEP,
    REASON_STEP_LIMIT,
)


def reason_code(reason: str) -> str:
    """The snake_case form sent to the model (`unknown tool` -> `unknown_tool`)."""
    return reason.replace(" ", "_")


# --------------------------------------------------------------------------------------
# Argument rules
# --------------------------------------------------------------------------------------

COURSE_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
TOKEN_RE = re.compile(re.escape(TOKEN_PREFIX) + f"[0-9a-f]{{{TOKEN_HEX_CHARS}}}")


@dataclass(frozen=True)
class _ArgRule:
    required: frozenset[str]
    optional: frozenset[str] = frozenset()

    @property
    def known(self) -> frozenset[str]:
        return self.required | self.optional


ARG_RULES: Mapping[str, _ArgRule] = MappingProxyType(
    {
        GET_COURSE_STATE: _ArgRule(required=frozenset(), optional=frozenset({"course_id"})),
        GET_CONFIDENCE: _ArgRule(required=frozenset({"course_id"})),
        GET_WEEKLY_LOAD: _ArgRule(required=frozenset()),
        SIMULATE_PLAN: _ArgRule(required=frozenset({"strategy"})),
        COMMIT_PLAN: _ArgRule(required=frozenset({"token"})),
    }
)


def is_token(value: object) -> bool:
    """True for a string of the exact token form `sim_` + 24 lowercase hex characters."""
    return type(value) is str and TOKEN_RE.fullmatch(value) is not None


# --------------------------------------------------------------------------------------
# Run state
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Simulation:
    """A plan `simulate_plan` made, kept under its token until `commit_plan` uses it."""

    token: str
    strategy: str
    plan: Plan


@dataclass
class RunState:
    """Counters and the token registry of ONE run. Create one per run; never share it."""

    model_calls: int = 0
    simulations: int = 0  # simulate_plan calls that passed policy (= executed)
    commits: int = 0  # commit_plan calls that passed policy
    issued: dict[str, Simulation] = field(default_factory=dict)
    used: set[str] = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def start_model_call(self) -> bool:
        """Count a model call; False (nothing counted) when `MAX_STEPS` calls were made."""
        with self._lock:
            if self.model_calls >= MAX_STEPS:
                return False
            self.model_calls += 1
            return True

    def issue(self, sim: Simulation) -> None:
        """Register a simulated plan under its token. A malformed or repeated token is a bug in
        the token factory, so it raises instead of silently replacing a plan."""
        if not is_token(sim.token):
            raise ValueError("token_factory returned a token of the wrong form")
        with self._lock:
            if sim.token in self.issued:
                raise ValueError("token_factory returned a token twice")
            self.issued[sim.token] = sim

    def simulation(self, token: str) -> Simulation | None:
        with self._lock:
            return self.issued.get(token)


# --------------------------------------------------------------------------------------
# Decisions
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Decision:
    """`allowed` with the validated arguments (plain `str` values), or refused with a fixed
    `reason` (one of `REASONS`)."""

    allowed: bool
    reason: str | None = None
    args: Mapping[str, str] = field(default_factory=dict)

    @staticmethod
    def refuse(reason: str) -> Decision:
        if reason not in REASONS:
            raise ValueError("unknown refusal reason")
        return Decision(allowed=False, reason=reason)


def _validate_args(name: str, args: Any, course_ids: Collection[str]) -> Decision:
    rule = ARG_RULES[name]
    if not isinstance(args, Mapping):
        return Decision.refuse(REASON_BAD_ARGUMENTS)
    keys = list(args.keys())
    if any(type(k) is not str or k not in rule.known for k in keys):
        return Decision.refuse(REASON_UNKNOWN_ARGUMENT)
    if any(k not in args for k in rule.required):
        return Decision.refuse(REASON_MISSING_ARGUMENT)
    clean: dict[str, str] = {}
    for k in sorted(keys):
        v = args[k]
        if type(v) is not str:
            return Decision.refuse(REASON_NOT_A_STRING)
        clean[k] = v
    if "course_id" in clean:
        cid = clean["course_id"]
        # Same refusal for a malformed id, another student's course and a course that does not
        # exist (404-equivalent: nothing tells the model which one it was).
        if COURSE_ID_RE.fullmatch(cid) is None or cid not in course_ids:
            return Decision.refuse(REASON_UNKNOWN_COURSE)
    if "strategy" in clean and clean["strategy"] not in STRATEGIES:
        return Decision.refuse(REASON_UNKNOWN_STRATEGY)
    if "token" in clean and not is_token(clean["token"]):
        return Decision.refuse(REASON_BAD_TOKEN)
    return Decision(allowed=True, args=clean)


def authorize(state: RunState, name: Any, args: Any, course_ids: Collection[str]) -> Decision:
    """Check one tool call and, when allowed, claim it in `state` (atomically).

    Order: allow-list, argument shape and types, field values (course, strategy, token form),
    then the run rules (simulation limit; for a commit: token issued in this run, not used,
    then the commit limit). Only an allowed call changes `state`."""
    if type(name) is not str or name not in TOOL_NAMES:
        return Decision.refuse(REASON_UNKNOWN_TOOL)
    decision = _validate_args(name, args, course_ids)
    if not decision.allowed:
        return decision
    with state._lock:
        if name == SIMULATE_PLAN:
            if state.simulations >= MAX_SIMULATIONS:
                return Decision.refuse(REASON_SIMULATION_LIMIT)
            state.simulations += 1
        elif name == COMMIT_PLAN:
            token = decision.args["token"]
            if token not in state.issued:
                return Decision.refuse(REASON_TOKEN_NOT_ISSUED)
            if token in state.used:
                return Decision.refuse(REASON_TOKEN_USED)
            if state.commits >= MAX_COMMITS:
                return Decision.refuse(REASON_COMMIT_LIMIT)
            state.commits += 1
            state.used.add(token)
    return decision
