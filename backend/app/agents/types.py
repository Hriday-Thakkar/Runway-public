"""Shared interface of the Planning Agent (task S2). Everything other files agree on lives here.

The agent never touches a database. It reads and writes through `AgentStore`, a Protocol that
S1 implements with the real repositories (`backend/app/models/`, Ankit's P1/P2). Tests and local
work use `memory_store.InMemoryAgentStore`. See `README.md` in this folder.

Vocabulary:
- **step**: one model call (`gateway.generate`). A run makes at most `MAX_STEPS` of them. Each
  step executes at most one tool call.
- **trace row** (`Step`): one `agent_steps` row. Every model call and every tool call (executed or
  refused) gets a row, numbered from 1 in the order they happened.
- **token**: what `simulate_plan` returns; `commit_plan` accepts only a token issued by
  `simulate_plan` in the same run, once.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Literal, Protocol

from app.ai.llm import ToolSpec
from app.engines.confidence import ConfidenceResult
from app.engines.plantypes import Assessment, CalendarEvent, Plan

# --------------------------------------------------------------------------------------
# Limits (per run)
# --------------------------------------------------------------------------------------

MAX_STEPS = 10  # model calls; the 11th is refused and ends the run
MAX_SIMULATIONS = 3  # executed simulate_plan calls; the 4th is refused
MAX_COMMITS = 1  # commit_plan calls that passed policy; the 2nd is refused

TOKEN_PREFIX = "sim_"
TOKEN_HEX_CHARS = 24  # sim_ + 24 lowercase hex characters (96 random bits)

MAX_EXPLANATION_CHARS = 500  # longer final text is rejected by the guard (text becomes null)

# --------------------------------------------------------------------------------------
# Tools (names fixed by docs/spec.md)
# --------------------------------------------------------------------------------------

GET_COURSE_STATE = "get_course_state"
GET_CONFIDENCE = "get_confidence"
GET_WEEKLY_LOAD = "get_weekly_load"
SIMULATE_PLAN = "simulate_plan"
COMMIT_PLAN = "commit_plan"

TOOL_NAMES: tuple[str, ...] = (
    GET_COURSE_STATE,
    GET_CONFIDENCE,
    GET_WEEKLY_LOAD,
    SIMULATE_PLAN,
    COMMIT_PLAN,
)

# Strategies the model may pick. The model chooses a word; what each word does is fixed in
# `strategies.py` (`simulate_strategy`). The scheduler computes every time.
# - minimal_change: keep every block of other assessments where it is; re-place only what the
#   change touched (A2 `replan`). This is also the code fallback.
# - rebalance: re-place every open block around the change (done blocks stay).
# - lighter_days: rebalance with at most 240 study minutes per day.
# - shorter_sessions: rebalance with 90-minute sessions.
# Each one yields a plan with no `plan_violations` under the default settings, and a later
# default `replan` with unchanged inputs keeps it (checked in tests on the demo fixture).
Strategy = Literal["minimal_change", "rebalance", "lighter_days", "shorter_sessions"]
STRATEGIES: tuple[str, ...] = ("minimal_change", "rebalance", "lighter_days", "shorter_sessions")
DEFAULT_STRATEGY: Strategy = "minimal_change"  # what the code fallback uses

LIGHTER_DAYS_MAX_MINUTES = 240
SHORTER_SESSIONS_MINUTES = 90


# JSON Schemas sent to the model. `additionalProperties` is not sent (the provider's schema
# subset does not take it); the policy rejects unknown fields instead.
TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name=GET_COURSE_STATE,
        description=(
            "Read this student's courses and assessments (ids, kinds, due dates, planned "
            "hours). Omit course_id for all courses."
        ),
        parameters={
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "A course id."}},
        },
    ),
    ToolSpec(
        name=GET_CONFIDENCE,
        description="Read the computed confidence value, label and reasons for one course.",
        parameters={
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "A course id."}},
            "required": ["course_id"],
        },
    ),
    ToolSpec(
        name=GET_WEEKLY_LOAD,
        description="Read the busyness score, band and planned study hours for the next weeks.",
        parameters={"type": "object", "properties": {}},
    ),
    ToolSpec(
        name=SIMULATE_PLAN,
        description=(
            "Run the scheduler with one strategy. Changes nothing. Returns a token and a "
            "summary of the plan it would make. You never choose times; the scheduler does."
        ),
        parameters={
            "type": "object",
            "properties": {
                "strategy": {
                    "type": "string",
                    "enum": list(STRATEGIES),
                    "description": (
                        "minimal_change: move only what the change touched. rebalance: "
                        "re-spread all open study time around the change. lighter_days: "
                        "rebalance with less study time per day. shorter_sessions: "
                        "rebalance with shorter study blocks."
                    ),
                }
            },
            "required": ["strategy"],
        },
    ),
    ToolSpec(
        name=COMMIT_PLAN,
        description="Save the plan from one simulate_plan call in this run, by its token.",
        parameters={
            "type": "object",
            "properties": {"token": {"type": "string", "description": "From simulate_plan."}},
            "required": ["token"],
        },
    ),
)

# --------------------------------------------------------------------------------------
# What the store provides (code-computed inputs, loaded once per run)
# --------------------------------------------------------------------------------------

UserId = int


@dataclass(frozen=True)
class CourseInfo:
    """One of the student's courses. `name` is third-party text (from Canvas)."""

    course_id: str
    class_key: str  # matches `Assessment.class_key` and the planner's label map
    name: str


@dataclass(frozen=True)
class PlannerInputs:
    """Everything the planner needs, already computed by code (S1 builds it from the DB)."""

    assessments: tuple[Assessment, ...]  # this student's open assessments
    labels: Mapping[str, str]  # class_key -> effective confidence label
    events: tuple[CalendarEvent, ...] = ()
    # class_key -> planning confidence (the blend of Runway's value and the student's, spec R25).
    confidence: Mapping[str, float] = field(default_factory=dict)
    week_busyness: Mapping[date, int] = field(default_factory=dict)  # Monday -> 0..100


@dataclass(frozen=True)
class PlanVersion:
    """The current plan and its version id (for example "v14"; opaque to the agent)."""

    version_id: str
    plan: Plan


class StaleVersionError(Exception):
    """`commit_plan` was called with `based_on` that is no longer the current version.
    The store changed nothing."""


class AgentStore(Protocol):
    """What S1 must implement over the real tables. Every method is scoped by `user_id`;
    nothing here can reach another student's data.

    Rules for the real implementation (S1):
    1. The caller writes the fact (for example the new due date) **before** the run, so
       `planner_inputs` already holds it.
    2. No database transaction stays open across model calls (a run can take 10 model calls
       with retries). Each method opens and closes its own transaction.
    3. `commit_plan` is atomic: the `plan_versions` row and all its `plan_blocks` rows are
       written in one transaction, or nothing is (an exception leaves no partial rows).
    4. `commit_plan` is a compare-and-set enforced by the database (row lock on the current
       version, or a unique (user_id, parent_version) constraint), not by a process lock. It
       raises `StaleVersionError` (and writes nothing) when the current version is not
       `based_on`."""

    def courses(self, user_id: UserId) -> Sequence[CourseInfo]: ...

    def planner_inputs(self, user_id: UserId) -> PlannerInputs: ...

    def confidence(self, user_id: UserId, course_id: str) -> ConfidenceResult | None:
        """None when the course is not this student's (404-equivalent) or has no value."""
        ...

    def current_plan(self, user_id: UserId) -> PlanVersion: ...

    def commit_plan(
        self, user_id: UserId, *, plan: Plan, based_on: str, run_id: str, reason: str
    ) -> str:
        """Save `plan` as the new current version; return its version id."""
        ...


# --------------------------------------------------------------------------------------
# A run
# --------------------------------------------------------------------------------------

ChangeKind = Literal[
    "date_change", "new_assessment", "cancellation", "grade_posted", "confidence_change", "other"
]


@dataclass(frozen=True)
class ChangeNotice:
    """Why the agent runs. Ids and dates are code values; `quote` is third-party text (the
    announcement sentence) and is only ever sent to the model as an untrusted block."""

    kind: ChangeKind
    course_id: str | None = None
    assessment_id: str | None = None
    old_due: datetime | None = None
    new_due: datetime | None = None
    quote: str | None = None


@dataclass(frozen=True)
class Step:
    """One `agent_steps` row. `kind` is `model`, `tool` or `refused`. Summaries hold no prompt
    text; tool arguments are sanitised and cut to 200 characters."""

    n: int
    kind: Literal["model", "tool", "refused"]
    name: str
    input_summary: str
    output_summary: str

    def trace_line(self) -> str:
        """The admin trace line (contract 3.9). Refused rows start with `REFUSED`."""
        if self.kind == "refused":
            return f"REFUSED {self.name}: {self.output_summary}"
        return f"{self.kind} {self.name}: {self.output_summary}"


@dataclass(frozen=True)
class RunContext:
    """Set by the caller (S1). `user_id` is the signed-in student and is never taken from the
    model. `run_id` is the `agent_runs` id. `now` is the only clock the run uses.
    `token_factory` returns a fresh token string (default: `sim_` + 24 random hex); tests
    pass a deterministic one. `on_step` is called with each trace row as it is made; an
    exception from it is logged (type only) and ignored, so the run and its result survive."""

    user_id: UserId
    run_id: str
    now: datetime
    change: ChangeNotice
    trigger: str = "sync"
    token_factory: Callable[[], str] | None = None
    on_step: Callable[[Step], None] | None = None


@dataclass(frozen=True)
class Explanation:
    """Contract section 1 AI text object. `text` is null unless the number guard passed."""

    text: str | None
    state: Literal["ai", "basic"]
    numbers_checked: bool

    def to_contract(self) -> dict[str, Any]:
        return {"text": self.text, "state": self.state, "numbersChecked": self.numbers_checked}


BASIC_EXPLANATION = Explanation(text=None, state="basic", numbers_checked=False)

RunResult = Literal["committed", "basic", "no_change", "conflict"]


@dataclass(frozen=True)
class AgentResult:
    """What a run returns. S1 writes `agent_runs` (result, tokens), `agent_steps` (steps) and
    the decision card (explanation, plan_from, plan_to).

    - `result`: `committed` (the agent committed a simulated plan), `basic` (the code fallback
      made and committed the plan), `no_change` (the chosen plan equals the base plan by
      `plan_digest`; nothing saved), `conflict` (the plan changed during the run and again
      during the fallback retry; nothing saved).
    - `source`: who made `plan` (`agent` or `fallback`); `plan` is the base plan when nothing
      was saved. `base_plan` is the plan the run (or the fallback retry) started from, so S1
      can build the card's `changed` text with `plandiff.diff(base_plan, plan)` and S3 can
      store the diff for Undo without re-reading a version that may have moved.
    - `fallback_reason`: why the fallback ran (`llm_error:<kind>`, `step_limit`,
      `no_commit`, `commit_failed`, `stale_version`), else None.
    """

    run_id: str
    result: RunResult
    source: Literal["agent", "fallback"]
    plan: Plan
    base_plan: Plan
    plan_from: str
    plan_to: str | None
    explanation: Explanation
    steps: tuple[Step, ...]
    fallback_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0  # sum of model call latencies (from `LLMResult.call`)
    strategy: str | None = None  # the committed simulation's strategy, or DEFAULT_STRATEGY
