"""Plan diff with exact inverse, for Undo and Redo.

    d = diff(old, new)
    apply(old, d) == new
    apply(new, invert(d)) == old      # exact, including ids, reasons and `why` text

A diff stores whole blocks (before and after), never just ids, so applying its inverse
restores every field. It also stores a SHA-256 digest of the whole serialized plan before
and after (`plan_digest`). `apply(plan, d)` raises `PlanConflict` unless
`plan_digest(plan) == d.before_digest`, i.e. unless `plan` serializes exactly like the plan
the diff was made from (same blocks, every field, same `not_fitting` and `items`). An extra
block or an untouched block marked done since is therefore refused, not guessed at.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.engines.plantypes import Block, NotFit, Plan, PlannedItem

DIFF_FORMAT_VERSION = 1


class PlanConflict(ValueError):
    """The plan does not match the state the diff expects."""


def plan_digest(plan: Plan) -> str:
    """SHA-256 of the plan's canonical JSON form (`Plan.to_dict`, sorted keys)."""
    raw = json.dumps(plan.to_dict(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class BlockChange:
    kind: str  # "moved" | "done" | "undone" | "changed"
    before: Block
    after: Block


@dataclass(frozen=True)
class PlanDiff:
    added: tuple[Block, ...]  # sorted by id
    removed: tuple[Block, ...]  # sorted by id
    changed: tuple[BlockChange, ...]  # sorted by block id
    not_fitting_before: tuple[NotFit, ...]
    not_fitting_after: tuple[NotFit, ...]
    items_before: tuple[PlannedItem, ...]
    items_after: tuple[PlannedItem, ...]
    before_digest: str
    after_digest: str

    @property
    def is_empty(self) -> bool:
        return self.before_digest == self.after_digest

    def counts(self) -> dict[str, int]:
        out = {"added": len(self.added), "removed": len(self.removed)}
        for kind in ("moved", "done", "undone", "changed"):
            out[kind] = sum(1 for c in self.changed if c.kind == kind)
        return out

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe dict; `PlanDiff.from_dict` reloads an equal diff."""
        return {
            "format": DIFF_FORMAT_VERSION,
            "added": [b.to_dict() for b in self.added],
            "removed": [b.to_dict() for b in self.removed],
            "changed": [
                {"kind": c.kind, "before": c.before.to_dict(), "after": c.after.to_dict()}
                for c in self.changed
            ],
            "not_fitting_before": [n.to_dict() for n in self.not_fitting_before],
            "not_fitting_after": [n.to_dict() for n in self.not_fitting_after],
            "items_before": [i.to_dict() for i in self.items_before],
            "items_after": [i.to_dict() for i in self.items_after],
            "before_digest": self.before_digest,
            "after_digest": self.after_digest,
        }

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> PlanDiff:
        if d.get("format") != DIFF_FORMAT_VERSION:
            raise ValueError(f"unknown diff format {d.get('format')!r}")
        return cls(
            added=tuple(Block.from_dict(b) for b in d["added"]),
            removed=tuple(Block.from_dict(b) for b in d["removed"]),
            changed=tuple(
                BlockChange(c["kind"], Block.from_dict(c["before"]), Block.from_dict(c["after"]))
                for c in d["changed"]
            ),
            not_fitting_before=tuple(NotFit.from_dict(n) for n in d["not_fitting_before"]),
            not_fitting_after=tuple(NotFit.from_dict(n) for n in d["not_fitting_after"]),
            items_before=tuple(PlannedItem.from_dict(i) for i in d["items_before"]),
            items_after=tuple(PlannedItem.from_dict(i) for i in d["items_after"]),
            before_digest=str(d["before_digest"]),
            after_digest=str(d["after_digest"]),
        )


def _change_kind(before: Block, after: Block) -> str:
    if (before.start, before.end) != (after.start, after.end):
        return "moved"
    if before.done != after.done:
        return "done" if after.done else "undone"
    return "changed"


def _by_id(blocks: tuple[Block, ...]) -> dict[str, Block]:
    out: dict[str, Block] = {}
    for b in blocks:
        if b.id in out:
            raise PlanConflict(f"duplicate block id {b.id}")
        out[b.id] = b
    return out


def diff(old: Plan, new: Plan) -> PlanDiff:
    a, b = _by_id(old.blocks), _by_id(new.blocks)
    added = tuple(b[i] for i in sorted(b) if i not in a)
    removed = tuple(a[i] for i in sorted(a) if i not in b)
    changed = tuple(
        BlockChange(_change_kind(a[i], b[i]), a[i], b[i])
        for i in sorted(a)
        if i in b and a[i] != b[i]
    )
    return PlanDiff(
        added=added,
        removed=removed,
        changed=changed,
        not_fitting_before=old.not_fitting,
        not_fitting_after=new.not_fitting,
        items_before=old.items,
        items_after=new.items,
        before_digest=plan_digest(old),
        after_digest=plan_digest(new),
    )


def invert(d: PlanDiff) -> PlanDiff:
    return PlanDiff(
        added=d.removed,
        removed=d.added,
        changed=tuple(
            BlockChange(_change_kind(c.after, c.before), c.after, c.before) for c in d.changed
        ),
        not_fitting_before=d.not_fitting_after,
        not_fitting_after=d.not_fitting_before,
        items_before=d.items_after,
        items_after=d.items_before,
        before_digest=d.after_digest,
        after_digest=d.before_digest,
    )


def apply(plan: Plan, d: PlanDiff) -> Plan:
    """Apply a diff to the exact plan it was made from.

    Checks, in order, raising PlanConflict on the first failure: `not_fitting` and `items`
    equal the diff's "before" side; every removed or changed block is present and equal to
    its stored "before" copy; no added id exists yet; and finally the whole plan's digest
    equals `before_digest` (catches extra blocks and edits to untouched blocks). The result
    is checked against `after_digest` too.
    """
    blocks = _by_id(plan.blocks)
    if plan.not_fitting != d.not_fitting_before or plan.items != d.items_before:
        raise PlanConflict("plan metadata does not match the diff")
    for r in d.removed:
        if blocks.get(r.id) != r:
            raise PlanConflict(f"block {r.id} to remove is missing or different")
        del blocks[r.id]
    for c in d.changed:
        if c.before.id != c.after.id:
            raise PlanConflict("a change cannot rename a block")
        if blocks.get(c.before.id) != c.before:
            raise PlanConflict(f"block {c.before.id} to change is missing or different")
        blocks[c.after.id] = c.after
    for x in d.added:
        if x.id in blocks:
            raise PlanConflict(f"block {x.id} to add already exists")
        blocks[x.id] = x
    if plan_digest(plan) != d.before_digest:
        raise PlanConflict("plan is not the one this diff was made from")
    ordered = tuple(sorted(blocks.values(), key=lambda b: (b.start, b.id)))
    out = Plan(blocks=ordered, not_fitting=d.not_fitting_after, items=d.items_after)
    if plan_digest(out) != d.after_digest:
        raise PlanConflict("applying the diff did not give the expected plan")
    return out
