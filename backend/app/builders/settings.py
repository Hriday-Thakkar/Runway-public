"""`GET/PATCH /api/settings` (contract 3.7): the student's choices and what Runway stores."""

from __future__ import annotations

import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.models import User, repo

PROVIDER = {"name": "Gemini on Vertex AI", "note": None}

# Only the sources Runway really reads. There is no email source.
STORED = [
    {
        "source": "Canvas",
        "stored": "Courses, grades, assignments, announcements, syllabi",
        "never": "Never your password or cookies",
    },
    {
        "source": "Canvas calendar",
        "stored": "Course event times, titles and places",
        "never": "Runway never changes your calendar",
    },
    {
        "source": "Your plan",
        "stored": "Every plan version with its reason",
        "never": "Kept until you delete it",
    },
]

# The sync log's first line is written by `app.ingest.store.ingest`; a test pins the wording.
CONNECTED = re.compile(r"^Connected to (\S+)$")


def canvas_host(entries: list) -> str | None:
    """The Canvas host the browser extension last reported, read from the sync log."""
    for entry in entries or []:
        text = entry.get("text") if isinstance(entry, dict) else None
        match = CONNECTED.match(text) if isinstance(text, str) else None
        if match:
            return match.group(1)
    return None


def settings_view(user: User, db: Session) -> dict:
    sync = repo.latest_sync(user.id, db)
    host = last = None
    if sync is not None:
        host = canvas_host(sync.log)
        try:
            zone = ZoneInfo(user.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            zone = ZoneInfo("UTC")
        last = sync.received_at.astimezone(zone).isoformat()
    return {
        "autonomy": user.autonomy,
        "plainBackdrop": user.plain_backdrop,
        "canvasFiles": user.canvas_files,
        "maxFileMb": user.max_file_mb,
        "canvas": {"host": host or "", "lastSyncAt": last},
        "stored": STORED,
        "provider": PROVIDER,
    }
