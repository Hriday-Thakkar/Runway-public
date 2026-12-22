"""C3e: on a course's first sync, announcements older than HISTORY_DAYS are history, not news.

They are stored as `processed`, so the pipeline (which reads only `new`) never sends them to the
model. Recent ones, later syncs and edits are read as before. Fixture capturedAt: 2026-11-30.
"""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Announcement, Change
from tests.ingest import test_ingest_router as router
from tests.ingest.test_ingest_router import RAW, pair, post

env = router.env
queued = router.queued

BASELINE = RAW["sync_01_baseline"]


def copy(raw: dict) -> dict:
    return json.loads(json.dumps(raw))


def states(engine) -> dict[int, str]:
    with Session(engine) as db:
        return {a.canvas_id: a.state for a in db.scalars(select(Announcement))}


def test_first_sync_stores_old_announcements_as_history(env):
    _, engine, client, maya, _, _ = env
    assert post(client, pair(engine, maya.id), BASELINE).status_code == 202
    # 290 (Nov 16), 291 (Nov 13), 293 (Nov 18) are over 7 days before Nov 30; 292, 294 are Nov 25.
    assert states(engine) == {
        290: "processed",
        291: "processed",
        292: "new",
        293: "processed",
        294: "new",
    }
    with Session(engine) as db:
        kinds = [c.kind for c in db.scalars(select(Change)) if c.entity_type == "announcement"]
    assert len(kinds) == 5  # still a change each, as the spec's first-sync rule says


def test_an_old_announcement_on_a_later_sync_is_still_read(env):
    """Once a course has announcements, a newly seen one is news whatever its date (the extension
    may have been offline for a while)."""
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, BASELINE)
    raw = copy(BASELINE)
    raw["capturedAt"] = "2026-11-30T08:00:00-06:00"
    late = copy(raw["announcements"][0])
    late.update(id=900, title="Reminder", postedAt="2026-11-01T10:00:00-06:00")
    raw["announcements"].append(late)
    post(client, token, raw)
    assert states(engine)[900] == "new"


def test_a_course_added_later_gets_the_same_rule(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    first = copy(BASELINE)
    first["announcements"] = [a for a in first["announcements"] if a["courseId"] != 4411]
    post(client, token, first)
    assert 290 not in states(engine)
    post(client, token, BASELINE)  # course 4411's announcements arrive for the first time
    assert states(engine)[290] == "processed"


def test_editing_a_history_announcement_sends_it_to_be_read(env):
    _, engine, client, maya, _, _ = env
    token = pair(engine, maya.id)
    post(client, token, BASELINE)
    raw = copy(BASELINE)
    raw["capturedAt"] = "2026-11-30T08:00:00-06:00"
    raw["announcements"][0]["body"] += " Update: the exam moved."
    post(client, token, raw)
    assert states(engine)[290] == "new"
