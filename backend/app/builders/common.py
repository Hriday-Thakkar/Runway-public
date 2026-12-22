"""Small helpers every builder shares."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.builders.student import StudentData


def iso(data: StudentData, moment: datetime | None) -> str | None:
    """ISO 8601 in the student's zone with its offset ("2026-12-11T11:00:00-06:00")."""
    return None if moment is None else data.local(moment).isoformat(timespec="seconds")


def iso_required(data: StudentData, moment: datetime) -> str:
    return data.local(moment).isoformat(timespec="seconds")


def ai_text(text: str | None, state: str, numbers_checked: bool) -> dict[str, Any]:
    """Words a model may have written. In the basic state there are no words, only numbers."""
    shown = text if state == "ai" else None
    return {"text": shown, "state": state, "numbersChecked": bool(numbers_checked and shown)}


def round1(value: float) -> float:
    return round(value, 1)


def initials(name: str) -> str:
    """ "Kelly Brooks" -> "KB"; one word gives one letter."""
    words = name.split()
    if not words:
        return ""
    ends = [words[0]] if len(words) == 1 else [words[0], words[-1]]
    return "".join(word[0] for word in ends).upper()
