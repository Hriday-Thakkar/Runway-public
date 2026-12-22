"""Frozen dataclasses shared by the planner and the plan diff.

All collections are tuples sorted in a fixed order, so two plans built from the same
input compare equal and have identical `repr` (byte-identical output).

`Plan.to_dict()` / `Plan.from_dict()` give a JSON-safe form (datetimes as ISO 8601 with
their UTC offset) that reloads to an equal plan. Store the whole dict (blocks, reasons,
`why`, `not_fitting` and `items`): `replan` needs `items` to keep a minimal diff and
`apply` needs every field to match.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import date, datetime
from typing import Any

PLAN_FORMAT_VERSION = 1


def _out(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return v


def _to_dict(obj: Any) -> dict[str, Any]:
    return {f.name: _out(getattr(obj, f.name)) for f in fields(obj)}


def _dt(v: Any) -> datetime:
    if not isinstance(v, str):
        raise ValueError(f"expected an ISO datetime string, got {v!r}")
    return datetime.fromisoformat(v)


def _check_keys(d: Mapping[str, Any], cls: type) -> None:
    expected = sorted(f.name for f in fields(cls))
    if sorted(d) != expected:
        raise ValueError(f"{cls.__name__}: expected keys {expected}, got {sorted(d)}")


KINDS = ("quiz", "essay", "project", "exam", "final")


@dataclass(frozen=True)
class Assessment:
    """Something to prepare for. `minutes` is the total study time; None uses the default."""

    id: str
    class_key: str
    title: str
    kind: str  # one of KINDS ("exam" is a midterm)
    due: datetime
    minutes: int | None = None


@dataclass(frozen=True)
class CalendarEvent:
    id: str
    title: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class BlockReason:
    """Structured reason behind a block (the Why tooltip is rendered from it)."""

    code: str  # "lead_time" | "moved_earlier"
    assessment_id: str
    class_key: str
    kind: str
    label: str  # confidence label used for the lead time
    due: datetime
    lead_days: int  # from LeadTimePolicy (label + kind)
    busy_pull_days: int  # extra days because the due week is busy
    busy_week_score: int | None  # busyness score of the due week, when known

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> BlockReason:
        _check_keys(d, cls)
        return cls(**{**d, "due": _dt(d["due"])})


@dataclass(frozen=True)
class Block:
    id: str  # "blk_<assessment id>_<seq>", stable across replans
    assessment_id: str
    class_key: str
    title: str
    start: datetime
    end: datetime
    done: bool
    reason: BlockReason
    why: str  # template sentence filled from `reason`

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)

    def to_dict(self) -> dict[str, Any]:
        return {**_to_dict(self), "reason": self.reason.to_dict()}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Block:
        _check_keys(d, cls)
        return cls(
            **{
                **d,
                "start": _dt(d["start"]),
                "end": _dt(d["end"]),
                "reason": BlockReason.from_dict(d["reason"]),
            }
        )


@dataclass(frozen=True)
class NotFit:
    """Work that was cut or moved outside its normal window (feeds `notEverythingFits`)."""

    kind: str  # "cut" | "moved"
    assessment_id: str
    class_key: str
    minutes: int
    reason_code: str  # "no_free_time" | "due_too_soon" | "window_full"
    text: str
    moved_to: date | None = None

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> NotFit:
        _check_keys(d, cls)
        moved = d["moved_to"]
        return cls(**{**d, "moved_to": None if moved is None else date.fromisoformat(moved)})


@dataclass(frozen=True)
class PlannedItem:
    """What the plan assumed about one assessment; `replan` compares these to find changes."""

    assessment_id: str
    class_key: str
    title: str
    kind: str
    due: datetime
    minutes: int
    label: str
    lead_days: int
    busy_pull_days: int

    def to_dict(self) -> dict[str, Any]:
        return _to_dict(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> PlannedItem:
        _check_keys(d, cls)
        return cls(**{**d, "due": _dt(d["due"])})


@dataclass(frozen=True)
class Plan:
    blocks: tuple[Block, ...]  # sorted by (start, id)
    not_fitting: tuple[NotFit, ...]  # sorted by (kind, assessment id)
    items: tuple[PlannedItem, ...]  # sorted by assessment id

    def block(self, block_id: str) -> Block | None:
        for b in self.blocks:
            if b.id == block_id:
                return b
        return None

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe dict (json.dumps works on it); `Plan.from_dict` reloads an equal plan."""
        return {
            "format": PLAN_FORMAT_VERSION,
            "blocks": [b.to_dict() for b in self.blocks],
            "not_fitting": [n.to_dict() for n in self.not_fitting],
            "items": [i.to_dict() for i in self.items],
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Plan:
        if d.get("format") != PLAN_FORMAT_VERSION:
            raise ValueError(f"unknown plan format {d.get('format')!r}")
        if sorted(d) != ["blocks", "format", "items", "not_fitting"]:
            raise ValueError(f"Plan: unexpected keys {sorted(d)}")
        return cls(
            blocks=tuple(Block.from_dict(b) for b in d["blocks"]),
            not_fitting=tuple(NotFit.from_dict(n) for n in d["not_fitting"]),
            items=tuple(PlannedItem.from_dict(i) for i in d["items"]),
        )


EMPTY_PLAN = Plan(blocks=(), not_fitting=(), items=())
