"""In-memory `AgentStore`: the reference implementation of the Protocol in `types.py`.

Used by tests and local work until S1 wires the real repositories. It behaves like the database
should: every read is scoped by `user_id`, and `commit_plan` is all-or-nothing (a failure while
writing blocks rolls back the version row and every block already written).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from app.agents.types import (
    CourseInfo,
    PlannerInputs,
    PlanVersion,
    StaleVersionError,
    UserId,
)
from app.engines.confidence import ConfidenceResult
from app.engines.plantypes import Block, Plan


@dataclass
class _UserData:
    courses: list[CourseInfo]
    inputs: PlannerInputs
    confidence: dict[str, ConfidenceResult]  # course_id -> result
    versions: list[PlanVersion] = field(default_factory=list)  # last one is current


@dataclass(frozen=True)
class VersionRow:
    """A `plan_versions` row."""

    user_id: UserId
    version_id: str
    run_id: str | None
    reason: str


@dataclass(frozen=True)
class BlockRow:
    """A `plan_blocks` row."""

    version_id: str
    block: Block


def _next_version(current: str, count: int) -> str:
    """`v14` -> `v15`; any other id format gets `v<count + 1>`."""
    if current.startswith("v") and current[1:].isdigit():
        return f"v{int(current[1:]) + 1}"
    return f"v{count + 1}"


class InMemoryAgentStore:
    """`commit_hook(i)` is called after the i-th block row is written (from 1); a test can make
    it raise to check that a failed commit leaves no partial rows."""

    def __init__(self, *, commit_hook: Callable[[int], None] | None = None) -> None:
        self._users: dict[UserId, _UserData] = {}
        self._lock = threading.Lock()
        self.version_rows: list[VersionRow] = []
        self.block_rows: list[BlockRow] = []
        self.commit_hook = commit_hook

    # -- setup -------------------------------------------------------------------------

    def add_user(
        self,
        user_id: UserId,
        *,
        courses: Sequence[CourseInfo],
        inputs: PlannerInputs,
        confidence: Mapping[str, ConfidenceResult] | None = None,
        plan: Plan,
        version_id: str = "v1",
    ) -> None:
        """Register a student with a starting plan (written as its first version row)."""
        with self._lock:
            self._users[user_id] = _UserData(
                courses=list(courses),
                inputs=inputs,
                confidence=dict(confidence or {}),
                versions=[PlanVersion(version_id, plan)],
            )
            self.version_rows.append(VersionRow(user_id, version_id, None, "initial"))
            self.block_rows.extend(BlockRow(version_id, b) for b in plan.blocks)

    def set_inputs(self, user_id: UserId, inputs: PlannerInputs) -> None:
        with self._lock:
            self._users[user_id].inputs = inputs

    def versions(self, user_id: UserId) -> list[PlanVersion]:
        with self._lock:
            return list(self._users[user_id].versions)

    def version_count(self, user_id: UserId | None = None) -> int:
        """Number of `plan_versions` rows (for one student, or all)."""
        with self._lock:
            return sum(1 for r in self.version_rows if user_id is None or r.user_id == user_id)

    # -- AgentStore --------------------------------------------------------------------

    def _user(self, user_id: UserId) -> _UserData:
        data = self._users.get(user_id)
        if data is None:
            raise KeyError("unknown user")
        return data

    def courses(self, user_id: UserId) -> Sequence[CourseInfo]:
        with self._lock:
            return tuple(self._user(user_id).courses)

    def planner_inputs(self, user_id: UserId) -> PlannerInputs:
        with self._lock:
            return self._user(user_id).inputs

    def confidence(self, user_id: UserId, course_id: str) -> ConfidenceResult | None:
        with self._lock:
            return self._user(user_id).confidence.get(course_id)

    def current_plan(self, user_id: UserId) -> PlanVersion:
        with self._lock:
            return self._user(user_id).versions[-1]

    def commit_plan(
        self, user_id: UserId, *, plan: Plan, based_on: str, run_id: str, reason: str
    ) -> str:
        with self._lock:
            data = self._user(user_id)
            if data.versions[-1].version_id != based_on:
                raise StaleVersionError(f"current version is not {based_on}")
            version_id = _next_version(data.versions[-1].version_id, len(data.versions))
            # One transaction: remember the lengths, write, roll back on any failure.
            n_versions, n_blocks = len(self.version_rows), len(self.block_rows)
            try:
                self.version_rows.append(VersionRow(user_id, version_id, run_id, reason))
                for i, b in enumerate(plan.blocks, 1):
                    self.block_rows.append(BlockRow(version_id, b))
                    if self.commit_hook is not None:
                        self.commit_hook(i)
            except BaseException:
                del self.version_rows[n_versions:]
                del self.block_rows[n_blocks:]
                raise
            data.versions.append(PlanVersion(version_id, plan))
            return version_id
