"""Assessment types are re-derived on every sync, so a rule fix reaches rows stored before it.

A real account had "Final Project …" items stored as `final`; Home counts teaching weeks up to
the first final, so an early one read "Week 6 of 6" in December.
"""

from __future__ import annotations

import json

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Assessment
from tests.ingest import test_ingest_router as router
from tests.ingest.test_ingest_router import RAW, pair, post

env = router.env
queued = router.queued


def with_proposal() -> dict:
    raw = json.loads(json.dumps(RAW["sync_01_baseline"]))
    extra = json.loads(json.dumps(raw["assignments"][0]))
    extra.update(id=990, name="Final Project Proposal", isQuiz=False)
    raw["assignments"].append(extra)
    return raw


def type_of(engine, canvas_id: int) -> str:
    with Session(engine) as db:
        return db.scalar(select(Assessment.type).where(Assessment.canvas_id == canvas_id))


def test_a_final_project_is_stored_as_a_project(env):
    _, engine, client, maya, _, _ = env
    assert post(client, pair(engine, maya.id), with_proposal()).status_code == 202
    assert type_of(engine, 990) == "project"


def test_a_row_typed_by_the_old_rule_is_fixed_on_the_next_sync(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    raw = with_proposal()
    post(client, token, raw)
    with Session(engine) as db:  # what the old rule stored
        db.execute(update(Assessment).where(Assessment.canvas_id == 990).values(type="final"))
        db.commit()
    raw["capturedAt"] = "2026-11-30T08:00:00-06:00"
    post(client, token, raw)
    assert type_of(engine, 990) == "project"
