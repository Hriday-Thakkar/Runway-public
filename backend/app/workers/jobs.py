"""Jobs the queue runs by name (`enqueue("process_sync", sync_id)`, see `queue.py`).

`process_sync` is S1: it reads what ingest stored for one sync and turns it into verified facts,
decision cards and a new plan version. The work is in `app/pipeline/`. The model is reached only
through `app.ai` (the one door), never directly from here.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.agents.loop import Gateway
from app.models import User
from app.pipeline.process import read_syllabi, run_sync
from app.pipeline.timeutil import zone_for


def process_sync(
    sync_id: int,
    *,
    engine: Engine | None = None,
    gateway: Gateway | None = None,
    now: datetime | None = None,
) -> None:
    """Process the sync `sync_id`. The queue passes only the id; the keyword arguments are for
    tests. Never raises: a failure marks the sync `failed` and is logged without any text from
    Canvas. Running it again for a finished sync changes nothing."""
    from app.ai.llm import get_gateway
    from app.db import get_engine

    run_sync(
        sync_id,
        engine=engine or get_engine(),
        gateway=gateway or get_gateway(),
        now=now or datetime.now(UTC),
    )


def read_syllabus(
    user_id: int,
    course_id: int,
    *,
    engine: Engine | None = None,
    gateway: Gateway | None = None,
    now: datetime | None = None,
) -> None:
    """Read one class's syllabus after the student pasted it in. Never raises."""
    from app.ai.llm import get_gateway
    from app.db import get_engine

    try:
        engine = engine or get_engine()
        with Session(engine) as db:
            user = db.get(User, user_id)
            zone = zone_for(user.timezone) if user is not None else None
        if zone is None:
            return
        read_syllabi(
            engine, gateway or get_gateway(), user_id, now or datetime.now(UTC), zone, course_id
        )
    except Exception as exc:  # noqa: BLE001 - a queued job must not raise
        logging.getLogger(__name__).error("read_syllabus failed (%s)", type(exc).__name__)
