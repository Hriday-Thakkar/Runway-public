"""Changing the plan: mark a block done, and restore an earlier version (docs/api-contract.md 3.4).

- `POST /api/plan/blocks/{id}/done` (student, CSRF): `{ "done": true }` (the default) or
  `{ "done": false }`. It changes the block in the current version and its stored plan, and
  makes no new version. A block that starts after today cannot be marked done: 409 `not_started`.
- `POST /api/plan/versions/{v}/restore` (student, CSRF): `{ "basedOnVersion": "v15" }`. Saves the
  chosen version again as the newest one (so the history shows what happened) and makes it
  current. 409 `plan_conflict` when `basedOnVersion` is no longer current, 409 `not_restorable`
  for a version that has no saved plan. Restoring the current version changes nothing.

Both answer `{ "plan": <this week>, "planVersion": "v16" }`. Only this student's blocks and
versions are visible; anything else is 404. Skip, move, free slots and the glance preview need the
planner and are not here.
"""

from __future__ import annotations

import copy
import re
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.builders.plan import plan_view
from app.builders.student import StudentData, load_student, monday_of
from app.db import get_db
from app.errors import ApiError
from app.models import PlanBlock, PlanVersion, User, repo
from app.pipeline import store

router = APIRouter(tags=["plan"])

Student = Annotated[User, Depends(require_role("student"))]
Db = Annotated[Session, Depends(get_db)]
VERSION = re.compile(r"^v(\d{1,9})$")


class DoneBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    done: bool = True


class RestoreBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    basedOnVersion: Annotated[str, Field(pattern=r"^v\d{1,9}$")]  # noqa: N815 (the contract's name)


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "We couldn't find that.")


def _conflict() -> ApiError:
    return ApiError(
        409,
        "plan_conflict",
        "Your plan changed while you were looking. Reload to see the latest.",
    )


def _answer(request: Request, user: User, db: Session) -> dict:
    data: StudentData = load_student(user, db, request.app.state.settings.today)
    plan = data.plan
    return {
        "plan": plan_view(data, monday_of(data.today)),
        "planVersion": f"v{plan.version_no}" if plan else "v0",
    }


@router.post("/plan/blocks/{block_id}/done")
def mark_done(
    block_id: str, request: Request, user: Student, db: Db, body: DoneBody | None = None
) -> dict:
    done = True if body is None else body.done
    for _ in range(3):
        # Take the current version's lock first (a skip or move in flight holds it), then read.
        store.lock_current_version(db, user.id)
        data = load_student(user, db, request.app.state.settings.today)
        block = next((b for b in data.blocks if b.block_key == block_id), None)
        if data.plan is None or block is None:
            raise _not_found()
        if done and data.local(block.starts_at).date() > data.today:
            raise ApiError(409, "not_started", "That study block hasn't started yet.")
        block.done = done
        snapshot = copy.deepcopy(data.plan.snapshot)
        for stored in snapshot.get("blocks", []) if isinstance(snapshot, dict) else []:
            if isinstance(stored, dict) and stored.get("id") == block_id:
                stored["done"] = done
        data.plan.snapshot = snapshot  # a new object, so the change is saved
        db.flush()  # the write lock is ours from here
        current = repo.current_plan_version(user.id, db)
        if current is not None and current.id == data.plan.id:
            db.commit()
            return _answer(request, user, db)
        # A skip, move or restore saved a newer version while we read: our mark went onto a
        # plan that is no longer the current one. Throw it away and mark the current one.
        db.rollback()
    raise _conflict()


@router.post("/plan/versions/{version}/restore")
def restore_version(
    version: str, body: RestoreBody, request: Request, user: Student, db: Db
) -> dict:
    wanted = VERSION.match(version)
    target = None if wanted is None else repo.get_plan_version(user.id, db, int(wanted.group(1)))
    current = repo.current_plan_version(user.id, db)
    if target is None or current is None:
        raise _not_found()
    if f"v{current.version_no}" != body.basedOnVersion:
        raise _conflict()
    if target.id == current.id:
        return _answer(request, user, db)  # already there: the same answer again
    blocks = repo.list_plan_blocks(user.id, db, target.id)
    if not target.snapshot or not blocks:
        raise ApiError(
            409, "not_restorable", "That version can't be restored: no plan was saved for it."
        )

    newest = repo.list_plan_versions(user.id, db)[0].version_no
    restored = PlanVersion(
        user_id=user.id,
        version_no=newest + 1,
        reason=f"Restored v{target.version_no}.",
        is_current=True,
        snapshot=copy.deepcopy(target.snapshot),
    )
    current.is_current = False
    db.add(restored)
    try:
        db.flush()
        db.add_all(_copy_blocks(user.id, restored.id, blocks))
        db.commit()
    except IntegrityError:
        db.rollback()  # another request saved the next version first
        raise _conflict() from None
    return _answer(request, user, db)


def _copy_blocks(user_id: int, version_id: int, blocks: list[PlanBlock]) -> list[PlanBlock]:
    return [
        PlanBlock(
            user_id=user_id,
            plan_version_id=version_id,
            block_key=b.block_key,
            course_id=b.course_id,
            assessment_id=b.assessment_id,
            title=b.title,
            starts_at=b.starts_at,
            ends_at=b.ends_at,
            why_text=b.why_text,
            done=b.done,
            skipped=b.skipped,
        )
        for b in blocks
    ]
