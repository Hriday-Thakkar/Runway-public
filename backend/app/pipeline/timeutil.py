"""Moving between the database (aware UTC) and the local wall-clock times the AI contracts use.

The extractor and verifier work in naive local time of the student's zone ("Friday 11:00 am");
the database stores UTC; the planner wants aware times in the student's zone. All three
conversions live here so the daylight-saving rules are written once.

A local time that does not exist (02:30 on the spring-forward day) is read as the instant after the
gap, and one that happens twice (01:30 on the fall-back day) as its first occurrence.
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_ZONE = "America/Chicago"


def zone_for(name: str | None) -> ZoneInfo:
    """The student's zone; an unknown or empty name falls back to `DEFAULT_ZONE`."""
    try:
        return ZoneInfo(name or DEFAULT_ZONE)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return ZoneInfo(DEFAULT_ZONE)


def to_local(moment: datetime, zone: ZoneInfo) -> datetime:
    """An aware datetime in `zone`. Naive input is read as UTC (the database's convention)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(zone)


def to_naive_local(moment: datetime, zone: ZoneInfo) -> datetime:
    """The wall-clock time in `zone` with no zone attached (what `app.ai.contracts` uses)."""
    return to_local(moment, zone).replace(tzinfo=None)


def from_naive_local(naive: datetime, zone: ZoneInfo) -> datetime:
    """The aware UTC instant for a wall-clock time in `zone` (see the module docstring)."""
    if naive.tzinfo is not None:
        raise ValueError("expected a naive local datetime")
    return naive.replace(tzinfo=zone, fold=0).astimezone(UTC)
