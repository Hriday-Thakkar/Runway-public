"""The admin console's APIs (docs/api-contract.md 3.9).

Every route here needs the `admin` role (a student or supporter gets 403 `wrong_role`, a visitor
401). Students appear only as a hashed id (`app.builders.admin.student_hash`), never by name or
email. Routes are added as B3 is built; each one goes through `router`, so the role check cannot
be forgotten.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.builders.admin import (
    USAGE_DAYS,
    USER_LIMIT,
    day_start,
    evals_view,
    held_view,
    parse_held_ref,
    parse_run_ref,
    run_ref,
    run_view,
    stats_view,
    student_hash,
    trace_line,
    usage_view,
    users_view,
)
from app.db import get_db
from app.errors import ApiError
from app.models import AgentRun, AgentStep, Announcement, Course, Fact, User
from app.models.types import utcnow

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_role("admin"))])

Db = Annotated[Session, Depends(get_db)]

# The admin reads every student's runs, so these queries have no `user_id` filter on purpose. That
# is safe only because the router requires the admin role, and the answers carry hashed ids.
DEFAULT_LIMIT, MAX_LIMIT = 25, 100
# Waiting for an admin. Status only: the seed and the pipeline name the fact's kind differently.
HELD = (Fact.status == "held",)


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "We couldn't find that.")


@router.get("/runs")
def list_runs(
    request: Request,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> dict:
    """Recent runs of all students, newest first. `cursor` is the id of the last run you got."""
    query = select(AgentRun).order_by(AgentRun.id.desc()).limit(limit + 1)
    if cursor is not None:
        after = parse_run_ref(f"r-{cursor}")
        if after is None:
            raise ApiError(400, "validation_failed", "That page isn't valid.", fields=["cursor"])
        query = query.where(AgentRun.id < after)
    rows = list(db.scalars(query))
    page, more = rows[:limit], len(rows) > limit
    key = request.app.state.settings.id_hash_key
    return {
        "runs": [run_view(run, key) for run in page],
        "nextCursor": str(page[-1].id) if more else None,
    }


@router.get("/runs/{run_id}")
def run_trace(run_id: str, db: Db) -> dict:
    """The run's steps in order. A refused step starts with REFUSED."""
    number = parse_run_ref(run_id)
    run = db.get(AgentRun, number) if number is not None else None
    if run is None:
        raise _not_found()
    steps = db.scalars(select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.n))
    return {"id": run_ref(run.id), "steps": [trace_line(step) for step in steps]}


@router.get("/stats")
def stats(request: Request, db: Db) -> dict:
    """Today's runs (UTC day, or the pinned demo day), and everything held right now."""
    today = day_start(request.app.state.settings.today)
    runs_today = list(db.scalars(select(AgentRun).where(AgentRun.started_at >= today)))
    total = db.scalar(select(func.count()).select_from(Fact).where(*HELD)) or 0
    fresh = db.execute(
        select(func.count(), func.min(Fact.created_at)).where(*HELD, Fact.created_at >= today)
    ).one()
    return stats_view(runs_today, total, (fresh[0], fresh[1]) if fresh[0] else None)


@router.get("/held")
def list_held(request: Request, db: Db) -> dict:
    """Announcements held for review, newest first. Nothing in them is applied to any plan."""
    rows = db.execute(
        select(Fact, Course.code)
        .outerjoin(
            Announcement,
            (Fact.source_type == "announcement")
            & (Announcement.id == Fact.source_id)
            & (Announcement.user_id == Fact.user_id),
        )
        .outerjoin(Course, Course.id == Announcement.course_id)
        .where(*HELD)
        .order_by(Fact.created_at.desc(), Fact.id.desc())
    )
    key = request.app.state.settings.id_hash_key
    return {"items": [held_view(fact, code, key) for fact, code in rows]}


def _resolve(db: Session, request: Request, admin: User, item_id: str, outcome: str) -> Response:
    """Close a held item as `released` or `discarded` and log who did it.

    Neither applies anything: a held item stores no extraction (`value` is empty, because the
    pipeline stops before extracting), so releasing means "an admin reviewed it and it is not a
    threat", and the student's plan does not change. The closing is one conditional UPDATE, so
    two admins racing cannot both win; the loser gets 404, as for an item never there.
    """
    number = parse_held_ref(item_id)
    fact = db.get(Fact, number) if number is not None else None
    if fact is None:
        raise _not_found()
    closed = db.execute(
        update(Fact).where(Fact.id == fact.id, Fact.status == "held").values(status="reverted")
    ).rowcount
    if closed != 1:
        db.rollback()
        raise _not_found()
    now = utcnow()
    who = student_hash(admin.id, request.app.state.settings.id_hash_key)
    run = AgentRun(
        user_id=fact.user_id, trigger="admin", result=outcome, started_at=now, finished_at=now
    )
    db.add(run)
    db.flush()
    db.add(
        AgentStep(
            user_id=fact.user_id,
            run_id=run.id,
            n=1,
            kind="tool",
            name=f"{'release' if outcome == 'released' else 'discard'}_held",
            input_summary=f"fact {fact.id} by admin {who}",
            output_summary=f"{outcome}; the plan was not changed",
        )
    )
    db.commit()
    return Response(status_code=204)


@router.post("/held/{item_id}/release")
def release_held(
    item_id: str, request: Request, db: Db, admin: Annotated[User, Depends(require_role("admin"))]
) -> Response:
    """The admin has reviewed the item and it is not a threat. Nothing is applied (see above)."""
    return _resolve(db, request, admin, item_id, "released")


@router.post("/held/{item_id}/discard")
def discard_held(
    item_id: str, request: Request, db: Db, admin: Annotated[User, Depends(require_role("admin"))]
) -> Response:
    """The admin has reviewed the item and it stays out."""
    return _resolve(db, request, admin, item_id, "discarded")


EVAL_DIR = Path(__file__).resolve().parents[3] / "eval"  # `/eval` in the image


@router.get("/evals")
def evals(request: Request) -> dict:
    """The latest evaluation run, grouped. 404 when no run (or no case list) is on this server."""
    folder = Path(request.app.state.settings.eval_dir or EVAL_DIR)
    try:
        results = json.loads((folder / "results.json").read_text(encoding="utf-8"))
        lines = (folder / "cases.jsonl").read_text(encoding="utf-8").splitlines()
        cases = [json.loads(line) for line in lines if line.strip()]
        if not isinstance(results, dict):
            raise ValueError("results.json is not an object")
    except (OSError, ValueError):
        raise ApiError(
            404, "not_found", "There are no evaluation results on this server."
        ) from None
    return evals_view(results, [c for c in cases if isinstance(c, dict)])


@router.get("/usage")
def usage(request: Request, db: Db) -> dict:
    """Tokens (in millions) and cost per day for the last 30 days."""
    since = day_start(request.app.state.settings.today) - timedelta(days=USAGE_DAYS - 1)
    return usage_view(list(db.scalars(select(AgentRun).where(AgentRun.started_at >= since))))


@router.get("/users")
def users(request: Request, db: Db) -> dict:
    """Accounts by hashed id and role, newest first (at most 500). Never a name or email."""
    rows = db.scalars(select(User).order_by(User.id.desc()).limit(USER_LIMIT))
    return users_view(list(rows), request.app.state.settings.id_hash_key)
