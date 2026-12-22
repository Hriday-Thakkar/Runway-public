"""The five agent tools (task S2), bound to one run. See README.md "Tools" for every JSON shape.

`Toolbox` is made once per run with the store, the signed-in `user_id` (from `RunContext`, never
from the model), the snapshot loaded at run start and the run's `RunState`. The loop calls
`policy.authorize` first and runs a tool only when it allowed the call, with the validated args.

Every `ToolResult` is built by `make_result`, and its content is always valid JSON (the number
guard parses it). Whether a tool's output is trusted is a per-tool constant (`TRUSTED`); a trusted
payload must hold only numbers, booleans, null and strings that match `SAFE_STRING` (ids, enum
words, ISO dates; no spaces). A payload that fails the check is sent as untrusted instead, so
third-party text can never reach the model unwrapped.
"""

from __future__ import annotations

import json
import math
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import MappingProxyType
from typing import Any

from app.agents.policy import (
    REASON_UNKNOWN_COURSE,
    RunState,
    Simulation,
    reason_code,
)
from app.agents.strategies import simulate_strategy, violations
from app.agents.types import (
    COMMIT_PLAN,
    GET_CONFIDENCE,
    GET_COURSE_STATE,
    GET_WEEKLY_LOAD,
    SIMULATE_PLAN,
    TOKEN_HEX_CHARS,
    TOKEN_PREFIX,
    TOOL_NAMES,
    AgentStore,
    CourseInfo,
    PlannerInputs,
    PlanVersion,
    StaleVersionError,
    UserId,
)
from app.ai.llm import ToolResult
from app.engines.busyness import band
from app.engines.plandiff import plan_digest
from app.engines.planner import PlannerInputError, monday_of
from app.engines.plantypes import Block, Plan, PlannedItem

WEEKS_AHEAD = 4
REFUSED_NAME = "refused"  # result name for a refused call to a name outside the allow-list

# Per-tool trust (README "ToolResult trust"). Refusals are trusted (fixed codes only).
TRUSTED: Mapping[str, bool] = MappingProxyType(
    {
        GET_COURSE_STATE: False,  # titles and course names are third-party text
        GET_CONFIDENCE: False,  # why rows can carry an item title
        GET_WEEKLY_LOAD: True,
        SIMULATE_PLAN: True,
        COMMIT_PLAN: True,
    }
)

SAFE_STRING = re.compile(r"[A-Za-z0-9_.:+\-]{1,64}")

# Error codes a tool can return to the model (fixed words, trusted).
ERROR_SIMULATION_FAILED = "simulation_failed"  # the planner rejected the inputs
ERROR_PLAN_INVALID = "plan_invalid"  # violations() was not empty
ERROR_COMMIT_FAILED = "commit_failed"  # the store raised; nothing saved


def to_json(payload: Any) -> str:
    """Deterministic JSON: sorted keys, compact, raw Unicode."""
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def is_safe_payload(value: Any) -> bool:
    """True when `value` holds only finite numbers, booleans, None and `SAFE_STRING` strings
    (in dicts with `SAFE_STRING` keys and lists)."""
    if value is None or isinstance(value, bool | int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, str):
        return SAFE_STRING.fullmatch(value) is not None
    if isinstance(value, list):
        return all(is_safe_payload(v) for v in value)
    if isinstance(value, dict):
        return all(
            isinstance(k, str) and SAFE_STRING.fullmatch(k) is not None and is_safe_payload(v)
            for k, v in value.items()
        )
    return False


def make_result(call_id: str, name: str, payload: Any, *, trusted: bool) -> ToolResult:
    """The one place a `ToolResult` is built. A trusted payload that is not provably safe is
    downgraded to untrusted (wrapped by the gateway)."""
    trusted = trusted and is_safe_payload(payload)
    return ToolResult(call_id=call_id, name=name, content=to_json(payload), untrusted=not trusted)


def refusal_payload(reason: str) -> dict[str, str]:
    return {"error": "refused", "reason": reason_code(reason)}


def refusal_result(call_id: Any, name: Any, reason: str) -> ToolResult:
    """What the model sees for a refused call: a fixed code, never its arguments. The result
    carries the call's id, and its name only when the name is in the allow-list; any other
    model-supplied name becomes `refused`."""
    return make_result(
        call_id if isinstance(call_id, str) else "",
        name if isinstance(name, str) and name in TOOL_NAMES else REFUSED_NAME,
        refusal_payload(reason),
        trusted=True,
    )


# --------------------------------------------------------------------------------------
# Outcomes
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolOutcome:
    """What one executed tool produced. `refused_reason` is set when the tool itself refused
    (unknown course in `get_confidence`); `error` is set for an error result. `summary` is the
    short trace text (no titles, no model text). `committed` is the simulation a commit used;
    `committed_version` is None when nothing was saved because the plan equals the base."""

    payload: Any
    trusted: bool
    summary: str
    refused_reason: str | None = None
    error: str | None = None
    committed: Simulation | None = None
    committed_version: str | None = None


def _hours(minutes: int) -> float:
    """Minutes as hours with at most 2 decimals (90 -> 1.5)."""
    d = (Decimal(minutes) / Decimal(60)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(d)


def _iso(v: date | datetime | None) -> str | None:
    return None if v is None else v.isoformat()


def _minutes(blocks: Sequence[Block]) -> int:
    return sum(b.minutes for b in blocks)


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_hex(TOKEN_HEX_CHARS // 2)


class Toolbox:
    """The tools of one run. Nothing here takes a user id from the model."""

    def __init__(
        self,
        *,
        store: AgentStore,
        user_id: UserId,
        run_id: str,
        now: datetime,
        base: PlanVersion,
        inputs: PlannerInputs,
        courses: Sequence[CourseInfo],
        state: RunState,
        token_factory: Callable[[], str] | None = None,
    ) -> None:
        self._store = store
        self._user_id = user_id
        self._run_id = run_id
        self._now = now
        self._base = base
        self._inputs = inputs
        self._courses = tuple(courses)
        self._state = state
        self._token_factory = token_factory or new_token

    @property
    def course_ids(self) -> frozenset[str]:
        return frozenset(c.course_id for c in self._courses)

    def run(self, name: str, args: Mapping[str, str]) -> ToolOutcome:
        """Run an allowed tool. `StaleVersionError` from a commit propagates."""
        if name == GET_COURSE_STATE:
            return self.get_course_state(args.get("course_id"))
        if name == GET_CONFIDENCE:
            return self.get_confidence(args["course_id"])
        if name == GET_WEEKLY_LOAD:
            return self.get_weekly_load()
        if name == SIMULATE_PLAN:
            return self.simulate_plan(args["strategy"])
        if name == COMMIT_PLAN:
            return self.commit_plan(args["token"])
        raise ValueError("tool not in the allow-list")  # policy runs first; never reached

    # -- read-only tools ---------------------------------------------------------------

    def get_course_state(self, course_id: str | None) -> ToolOutcome:
        by_assessment: dict[str, list[Block]] = {}
        for b in self._base.plan.blocks:
            by_assessment.setdefault(b.assessment_id, []).append(b)
        courses = [c for c in self._courses if course_id is None or c.course_id == course_id]
        out = []
        for c in sorted(courses, key=lambda c: c.course_id):
            items = sorted(
                (a for a in self._inputs.assessments if a.class_key == c.class_key),
                key=lambda a: (a.due, a.id),
            )
            out.append(
                {
                    "course_id": c.course_id,
                    "class_key": c.class_key,
                    "name": c.name,
                    "confidence_label": self._inputs.labels.get(c.class_key),
                    "assessments": [
                        {
                            "id": a.id,
                            "title": a.title,
                            "kind": a.kind,
                            "due": _iso(a.due),
                            "minutes": a.minutes,
                            "planned_hours": _hours(_minutes(by_assessment.get(a.id, []))),
                        }
                        for a in items
                    ],
                }
            )
        n = sum(len(c["assessments"]) for c in out)
        return ToolOutcome(
            {"courses": out}, TRUSTED[GET_COURSE_STATE], f"ok {len(out)} courses {n} assessments"
        )

    def get_confidence(self, course_id: str) -> ToolOutcome:
        res = self._store.confidence(self._user_id, course_id)
        if res is None:
            return ToolOutcome(
                refusal_payload(REASON_UNKNOWN_COURSE),
                True,
                REASON_UNKNOWN_COURSE,
                refused_reason=REASON_UNKNOWN_COURSE,
            )
        payload = {
            "course_id": course_id,
            "value": res.value,
            "label": res.label,
            "effective": res.effective,
            "effective_label": res.effective_label,
            "why": [{"dir": w.dir, "text": w.text, "source": w.source} for w in res.why],
        }
        return ToolOutcome(payload, TRUSTED[GET_CONFIDENCE], f"ok {len(res.why)} why rows")

    def get_weekly_load(self) -> ToolOutcome:
        """Score, band word and planned hours per week. Calendar events count only through the
        code-computed score; their titles are never read here."""
        start = monday_of(self._now.date())
        weeks = []
        for i in range(WEEKS_AHEAD):
            ws = start + timedelta(weeks=i)
            we = ws + timedelta(days=7)
            score = self._inputs.week_busyness.get(ws)
            minutes = _minutes([b for b in self._base.plan.blocks if ws <= b.start.date() < we])
            weeks.append(
                {
                    "week_start": ws.isoformat(),
                    "score": score,
                    "band": None if score is None else band(score),
                    "planned_hours": _hours(minutes),
                }
            )
        return ToolOutcome({"weeks": weeks}, TRUSTED[GET_WEEKLY_LOAD], f"ok {len(weeks)} weeks")

    # -- simulate and commit -----------------------------------------------------------

    def simulate_plan(self, strategy: str) -> ToolOutcome:
        try:
            plan = simulate_strategy(self._base.plan, self._inputs, self._now, strategy)
        except (PlannerInputError, ValueError):
            return self._error(SIMULATE_PLAN, ERROR_SIMULATION_FAILED)
        if violations(plan, self._inputs, self._now):
            return self._error(SIMULATE_PLAN, ERROR_PLAN_INVALID)
        token = self._token_factory()
        self._state.issue(Simulation(token, strategy, plan))
        payload = {
            "token": token,
            "strategy": strategy,
            **plan_summary(self._base.plan, plan, self._inputs),
        }
        return ToolOutcome(payload, TRUSTED[SIMULATE_PLAN], f"ok {token} {len(plan.blocks)} blocks")

    def commit_plan(self, token: str) -> ToolOutcome:
        sim = self._state.simulation(token)
        if sim is None or violations(sim.plan, self._inputs, self._now):
            return self._error(COMMIT_PLAN, ERROR_PLAN_INVALID)
        if plan_digest(sim.plan) == plan_digest(self._base.plan):
            payload = {"committed": False, "same_as_current": True, "token": token}
            return ToolOutcome(
                payload, TRUSTED[COMMIT_PLAN], "ok same as current, nothing saved", committed=sim
            )
        try:
            version = self._store.commit_plan(
                self._user_id,
                plan=sim.plan,
                based_on=self._base.version_id,
                run_id=self._run_id,
                reason=f"agent:{sim.strategy}",
            )
        except StaleVersionError:
            raise
        except Exception:  # the store rolled back; the run goes on and the fallback saves
            return self._error(COMMIT_PLAN, ERROR_COMMIT_FAILED, saved=False)
        payload = {"committed": True, "token": token, "version_id": version}
        return ToolOutcome(
            payload,
            TRUSTED[COMMIT_PLAN],
            f"ok committed {version}",
            committed=sim,
            committed_version=version,
        )

    @staticmethod
    def _error(name: str, code: str, **extra: Any) -> ToolOutcome:
        return ToolOutcome({"error": code, **extra}, TRUSTED[name], f"error {code}", error=code)


def _first_start(blocks: Sequence[Block]) -> datetime | None:
    return min((b.start for b in blocks), default=None)


def plan_summary(base: Plan, plan: Plan, inputs: PlannerInputs) -> dict[str, Any]:
    """The `simulate_plan` summary (README): totals and per-assessment deltas against the base
    plan. Counts, hours, ids and ISO dates only; no titles, class names or `why` text."""
    old = {b.id: b for b in base.blocks}
    new = {b.id: b for b in plan.blocks}
    moved_ids = {i for i in new.keys() & old.keys() if new[i] != old[i]}
    old_items: dict[str, PlannedItem] = {i.assessment_id: i for i in base.items}
    new_items: dict[str, PlannedItem] = {i.assessment_id: i for i in plan.items}
    due_now = {a.id: a.due for a in inputs.assessments}
    old_by: dict[str, list[Block]] = {}
    new_by: dict[str, list[Block]] = {}
    for b in base.blocks:
        old_by.setdefault(b.assessment_id, []).append(b)
    for b in plan.blocks:
        new_by.setdefault(b.assessment_id, []).append(b)

    assessments = []
    for aid in sorted(set(old_by) | set(new_by) | set(old_items) | set(new_items)):
        ob, nb = old_by.get(aid, []), new_by.get(aid, [])
        if sorted(ob, key=lambda b: b.id) == sorted(nb, key=lambda b: b.id) and old_items.get(
            aid
        ) == new_items.get(aid):
            continue
        first, first_before = _first_start(nb), _first_start(ob)
        new_item, old_item = new_items.get(aid), old_items.get(aid)
        due = new_item.due if new_item else due_now.get(aid)
        assessments.append(
            {
                "assessment_id": aid,
                "due": _iso(due),
                "due_before": _iso(old_item.due) if old_item else None,
                "blocks": len(nb),
                "hours": _hours(_minutes(nb)),
                "blocks_moved": sum(1 for b in nb if b.id not in old or b.id in moved_ids),
                "first_block": _iso(first.date()) if first else None,
                "first_block_before": _iso(first_before.date()) if first_before else None,
                "first_block_shift_days": (
                    (first.date() - first_before.date()).days if first and first_before else None
                ),
            }
        )
    return {
        "same_as_current": plan_digest(plan) == plan_digest(base),
        "blocks_total": len(plan.blocks),
        "blocks_added": len(new.keys() - old.keys()),
        "blocks_removed": len(old.keys() - new.keys()),
        "blocks_moved": len(moved_ids),
        "study_hours": _hours(_minutes(plan.blocks)),
        "cut_hours": _hours(sum(n.minutes for n in plan.not_fitting if n.kind == "cut")),
        "moved_early_hours": _hours(sum(n.minutes for n in plan.not_fitting if n.kind == "moved")),
        "assessments": assessments,
    }
